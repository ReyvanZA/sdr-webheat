#!/usr/bin/python3
"""analyse.py scan.csv.gz[,scan2...] low high [steady short]   (MHz, dB) What one band or signal did during the day, as JSON.
blocks: per quarter of an hour of the day: [seconds scanned, seconds heard, average dB, peak dB, seconds that the steady signals in a band were there].
floor:  the noise floor of the selection in dB: its quietest tenth, without the steady signals. When those fill most of it, the quiet level near it.
times:  each time that it was heard: [start, end, seconds, dB, seconds of silence before it or null, on at the start or end of the scan].
Heard means the same as in the list of signals, see detect.py. A line of the map is the smallest piece of time."""
import json
import sys
from datetime import datetime, timedelta
from typing import Any
import numpy as np
from detect import LIMITS, load, loud
AROUND = 75e6       # Hz on each side, to know the noise floor. Also at the edge of a scan it must hold the 20 parts that flatten() needs
QUARTER = 900       # seconds
MOST = 300          # times in the list

def lengths(times: list[datetime]) -> tuple[list[float], list[bool]]:
    """Seconds that each line covers, and whether the scan was interrupted just before it. rtl_power writes a line at its end."""
    gaps = [(b - a).total_seconds() for a, b in zip(times, times[1:])]
    usual = float(np.median(gaps))
    fine = [0 < g <= 2.5 * usual for g in gaps]
    return [usual] + [g if ok else usual for g, ok in zip(gaps, fine)], [True] + [not ok for ok in fine]

def heard(f: Any, m: Any, at: Any, limits: Any) -> tuple[Any, Any, bool, float, float, Any]:
    """Per line: is there a signal at these steps, and how strong? Then: is it steady, which share is, the noise floor, and per line: is a steady signal there that was left out?
    A steady signal counts when it is most of the selection, as in detect.py. Otherwise it would hide everything that comes and goes, so it is left out and its share is given."""
    usual = np.percentile(m[:, at], 30, axis=0)     # as in loud(), which changes m
    over, always, m, hit = loud(f, m, limits)
    share = float(always[at].mean())
    steady = share > .5
    floor = float(np.median(usual - over[at]) if steady else np.percentile(usual[~always[at]], 10))
    high = m[:, at[always[at]]] + over[at[always[at]]]
    there = (high >= limits[0]).any(1)
    if steady:
        return there, high.max(1), True, share, floor, there & False
    at = at[~always[at]]
    return hit[:, at].any(1), m[:, at].max(1), False, share, floor, there

def one(src: str, lo: float, hi: float, limits: Any) -> Any:
    """One scan: None when it does not cover the selection, 'short' when it has too few lines to know what is usual."""
    near = (lo - AROUND, hi + AROUND)
    f, m, stamps = load(src, near, near)
    if not stamps:
        return None
    step = float(np.median(np.diff(f)))
    at = np.flatnonzero((f >= lo) & (f <= hi))
    if not len(at):         # narrower than a step
        k = int(np.abs(f - (lo + hi) / 2).argmin())
        if abs(f[k] - (lo + hi) / 2) > step:
            return None
        at = np.array([k])
    if len(stamps) < 5:
        return 'short'
    levels = m[:, at].copy()
    on, high, steady, share, floor, there = heard(f, m, at, limits)
    times = [datetime.strptime(t, '%Y-%m-%d %H:%M:%S') for t in stamps]
    return times, on, high, levels.mean(1), levels.max(1), steady, share, step, floor, there

def spells(times: list[datetime], secs: list[float], broken: list[bool], on: Any, high: Any) -> list[list[Any]]:
    """The stretches of lines in which it was heard."""
    out: list[list[Any]] = []
    silent: Any = None              # seconds of silence so far; None: the scan did not see the start of it
    for i, t in enumerate(times):
        if broken[i]:
            silent = None
            if i and on[i - 1]:
                out[-1][5] = True
        if not on[i]:
            silent = secs[i] + (silent or 0) if silent is not None or (i and on[i - 1] and not broken[i]) else None
            continue
        if i and on[i - 1] and not broken[i]:
            out[-1][1] = str(t)
            out[-1][2] += secs[i]
            out[-1][3] = max(out[-1][3], float(high[i]))
        else:
            out.append([str(t - timedelta(seconds=round(secs[i]))), str(t), secs[i], float(high[i]), silent, broken[i]])
        silent = None
    if on[-1]:
        out[-1][5] = True
    return out

def analyse(sources: list[str], lo: float, hi: float, limits: Any = LIMITS) -> dict[str, Any]:
    total = [[0., 0., 0., -999., 0.] for _ in range(86400 // QUARTER)]
    found: list[list[Any]] = []
    floors: list[float] = []
    scans, short, line, steps, steady, share = 0, 0, 0., 0., False, 0.
    for src in sources:
        r = one(src, lo, hi, limits)
        if r is None or r == 'short':
            short += r is not None
            continue
        times, on, high, mean, peak, always, part, step, floor, there = r
        floors.append(floor)
        scans, steady, share, steps = scans + 1, steady or always, max(share, part), max(steps, step)
        secs, broken = lengths(times)
        line = max(line, float(np.median(secs)))
        for i, t in enumerate(times):
            half = t - timedelta(seconds=secs[i] / 2)
            b = total[(half.hour * 3600 + half.minute * 60 + half.second) // QUARTER]
            b[0] += secs[i]
            b[1] += secs[i] * bool(on[i])
            b[2] += secs[i] * float(mean[i])
            b[3] = max(b[3], float(peak[i]))
            b[4] += secs[i] * bool(there[i])
        found += spells(times, secs, broken, on, high)
    found.sort(key=lambda s: str(s[0]))
    return {'scans': scans, 'short': short, 'line': round(line), 'step': round(steps / 1e3, 1), 'steady': steady, 'share': round(share, 3),
            'floor': round(float(np.median(floors)), 1) if floors else None,
            'blocks': [[round(n), round(h), round(s / n, 1), round(p, 1), round(c)] if n else None for n, h, s, p, c in total],
            'count': len(found), 'times': [[a, b, round(n), round(d, 1), None if q is None else round(q), cut] for a, b, n, d, q, cut in found[-MOST:]]}

if __name__ == '__main__':
    print(json.dumps(analyse(sys.argv[1].split(','), float(sys.argv[2]) * 1e6, float(sys.argv[3]) * 1e6, [int(x) for x in sys.argv[4:6]] or LIMITS)))
