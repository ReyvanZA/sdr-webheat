"""Finds the messages of Sigfox devices in what rtl_sdr records, and prints a line of JSON for each. tools.py starts it.

renard-phy only reads recordings, and takes one signal from each. Here every message shows while the dongle listens, also when
devices send at the same time. A message is 1 to 2 seconds long and only 100 or 600 Hz wide, anywhere in a band of 192 kHz.
"""
import json
import os
import sys
from typing import Any, BinaryIO, Iterator

os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')      # for numpy. More would only keep the computer busy

import numpy as np  # noqa: E402

RATE = 250000                                       # of the recording
WINDOW, KEEP = 7, 3                                 # seconds to look at, and how much of them to look at again with the next part
MOST = 12                                           # signals to try in each part, the strongest first
ABOVE, SURE = 3.5, .6                               # how far above the noise, and how much like the start of a message (at most 1)
STEPS = 8                                           # tries in each bit, to find where the bits begin
AGAIN = 60                                          # seconds in which the same message of the same device is a copy
# a device sends its message three times, each time on another frequency. The type says which copy it is, and how long
TYPES = {t: (copy, size) for size, types in {8: (0x06b, 0x6e0, 0x034), 9: (0x08d, 0x0d2, 0x302), 12: (0x35f, 0x598, 0x5a3),
                                             16: (0x611, 0x6bf, 0x72c), 20: (0x94c, 0x971, 0x997)}.items() for copy, t in enumerate(types)}
LEAD, HEAD, LONGEST = 20, 32, 20 + 12 + 20 * 8 + 16  # bits: the 1010... at the start, the same with the type, and a whole message
Message = dict[str, Any]


def crc(data: bytes) -> int:
    """CRC-16 with polynomial 0x1021, turned around at the end."""
    r = 0
    for x in data:
        r ^= x << 8
        for _ in range(8):
            r = (r << 1 ^ (0x1021 if r & 0x8000 else 0)) & 0xffff
    return r ^ 0xffff


def plain(bits: list[int], copy: int) -> list[int]:
    """The second and third copy are mixed: each bit with the two before it, or with only the second one before it."""
    if not copy:
        return bits
    out = [0, 0]
    for b in bits:
        out.append(b ^ out[-2] ^ (out[-1] if copy == 1 else 0))
    return out[2:]


def read(kind: int, bits: list[int]) -> Message | None:
    """What is in a message, from the bits after its type. None when one of them is wrong."""
    copy, size = TYPES[kind]
    raw = np.packbits(plain(bits, copy)).tobytes()
    data, check = raw[:size], int.from_bytes(raw[size:], 'big')
    if crc(data) != check:
        return None
    flags = data[0] >> 4
    one = size == 8 and flags >= 8                  # without the first flag, a message of this size is empty
    end = size - 2 - (0 if size == 8 else flags >> 2)     # a signature of 2 to 5 bytes comes last. Only the network can check it
    if end < 6:
        return None
    return {'device': '%08X' % int.from_bytes(data[2:6], 'little'), 'number': (data[0] & 15) << 8 | data[1],
            'bit' if one else 'data': flags >> 2 & 1 if one else data[6:end].hex(), 'asks': bool(flags & 2)}


def pattern(kind: int) -> list[int]:
    return [1 if b == '1' else -1 for b in '10' * (LEAD // 2) + format(kind, '012b')]


KINDS = list(TYPES)
PATTERNS = np.array([pattern(k) for k in KINDS], dtype=np.float32).T


def candidates(x: Any, baud: int) -> list[tuple[int, float, float]]:
    """Narrow signals that last as long as a message: the sample where one is strongest, its place in Hz, and how far above the noise."""
    size = round(2 * RATE / baud)
    frames = np.abs(np.fft.fft(x[:len(x) // size * size].reshape(-1, size) * np.hanning(size).astype(np.float32), axis=1)) ** 2
    frames = np.fft.fftshift(frames, axes=1)
    total = np.cumsum(np.vstack([np.zeros((1, size)), frames]), axis=0)
    power = (total[40:] - total[:-40]) / 40                                         # 80 bits long
    power = power + np.roll(power, 1, 1) + np.roll(power, -1, 1)
    noise = np.maximum(3 * np.median(frames, axis=0) / np.log(2), np.median(power))  # a signal that is always there is no message
    near = size // 50                                                               # and neither is one that is wide
    wide = np.median(power[:, :near * 50].reshape(len(power), near, 50), axis=2).repeat(50, 1)
    high = power / np.maximum(noise, np.pad(wide, ((0, 0), (0, size - near * 50)), mode='edge'))
    out = []
    peak = high.max(axis=0)
    for _ in range(MOST):
        at = int(peak.argmax())
        if peak[at] < ABOVE:
            break
        out.append((int(high[:, at].argmax()) * size, (at - size // 2) * RATE / size, float(peak[at])))
        peak[max(0, at - 4):at + 5] = 0
    return out


def steps(x: Any, hz: float, baud: int) -> Any:
    """How each bit turns against the one before it, STEPS times in each bit, for a signal at hz."""
    z = np.concatenate([[0], np.cumsum(x * np.exp(-2j * np.pi * hz / RATE * np.arange(len(x))))])
    bit = RATE / baud
    at = np.arange(0, len(x) - bit, bit / STEPS)
    places = np.arange(len(z))
    y = np.interp(at + bit, places, z) - np.interp(at, places, z)
    return y[STEPS:] * np.conj(y[:-STEPS])


def begin(d: Any) -> tuple[float, int, int, complex]:
    """Where a message begins: how sure that is, the step, its type, and how far every bit is turned by an error in the frequency."""
    rows = len(d) - STEPS * (HEAD - 1)
    if rows < 1:
        return 0, 0, 0, 1
    part = d[np.arange(rows)[:, None] + STEPS * np.arange(HEAD)]
    fit = part @ PATTERNS
    score = np.abs(fit) / (np.abs(part).sum(axis=1)[:, None] + 1e-12)
    row, kind = np.unravel_index(int(score.argmax()), score.shape)
    return float(score[row, kind]), int(row), KINDS[int(kind)], complex(fit[row, kind])


def follow(d: Any, turn: complex) -> list[int]:
    """The bits. The frequency of a cheap device moves while it sends, so the turn of each bit corrects that of the next."""
    out = []
    for one in d:
        bit = (one * turn.conjugate()).real > 0
        out.append(int(bit))
        turn = .9 * turn + .1 * (one if bit else -one)
    return out


def message(x: Any, at: int, hz: float, baud: int) -> tuple[Message, float] | None:
    """The message around sample at, and its exact place in Hz."""
    bit = RATE / baud
    x = x[max(0, int(at - (LONGEST - 70) * bit)):int(at + (LONGEST + 12) * bit)]
    *_, turn = begin(steps(x, hz, baud))
    hz += float(np.angle(turn)) * baud / (2 * np.pi)
    d = steps(x, hz, baud)
    score, row, kind, turn = begin(d)
    if score < SURE:
        return None
    count = TYPES[kind][1] * 8 + 16
    got = d[row + STEPS * HEAD:][::STEPS][:count]
    found = read(kind, follow(got.tolist(), turn / HEAD)) if len(got) == count else None
    return (found, hz) if found else None


def parts(source: BinaryIO) -> Iterator[Any]:
    """The recording in parts of WINDOW seconds. Each begins with the end of the one before it, so no message is cut in two."""
    kept = np.zeros(0, dtype=np.complex64)
    while True:
        raw = source.read((WINDOW * RATE - len(kept)) * 2)
        new = np.frombuffer(raw[:len(raw) // 2 * 2], dtype=np.uint8).astype(np.float32).view(np.complex64)
        whole = np.concatenate([kept, new])
        if len(new) < RATE:                         # the dongle is gone
            return
        yield whole - whole.mean()                  # without the tone of the dongle itself
        kept = whole[-KEEP * RATE:]


def listen(source: BinaryIO, mhz: float, bauds: list[int]) -> Iterator[Message]:
    told: dict[tuple[Any, ...], int] = {}
    for n, x in enumerate(parts(source)):
        now = n * (WINDOW - KEEP)
        told = {k: v for k, v in told.items() if now - v < AGAIN}
        for baud in bauds:
            for at, hz, high in candidates(x, baud):
                got = message(x, at, hz, baud)
                if got and tuple(got[0].values()) not in told:
                    told[tuple(got[0].values())] = now
                    yield {**got[0], 'mhz': round(mhz + got[1] / 1e6, 4), 'strength': round(10 * float(np.log10(high)))}


if __name__ == '__main__':
    try:
        for m in listen(sys.stdin.buffer, float(sys.argv[1]), [int(b) for b in sys.argv[2:]]):
            print(json.dumps(m), flush=True)
    except KeyboardInterrupt:
        pass
