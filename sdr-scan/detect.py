#!/usr/bin/python3
"""detect.py scan.csv.gz [--clip=lo:hi]   Lists the signals in a rtl_power log as JSON.
always:  the usual level of a frequency is clearly above the noise floor around it.
burst:   now and then clearly above its own usual level. started/stopped: one such stretch at the end or the start.
changes: always there, with a varying level. A rise over a wide stretch at once is taken out first,
         so a moved aerial or a passing burst of interference does not fill the list."""
import json
import sys
from itertools import groupby
from typing import Any
import numpy as np
from heatmap import lines, flatten, trim
ALWAYS, BURST = 6., 7.      # dB

MOST = 40_000_000           # values in memory; about 160 MB

def halve(rows: Any, times: Any) -> Any:
    """Two sweeps become one, with the strongest value of both."""
    return [np.maximum(*rows[i:i + 2]) if i + 1 < len(rows) else rows[i] for i in range(0, len(rows), 2)], times[::2]

def load(src: Any, clip: Any, only: Any = None) -> Any:
    f0, rows, times, group, wait = None, [], [], 1, []
    for t, grp in groupby(lines(src, only), key=lambda q: q[0]):
        grp = flatten(list(grp))
        if clip:
            grp = trim(grp, *clip)
        if not grp:
            continue
        f = np.concatenate([a + s * (np.arange(len(v)) + .5) for _, a, s, v in grp])
        z = np.concatenate([q[3] for q in grp])
        ok = np.isfinite(z); f, z = f[ok], z[ok]
        o = np.argsort(f, kind='stable'); f, z = f[o], z[o]
        if f0 is None:
            f0 = f
        if len(f) < .9 * len(f0):       # sweep cut short by a stop
            continue
        wait.append(((z if np.array_equal(f, f0) else np.interp(f0, f, z)).astype(np.float32), t))
        if len(wait) == group:
            rows.append(np.maximum.reduce([w[0] for w in wait])); times.append(wait[0][1]); wait = []
        if len(rows) * len(f0) > MOST:
            rows, times = halve(rows, times); group *= 2
    return f0, np.array(rows), times

def around(z: Any, n: Any, p: Any) -> Any:
    """Level of the neighbourhood: percentile p per block of n steps, joined by straight lines. z: 1 or 2 dimensions."""
    z = np.atleast_2d(z); W = z.shape[1]; k = max(1, W // n)
    cut = np.linspace(0, W, k + 1).astype(int)
    b = np.stack([np.percentile(z[:, i:j], p, axis=1) for i, j in zip(cut, cut[1:])], 1)
    if k > 2:                           # one busy block does not lift its own neighbourhood
        q = np.pad(b, ((0, 0), (1, 1)), mode='edge')
        b = np.median(np.stack([q[:, :-2], q[:, 1:-1], q[:, 2:]]), 0)
    at = (cut[:-1] + cut[1:]) / 2
    return np.stack([np.interp(np.arange(W), at, r) for r in b]).astype(np.float32)

def quiet(z: Any, n: Any) -> Any:
    """Noise floor near each frequency. Looks up to 5 blocks of n steps away, so that a wide block of masts still stands out.
    The noise of a receiver can rise and stay high. So only what is above both sides is a signal: the highest of the two sides counts."""
    k = max(1, len(z) // n)
    cut = np.linspace(0, len(z), k + 1).astype(int)
    b = [np.percentile(z[i:j], 10) for i, j in zip(cut, cut[1:])]
    b = [max(min(b[max(0, i - 5):i + 1]), min(b[i:i + 6])) for i in range(k)]
    return np.interp(np.arange(len(z)), (cut[:-1] + cut[1:]) / 2, b).astype(np.float32)

def runs(on: Any, gap: Any) -> Any:
    i = np.flatnonzero(on)
    return [(int(p[0]), int(p[-1]) + 1) for p in np.split(i, np.flatnonzero(np.diff(i) > gap + 1) + 1)] if len(i) else []

def loud(f: Any, m: Any) -> Any:
    """Where there is a signal: (height of the usual level above the noise floor, always there, m without the usual level, comes and goes).
    m is changed. With fewer than 5 sweeps the last one is None."""
    step = float(np.median(np.diff(f)))
    base = np.percentile(m, 30, axis=0).astype(np.float32)
    over = base - quiet(base, max(20, int(10e6 / step)))
    if len(m) < 5:
        return over, over >= ALWAYS, m, None
    m -= base
    m -= around(m, max(20, int(3e6 / step)), 50)
    noise = 1.48 * float(np.median(np.abs(m[:, ::max(1, len(f) // 3000)])))
    return over, over >= ALWAYS, m, m >= max(BURST, 6 * noise)

def find(src: Any, clip: Any = None) -> Any:
    f, m, times = load(src, clip)
    if not times:
        return None
    n, step = len(times), float(np.median(np.diff(f)))
    over, always, m, hit = loud(f, m)
    out = []
    def add(kind: Any, i: Any, j: Any, k: Any, up: Any, seen: Any) -> None:
        on = np.flatnonzero(seen)
        out.append({'mhz': round(float(f[k]) / 1e6, 3), 'lo': round(float(f[i] - step / 2) / 1e6, 3), 'hi': round(float(f[j - 1] + step / 2) / 1e6, 3),
                    'kind': kind, 'db': round(up, 1), 'seen': len(on), 'times': len(runs(seen, 0)), 'first': times[on[0]], 'last': times[on[-1]]})
    for i, j in runs(always, 1):
        add('always', i, j, i + int(over[i:j].argmax()), float(over[i:j].max()), np.ones(n, bool))
    if hit is not None:
        for i, j in runs(hit.any(0), 1):
            seen = hit[:, i:j].any(1)
            if always[i:j].mean() > .5:
                kind = 'changes'
            else:
                kind = 'burst'
                if len(runs(seen, 0)) == 1 and seen.sum() > 2 and seen[0] != seen[-1]:
                    kind = 'stopped' if seen[0] else 'started'
            add(kind, i, j, i + int(np.where(hit[:, i:j], m[:, i:j], 0).sum(0).argmax()), float(m[:, i:j].max()), seen)
    out.sort(key=lambda s: -s['db'])
    return {'sweeps': n, 'start': times[0], 'end': times[-1], 'lo': round(float(f[0]) / 1e6, 3), 'hi': round(float(f[-1]) / 1e6, 3), 'step': round(step / 1e6, 4), 'signals': out[:600]}

if __name__ == '__main__':
    r = find(sys.argv[1], next(([float(x) * 1e6 for x in a[7:].split(':')] for a in sys.argv if a.startswith('--clip=')), None))
    if '--show' in sys.argv:
        from collections import Counter
        print(r and {k: v for k, v in r.items() if k != 'signals'}, Counter(s['kind'] for s in r['signals']))
        for s in [s for s in r['signals'] if s['kind'] != 'always'][:32]:
            print(s['kind'][:6], '%.2f' % s['mhz'], 'w%.2f' % (s['hi'] - s['lo']), 'db', s['db'], 'seen', s['seen'], 'x', s['times'], s['first'][11:], s['last'][11:])
        print('always:', '  '.join('%.2f/w%.1f/%d' % (s['mhz'], s['hi'] - s['lo'], s['db']) for s in r['signals'] if s['kind'] == 'always')[:900])
    else:
        print(json.dumps(r))
