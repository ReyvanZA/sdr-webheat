"""Tells which Orbcomm satellites SatDump hears, and prints a line of JSON for each. tools.py starts it.

SatDump prints every packet, a few for each second. This keeps one line a minute for each satellite: where it is and on which channels it was heard.
"""
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from collections import Counter, deque
from pathlib import Path
from typing import Any

PIPELINE = 'orbcomm_stx_auto_plotter'           # listens to all channels at once, and adds the ones that the satellites name
AGAIN, GONE = 60, 600                           # seconds: between two lines about a satellite, and without a word until it counts as a new pass
LATEST = 20                                     # reports of a satellite that count for its channels
SILENT = float(os.environ.get('SDR_SILENT', '180'))      # seconds without work after which the dongle gives nothing any more
IDLE = .03                                      # of one processor. With a dongle that works, it is ten times as much
CHANNEL = re.compile(r'\(I\) Synchronization, Freq ([\d.]+) Mhz')
PLACE = re.compile(r'\(I\) SCID (\d+),.* Lon (-?[\d.]+), Lat (-?[\d.]+), Alt (-?[\d.]+) ')
ERROR = re.compile(r'\(E\) ')
ORBITS = re.compile(r'curl|TLE')                # of no use here: a satellite says itself where it is


class Sky:
    """The satellites of now, from what SatDump prints. In each block of data, the channel comes before the place of the satellite."""

    def __init__(self) -> None:
        self.channel = 0.0
        self.heard: dict[int, deque[float]] = {}         # for each satellite, the channels of its latest reports
        self.last: dict[int, float] = {}
        self.told: dict[int, tuple[float, list[float]]] = {}

    def channels(self, number: int) -> list[float]:
        """Where it was heard at least twice of late. When the start of a block is damaged, its place lands on the channel of the block before it, maybe of another satellite. So a rare one does not count."""
        late = self.heard[number]
        return sorted(mhz for mhz, times in Counter(late).items() if times >= 2 and times * 5 >= len(late))

    def read(self, line: str, now: float) -> dict[str, Any] | None:
        """What to tell about a satellite, or None when there is no news."""
        m = CHANNEL.search(line)
        if m:
            self.channel = float(m[1])
            return None
        m = PLACE.search(line)
        if not m or not self.channel or not 400 < float(m[4]) < 1500:        # km: another height is damaged data
            return None
        number = int(m[1])
        if now - self.last.get(number, 0) > GONE:
            self.heard[number] = deque(maxlen=LATEST)
            self.told.pop(number, None)
        self.last[number] = now
        self.heard[number].append(self.channel)
        on, (when, before) = self.channels(number), self.told.get(number, (0, []))
        if not on or now - when < AGAIN and set(on) <= set(before):
            return None
        self.told[number] = now, on
        return {'satellite': number, 'lat': float(m[3]), 'lon': float(m[2]), 'km': round(float(m[4])), 'mhz': on}


def alone() -> dict[str, str]:
    """SatDump first gets the orbits of all satellites from a website, and would wait forever when that does not answer. They are of no use here, so it gives up at once."""
    nobody = 'http://127.0.0.1:9'
    return {**os.environ, 'http_proxy': nobody, 'https_proxy': nobody, 'no_proxy': ''}


def work(pid: int) -> float:
    """Seconds of processor time that a program used."""
    x = Path('/proc/%d/stat' % pid).read_text().rpartition(')')[2].split()
    return (int(x[11]) + int(x[12])) / os.sysconf('SC_CLK_TCK')


def unplugged(pid: int) -> bool:
    """Does it hold a USB device that is not there any more?"""
    held = [os.readlink(f) for f in Path('/proc/%d/fd' % pid).iterdir()]
    return any(x.startswith('/dev/bus/usb/') and not Path(x).exists() for x in held)


def guard(p: subprocess.Popen[str]) -> None:
    """SatDump stays when its dongle is gone, and then the scans would wait for nothing."""
    before, since = 0.0, time.monotonic()
    while p.poll() is None:
        time.sleep(1)
        try:
            lost, now = unplugged(p.pid), work(p.pid)
        except OSError:                          # it stops just now
            continue
        passed = time.monotonic() - since
        if lost or passed >= SILENT and now - before < IDLE * passed:
            print('SatDump gets nothing from the dongle any more.', flush=True)
            end(p)
        elif passed >= SILENT:
            before, since = now, time.monotonic()


def end(p: subprocess.Popen[Any]) -> None:
    """Friendly first: then it takes the power off the aerial cable."""
    p.terminate()
    try:
        p.wait(6)
    except subprocess.TimeoutExpired:
        p.kill()


def stop(*_: object) -> None:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)       # once is enough
    sys.exit(0)


def main(folder: str, options: list[str]) -> int:
    signal.signal(signal.SIGTERM, stop)
    (Path(folder) / (PIPELINE + '_plotter.frm')).symlink_to('/dev/null')      # it keeps all that it receives, up to 100 MB or more a day
    sky = Sky()
    with subprocess.Popen(['satdump', 'live', PIPELINE, folder, *options], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', env=alone()) as p:
        try:
            threading.Thread(target=guard, args=(p,), daemon=True).start()
            assert p.stdout
            for line in p.stdout:
                found = sky.read(line, time.time())
                if found:
                    print(json.dumps(found), flush=True)
                elif ERROR.search(line) and not ORBITS.search(line):
                    print(line, end='', flush=True)
        finally:
            end(p)
    return p.returncode


if __name__ == '__main__':
    sys.exit(main(sys.argv[1], sys.argv[2:]))
