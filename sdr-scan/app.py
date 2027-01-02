#!/usr/bin/python3
"""Heat-map page for the RTL-SDR dongle: daily scan, band scans, stop button."""
import gzip
import json
import math
import os
import random
import re
import select
import shutil
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import IO, Any
from urllib.parse import parse_qsl, quote, unquote
from colours import stand_out, wanted
from dongles import Dongles, NotSure, judge
from guide import guide
from known import index
from recordings import Recordings
from outputs import Outputs
from regions import where
from tools import Busy, Tools
from updates import Updates
HERE = Path(__file__).resolve().parent
SHORTWAVE = os.environ.get('SDR_SHORTWAVE', str(HERE / 'shortwave.py'))   # instead of rtl_power, for the input of an RTL-SDR Blog V3
LOW = ('q', 'on')   # the settings for direct sampling that reach below 24 MHz
NOT_LOW = 'This scan is below 24 MHz. That needs direct sampling, which is off. If you have an RTL-SDR Blog V3, choose that dongle in Settings and turn it on there.'
DATA = Path(os.environ.get('SDR_DATA', '/var/lib/sdr-scan'))
VIEWS = DATA / 'views'   # the same maps in other colours
FULL = DATA / 'full'   # full-detail pictures, made on request, newest 20 kept
SIGS = DATA / 'signals'   # list of signals per map, made by detect.py
COMPARED = 80             # the newest of those, to tell which signals were there before
MAPS, RAW, KEPT, CONF = DATA / 'maps', DATA / 'raw', DATA / 'kept', DATA / 'settings.json'
FIRST_DRAW, REDRAW = int(os.environ.get('SDR_FIRST_DRAW', 600)), 3600   # seconds: picture of a running scan
RETRY_DRAW = min(60, FIRST_DRAW)   # seconds: when there was nothing to draw yet
KEEP_DAYS = os.environ.get('SDR_KEEP_DAYS', '180')   # raw logs, until the page has a value of its own; pictures and levels stay
MIN_FREE = 2 * 2**30   # below this the oldest raw logs go first
PORT = int(os.environ.get('SDR_PORT', 80))
LIVE = os.environ.get('SDR_LIVE', '/')   # address of the live receiver; ':8073' is a port on this host, empty hides the button
# label, low MHz, high MHz (main European use; together they cover the whole tuner)
PLAN = [
    ('Full range', 37, 1700), ('Amateur 12 m', 24.89, 24.99), ('CB radio (27 MHz)', 26.5, 27.5), ('Amateur 10 m', 28, 29.7),
    ('Land mobile and military', 29.7, 50), ('Amateur 6 m', 50, 52), ('Military and wind radar', 52, 70),
    ('Amateur 4 m', 70, 70.5), ('Land mobile 4 m band', 70.5, 87.5), ('FM radio', 87.5, 108), ('Aircraft navigation', 108, 117.975),
    ('Aircraft voice', 117.975, 137), ('Weather satellites', 137, 138), ('Military and land mobile', 138, 144),
    ('Amateur 2 m', 144, 146), ('Land mobile 2 m band', 146, 156), ('Marine VHF', 156, 162.05), ('Land mobile and alarms', 162.05, 169.4),
    ('Pagers and 169 MHz devices', 169.4, 169.8), ('Land mobile and microphones', 169.8, 174), ('DAB+ radio', 174, 230),
    ('Military aircraft', 230, 380), ('TETRA emergency services', 380, 395), ('TETRA other', 395, 400), ('Satellites and weather balloons', 400, 406.1),
    ('Land mobile 70 cm band', 406.1, 430), ('Amateur 70 cm', 430, 440), ('433 MHz devices', 433.05, 434.79),
    ('Land mobile 440', 440, 446), ('PMR446 walkie-talkies', 446, 446.2), ('Land mobile and 450 MHz network', 446.2, 470),
    ('Digital TV', 470, 694), ('700 MHz mobile, phones', 694, 758), ('700 MHz mobile, masts', 758, 791), ('800 MHz mobile, masts', 791, 821),
    ('800 MHz mobile, phones', 832, 862), ('868 MHz devices and LoRa', 863, 870), ('GSM-R rail and 900 MHz, phones', 874, 915),
    ('GSM-R rail and 900 MHz, masts', 919, 960), ('Aircraft distance and ID', 960, 1164), ('ADS-B aircraft position', 1088, 1092),
    ('GPS L5 and L2, Galileo', 1164, 1240), ('Amateur 23 cm', 1240, 1300), ('Radar', 1300, 1400), ('Radio astronomy (quiet)', 1400, 1427),
    ('1400 MHz mobile, masts', 1427, 1518), ('Satellite phones, down', 1518, 1559), ('GPS L1 and Galileo', 1559, 1610),
    ('Iridium satellites', 1610, 1626.5), ('Satellite phones, up', 1626.5, 1675), ('Weather satellites 1.7 GHz', 1675, 1710), ('1800 MHz mobile, phones', 1710, 1750),
]
# what is the same for everyone: the page and its signal index
FIXED: dict[str, Any] = {'/': lambda: ((HERE / 'index.html').read_bytes(), 'text/html; charset=utf-8'), '/index': lambda: ([{**k, 'how': guide(str(k['name'])), 'where': where(str(k['name']))} for k in index()],)}
STEPS = (1, 5, 10, 25, 50, 100)   # kHz
MOST = 35000   # steps in one sweep; more would need too much memory and disk
def band(label: Any, lo: Any, hi: Any) -> Any:
    span = hi - lo
    return dict(label=label, lo=lo, hi=hi, step=min(100, max(1, round(span / 2))), sec=60 if span > 500 else 10)
def with_step(b: Any, step: Any) -> Any:   # step: 'auto' or a number of kHz
    if step in (None, '', 'auto'):
        return b
    step = int(step)
    if step not in STEPS:
        raise ValueError('Choose a step size from the list.')
    if (b['hi'] - b['lo']) * 1000 / step > MOST:
        raise ValueError('Steps of %d kHz are too small for %g to %g MHz. Choose a larger step.' % (step, b['lo'], b['hi']))
    return dict(b, step=step)
INTERVALS = (5, 10, 30, 60)   # seconds for one line of the map
LINES, CELLS = 2400, 40e6     # the most lines, and lines times steps, that a map can have without needing too much memory
HOP = .037                    # seconds that a dongle needs for each part of a range. Measured: 82 parts in 3 seconds
def one_pass(lo: float, hi: float, crop: str) -> float:
    """Seconds to go across a range once. A part is 2.8 MHz, less the edges that are cut off."""
    return math.ceil((hi - lo) / (2.8 * (1 - (int(crop) if hi - lo <= 1000 else 0) / 100)) - 1e-9) * HOP
def interval(b: Any, choice: Any, minutes: int, crop: str) -> int:   # choice: 'auto' or a number of seconds
    if choice in (None, '', 'auto'):
        return int(max(b['sec'], minutes * 60 // 1200))
    sec, once = int(choice) if str(choice).isdigit() else 0, one_pass(b['lo'], b['hi'], crop)
    if sec not in INTERVALS:
        raise ValueError('Choose an interval from the list.')
    if sec < once:
        raise ValueError('One pass across %g to %g MHz takes about %.1f seconds. Choose a longer interval.' % (b['lo'], b['hi'], once))
    if minutes * 60 / sec > LINES or minutes * 60 / sec * min(30000, (b['hi'] - b['lo']) * 1000 / b['step']) > CELLS:
        raise ValueError('This gives too many lines for one map. Choose a longer interval, a larger step or a shorter scan.')
    return sec
BANDS = {str(i): band(*b) for i, b in enumerate(PLAN)}
def clip(raw: Any) -> Any:   # full-range maps show only the full range, also when the log holds more
    return ['--clip=%g:%g' % PLAN[0][1:]] if 'Full-range_' in raw.name else []
SLOT = re.compile(r'daily-.+_(\d{4}-\d\d-\d\d)_\d{4}\.csv\.gz')
NAMED = re.compile(r'^daily-([\d.]+)-to-([\d.]+)-MHz_')   # the range of a scan from before it was kept with the map
def slug(t: Any) -> Any: return re.sub(r'[^A-Za-z0-9.]+', '-', t).strip('-')
RUNS = ('sequential', 'random', 'rotate')   # the ranges of an aerial plan: as listed, in another order each day, or one range per day
MINUTES = (2, 10, 60, 180, 720, 1440)
LARGEST = {'/tool/list': 8_000_000}                 # bytes of a request. All others are small
now = datetime.now

def midnight() -> Any:
    return (now() + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)

def due(day: Any, t: Any) -> Any:
    """The daily job for time t: (job, end, file name). An aerial plan divides the day into equal scans, or gives each day one range.
    The name of a scan that has the whole day has no time in it, so that it stays a map of its own."""
    start = t.replace(hour=0, minute=0, second=0, microsecond=0)
    if 'plan' not in day:
        job, long, tag = dict(day), 86400, ''
    elif day.get('run') == 'rotate':
        k = max(0, (t.date() - date.fromisoformat(day['first'])).days)   # a long scan past midnight can make it start a day early
        job, long, tag = dict(day['plan'][k % len(day['plan'])], comment=day['comment']), 86400, ''
    else:
        long = 86400 / day['scans']
        k = int((t - start).total_seconds() // long)
        start += timedelta(seconds=k * long)
        job, tag = dict(day['plan'][k % len(day['plan'])], comment=day['comment']), start.strftime('_%H%M')
    job.update(kind='daily', sec=max(job['sec'], int(long // 1200)), slot=start.strftime('%H:%M') if tag else '')
    name = 'daily-%s_%s%s.csv.gz' % (slug(job['label']), start.strftime('%Y-%m-%d'), tag)
    return job, start + timedelta(seconds=long), name

def mixed(day: dict[str, Any], last: Any, same_day: bool = False) -> dict[str, Any]:
    """The plan for a new day. With a random order: another one than the day before. On the same day, the same scans keep their order."""
    if day.get('run') != 'random':
        return day
    def places(plan: Any) -> list[Any]:
        return [(b['lo'], b['hi']) for b in plan]
    plan = [day['plan'][i % len(day['plan'])] for i in range(day['scans'])]
    before = places((last or {}).get('plan', []))
    if same_day and last and last.get('run') == 'random' and sorted(places(plan)) == sorted(before):
        new = dict(zip(places(plan), plan))
        return dict(day, plan=[new[p] for p in before])
    random.shuffle(plan)
    while places(plan) == before and len(set(before)) > 1:
        random.shuffle(plan)
    return dict(day, plan=plan)

def pack(src: IO[bytes], out: IO[bytes]) -> None:
    """Compress what rtl_power measures. All of it goes to the log when it pauses, and at least every second: the gzip program can hold it back for an hour."""
    with src, gzip.GzipFile(fileobj=out, mode='wb', compresslevel=6) as z:
        last = time.monotonic()
        while part := os.read(src.fileno(), 65536):
            z.write(part)
            if time.monotonic() - last > 1 or not select.select([src], [], [], .1)[0]:
                z.flush()
                out.flush()
                last = time.monotonic()

def times(stem: str, sec: int) -> list[str]:
    """When a scan measured its first and last line, local time. Empty when that is not known. sec: for one line, which gets its time when it is complete.
    From the list of signals, because that stays when the log is deleted. The time of the log file itself changes at a restart. A very large scan is read in groups of lines, so its stop can be a few lines early."""
    try:
        q = json.loads((SIGS / (stem + '.json')).read_text())
        first, last = (datetime.strptime(q[k], '%Y-%m-%d %H:%M:%S') for k in ('start', 'end'))
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return [t.strftime('%Y-%m-%d %H:%M') for t in (first - timedelta(seconds=sec), last)]

class Scanner(threading.Thread):
    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.cv = threading.Condition(threading.RLock())
        self.drawing = threading.Lock()
        self.manual: Any = None
        self.job: Any = None
        self.cancel = self.held = self.on_air = False   # held: a tool has the dongle. on_air: a scan has it
        self.air = -1             # the dongle of the scan that runs now
        self.taken: Any = lambda: -1   # the dongle that a tool uses now
        self.known: dict[str, Any] = {}   # map: (times, what the page shows)
        self.failed: dict[str, list[int]] = {}   # list of signals: the limits that it could not be made with
        self.msg = ''
        self.retry = 0.0
        self.conf: dict[str, Any] = {'daily': False, 'paused': '', 'next': dict(BANDS['0'], comment=''), 'today': None, 'date': ''}
        try:
            self.conf.update(json.loads(CONF.read_text()))
        except (OSError, ValueError):
            pass
        self.dongles = Dongles(self.conf, self.save, KEEP_DAYS, os.environ.get('SDR_KEEP_SINCE', ''))

    def save(self) -> None:   # in one move, so that a crash never leaves half a file
        with self.cv:
            tmp = CONF.with_suffix('.tmp')
            tmp.unlink(missing_ok=True)
            tmp.touch(0o600)      # it can hold the keys of meters
            tmp.write_text(json.dumps(self.conf))
            tmp.replace(CONF)

    def state(self, rev: Any = '') -> Any:
        with self.cv:
            j, maps, slots = self.job, self.maps(), self.slots_today()
            parts = [self.meta(MAPS / s['map']) for s in slots if s['map']]   # today's scans, each on its own
            new = str(hash(json.dumps([[m['name'], m['time'], m['raws'], m['log'], m['times'], m['scans']] for m in maps + parts])))
            return {
                'job': j and {k: j.get(k) for k in ('label', 'phase', 'start', 'end', 'kind', 'map', 'step', 'minutes')},
                'daily': self.conf['daily'], 'msg': self.msg, 'live': LIVE, 'held': self.held,
                'paused': self.conf['paused'] == str(now().date()),
                'next': self.conf['next'], 'form': self.conf.get('form'),
                'today': self.conf['today']['label'] if self.conf['date'] == str(now().date()) else None,
                'slots': slots, 'turns': self.turns(), 'current': self.current(maps), 'caution': self.dongles.risky(),
                'plan': [list(b) for b in PLAN[1:]], 'steps': STEPS, 'most': MOST,
                'intervals': INTERVALS, 'lines': LINES, 'cells': CELLS, 'hop': HOP, 'crop': int(self.dongles.crop),
                'bands': [[k, '%s (%g to %g MHz)' % (v['label'], v['lo'], v['hi']), v['lo'], v['hi'], v['step']] for k, v in BANDS.items()],
                'rev': new, 'maps': None if rev == new else maps, 'parts': None if rev == new else parts}

    def maps(self) -> Any:
        """Newest first. The single scans of a day plan are left out once the day has one picture."""
        files = sorted(MAPS.glob('*.png'), key=lambda p: p.stat().st_mtime, reverse=True)
        plans = {p.name[11:21] for p in files if p.name.startswith('daily-Plan_')}
        slot = {p: SLOT.fullmatch(p.stem + '.csv.gz') for p in files}
        return [self.whole_day(self.meta(p), [q for q in files if (d := slot[q]) and d[1] == p.name[11:21]]) if p.name.startswith('daily-Plan_') else self.meta(p)
                for p in files if not (slot[p] and slot[p][1] in plans)]

    def whole_day(self, m: dict[str, Any], files: list[Path]) -> dict[str, Any]:
        """The map of a day plan, with what is known of each of its scans."""
        scans = sorted((self.meta(p) for p in files), key=lambda s: s['times'][0] if s['times'] else '%s %s:%s' % (s['day'], s['name'][-8:-6], s['name'][-6:-4]))
        ranges, spans = [x for s in scans for x in s['ranges']], [s['times'] for s in scans if s['times']]
        return dict(m, scans=[{k: s[k] for k in ('name', 'ranges', 'step', 'times')} for s in scans],
                    ranges=[x for i, x in enumerate(ranges) if x not in ranges[:i]] or m['ranges'],
                    times=[min(t[0] for t in spans), max(t[1] for t in spans)] if spans else [])

    def current(self, maps: Any) -> Any:
        """The map to show first: today's plan, today's newest daily scan, the scan that runs, or else the newest."""
        j, names = self.job, {m['name'] for m in maps}
        today = str(now().date())
        plan = 'daily-Plan_%s.png' % today
        if plan in names and self.slots_today():   # not when the plan was changed to one range for the whole day
            return plan
        daily = [m['name'] for m in maps if m['kind'] == 'daily' and m['day'] == today]
        return daily[0] if daily else j['map'] if j else maps[0]['name'] if maps else None

    def slots_today(self) -> Any:
        """The ranges of today's plan, with their times and how far they are."""
        day, t = self.conf['today'], now()
        if self.conf['date'] != str(t.date()) or not day or 'plan' not in day or day.get('run') == 'rotate':
            return []
        out, start = [], t.replace(hour=0, minute=0, second=0, microsecond=0)
        for k in range(day['scans']):
            job, end, name = due(day, start + timedelta(seconds=86400 / day['scans'] * k + 1))
            begin = end - timedelta(days=1 / day['scans'])
            made = any((d / name).exists() for d in (KEPT, RAW))
            running = self.job and self.job.get('map') == name[:-7] + '.png' and self.job['phase'] == 'scanning'
            picture = name[:-7] + '.png'
            state = 'running' if running else 'later' if begin > t else 'waiting' if end > t else 'done' if made else 'missed'
            out.append({'lo': job['lo'], 'hi': job['hi'], 'step': job['step'], 'map': picture if (MAPS / picture).exists() else '', 'from': begin.strftime('%H:%M'), 'to': end.strftime('%H:%M'), 'state': state})
        return out

    def turns(self) -> list[dict[str, Any]]:
        """One range per day: the range of today, and those of the days after it until the plan starts again."""
        day, then, t = self.conf['today'], self.conf['next'], now()
        if self.conf['date'] != str(t.date()) or not day or day.get('run') != 'rotate':
            return []
        days = [(day, t)]
        if then.get('run') == 'rotate':
            days += [(then, t + timedelta(days=i)) for i in range(1, len(then['plan']) + (then != day))]
        return [{'day': str(u.date()), **{k: job[k] for k in ('lo', 'hi', 'step')}} for job, u in ((due(d, u)[0], u) for d, u in days)]

    def meta(self, p: Any) -> Any:
        side = p.with_suffix('.json')
        when = (p.stat().st_mtime, side.stat().st_mtime if side.exists() else 0)
        old = self.known.get(p.name)
        if not old or old[0] != when:
            try:
                m = json.loads(side.read_text())
            except (OSError, ValueError):
                m = {}
            levels = m.get('levels', [])
            place = levels[0][4]['blocks'] if levels and len(levels[0]) > 4 else []
            raws = [p.stem + '.csv.gz']
            if p.name.startswith('daily-Plan_'):
                raws = [f.name for f in self.slots(p.name[11:21])]
            old = self.known[p.name] = (when, {
                'times': times(p.stem, m.get('sec') or 0), 'scans': [],
                'name': p.name, 'time': int(when[0]), 'title': m.get('title', p.stem), 'comment': m.get('comment', ''), 'levels': levels,
                'ranges': m.get('ranges') or self.old_ranges(p.name, place), 'step': m.get('step'), 'gain': m.get('gain'), 'sec': m.get('sec'),
                'kind': 'daily' if p.name.startswith('daily-') else 'manual', 'day': (re.search(r'\d{4}-\d\d-\d\d', p.name) or [''])[0], 'raws': raws})
        return dict(old[1], raws=[f for f in old[1]['raws'] if (KEPT / f).exists()],
                    log=any((d / f).exists() for f in old[1]['raws'] for d in (KEPT, RAW)))   # RAW: a scan that is not finished

    @staticmethod
    def old_ranges(name: str, place: list[list[float]]) -> list[list[float]]:
        """For a map from before its ranges were kept with it: from the picture, or else from the name."""
        return [[round(b[0], 1), round(b[1], 1)] for b in place] or [[float(x) for x in q] for q in NAMED.findall(name)]

    # what the tools need, see tools.Scans
    def busy(self) -> Any:
        return bool(self.job or self.manual)

    def uses(self, d: Any) -> Any:
        """Does the scan that runs now, or the next one, use this dongle?"""
        with self.cv:
            if self.on_air and self.air in (d.index, -1):   # -1: it is choosing its dongle
                return True
        try:
            return self.dongles.pick('scans')[0].index == d.index
        except ValueError:
            return False

    def hold(self) -> None:
        with self.cv:
            self.held, self.manual, self.cancel = True, None, self.job is not None
            self.cv.notify_all()

    def wait_free(self, stop: Any) -> Any:
        end = time.time() + 180
        with self.cv:
            while self.on_air and time.time() < end and not stop():
                self.cv.wait(.2)
            return not self.on_air and not stop()

    def release(self, resume: Any) -> None:
        with self.cv:
            self.held = False
            if not resume:
                self.pause()
            self.cv.notify_all()

    def pause(self) -> None:   # until tomorrow, or until someone resumes it
        with self.cv:
            self.conf['paused'] = str(now().date())
            self.save()

    def unpause(self) -> None:
        with self.cv:
            self.conf['paused'], self.retry = '', 0
            self.save()
            self.cv.notify_all()

    def start_band(self, b: Any, minutes: Any, comment: Any, choice: Any = 'auto') -> None:
        sec = interval(b, choice, minutes, self.dongles.crop)
        with self.cv:
            if self.held:
                raise ValueError('A tool is using the dongle. Stop it first.')
            if self.manual or (self.job and self.job['kind'] == 'manual'):
                raise ValueError('A band scan is already running. Stop it first.')
            self.manual = dict(b, kind='manual', minutes=minutes, comment=comment, sec=sec)
            self.msg = ''
            self.cv.notify_all()

    def stop(self) -> None:
        with self.cv:
            single = self.manual or self.job and self.job['kind'] == 'manual'
            self.manual, self.msg = None, ''
            self.cancel = self.job is not None
            if not single:            # after a single scan, the daily scan goes on
                self.conf['paused'] = str(now().date())
            self.save()
            self.cv.notify_all()

    def set_plan(self, day: Any, form: Any, start_now: Any) -> None:
        with self.cv:
            if day.get('run') == 'rotate':
                day['first'] = str(now().date() + timedelta(days=0 if start_now else 1))
            self.conf.update(next=day, form=form or self.conf.get('form'))
            if start_now:
                self.conf.update(daily=True, paused='', date=str(now().date()), today=mixed(day, self.conf['today'], self.conf['date'] == str(now().date())))
                self.msg, self.retry = '', 0
                if self.job and self.job['kind'] == 'daily':
                    self.cancel = True
            self.save()
            self.cv.notify_all()

    def set_daily(self, on: Any) -> None:
        with self.cv:
            self.conf.update(daily=on, paused='')
            self.msg, self.retry = '', 0
            if not on and self.job and self.job['kind'] == 'daily':
                self.cancel = True
            self.save()
            self.cv.notify_all()

    def salvage(self) -> None:
        # a restart cuts the log short: rewrite what is readable, so a new part can follow
        for f in RAW.glob('*.csv.gz'):
            tmp = f.with_suffix('.tmp')
            with open(tmp, 'wb') as out:
                x = subprocess.Popen(['gzip', '-dc', str(f)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                subprocess.run(['sh', '-c', '{ cat; echo; } | gzip -c'], stdin=x.stdout, stdout=out)
                x.stdout.close(); x.wait()
            tmp.replace(f)
            if not f.name.startswith('daily-'):
                self.render(f, True)

    def run(self) -> None:
        try:
            self.salvage()
        except Exception as e:
            print('error:', repr(e), file=sys.stderr, flush=True)
        threading.Thread(target=self.renew_all, daemon=True).start()
        while True:
            try:
                self.step()
            except Exception as e:
                print('error:', repr(e), file=sys.stderr, flush=True)
                self.msg = 'Something went wrong; see the log of sdr-scan.'
                time.sleep(5)
            with self.cv:
                self.job, self.on_air, self.air = None, False, -1
                self.cv.notify_all()

    def choose(self, today: str) -> Any:
        """The scan to do now, if any: (job, end, name of the log, name of the daily log of this moment)."""
        with self.cv:
            job, self.manual = self.manual, None
            end: Any = None
            self.cancel = False
            if self.conf['date'] != today:
                self.conf.update(date=today, today=mixed(self.conf['next'], self.conf['today']))
                self.save()
            plan, until, current = due(self.conf['today'], now())
            if job is None:
                if (not self.held and self.conf['daily'] and self.conf['paused'] != today and time.time() >= self.retry
                        and (until - now()).total_seconds() > 120):
                    job, end = plan, until
            else:
                end = now() + timedelta(minutes=job['minutes'])
            name = ''
            if job:
                name = current if job['kind'] == 'daily' else '%s_%s.csv.gz' % (slug(job['label']), now().strftime('%Y-%m-%d_%H%M%S'))
                job.update(phase='scanning', start=now().strftime('%H:%M'), end=end.strftime('%H:%M'), map=name[:-7] + '.png')
                self.job, self.on_air = job, True
            return job, end, name, current

    @staticmethod
    def one_value(raw: Path, old: Any, **new: Any) -> dict[str, Any]:
        """The settings of a map. A scan can go on in an existing log with another gain or interval: then None, for 'changed'."""
        if not raw.exists() or raw.stat().st_size <= 100:
            return new
        return {k: v if old.get(k, v if k == 'sec' else None) == v else None for k, v in new.items()}

    def step(self) -> None:
        today = str(now().date())
        job, end, name, current = self.choose(today)
        for f in RAW.glob('daily-*.csv.gz'):   # finish earlier days and earlier scans of the plan
            if f.name != current:
                self.render(f, True)
        if job is None:
            with self.cv:
                if not self.manual:
                    self.cv.wait(5)
            return
        daily = job['kind'] == 'daily'
        if daily:
            raw = RAW / current
            title = 'Daily: %s, %s %s' % (job['label'], today, job['slot'])
            if (KEPT / current).exists() and not raw.exists():   # started again after a change of plan
                (KEPT / current).replace(raw)
        else:
            raw = RAW / name
            title = '%s, %s' % (job['label'], now().strftime('%Y-%m-%d %H:%M'))
        side = MAPS / (raw.name[:-7] + '.json')
        old = json.loads(side.read_text()) if side.exists() else {}
        try:
            dongle, how = self.dongles.pick('scans', direct=LOW if job['lo'] < 24 else ())
            self.air = dongle.index   # first claim it, then look: a tool that starts now does the same
            if job['lo'] < 24 and how['direct'] == 'off':
                raise ValueError(NOT_LOW)
            if dongle.index == self.taken():
                raise ValueError('A tool is using the dongle. Stop it first.')
        except ValueError as e:
            self.msg, self.retry = str(e), time.time() + 60
            return
        job['sec'] = max(job['sec'], math.ceil(one_pass(job['lo'], job['hi'], how['crop'])))   # never less than one pass
        side.write_text(json.dumps(dict(old, title=title.strip(), comment=job['comment'], ranges=[[job['lo'], job['hi']]], step=job['step'],
                                        **self.one_value(raw, old, gain=how['gain'], sec=job['sec']))))
        ok = self.scan(job, raw, end, dongle, how)
        self.free_dongle()
        with self.cv:
            cancelled = self.cancel
            self.on_air, self.air = False, -1
            self.cv.notify_all()
            if self.job:
                self.job['phase'] = 'making the picture'
        if not ok:
            self.msg = 'The dongle is in use or not found. ' + ('Close OpenWebRX+, then try again.' if LIVE else 'Check that it is plugged in, then try again.')
            self.retry = time.time() + 60
        if job['kind'] == 'manual':
            self.render(raw, True)
        elif cancelled:
            self.render(raw, False)
        elif self.manual:             # a single scan waits: do not keep it waiting for this picture
            threading.Thread(target=self.render, args=(raw, False), daemon=True).start()

    @staticmethod
    def power(job: Any, secs: int, dongle: Any, how: dict[str, str]) -> list[str]:
        """The command for rtl_power, or for what takes its place below 24 MHz."""
        cmd = [*([sys.executable, SHORTWAVE] if job['lo'] < 24 and how['direct'] == 'q' else ['rtl_power']), '-f', '%d:%d:%d' % (job['lo'] * 1e6, job['hi'] * 1e6, job['step'] * 1e3),
               '-i', str(job['sec']), '-e', str(secs), '-d', str(dongle.index)]
        if how['gain'] != 'auto':
            cmd += ['-g', how['gain']]
        if how['ppm'] != '0':
            cmd += ['-p', how['ppm']]
        if how['bias'] == 'on':
            cmd.append('-T')
        if job['lo'] < 24 and how['direct'] == 'on':   # only below the tuner; band() allows that only with direct sampling
            cmd.append('-D')
        if how['crop'] != '0' and job['hi'] - job['lo'] <= 1000:   # wider makes rtl_power crash; heatmap.py evens those out
            cmd += ['-c', '%g' % (int(how['crop']) / 100)]
        cmd.append('-')
        return cmd

    def scan(self, job: Any, raw: Any, end: Any, dongle: Any, how: Any) -> Any:
        secs = max(1, int((end - now()).total_seconds()))
        cmd = self.power(job, secs, dongle, how)
        before = raw.stat().st_size if raw.exists() else 0
        with open(raw, 'ab') as out:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            z = threading.Thread(target=pack, args=(p.stdout, out), daemon=True)
            z.start()
            sent = None
            quick = job['kind'] == 'manual' and secs <= 3600
            clear = time.time() + 5   # by then it works: an older message about the dongle is no longer true
            draw = time.time() + (5 if before > 100 else 60 if quick else FIRST_DRAW)   # a resumed scan has data already
            while p.poll() is None:
                with self.cv:
                    self.cv.wait(0.5)
                    halt = self.cancel or (job['kind'] == 'daily' and self.manual)
                if self.msg and time.time() > clear:
                    self.msg = ''
                if not halt and time.time() > draw:
                    draw = time.time() + (RETRY_DRAW if not (MAPS / job['map']).exists() else 300 if quick else REDRAW)
                    threading.Thread(target=self.render, args=(raw, False), daemon=True).start()
                if halt and sent is None:
                    p.terminate()
                    sent = time.time()
                elif (sent and time.time() - sent > 25) or now() > end + timedelta(seconds=job['sec'] + 60):
                    p.kill()
            z.join()
        return bool(sent) or raw.stat().st_size - before > 100

    def free_dongle(self) -> None:
        # OpenWebRX+ may have given up on the dongle while a scan held it
        cmd = os.environ.get('SDR_RELEASE', 'sudo -n /usr/bin/systemctl restart openwebrx').split()
        if cmd:   # empty: nothing else uses the dongle
            subprocess.run(cmd, timeout=60, stdout=subprocess.DEVNULL)

    def render(self, raw: Any, delete: Any) -> None:
        with self.drawing:
            self.draw(raw, delete)

    def draw(self, raw: Any, delete: Any) -> None:
        if not raw.exists():
            return
        self.one(raw, delete)
        m = SLOT.fullmatch(raw.name)
        if m:
            self.day(m[1])

    @staticmethod
    def slots(date: Any) -> Any:   # the scans of a day plan in time order
        f = [f for d in (KEPT, RAW) for f in d.glob('daily-*_%s_*.csv.gz' % date) if SLOT.fullmatch(f.name)]
        return sorted({x.name: x for x in f}.values(), key=lambda x: (x.name[-11:-7], x.stat().st_mtime))

    def day(self, date: Any) -> None:
        """All scans of a day plan in one picture, under each other."""
        src = self.slots(date)
        if len(src) < 2:
            return
        out = MAPS / ('daily-Plan_%s.png' % date)
        tmp = out.with_suffix('.tmp')
        r = subprocess.run([sys.executable, str(HERE / 'heatmap.py'), ','.join(map(str, src)), str(tmp), json.dumps(PLAN[1:]), '--also=' + str(VIEWS)], stdout=subprocess.PIPE)
        if r.returncode == 0:
            tmp.replace(out)
            sides = [json.loads(p.read_text()) for p in (MAPS / (f.name[:-7] + '.json') for f in src) if p.exists()]
            ranges = [x for i, x in enumerate(y[0] for y in (m.get('ranges') for m in sides) if y)]
            same = {k: next(iter(v)) if len(v) == 1 else None for k, v in ((k, {m.get(k) for m in sides}) for k in ('step', 'gain', 'sec'))}
            out.with_suffix('.json').write_text(json.dumps({
                'title': 'Day plan, %d scans, %s' % (len(src), date), 'comment': next((m['comment'] for m in sides if m.get('comment')), ''),
                'ranges': [x for i, x in enumerate(ranges) if x not in ranges[:i]], **same, 'levels': json.loads(r.stdout)['bands']}))

    def one(self, raw: Any, delete: Any) -> None:
        out = MAPS / (raw.name[:-7] + '.png')
        tmp = out.with_suffix('.tmp')
        r = subprocess.run([sys.executable, str(HERE / 'heatmap.py'), str(raw), str(tmp), json.dumps(PLAN[1:]), '--also=' + str(VIEWS)] + clip(raw), stdout=subprocess.PIPE)
        self.detect(raw)              # first, so that the map never appears without its signals
        if r.returncode == 0:
            tmp.replace(out)
            side = out.with_suffix('.json')
            m = json.loads(side.read_text()) if side.exists() else {}
            side.write_text(json.dumps(dict(m, levels=json.loads(r.stdout)['bands'])))
        if delete:
            if out.exists():
                raw.replace(KEPT / raw.name)
            else:
                raw.unlink()
                out.with_suffix('.json').unlink(missing_ok=True)
            self.tidy()

    def detect(self, raw: Any, made: float | None = None) -> None:
        """Lists the signals of a log. made: the time that the list keeps, so that an old scan does not become the newest."""
        r = subprocess.run([sys.executable, str(HERE / 'detect.py'), str(raw), '--limits=%d:%d' % tuple(self.dongles.limits)] + clip(raw), stdout=subprocess.PIPE)
        if r.returncode == 0 and r.stdout.strip() not in (b'', b'null'):
            SIGS.mkdir(exist_ok=True)
            tmp = SIGS / (raw.name[:-7] + '.tmp')
            tmp.write_bytes(r.stdout)
            if made is not None:
                os.utime(tmp, (made, made))
            tmp.replace(tmp.with_suffix('.json'))

    def renew(self, f: Path) -> None:
        """Makes a list of signals again when it was made with other limits, or before there were any. Without its raw log it stays as it is."""
        if f.exists() and json.loads(f.read_text()).get('limits') != self.dongles.limits:
            with self.drawing:        # one at a time, for the memory; and a log does not move while it is read
                src = self.logs(f.stem + '.png')
                if src and json.loads(f.read_text()).get('limits') != self.dongles.limits != self.failed.get(f.name):
                    self.failed[f.name] = self.dongles.limits       # until it works. A log that cannot be read is not tried at every look
                    self.detect(src[0], f.stat().st_mtime)
                    if json.loads(f.read_text()).get('limits') == self.failed[f.name]:
                        del self.failed[f.name]

    def renew_all(self) -> None:
        """Also the lists that nobody opens: signals() compares with them."""
        for f in sorted(SIGS.glob('*.json'), key=lambda f: f.stat().st_mtime, reverse=True)[:COMPARED]:
            try:
                self.renew(f)
            except (OSError, ValueError) as e:
                print('error:', f.name, repr(e), file=sys.stderr, flush=True)

    def signals(self, name: Any) -> Any:
        """Signals of a map, each compared with the scans of earlier days that covered its frequency."""
        stem = name[:-4]
        if stem.startswith('daily-Plan_'):
            mine = sorted(f for f in SIGS.glob('daily-*_%s_*.json' % stem[11:]) if SLOT.fullmatch(f.stem + '.csv.gz'))
        else:
            mine = [f for f in [SIGS / (stem + '.json')] if f.exists()]
        for f in mine:
            self.renew(f)
        mine = [json.loads(f.read_text()) for f in mine]
        if not mine:
            return {'sweeps': 0, 'signals': []}
        day, old = min(q['start'] for q in mine)[:10], []
        for f in sorted(SIGS.glob('*.json'), key=lambda f: f.stat().st_mtime, reverse=True)[:COMPARED]:
            q = json.loads(f.read_text())
            if q['start'][:10] < day:
                old.append((q['lo'], q['hi'], [(s['lo'], s['hi']) for s in q['signals']]))
        out = []
        for q in mine:
            for s in q['signals']:
                f = s['mhz']
                near = [o for o in old if o[0] <= f <= o[1]]
                s.update(of=q['sweeps'], scans=len(near), known=sum(any(a - .1 <= f <= b + .1 for a, b in o[2]) for o in near))
                out.append(s)
        return {'sweeps': sum(q['sweeps'] for q in mine), 'signals': sorted(out, key=lambda s: -s['db'])}

    @staticmethod
    def small(name: Any, view: Any) -> Any:
        p = VIEWS / view / name
        return p if view != 'plain' and p.exists() else MAPS / name

    def logs(self, name: str) -> list[Path]:
        """The raw logs of a map, in time order. Empty when they are deleted."""
        if name.startswith('daily-Plan_'):
            return list(self.slots(name[11:21]))
        return [d / (name[:-4] + '.csv.gz') for d in (KEPT, RAW) if (d / (name[:-4] + '.csv.gz')).exists()][:1]

    def analyse(self, name: str, query: str) -> Any:
        """What one band or signal of a map did during the day, see analyse.py."""
        q = re.fullmatch(r'lo=(\d{1,4}(?:\.\d{1,6})?)&hi=(\d{1,4}(?:\.\d{1,6})?)(?:&.*)?', query)
        if not q or not .5 <= float(q[1]) < float(q[2]) <= 1766:
            raise ValueError('Choose a band or a signal of this map.')
        with self.drawing:        # one at a time, for the memory; and a log does not move while it is read
            src = self.logs(name)
            if not src:
                raise ValueError('The raw log of this map is not there any more, so it cannot be analysed.')
            r = subprocess.run([sys.executable, str(HERE / 'analyse.py'), ','.join(map(str, src)), q[1], q[2], *map(str, self.dongles.limits)], stdout=subprocess.PIPE)
        if r.returncode:
            raise ValueError('The raw log of this map could not be read.')
        return json.loads(r.stdout)

    def full(self, name: Any, view: Any) -> Any:
        out, small = FULL / (view + '_' + name), self.small(name, view)
        with self.drawing:
            if not out.exists() or out.stat().st_mtime < small.stat().st_mtime:
                src = self.logs(name)
                cut = clip(src[0]) if src and not name.startswith('daily-Plan_') else []
                if not src:
                    return small
                tmp = out.with_suffix('.tmp')
                r = subprocess.run([sys.executable, str(HERE / 'heatmap.py'), ','.join(map(str, src)), str(tmp), '[]', '--full', '--view=' + view] + cut, stdout=subprocess.DEVNULL)
                if r.returncode:
                    return small
                tmp.replace(out)
                for f in sorted(FULL.glob('*.png'), key=lambda f: f.stat().st_mtime)[:-20]:
                    f.unlink()
            return out

    def tidy(self) -> None:
        for f in sorted(KEPT.glob('*.gz'), key=lambda f: f.stat().st_mtime):
            old = time.time() - f.stat().st_mtime > int(self.dongles.days) * 86400
            if not old and shutil.disk_usage(KEPT).free > MIN_FREE:
                break
            f.unlink()

class Web(BaseHTTPRequestHandler):
    def reply(self, code: Any, body: Any, kind: Any = 'application/json') -> None:
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> Any:
        path, _, query = self.path.partition('?')
        view = next((v for v in ('even', 'change') if 'v=' + v in query.split('&')), 'plain')
        if path in FIXED:
            return self.reply(200, *FIXED[path]())
        if path == '/state':
            return self.reply(200, SCAN.state(query[4:] if query.startswith('rev=') else ''))
        if path == '/settings':
            if query == 'look' or not SCAN.dongles.seen:
                SCAN.dongles.look()
            return self.reply(200, self.settings())
        if path == '/tool':
            want = re.fullmatch(r'after=(\d{1,9})(?:&of=([a-z0-9]{1,20}))?', query)
            r = TOOLS.state(int(want[1]), want[2] or '') if want else TOOLS.state()
            # behind a proxy, the pages of the tools are on this computer and not at the address of the proxy
            here = self.connection.getsockname()[0].removeprefix('::ffff:')
            r['address'] = here if any(h.lower().startswith('x-forwarded-') for h in self.headers.keys()) and not here.startswith('127.') else ''
            r['updates'] = UPDATES.describe()
            return self.reply(200, r)
        m = re.fullmatch(r'/(maps|full)/([A-Za-z0-9.+_-]+\.png)', path)
        if m and (MAPS / m[2]).is_file():
            try:
                how = wanted(query)
            except ValueError as e:
                return self.reply(400, {'error': str(e)})
            return self.reply(200, stand_out((SCAN.full if m[1] == 'full' else SCAN.small)(m[2], view).read_bytes(), *how), 'image/png')
        m = re.fullmatch(r'/(signals|analysis)/([A-Za-z0-9.+_-]+\.png)', path)
        if m and (MAPS / m[2]).is_file():
            return self.listed(m[1], m[2], query)
        m = re.fullmatch(r'/raw/([A-Za-z0-9.+_-]+\.csv\.gz)', path)
        if m and (KEPT / m[1]).is_file():
            with open(KEPT / m[1], 'rb') as f:
                self.send_response(200)
                self.send_header('Content-Type', 'application/gzip')
                self.send_header('Content-Length', str(os.fstat(f.fileno()).st_size))
                self.end_headers()
                shutil.copyfileobj(f, self.wfile)
            return
        self.stream(path, query)

    def stream(self, path: str, query: str) -> None:
        if path == '/tool/sound':
            return self.sound()
        if path == '/recordings':
            return self.recordings(query)
        if path.startswith('/recordings/'):
            return self.recording(path[12:])
        self.picture(path)

    def recordings(self, query: str) -> None:
        """The newest calls. most: how many. name: only of this channel."""
        q = dict(parse_qsl(query))
        most = q.get('most', '100')
        if not re.fullmatch(r'\d{1,5}', most):
            return self.reply(400, {'error': 'Unknown request'})
        self.reply(200, RECORDINGS.describe(int(most), q.get('name', '')))

    def recording(self, file: str) -> None:
        """An MP3 file, whole or a part of it: some browsers only play what they can ask for in parts."""
        there = RECORDINGS.find(file)
        try:
            body = there[0].read_bytes() if there else b''
        except OSError:                   # deleted just now
            body = b''
        if not there or not body:
            return self.reply(404, {'error': 'not found'})
        part = re.fullmatch(r'bytes=(\d{1,12})-(\d{0,12})', self.headers.get('Range', ''))
        lo, hi = (int(part[1]), min(int(part[2] or len(body)), len(body) - 1)) if part else (0, len(body) - 1)
        if lo > hi:
            lo, hi, part = 0, len(body) - 1, None
        self.send_response(206 if part else 200)
        if part:
            self.send_header('Content-Range', 'bytes %d-%d/%d' % (lo, hi, len(body)))
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Type', 'audio/mpeg')
        self.send_header('Content-Length', str(hi - lo + 1))
        self.send_header('Content-Disposition', "inline; filename*=UTF-8''" + quote(there[1].download()))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(body[lo:hi + 1])

    def sound(self) -> None:
        """What a live tool hears, line by line, until it stops or the page goes away."""
        try:
            heard = TOOLS.air.join()
        except ValueError as e:
            return self.reply(409, {'error': str(e)})
        try:
            self.connection.settimeout(10)    # a phone that lost its network says nothing, and would keep its place
            self.send_response(200)
            self.send_header('Content-Type', 'application/x-ndjson')
            self.send_header('Cache-Control', 'no-store, no-transform')
            self.send_header('X-Accel-Buffering', 'no')        # a proxy such as nginx would keep the sound back
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            while line := heard.get():
                self.wfile.write(line.encode())
        except OSError:                   # the page is gone
            pass
        finally:
            TOOLS.air.leave(heard)

    def picture(self, path: str) -> None:
        """One picture that a tool made, or everything of that pass in one file."""
        m = re.fullmatch(r'/pictures/([0-9_-]{17})(?:\.zip|/(.+\.png))', path)
        run, name = (m[1], unquote(m[2] or '')) if m else ('', '')
        f = TOOLS.pictures.find(run, name)
        if not m or run == TOOLS.now or not f:       # also when it is not ready yet
            return self.reply(404, {'error': 'not found'})
        if name:
            return self.reply(200, f.read_bytes(), 'image/png')
        self.send_response(200)
        self.send_header('Content-Type', 'application/zip')
        self.send_header('Content-Disposition', 'attachment; filename="weather-satellite-%s.zip"' % run)
        self.end_headers()
        TOOLS.pictures.pack(run, self.wfile)

    def listed(self, kind: str, name: str, query: str) -> None:
        try:
            self.reply(200, SCAN.signals(name) if kind == 'signals' else SCAN.analyse(name, query))
        except ValueError as e:
            self.reply(400, {'error': str(e)})

    @staticmethod
    def settings() -> dict[str, Any]:
        return {**SCAN.dongles.describe(), 'updates': UPDATES.describe()}

    @staticmethod
    def band(q: Any) -> Any:
        if q['band'] != 'custom':
            return BANDS[q['band']]
        lo, hi = float(q['low'] or 0), float(q['high'] or 0)
        if lo < 24:   # below the tuner: only by direct sampling, which ends at 28.8
            if SCAN.dongles.pick('scans', direct=LOW)[1]['direct'] == 'off' and 0 < lo < hi:
                raise ValueError(NOT_LOW)
            if not (.5 <= lo < hi <= 28.8 and hi - lo >= .1):
                raise ValueError('Fill in a range between 24 and 1766 MHz, at least 0.1 MHz wide. Below 24 MHz, it must lie between 0.5 and 28.8 MHz.')
        elif not (lo < hi <= 1766 and hi - lo >= .1):
            raise ValueError('Fill in a range between 24 and 1766 MHz, at least 0.1 MHz wide.')
        return band('%g to %g MHz' % (lo, hi), lo, hi)

    def do_POST(self) -> Any:
        # JSON only: a form on another site cannot send this
        size = int(self.headers.get('Content-Length') or 0)
        if self.headers.get('Content-Type') != 'application/json' or size > LARGEST.get(self.path, 4000):
            return self.reply(415, {'error': 'JSON only'})
        try:
            q = json.loads(self.rfile.read(size) or b'{}')
            if not isinstance(q, dict):
                raise ValueError('Unknown request')
            if self.path == '/start':
                minutes = int(q['minutes'])
                if minutes not in MINUTES:
                    raise ValueError('Unknown duration')
                SCAN.start_band(with_step(self.band(q), q.get('step')), minutes, str(q.get('comment', ''))[:300].strip(), q.get('interval'))
            elif self.path == '/plan':
                day, form = self.day_plan(q)
                SCAN.set_plan(day, form, q.get('now') is True)
            elif self.path == '/stop':
                TOOLS.stop(False)
                SCAN.stop()
            elif self.path.startswith('/tool/'):
                return self.reply(*self.tool(q))
            elif self.path == '/recordings/delete':
                RECORDINGS.delete(str(q['file']))
                return self.reply(200, {})
            elif self.path == '/settings/check':
                return self.reply(200, judge(str(q['key']), q['value']))
            elif self.path == '/settings':
                was = SCAN.dongles.limits
                SCAN.dongles.save(q)
                if SCAN.dongles.limits != was:
                    threading.Thread(target=SCAN.renew_all, daemon=True).start()
                OUTPUTS.soon.set()
                return self.reply(200, self.settings())
            elif self.path == '/updates':
                UPDATES.turn(q['on'])
                return self.reply(200, self.settings())
            elif self.path == '/settings/test':
                return self.reply(200, {'result': self.test_dongle(str(q.get('serial', '')))})
            elif self.path == '/daily':
                SCAN.set_daily(q['on'] is True)
            else:
                return self.reply(404, {'error': 'not found'})
        except Busy as e:
            return self.reply(409, {'error': str(e), 'busy': True})
        except NotSure as e:
            return self.reply(409, {'error': str(e), 'risks': e.risks})
        except (KeyError, TypeError, ValueError) as e:
            return self.reply(400, {'error': str(e)})
        self.reply(200, SCAN.state())

    def tool(self, q: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        if self.path == '/tool/start':
            TOOLS.start(str(q['id']), q.get('stop_scan') is True)
        elif self.path == '/tool/restart':
            TOOLS.restart(str(q['id']), q.get('stop_scan') is True)
        elif self.path == '/tool/stop':
            TOOLS.stop(q.get('resume') is True)
            if q.get('resume') is True:
                SCAN.unpause()
        elif self.path == '/tool/tell':
            TOOLS.tell(q['word'], q.get('mhz'))
        elif self.path == '/tool/back':
            TOOLS.put_back(q['mhz'])
        elif self.path == '/tool/live':
            TOOLS.set_live(q['what'], q['value'])
        elif self.path == '/tool/config':
            TOOLS.set_config(q)
        elif self.path == '/tool/list':
            TOOLS.set_list(q['text'])
        else:
            return 404, {'error': 'not found'}
        return 200, TOOLS.state()

    def day_plan(self, q: Any) -> Any:
        """The day that the page asks for, and the choices to show again in its form."""
        comment, form, run = str(q.get('comment', ''))[:300].strip(), None, q.get('run', 'sequential')
        if q['mode'] == 'aerial':
            ranges, scans, form = q['ranges'], int(q['scans']), {'length': float(q['length'])}
            if not (1 <= len(ranges) <= 48 and 1 <= scans <= 48):
                raise ValueError('Choose at least one range and 1 to 48 scans per day.')
            if run not in RUNS:
                raise ValueError('Choose a scan order from the list.')
            form.update(scans=scans, order=ranges, run=run, buffer=float(q.get('buffer') or 0))
            plan = [with_step(self.band({'band': 'custom', 'low': a, 'high': b}), q.get('step')) for a, b in ranges]
            kind = 'one range per day' if run == 'rotate' else '%d scan%s%s' % (scans, 's' * (scans > 1), ' in random order' * (run == 'random'))
            day = dict(plan=plan, scans=scans, run=run, comment=comment, label='aerial scanning, %s (%s)' % (
                kind, ', '.join(dict.fromkeys(b['label'] for b in plan))))
        else:
            day = dict(with_step(self.band(q), q.get('step')), comment=comment)
        day['choice'] = q.get('step') or 'auto'
        return day, form

    @staticmethod
    def test_dongle(serial: str) -> str:
        found = [d for d in SCAN.dongles.look() if d.serial == serial]
        if not found:
            return 'Not found. Is it plugged in?'
        with SCAN.cv:
            if SCAN.busy() or SCAN.held or TOOLS.using == found[0].index:
                return 'The dongle is in use. Stop the scan or the tool first.'
            SCAN.held = True   # no scan may start during the test
        try:
            return SCAN.dongles.test(found[0])
        finally:
            SCAN.release(True)

    def log_message(self, *a: Any) -> None:
        pass

if __name__ == '__main__':
    MAPS.mkdir(parents=True, exist_ok=True)
    RAW.mkdir(exist_ok=True)
    KEPT.mkdir(exist_ok=True)
    FULL.mkdir(exist_ok=True)
    SIGS.mkdir(exist_ok=True)
    for v in ('even', 'change'):
        (VIEWS / v).mkdir(parents=True, exist_ok=True)
    SCAN = Scanner()
    TOOLS = Tools(SCAN.conf, SCAN.save, SCAN.dongles, SCAN, LIVE, DATA)
    RECORDINGS = Recordings(DATA / 'recordings')
    SCAN.taken = lambda: TOOLS.using
    UPDATES = Updates(SCAN.conf, SCAN.save)
    OUTPUTS = Outputs(DATA, lambda: SCAN.dongles.outputs, lambda: TOOLS.now)
    SCAN.dongles.older = OUTPUTS.older
    SCAN.start()
    UPDATES.start()
    RECORDINGS.start()
    OUTPUTS.start()
    ThreadingHTTPServer(('', PORT), Web).serve_forever()
