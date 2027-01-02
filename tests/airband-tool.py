"""For GitHub: does the installed RTLSDR-Airband take the settings of the app? It listens to 6 seconds of simulated radio:
a voice in AM on one channel, one in FM on another, and nothing on the third."""
import contextlib
import io
import json
import sys
import tempfile
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'sdr-scan'))
import numpy as np  # noqa: E402

import channels  # noqa: E402
from recordings import Recordings  # noqa: E402

loader = SourceFileLoader('radio', str(ROOT / 'tests/fakes/radio'))
radio = module_from_spec(spec_from_loader('radio', loader))
loader.exec_module(radio)

tmp = Path(tempfile.mkdtemp())
rows = [{'hz': hz, 'name': name, 'mode': mode, 'squelch': 10, 'record': True} for hz, name, mode in ((118_300_000, 'One "x"; {é', 'am'), (119_400_000, 'Two', 'fm'), (119_000_000, 'Three', 'am'))]
(tmp / 'channels.json').write_text(json.dumps(rows))
mid, n, rng = channels.middle([r['hz'] for r in rows]), channels.RATE // 8, np.random.default_rng(1)
with open(tmp / 'iq', 'wb') as f:
    for i in range(48):
        t = (i * n + np.arange(n)) / channels.RATE
        x, voice = rng.normal(0, 3, n) + 1j * rng.normal(0, 3, n), radio.voice(t)
        if 2 <= t[0] < 4:
            x += 8 * (1 + .8 * voice) * np.exp(2j * np.pi * (rows[0]['hz'] - mid) * t) + 8 * np.exp(2j * np.pi * ((rows[1]['hz'] - mid) * t + np.cumsum(2500 * voice) / channels.RATE))
        f.write(np.clip(np.stack([x.real, x.imag], 1).ravel() + 127.5, 0, 255).astype(np.uint8).tobytes())

channels.device = lambda args: 'type = "file"; filepath = "%s"; speedup_factor = 1.0;' % (tmp / 'iq')
out = io.StringIO()
with contextlib.redirect_stdout(out):
    channels.main([str(tmp / 'channels.json'), str(tmp / 'recordings')])
said = [json.loads(x) for x in out.getvalue().splitlines() if x.startswith('{')]
calls = {d['ended']: d['seconds'] for d in said if 'ended' in d}
kept = {c['name']: c['seconds'] for c in Recordings(tmp / 'recordings', lambda: 24).describe(9)['calls']}
print('calls:', calls, 'recordings:', kept)
assert calls.keys() == kept.keys() == {'One "x"; {é', 'Two'}, out.getvalue()[-3000:]
assert all(1.5 < s < 2.6 for s in (*calls.values(), *kept.values()))
assert {k for d in said for k in d.get('sound', ())} == {'118300000', '119400000'}
print('fine')
