#!/usr/bin/python3
"""heatmap.py scan.csv[.gz][,scan2...] out.png [bands.json]   (input: rtl_power CSV)
Prints average and peak level (dB) per band as JSON."""
import os
import sys
import gzip
import json
from itertools import groupby
from typing import Any
import numpy as np
from PIL import Image, ImageDraw, ImageFont
L = 150

def lines(src: Any, only: Any = None) -> Any:
    """The parts of each sweep: time, start, step, levels. only: skip the parts outside these two frequencies, which is much faster."""
    with (gzip.open if src.endswith('.gz') else open)(src, 'rt') as fh:
        try:
            for line in fh:
                p = line.strip().split(', ')
                if len(p) < 7 or not line.endswith('\n'):
                    continue
                try:
                    if only and (float(p[3]) < only[0] or float(p[2]) > only[1]):
                        continue
                    yield p[0] + ' ' + p[1], float(p[2]), float(p[4]), np.array(p[6:], dtype=np.float32)
                except ValueError:
                    continue
        except EOFError:
            return

def flatten(grp: Any) -> Any:
    # rtl_power repeats the last value of each chunk; the tuner is also weaker at the edges of a chunk.
    # Measure that shape over all chunks of the sweep and take it out.
    grp = [(t, a, s, v[:-1] if len(v) > 2 and v[-1] == v[-2] else v) for t, a, s, v in grp]
    n = max(len(q[3]) for q in grp)
    same = [q[3] for q in grp if len(q[3]) == n and np.isfinite(q[3]).all()]
    if len(same) < 20 or n < 4:
        return grp
    m = np.array(same)
    shape = np.median(m - np.median(m, 1, keepdims=True), 0)
    return [(t, a, s, v - shape if len(v) == n else v) for t, a, s, v in grp]

VIEWS = ('plain', 'even', 'change')

def shade(g: Any, lo: Any, hi: Any, view: Any, span: Any = None) -> Any:
    """Colour index 0-255. Only the picture changes, never the logs or the levels."""
    W = g.shape[1]
    def thin(q: Any, p: Any) -> list[float]:
        return [float(x) for x in np.percentile(q[:, ::max(1, W // 1800)], p)]
    if view == 'plain':
        b, c = span or thin(g, (5, 99.7))
        g = g - b
    else:
        mid = np.median(g, 0)
        if view == 'even':      # each part of the band against its surroundings
            n = max(7, int(W * min(12e6 / (hi - lo), .1))) // 2
            mid = np.median(np.lib.stride_tricks.sliding_window_view(np.pad(mid, n, mode='reflect'), 2 * n + 1), 1)
        g = g - mid.astype(np.float32)
        b, c = thin(g, (10, 99)) if view == 'even' else thin(g, (50, 99.8))
        c = max(c, b + 6)       # do not blow up plain noise
        g -= b
    g *= 255 / max(c - b, 1)
    return g.clip(0, 255, out=g).astype(np.uint8)

def pool(b: Any, most: Any) -> Any:
    """Fewer rows, each keeping the strongest value, so that short bursts stay visible."""
    g, times, lo, hi = b
    if len(times) <= most:
        return b
    at = np.linspace(0, len(times), most, endpoint=False).astype(int)
    return np.maximum.reduceat(g, at, 0), [times[i] for i in at], lo, hi

def save(blocks: Any, out: Any, view: Any) -> Any:
    """One block per frequency range, under each other in time order. Each has its own frequency scale."""
    many, W = len(blocks) > 1, blocks[0][0].shape[1]
    span = None
    if many and view == 'plain':    # same colour, same strength in every block
        span = [float(x) for x in np.percentile(np.concatenate([b[0][:, ::max(1, W // 600)].ravel() for b in blocks]), (5, 99.7))]
    head = 56 if many else 30
    tall = [max(1, (max(60, 900 // len(blocks)) if many else 600) // len(b[1])) for b in blocks]
    im = Image.new('P', (W + L, sum(head + len(b[1]) * h for b, h in zip(blocks, tall))))
    k = np.linspace(0, 1, 256)
    pal = ([0, 40, 180, 255, 255], [0, 0, 20, 140, 255], [30, 130, 110, 0, 200])
    im.putpalette(np.stack([np.interp(k, [0, .25, .5, .75, 1], q) for q in pal], -1).astype(np.uint8).tobytes())
    d, y, place = ImageDraw.Draw(im), 0, []
    for (g, times, lo, hi), h in zip(blocks, tall):
        if many:
            d.rectangle((0, y, W + L, y + 2), fill=190)
            for x in range(L, W + L, 1800):     # repeated, so the full-detail picture keeps its headers
                d.text((x, y + 9), '%g to %g MHz,  %s to %s' % (round(lo / 1e6), round(hi / 1e6), times[0][11:16], times[-1][11:16]), fill=255, font=ImageFont.load_default(17))
        y += head
        place.append([round(lo / 1e6, 3), round(hi / 1e6, 3), y, y + len(times) * h])
        im.paste(Image.fromarray(shade(g, lo, hi, view, span).repeat(h, 0)), (L, y))
        for i in range(0, W, 150):
            d.text((L + i, y - 22 if not many else y - 20), '%.2f MHz' % ((lo + (hi - lo) * i / W) / 1e6), fill=255)
        for i in range(0, len(times), max(1, -(-20 // h))):
            d.text((4, y + i * h), times[i], fill=255)
        y += len(times) * h
    im.save(out, format='PNG')
    return {'left': L, 'w': im.width, 'h': im.height, 'blocks': place}     # MHz and pixels, for the page

def trim(grp: Any, lo: Any, hi: Any) -> Any:
    out = []
    for t, a, s, v in grp:
        i, j = max(0, int(np.ceil((lo - a) / s))), min(len(v), int((hi - a) / s))
        if j > i:
            out.append((t, a + i * s, s, v[i:j]))
    return out

def read(src: Any, bands: Any, W: Any, full_size: Any, clip: Any, acc: Any) -> Any:
    rows, times, lo, hi, full = [], [], None, None, 0
    for t, grp in groupby(lines(src), key=lambda q: q[0]):
        grp = flatten(list(grp))
        if clip:
            grp = trim(grp, *clip)
        if not grp:
            continue
        got = sum(q[2] * len(q[3]) for q in grp)
        if lo is None:
            lo, hi = min(q[1] for q in grp), max(q[1] + q[2] * len(q[3]) for q in grp)
            full, cols = got, sum(len(q[3]) for q in grp)
            if full_size:
                W = max(W, min(cols, 30000))   # one column per frequency step; browsers cannot show a wider picture
                full_size = False
            use = [('Whole scan', lo, hi)] + [b for b in bands if b[1] * 1e6 >= lo - 1e5 and b[2] * 1e6 <= hi + 1e5]
            use = use[:1] + [(n, a * 1e6, b * 1e6) for n, a, b in use[1:]]
        if got < .9 * full:   # sweep cut short by a stop
            continue
        f = np.concatenate([a + s * (np.arange(len(v)) + .5) for _, a, s, v in grp])
        z = np.concatenate([q[3] for q in grp])
        good = np.isfinite(z)
        f, z = f[good], z[good]
        o = np.argsort(f, kind='stable')
        f, z = f[o], z[o]
        for name, a, b in use:
            i, j = np.searchsorted(f, (a, b))
            if j > i:
                t0 = acc.setdefault(name, [0., 0, -999., []])
                t0[0] += float(z[i:j].sum()); t0[1] += int(j - i); t0[2] = max(t0[2], float(z[i:j].max()))
                t0[3].append(float(np.partition(z[i:j], (j - i) // 10)[(j - i) // 10]))   # noise floor: the quietest tenth of the band
        r = np.full(W, np.nan, dtype=np.float32)
        for _, a, s, v in grp:
            x = ((a + s * (np.arange(len(v)) + .5) - lo) / (hi - lo) * W).astype(int).clip(0, W - 1)
            np.fmax.at(r, x, v)
        ok = np.isfinite(r)
        if ok.any():
            rows.append(np.interp(np.arange(W), np.flatnonzero(ok), r[ok]).astype(np.float32))
            times.append(t)
    return (np.array(rows), times, lo, hi) if rows else None

def render(src: Any, out: Any, bands: Any = (), full_size: Any = False, view: Any = 'plain', also: Any = None, clip: Any = None) -> Any:
    acc: dict[str, Any] = {}
    blocks: list[Any] = []
    names: list[str] = []
    for f in src.split(','):
        W = max([1800] + [b[0].shape[1] for b in blocks])
        b = read(f, bands, W, full_size, clip, acc)
        if b is None:
            continue
        name = os.path.basename(f).split('_')[0]
        if blocks and names[-1] == name and b[0].shape[1] == blocks[-1][0].shape[1]:     # same range goes on
            a = blocks[-1]
            blocks[-1] = (np.concatenate([a[0], b[0]]), a[1] + b[1], a[2], a[3])
        else:
            blocks.append(b); names.append(name)
    if not blocks:
        raise ValueError('no usable data')
    sweeps, W = sum(len(b[1]) for b in blocks), max(b[0].shape[1] for b in blocks)
    # every block as wide as the widest one
    blocks = [(b[0] if b[0].shape[1] == W else b[0][:, np.arange(W) * b[0].shape[1] // W],) + b[1:] for b in blocks]
    if len(blocks) > 1 and not full_size:
        blocks = [pool(b, max(60, 1200 // len(blocks))) for b in blocks]
    place = save(blocks, out, view)
    for v in VIEWS[1:] if also else ():
        save(blocks, '%s/%s/%s.png' % (also, v, os.path.splitext(os.path.basename(out))[0]), v)
    # the first entry, 'Whole scan', also carries where each range is in the picture
    return {'sweeps': sweeps, 'bands': [[n, round(t / c, 1), round(m, 1), round(float(np.median(q)), 1)] + ([place] if n == 'Whole scan' else []) for n, (t, c, m, q) in acc.items()]}

if __name__ == '__main__':
    print(json.dumps(render(*sys.argv[1:3], json.loads(sys.argv[3]) if len(sys.argv) > 3 else (), '--full' in sys.argv,
                            next((a[7:] for a in sys.argv if a.startswith('--view=')), 'plain'),
                            next((a[7:] for a in sys.argv if a.startswith('--also=')), None),
                            next(([float(x) * 1e6 for x in a[7:].split(':')] for a in sys.argv if a.startswith('--clip=')), None))))
