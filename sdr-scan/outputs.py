"""Deletes the files that the tools saved once they are older than the days in Settings.

Raw logs and maps of the scans are not output files: they have a setting of their own.

A tool that saves files puts them in one of the FOLDERS, below the data folder. What lies directly in there, a
file or a folder, is one output. It counts from the last moment that something in it changed.
"""
import shutil
import threading
import time
from pathlib import Path
from typing import Callable

# A new tool that saves files adds its folder here. If it can leave an output open for longer than a day without
# writing to it, it also has to set Tools.now to its name, as the weather satellites do.
FOLDERS = ('pictures', 'recordings')


def changed(output: Path) -> float:
    """When something in it changed last. 0 when it is gone."""
    times = [0.]
    for f in (output, *output.rglob('*')):
        try:
            times.append(f.lstat().st_mtime)
        except OSError:          # deleted in the meantime
            pass
    return max(times)


class Outputs(threading.Thread):
    EVERY = 60                   # seconds

    def __init__(self, data: Path, days: Callable[[], str], busy: Callable[[], str]):
        """busy: the name of the output that a tool fills now, or ''."""
        super().__init__(daemon=True)
        self.data, self.days, self.busy = data, days, busy
        self.soon = threading.Event()        # the number of days changed

    def older(self, days: int) -> list[Path]:
        edge = time.time() - days * 86400
        there = [f for name in FOLDERS for f in (self.data / name).glob('*')]
        return [f for f in there if f.name != self.busy() and 0 < changed(f) < edge]

    def tidy(self) -> None:
        for f in self.older(int(self.days())):
            try:
                if f.is_dir() and not f.is_symlink():
                    shutil.rmtree(f)
                else:
                    f.unlink(missing_ok=True)
            except OSError as e:             # the others still go, and this one gets another try in a minute
                print('An old output file could not be deleted:', e, flush=True)

    def run(self) -> None:
        while True:
            self.soon.clear()
            self.tidy()
            self.soon.wait(self.EVERY)
