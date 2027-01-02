"""Listens to one Inmarsat channel with SatDump, and prints each message as a line of JSON. tools.py starts it.

SatDump only hears a channel when it is tuned within 300 Hz, and a dongle is often 1500 Hz off at these frequencies. So this
first looks where the signal really is. SatDump writes each packet in a file: this takes out the messages for everyone, and
deletes the files.
"""
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np

from dongles import listed
from orbcomm import alone, end, guard, stop

RATE, OFF = 1024000, 100000                 # samples per second. And Hz: it listens beside the channel, because some dongles make a tone of their own in the middle
SECONDS = 3                                 # of each look
REACH = 2500                                # Hz. The next channel is at 5000
CLEAR = 2                                   # times the noise: less than this cannot be read
LOST = float(os.environ.get('SDR_LOST', '60'))      # seconds without the signal, until it looks again
AGAIN = 60                                  # seconds between two lines that there is no signal
WIDTH = {'inmarsat_std_c': 1200, 'inmarsat_aero_6': 600, 'inmarsat_aero_12': 1200, 'inmarsat_aero_105': 5250}      # Hz
LOCK = re.compile(r'Lock : (\w+)')
ERROR = re.compile(r'\(E\) ')
USUAL = re.compile(r'curl|TLE|CRC|Parity|PKT length|CPU Does|Error loading')      # damaged packets, and parts that are of no use here
FOR_SHIPS = ('EGC Message', 'EGC Packet, single header')     # the folders of SatDump with messages to many ships at once
SUBSCRIBERS = (0x02, 0x33, 0x72)            # the kinds that are for paying groups of ships
Found = tuple[int, float]                   # how many Hz it is off, and its strength in dB


def find(data: bytes, width: int) -> Found | None:
    """Where the signal is in a recording, or None when there is none."""
    raw = np.frombuffer(data[:len(data) // 2 * 2], np.uint8).astype(np.float32) - 127.4
    size = 1 << 15
    x = (raw[::2] + 1j * raw[1::2])
    x = x[:len(x) // size * size].reshape(-1, size) * np.hanning(size)
    if not len(x):
        return None
    power = np.fft.fftshift((abs(np.fft.fft(x)) ** 2).mean(0))
    hz = (np.arange(size) - size // 2) * RATE / size - OFF
    noise = float(np.median(power[abs(hz) < OFF * .9])) or 1.
    near = abs(hz) < REACH + width
    hz, power = hz[near], power[near] / noise
    flat = power.clip(0, 6)                 # so that a thin line does not look like a signal
    box = np.ones(max(1, round(width * size / RATE)))
    level = np.convolve(flat, box / len(box), 'same')
    level[abs(hz) > REACH] = 0
    best = int(level.argmax())
    if level[best] < CLEAR:
        return None
    around = abs(hz - hz[best]) < width
    middle = float((hz * (flat - 1).clip(0))[around].sum() / (flat - 1).clip(0)[around].sum())
    strength = float(power[abs(hz - middle) < width / 2].mean()) - 1
    return round(middle), round(10 * float(np.log10(max(strength, .1))), 1)


def look(index: str, hz: int, width: int, options: dict[str, str]) -> Found | None:
    gain = ['-g', options['--gain']] if '--gain' in options else []
    power = ['-T'] if options['--bias'] == 'true' else []
    command = ['rtl_sdr', '-d', index, '-f', str(hz - OFF), '-s', str(RATE), '-n', str(RATE * SECONDS), '-p', options['--ppm_correction'], *gain, *power, '-']
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
        try:
            data, said = p.communicate(timeout=SECONDS + 20)
        except subprocess.TimeoutExpired:
            p.kill()
            sys.exit('Error: the dongle gives nothing any more')
        except BaseException:               # also after Stop
            end(p)
            raise
    if len(data) < RATE:                    # a quarter of what it asked for
        sys.exit('Error: ' + (said.decode(errors='replace').strip().splitlines() or ['the dongle gives nothing'])[-1])
    return find(data[RATE // 4 * 2:], width)        # the aerial amplifier may just have got its power


def moved(before: list[tuple[str, str, str]], now: list[tuple[str, str, str]], index: str) -> bool:
    """Whether this number can mean another dongle than before. That one may have another aerial, or be in use."""
    old, new = ([x for x in dongles if x[0] == index] for dongles in (before, now))
    unique = bool(old) and bool(old[0][2].strip()) and [x[2] for x in now].count(old[0][2]) == 1       # its serial number tells it apart
    return old != new if unique else before != now


class Messages:
    """What SatDump leaves in its folder."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.told: deque[tuple[str, str]] = deque(maxlen=500)       # a warning is repeated for hours

    def take(self) -> list[dict[str, Any]]:
        out = []
        for f in sorted(self.folder.glob('*/*.json'), key=lambda f: f.name):
            try:
                found = self.message(f.parent.name, json.loads(f.read_text(errors='replace')))
            except FileNotFoundError:
                continue
            except (ValueError, LookupError, AttributeError, TypeError):       # damaged, or it is still writing this one
                if time.time() - f.stat().st_mtime < 10:
                    continue
                found = None
            f.unlink(missing_ok=True)
            if found and (key := (found.get('aircraft', ''), found['text'])) not in self.told:
                self.told.append(key)
                out.append(found)
        return out

    @staticmethod
    def message(kind: str, d: dict[str, Any]) -> dict[str, Any] | None:
        text = str(d.get('message', '')).strip()
        if kind == 'ACARS' and text:
            return {'aircraft': str(d['plane_reg']).lstrip('.'), 'label': str(d['label']), 'text': text}
        if kind in FOR_SHIPS and text and d['service_code_b'] not in SUBSCRIBERS:
            return {'priority': str(d['priority']), 'service': str(d['service_code_and_address_name']), 'text': text}
        return None


def tell(what: dict[str, Any]) -> None:
    print(json.dumps(what), flush=True)


def listen(folder: Path, pipeline: str, hz: int, options: list[str]) -> bool:
    """Until the signal is gone. False: SatDump ended by itself."""
    messages, seen = Messages(folder), time.monotonic()
    with subprocess.Popen(['satdump', 'live', pipeline, str(folder), *options, '--frequency', str(hz)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', env=alone()) as p:

        def collect() -> None:
            try:
                while p.poll() is None and time.monotonic() - seen < LOST:
                    time.sleep(1)
                    for m in messages.take():
                        tell(m)
            finally:                        # also when the folder cannot be read: then it may not go on without this
                end(p)

        helpers = [threading.Thread(target=collect, daemon=True), threading.Thread(target=guard, args=(p,), daemon=True)]
        try:
            for t in helpers:
                t.start()
            assert p.stdout
            for line in p.stdout:
                lock = LOCK.search(line)
                if lock and lock[1] == 'SYNCED':
                    seen = time.monotonic()
                elif ERROR.search(line) and not USUAL.search(line):
                    print(line, end='', flush=True)
        finally:
            end(p)
            helpers[0].join(3)
            for m in messages.take():       # at the end, SatDump writes what it had of a long message
                tell(m)
    return time.monotonic() - seen > LOST


def main(folder: str, pipeline: str, hz: int, index: str, options: list[str]) -> int:
    signal.signal(signal.SIGTERM, stop)
    told, before = 0.0, listed()
    while True:
        if moved(before, listed(), index):
            sys.exit('Error: the dongle was unplugged or moved. Start the tool again.')
        found = look(index, hz, WIDTH[pipeline], dict(zip(options[::2], options[1::2], strict=True)))
        if found:
            tell({'strength': found[1], 'off': found[0]})
            if not listen(Path(folder), pipeline, hz + found[0], options):
                return 1
            told = 0.0
        elif not told or time.monotonic() - told > AGAIN:
            told = time.monotonic()
            tell({'strength': None})


if __name__ == '__main__':
    sys.exit(main(sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4], sys.argv[5:]))
