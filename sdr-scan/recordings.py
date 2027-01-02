"""The calls that the fixed channels tool recorded, one MP3 file for each. It deletes those that are older than you chose.

Everything about a call is in the name of its file, so there is no list to keep: the frequency in Hz, the name of the channel, and
when it began, in UTC. The name of the channel is written in letters that fit in any file name.
"""
import base64
import binascii
import re
import shutil
import threading
import time
from calendar import timegm
from pathlib import Path
from typing import Any, Callable, NamedTuple

FILE = re.compile(r'(\d{1,10})_([A-Za-z0-9_-]{1,170})_(\d{8}_\d{6})(?:-\d{1,3})?\.mp3')
LEFT = 600                          # seconds without a change after which an unfinished file is a leftover
# MPEG 1, 2 and 2.5 as in the header of an MP3 file: samples in a second, and samples in a frame
RATES = {3: ((44100, 48000, 32000), 1152), 2: ((22050, 24000, 16000), 576), 0: ((11025, 12000, 8000), 576)}


def start_of_name(hz: int, name: str) -> str:
    return '%d_%s' % (hz, base64.urlsafe_b64encode(name.encode()).decode().rstrip('='))


class Call(NamedTuple):
    file: str
    hz: int
    name: str
    at: int                         # seconds since 1970

    def download(self) -> str:
        """The name of the file on your own computer, with the time here."""
        return '%s_%s_%.10gMHz.mp3' % (time.strftime('%Y-%m-%d_%H-%M-%S', time.localtime(self.at)), re.sub(r'[^\w-]+', '-', self.name).strip('-') or 'Channel', self.hz / 1e6)


def read_name(file: str) -> Call | None:
    m = FILE.fullmatch(file)
    try:
        return m and Call(file, int(m[1]), base64.urlsafe_b64decode(m[2] + '=' * (-len(m[2]) % 4)).decode(), timegm(time.strptime(m[3], '%Y%m%d_%H%M%S')))
    except (binascii.Error, ValueError):
        return None


def length(f: Path) -> float:
    """Seconds, from what the encoder wrote at the start of the file. 0 = unknown."""
    with open(f, 'rb') as x:
        b = x.read(200)
    at = b.find(b'Xing')
    if len(b) < 4 or b[0] != 0xff or at < 0 or at + 12 > len(b) or not b[at + 7] & 1 or b[1] >> 3 & 3 not in RATES or b[2] >> 2 & 3 == 3:
        return 0
    rates, frame = RATES[b[1] >> 3 & 3]
    return int.from_bytes(b[at + 8:at + 12], 'big') * frame / rates[b[2] >> 2 & 3]


class Recordings:
    # bytes. The logs of the scans can fill a disk until 2 GB is free. So with less than FREE, there is ROOM for recordings, and with less than LAST for none
    FREE, ROOM, LAST = 3e9, 1e9, 1.5e9
    EVERY = 60                      # seconds between two looks at what is too old

    def __init__(self, folder: Path, hours: Callable[[], int]):
        """hours: how long a recording stays."""
        self.folder, self.hours = folder, hours
        self.lengths: dict[str, float] = {}

    def start(self) -> None:
        threading.Thread(target=self.watch, daemon=True).start()

    def watch(self) -> None:
        """All day, also when the tool is off."""
        while True:
            try:
                self.tidy()
            except OSError:         # a file that went away in the meantime. The next time is soon
                pass
            time.sleep(self.EVERY)

    def calls(self) -> list[Call]:
        """Newest first."""
        return sorted((c for f in self.folder.glob('*.mp3') if (c := read_name(f.name))), key=lambda c: (-c.at, c.file))

    def crowded(self, used: float) -> bool:
        """Do recordings have to go before their time? used: bytes that they take."""
        free = shutil.disk_usage(self.folder).free if self.folder.is_dir() else self.FREE
        return free < self.LAST or free < self.FREE and used > self.ROOM

    def tidy(self) -> None:
        now = time.time()
        for f in self.folder.glob('*.mp3.tmp'):     # the tool was cut off while it wrote this
            if read_name(f.name[:-4]) and now - f.stat().st_mtime > LEFT:
                f.rename(f.with_suffix(''))         # what it has can be played
        calls = self.calls()
        sizes = {c.file: (self.folder / c.file).stat() for c in calls}
        used = sum(x.st_size for x in sizes.values())
        for c in reversed(calls):                   # the oldest first. What counts is when a recording ended
            if now - sizes[c.file].st_mtime > self.hours() * 3600 or self.crowded(used):
                (self.folder / c.file).unlink(missing_ok=True)
                used -= sizes[c.file].st_size

    def find(self, file: str) -> tuple[Path, Call] | None:
        """Only a recording that is there. The name cannot lead to another folder."""
        c = read_name(file)
        return (self.folder / file, c) if c and (self.folder / file).is_file() else None

    def delete(self, file: str) -> None:
        there = self.find(file)
        if not there:
            raise ValueError('This recording is not there any more.')
        there[0].unlink(missing_ok=True)

    def seconds(self, c: Call) -> float:
        if c.file not in self.lengths:
            try:
                f = self.folder / c.file
                self.lengths[c.file] = length(f) or max(0., f.stat().st_mtime - c.at)     # cut off halfway: until it was written last
            except OSError:         # deleted just now
                return 0
        return self.lengths[c.file]

    def used(self, calls: list[Call]) -> int:
        total = 0
        for c in calls:
            try:
                total += (self.folder / c.file).stat().st_size
            except OSError:         # deleted just now
                pass
        return total

    def describe(self, most: int, name: str = '') -> dict[str, Any]:
        """The newest ones, of one channel or of all."""
        every = self.calls()
        mine = [c for c in every if not name or c.name == name]
        there = {c.file for c in every}
        self.lengths = {k: v for k, v in list(self.lengths.items()) if k in there}
        return {'total': len(mine), 'names': sorted({c.name for c in every}, key=str.lower), 'hours': self.hours(), 'crowded': self.crowded(self.used(every)), 'calls': [
            {'file': c.file, 'name': c.name, 'mhz': c.hz / 1e6, 'at': time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(c.at)), 'seconds': round(self.seconds(c), 1), 'download': c.download()}
            for c in mine[:most]]}
