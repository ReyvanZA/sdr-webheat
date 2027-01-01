"""Scans below 24 MHz with an RTL-SDR Blog V3. Takes the options of rtl_power and prints the same lines.

That dongle has its shortwave input on the second converter (Q). rtl_power can only listen on the first one (I), and hears
just noise there. So this asks librtlsdr for the right input. The library is there already, because rtl_power needs it too.
"""
import ctypes
import ctypes.util
import math
import signal
import sys
import time
from typing import Any, Iterator, NamedTuple, Protocol

import numpy as np

RATE = 2_800_000              # samples in a second, as rtl_power
SKIP, READ = 16384, 131072    # bytes: what is still from the previous frequency, and what counts. Two for each sample


class Dongle(Protocol):
    def tune(self, hz: int) -> None: ...
    def read(self, size: int) -> bytes: ...


class Part(NamedTuple):
    """What the dongle hears at the same time."""
    hz: int                   # where it is tuned
    low: float                # where its first step starts
    steps: int                # how many steps of it count
    size: float               # of one step, in Hz


def parts(lo: float, hi: float, step: float, crop: float) -> tuple[int, list[Part]]:
    """Cuts a range in parts that lie against each other. Also how many steps a whole part has, a power of two."""
    whole = int(2 ** max(4, math.ceil(math.log2(RATE / step))))
    size, count = RATE / whole, math.ceil((hi - lo) / (RATE * (1 - crop)) - 1e-9)
    steps = math.ceil((hi - lo) / count / size / 2) * 2
    return whole, [Part(round(lo + (i + .5) * steps * size), lo + i * steps * size, steps, size) for i in range(count)]


def power(raw: bytes, whole: int, steps: int) -> Any:
    """The strength of the middle steps, on the scale of rtl_power, as a sum over all pieces that fit in it."""
    x = (np.frombuffer(raw, np.uint8).astype(np.float32) - 127.5).view(np.complex64).reshape(-1, whole)
    window = np.hanning(whole + 1)[:-1]       # keeps a strong station from spilling over the whole part
    spectrum = np.fft.fftshift(np.fft.fft((x - x.mean(1, keepdims=True)) * window, axis=1), axes=1)
    edge = (whole - steps) // 2
    return (np.abs(spectrum[:, edge:edge + steps]) ** 2).sum(0) * 65536 / (window ** 2).sum() / whole / RATE


def sweep(dongle: Dongle, whole: int, plan: list[Part], until: float) -> list[tuple[int, Any]]:
    """Goes across all parts until it is time for a line, and at least once. For each part: how many pieces, and their mean strength."""
    found: list[tuple[int, Any]] = [(0, 0.) for _ in plan]
    while not found[0][0] or time.time() < until:
        for i, p in enumerate(plan):
            dongle.tune(p.hz)
            dongle.read(SKIP)
            n, total = found[i]
            found[i] = n + READ // 2 // whole, total + power(dongle.read(READ), whole, p.steps)
    return [(n, total / n) for n, total in found]


def lines(dongle: Dongle, lo: float, hi: float, step: float, crop: float, every: int, seconds: int) -> Iterator[str]:
    whole, plan = parts(lo, hi, step, crop)
    end = time.time() + seconds
    tick = time.time() + every
    while time.time() < end:
        found = sweep(dongle, whole, plan, tick)
        now = time.strftime('%Y-%m-%d, %H:%M:%S')
        for p, (n, mean) in zip(plan, found):
            levels = 10 * np.log10(np.maximum(mean, 1e-12))
            yield ', '.join([now, '%.0f' % p.low, '%.0f' % (p.low + p.steps * p.size), '%.2f' % p.size, str(n * whole), *('%.2f' % v for v in [*levels, levels[-1]])])        # rtl_power also gives the last one twice
        while tick <= time.time():
            tick += every


class Stick:
    """The real dongle."""

    def __init__(self, index: int, ppm: int, bias: bool, direct: int = 2, rate: int = RATE):
        name = ctypes.util.find_library('rtlsdr')
        if not name:
            raise OSError('librtlsdr is not installed')
        self.lib, self.dev = ctypes.CDLL(name), ctypes.c_void_p()
        self.ask('open', ctypes.byref(self.dev), ctypes.c_uint32(index))
        try:
            if direct:
                self.ask('set_direct_sampling', self.dev, direct)           # 2: the Q input. 0: the tuner, as it is when it opens
            if ppm:
                self.ask('set_freq_correction', self.dev, ppm)
            self.ask('set_bias_tee', self.dev, int(bias))
            self.ask('set_sample_rate', self.dev, ctypes.c_uint32(rate))
            self.ask('reset_buffer', self.dev)
        except OSError:
            self.close()
            raise

    def ask(self, what: str, *args: Any) -> None:
        code = getattr(self.lib, 'rtlsdr_' + what)(*args)
        if code:
            raise OSError('The dongle refused %s (%d)' % (what, code))

    def tune(self, hz: int) -> None:
        self.ask('set_center_freq', self.dev, ctypes.c_uint32(hz))
        time.sleep(.005)

    def read(self, size: int) -> bytes:
        data, got = ctypes.create_string_buffer(size), ctypes.c_int()
        self.ask('read_sync', self.dev, data, size, ctypes.byref(got))
        if got.value != size:
            raise OSError('The dongle sent too little. Is it still plugged in?')
        return data.raw

    def close(self) -> None:
        self.lib.rtlsdr_close(self.dev)


def main(args: list[str]) -> None:
    def value(flag: str, other: str) -> str:
        return args[args.index(flag) + 1] if flag in args else other
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))       # so that the dongle is closed
    lo, hi, step = (float(x) for x in value('-f', '').split(':'))
    dongle = Stick(int(value('-d', '0')), int(value('-p', '0')), '-T' in args)
    try:
        for line in lines(dongle, lo, hi, step, float(value('-c', '0')), int(value('-i', '10')), int(value('-e', '60'))):
            print(line, flush=True)
    finally:
        dongle.close()


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except (OSError, ValueError) as e:
        sys.exit('Error: %s' % e)
