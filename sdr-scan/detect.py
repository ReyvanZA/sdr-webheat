#!/usr/bin/python3
"""detect.py scan.csv.gz [--clip=lo:hi] [--limits=steady:short]   Lists the signals in a rtl_power log as JSON.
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
LIMITS = (6, 7)             # dB that a signal must be above the noise floor to be there always, and above its own usual level to come and go
REACH, LEAST = 50, 10       # MHz, see floor()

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

def floor(f: Any, z: Any) -> Any:
    """Noise floor at each frequency. Of each MHz the quietest tenth counts, and of all MHz up to REACH away on one side the lowest fifth.
    The noise of a receiver can rise and stay high, so the highest of the two sides is the floor: only what drops again on both sides is a signal.
    It is never higher than the lowest fifth close by, or a signal just before such a rise would not count.
    Near an end of the scan, the side with too little takes the first or last MHz up to LEAST, so that a signal there still has something to stand out from."""
    at, start = np.unique(np.floor(f / 1e6), return_index=True)
    low = np.array([np.percentile(p, 10) for p in np.split(z, start[1:])])
    n = len(low)
    def fifth(i: int, j: int) -> float:
        return float(np.percentile(low[max(0, i):j], 20))
    b = [min(max(fifth(i - REACH, max(i + 1, LEAST)), fifth(min(i, n - LEAST), i + REACH + 1)), fifth(min(i - LEAST // 2, n - LEAST), max(i + LEAST // 2 + 1, LEAST)))
         for i in range(n)]
    return np.interp(f, (at + .5) * 1e6, b).astype(np.float32)

def quiet(z: Any, n: Any) -> Any:
    """Noise floor near each frequency, for scans below 24 MHz. floor() is not tried there yet. Looks up to 5 blocks of n steps away, so that a wide block of masts still stands out."""
    k = max(1, len(z) // n)
    cut = np.linspace(0, len(z), k + 1).astype(int)
    b = np.pad([np.percentile(z[i:j], 10) for i, j in zip(cut, cut[1:])], 5, mode='reflect' if k > 5 else 'edge')
    b = np.percentile(np.lib.stride_tricks.sliding_window_view(b, 11), 30, axis=1)
    return np.interp(np.arange(len(z)), (cut[:-1] + cut[1:]) / 2, b).astype(np.float32)

def runs(on: Any, gap: Any) -> Any:
    i = np.flatnonzero(on)
    return [(int(p[0]), int(p[-1]) + 1) for p in np.split(i, np.flatnonzero(np.diff(i) > gap + 1) + 1)] if len(i) else []

def loud(f: Any, m: Any, limits: Any = LIMITS) -> Any:
    """Where there is a signal: (height of the usual level above the noise floor, always there, m without the usual level, comes and goes).
    m is changed. With fewer than 5 sweeps the last one is None."""
    step = float(np.median(np.diff(f)))
    base = np.percentile(m, 30, axis=0).astype(np.float32)
    over = base - (floor(f, base) if f[0] >= 24e6 else quiet(base, max(20, int(10e6 / step))))
    if len(m) < 5:
        return over, over >= limits[0], m, None
    m -= base
    m -= around(m, max(20, int(3e6 / step)), 50)
    noise = 1.48 * float(np.median(np.abs(m[:, ::max(1, len(f) // 3000)])))
    return over, over >= limits[0], m, m >= max(limits[1], 6 * noise)

def find(src: Any, clip: Any = None, limits: Any = LIMITS) -> Any:
    f, m, times = load(src, clip)
    if not times:
        return None
    n, step = len(times), float(np.median(np.diff(f)))
    over, always, m, hit = loud(f, m, limits)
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
    return {'sweeps': n, 'start': times[0], 'end': times[-1], 'lo': round(float(f[0]) / 1e6, 3), 'hi': round(float(f[-1]) / 1e6, 3), 'step': round(step / 1e6, 4), 'limits': list(limits), 'signals': out[:600]}

if __name__ == '__main__':
    r = find(sys.argv[1], next(([float(x) * 1e6 for x in a[7:].split(':')] for a in sys.argv if a.startswith('--clip=')), None),
             next(([int(x) for x in a[9:].split(':')] for a in sys.argv if a.startswith('--limits=')), LIMITS))
    if '--show' in sys.argv:
        from collections import Counter
        print(r and {k: v for k, v in r.items() if k != 'signals'}, Counter(s['kind'] for s in r['signals']))
        for s in [s for s in r['signals'] if s['kind'] != 'always'][:32]:
            print(s['kind'][:6], '%.2f' % s['mhz'], 'w%.2f' % (s['hi'] - s['lo']), 'db', s['db'], 'seen', s['seen'], 'x', s['times'], s['first'][11:], s['last'][11:])
        print('always:', '  '.join('%.2f/w%.1f/%d' % (s['mhz'], s['hi'] - s['lo'], s['db']) for s in r['signals'] if s['kind'] == 'always')[:900])
    else:
        print(json.dumps(r))
