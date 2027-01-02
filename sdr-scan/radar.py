"""Hears the radar that asks aircraft who they are, with dump1030, and prints a line of JSON when there is news. tools.py starts it.

dump1030 prints several lines for every question, and a radar asks hundreds in a second. So this counts them, and tells once a minute.
To read which aircraft a question is for, dump1030 first has to learn how this dongle bends the signal, from a recording.
"""
import os
import re
import signal
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Iterable

from masts import run, stop, tell

RATE, SECONDS = 2400000, 30                      # of the recording to learn from. A radar turns around in 4 to 12 seconds
FIRST, EVERY = int(os.environ.get('SDR_RADAR_FIRST', '10')), 60                            # seconds until the first news, and between news after that
SURE = 3                                         # times that the number of a radar must come by. One question alone can be misread
BROADCAST = ('000000', 'FFFFFF')                 # for every aircraft
ASKED = re.compile(r' UF=(\d+) .*?AA=([0-9A-F]{6}) \*')     # the star: dump1030 heard this aircraft more than once
RADAR = re.compile(r' UF=11 .*?\b(II|SI)=(\d+)')


WEAK = ('Keine gueltigen P6-Kandidaten', 'Keine decodierbaren Trainingsframes')     # what dump1030-learn says when it heard no radar, or not well enough
NO_DONGLE = ('rtlsdr_open', 'Keine RTL-SDR-Geraete', 'Ungueltiger Geraeteindex')


class Heard:
    """What came by since the last news."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.modes: Counter[str] = Counter()
        self.aircraft: Counter[str] = Counter()
        self.radars: Counter[str] = Counter()
        self.quiet = False                       # the last news was that there is none

    def all(self, out: Iterable[str]) -> None:
        for text in out:
            self.line(text)

    def line(self, text: str) -> None:
        with self.lock:
            if text.startswith('Mode ') and ' t=' in text:
                self.modes[text[5].lower()] += 1
                return
            m = ASKED.search(text)
            if m and m[2] not in BROADCAST:
                self.aircraft[m[2]] += 1
            m = RADAR.search(text)
            if m and m[2] != '0':                # 0: a radar without a number
                self.radars['%s %s' % (m[1], m[2])] += 1

    def news(self, seconds: int) -> None:
        with self.lock:
            modes, aircraft, radars = self.modes, self.aircraft, self.radars
            self.modes, self.aircraft, self.radars = Counter(), Counter(), Counter()
        if modes or not self.quiet:
            tell({'seconds': seconds, 'modes': modes, 'radars': sorted(k for k, n in radars.items() if n >= SURE)})
        for a in sorted(aircraft):
            tell({'aircraft': a})
        self.quiet = not modes


def learn(dongle: str, gain: list[str], ppm: str, tmp: Path) -> list[str]:
    """What dump1030 needs to read the questions. Nothing when it did not work: counting goes on without."""
    record, channel = tmp / 'recording', tmp / 'channel'
    failed = {'step': 'weak'}
    tell({'step': 'record', 'seconds': SECONDS})
    try:
        run(['rtl_sdr', '-d', dongle, '-f', '1030000000', '-s', str(RATE), '-n', str(RATE * SECONDS), '-p', ppm, *gain, str(record)])
        tell({'step': 'learn'})
        try:
            run(['dump1030-learn', 'realtest', str(record), '--sample-rate', str(RATE), '--max-decoded', '1', '--chan-out', str(channel)])
        except SystemExit as e:
            if not isinstance(e.code, str):      # someone pressed Stop
                raise
            if not any(x in e.code for x in WEAK):
                failed = {'step': 'broken', 'why': e.code.removeprefix('Error: ')[:200]}
    finally:
        record.unlink(missing_ok=True)           # 144 MB. Also after Stop
    tell({'step': 'ready'} if channel.exists() else failed)
    return ['--uplink-decode', '--chan', str(channel)] if channel.exists() else []


def watch(dongle: str, gain: str, ppm: str, tmp: Path, names: bool) -> None:
    extra = learn(dongle, [] if gain == 'auto' else ['-g', gain], ppm, tmp) if names else []
    heard, errors = Heard(), tmp / 'errors'
    # stdbuf: else the first questions of a weak radar wait in a buffer until there are more
    with open(errors, 'w') as err, subprocess.Popen(['stdbuf', '-oL', 'dump1030', '--device', dongle, '--gain', gain, '--ppm', ppm, '--sample-rate', str(RATE), '--msgs', '--continuous', *extra],
                                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=err, text=True, errors='replace') as p:
        assert p.stdout
        out = p.stdout
        reader = threading.Thread(target=heard.all, args=(out,), daemon=True)
        reader.start()
        wait = FIRST
        try:
            while reader.is_alive():
                begin = time.monotonic()
                reader.join(wait)
                if reader.is_alive():
                    heard.news(round(time.monotonic() - begin))
                wait = EVERY
        finally:
            p.terminate()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
    text = errors.read_text(errors='replace')
    if any(x in text for x in NO_DONGLE):
        sys.exit('Error: dump1030 cannot open the dongle')
    sys.exit('Error: dump1030 ended. ' + ' '.join(x for x in text.splitlines() if x.startswith('Fehler'))[:200])


def main(a: list[str]) -> None:
    signal.signal(signal.SIGTERM, stop)
    watch(a[0], a[1], a[2], Path(a[3]), 'names' in a[4:])


if __name__ == '__main__':
    main(sys.argv[1:])
