"""Compares the code with quality-baseline.json. The numbers may only go down; --save writes lower ones."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / 'tests' / 'quality-baseline.json'


def run(*c: str) -> str:
    r = subprocess.run(c, cwd=ROOT / 'sdr-scan', capture_output=True, text=True)
    if r.returncode not in (0, 1):
        sys.exit(r.stdout + r.stderr)
    return r.stdout


now: dict[str, int] = {}
for f in sorted((ROOT / 'sdr-scan').glob('*.py')):
    out = run('mypy', '--strict', '--ignore-missing-imports', '--no-error-summary', '--follow-imports=silent', f.name)
    now['type errors in ' + f.name] = sum(': error:' in x for x in out.splitlines())
    blocks = json.loads(run('radon', 'cc', '-j', f.name)).get(f.name, [])
    now['most complex part of ' + f.name] = max((b['complexity'] for b in blocks if b['type'] != 'class'), default=0)

old = json.loads(FILE.read_text()) if FILE.exists() else {}
worse = ['%s: %d, was %d' % (k, v, old.get(k, 0)) for k, v in now.items()
         if v > old.get(k, 0 if k.startswith('type') else 15)]
if worse and old:
    sys.exit('Quality went down:\n  ' + '\n  '.join(worse))
if '--save' in sys.argv:
    FILE.write_text(json.dumps(now, indent=1) + '\n')
print('Quality is not worse than the baseline.')
