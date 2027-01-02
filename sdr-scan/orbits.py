"""Gets the orbits of the satellites for SatDump. tools.py starts it, and ends it when it takes too long.

SatDump can get them by itself, but then it waits at its start until the site answers, and that can take for ever.
"""
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

from updates import opener

SITE = os.environ.get('SDR_ORBITS', 'https://celestrak.org/NORAD/elements/gp.php?GROUP=active&FORMAT=tle')
ORBIT = re.compile(r'^1 .{67}\r?\n2 .{67}\s*\Z', re.M)     # the last one, so a list that was cut off does not pass
DAY = 86400


def main(file: Path) -> int:
    """0 when the file is at most a day old. Otherwise what was there stays."""
    if file.exists() and file.stat().st_size and time.time() - file.stat().st_mtime < DAY:
        return 0
    with opener().open(urllib.request.Request(SITE, headers={'User-Agent': 'sdr-webheat'}), timeout=15) as a:
        text = a.read().decode('ascii', 'replace')
    if not ORBIT.search(text):           # such as a page with a complaint
        raise ValueError('The site gave no orbits')
    new = file.with_suffix('.new')
    new.write_text(text)
    new.replace(file)
    return 0


if __name__ == '__main__':
    sys.exit(main(Path(sys.argv[1])))
