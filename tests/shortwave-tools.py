"""For GitHub: does the installed dumphfdl take the command of the page? It gets a second of noise, and must read it to the end."""
import random
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'sdr-scan'))
import tools  # noqa: E402
from dongles import Dongle  # noqa: E402

noise = bytes(random.Random(1).choices(range(120, 136), k=500000))
for name, freqs in tools.HFDL:
    _, c = tools._hfdl(Dongle(0, ''), {'ppm': '0'}, freqs, Path())
    r = subprocess.run(c, input=noise, capture_output=True, timeout=60)
    print(r.returncode, name)
    if r.returncode or b'Usage' in r.stdout + r.stderr:
        sys.exit((r.stdout + r.stderr).decode())
# -D of rtl_sdr must be there. Without a dongle, it must complain about the dongle and not about the option
r = subprocess.run(['rtl_sdr', '-D', '-d', '0', '-f', '8901000', '-s', '250000', '-'], capture_output=True, text=True, timeout=60)
print(r.stderr)
if 'No supported devices' not in r.stderr:
    sys.exit('rtl_sdr did not accept the command')
