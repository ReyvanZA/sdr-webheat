"""Finds the dongles, keeps their settings, and says which values are a risk.

Every value is a string, checked by clean() before it is kept. A value that can work but is a risk is
kept only when the person has said yes to it: save() refuses it otherwise.
"""
import re
import subprocess
from dataclasses import dataclass
from typing import Any, Callable

GAINS = ('0.0 0.9 1.4 2.7 3.7 7.7 8.7 12.5 14.4 15.7 16.6 19.7 20.7 22.9 25.4 28.0 29.7 32.8 33.8 36.4 37.2 38.6 40.2 '
         '42.1 43.4 43.9 44.5 48.0 49.6').split()
USES = ('both', 'scans', 'tools')


def _choice(*options: str) -> Callable[[str], str]:
    def check(v: str) -> str:
        if v not in options:
            raise ValueError('Choose one of the values in the list.')
        return v
    return check


def _whole(lo: int, hi: int) -> Callable[[str], str]:
    def check(v: str) -> str:
        if not re.fullmatch(r'[+-]?\d{1,6}', v) or not lo <= int(v) <= hi:
            raise ValueError('Fill in a whole number from %d to %d.' % (lo, hi))
        return str(int(v))
    return check


@dataclass(frozen=True)
class Rule:
    name: str
    best: str                       # the recommended value
    clean: Callable[[str], str]     # raises ValueError for a value that cannot work
    risk: Callable[[str], str]      # why a value is a risk, or ''
    unit: str = ''

    def show(self, v: str) -> str:
        return {'auto': 'Automatic', 'on': 'On', 'off': 'Off', 'q': 'On, RTL-SDR Blog V3'}.get(v, '1 day' if v + self.unit == '1 days' else v + self.unit)


RULES = {
    'gain': Rule('Gain', '29.7', _choice('auto', *GAINS), lambda v: (
        'Strong signals nearby can overload the dongle and fill the map with false signals. This does not damage it.'
        if v != 'auto' and float(v) > 40 else ''), ' dB'),
    'ppm': Rule('Frequency correction', '0', _whole(-1000, 1000), lambda v: (
        'This is outside -100 to 100. Signals may appear at the wrong frequency.' if abs(int(v)) > 100 else ''), ' ppm'),
    'crop': Rule('Edges cut off', '30', _choice('0', '20', '30', '50', '70'), lambda v: (
        'You will see stripes in the map.' if int(v) < 20 else
        'Scans become much slower and can miss short signals.' if int(v) > 50 else ''), '%'),
    'direct': Rule('Direct sampling', 'off', _choice('off', 'q', 'on'), lambda v: (
        'Most dongles need a special connection for this. Without it you will see only noise.' if v == 'on' else '')),
    'bias': Rule('Power on the aerial cable', 'off', _choice('off', 'on'), lambda v: (
        'This can damage the dongle, or anything on the cable that is not made for it. Check your aerial and amplifier '
        'first.' if v == 'on' else '')),
}
DAYS = Rule('Days to keep raw logs', '180', _whole(1, 999999), lambda v: (
    'Raw logs older than this are deleted soon after you save. Deleted logs cannot be brought back.' if int(v) < 7 else
    'The logs may fill the disk.' if int(v) > 730 else ''), ' days')
OUTPUTS = Rule('Days to keep output files', '1', _whole(1, 3650), lambda v: (      # see outputs.py
    'The pictures and other files of the tools may fill the disk.' if int(v) > 30 else ''), ' days')
STEADY = Rule('Signals that are always there', '6', _whole(4, 12), lambda v: '', ' dB')      # see LIMITS in detect.py
SHORT = Rule('Signals that come and go', '7', _whole(5, 15), lambda v: '', ' dB')
SHARED = {'days': DAYS, 'outputs': OUTPUTS, 'steady': STEADY, 'short': SHORT}          # for all dongles together


class NotSure(ValueError):
    """A risky value without a yes. risks: {setting: {value, why, best}}"""

    def __init__(self, risks: dict[str, dict[str, str]]):
        super().__init__('Some values are a risk. Confirm them first.')
        self.risks = risks


def as_index(serial: str) -> int:
    """How librtlsdr reads a serial number before it looks for one: as a number in C style. -1: not a number."""
    m = re.fullmatch(r'0x([0-9a-f]+)|(0[0-7]*)|([1-9]\d*)', serial, re.I)
    return -1 if not m else int(m[1], 16) if m[1] else int(m[2], 8) if m[2] else int(m[3])


@dataclass(frozen=True)
class Dongle:
    index: int
    serial: str                # the second one with the same number gets ' (2)' behind it
    product: str = ''
    twin: bool = False         # another dongle has the same serial number
    mixed: bool = False        # librtlsdr reads this serial number as the index of another dongle


def shared(q: dict[str, Any]) -> dict[str, Any]:
    return {k: q[k] for k in SHARED if k in q}


def rule(key: str) -> Rule:
    if key not in RULES and key not in SHARED:
        raise ValueError('Unknown setting')
    return SHARED.get(key) or RULES[key]


def judge(key: str, value: object) -> dict[str, str]:
    """The cleaned value, with the reason if it is a risk."""
    r = rule(key)
    v = r.clean(str(value).strip())
    return {'value': v, 'show': r.show(v), 'why': r.risk(v), 'best': r.best, 'bestShow': r.show(r.best), 'name': r.name}


def listed() -> list[tuple[str, str, str]]:
    """Number, product and serial of each dongle. rtl_test lists them before it refuses a name that does not exist. It does not disturb a scan."""
    try:
        r = subprocess.run(['rtl_test', '-d', 'no-such-dongle'], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return re.findall(r'^\s*(\d+):\s+(.*?), SN: ?(.*)$', r.stdout + r.stderr, re.M)


class Dongles:
    """conf is the app's settings dict; write saves it."""

    def __init__(self, conf: dict[str, Any], write: Callable[[], None], days: str, since: str = ''):
        self.conf, self.write = conf, write
        self.default_days = days if days.isdigit() and 1 <= int(days) <= 999999 else DAYS.best
        self.stamp = '%s/%s' % (self.default_days, since)   # changes when someone gives the installer a number
        chosen = conf.get('days')
        if isinstance(chosen, str):                         # the form of the first build
            conf['days'] = [chosen, self.stamp]
        elif chosen and chosen[1] != self.stamp:            # older than the choice in the installer: never use it again
            del conf['days']
            write()
        conf.setdefault('dongles', {})
        self.seen: list[Dongle] = []
        self.older: Callable[[int], list[Any]] = lambda days: []      # the output files that are older

    def look(self) -> list[Dongle]:
        found = listed()
        serials = [s.strip() for _, _, s in found]
        self.seen = [Dongle(int(i), s + (' (%d)' % (serials[:n].count(s) + 1) if s in serials[:n] else ''), p.strip(), serials.count(s) > 1,
                            as_index(s) not in (-1, int(i)) and as_index(s) < len(found))
                     for n, ((i, p, _), s) in enumerate(zip(found, serials))]
        power = [d.serial for d in self.seen if d.twin and self.conf['dongles'].get(d.serial, {}).get('bias') == 'on']
        for s in power:               # nobody can tell which of the two got the yes, so ask again
            self.conf['dongles'][s]['bias'] = 'off'
        if power:
            self.write()
        return self.seen

    def settings(self, serial: str) -> dict[str, str]:
        mine = self.conf['dongles'].get(serial, {})
        out = {'name': 'Dongle ' + serial if serial else 'Dongle', 'use': 'both', **{k: r.best for k, r in RULES.items()}}
        out.update({k: v for k, v in mine.items() if k in out})
        if any(d.twin for d in self.seen if d.serial == serial):
            out['bias'] = 'off'       # nobody can tell which of the two gets the power
        return out

    def pick(self, role: str, serial: str = '', direct: tuple[str, ...] = ()) -> tuple[Dongle, dict[str, str]]:
        """The dongle for 'scans' or 'tools', with its settings. Looks again, because a number changes on a replug.
        direct: below 24 MHz, one with such a setting for direct sampling goes before the others."""
        seen = self.look()
        if not seen:                  # the list can fail where a scan still works
            d = Dongle(0, serial)
            return d, {**self.settings(serial), 'bias': 'off'}   # it may be another dongle
        fit = [d for d in seen if self.settings(d.serial)['use'] in ('both', role)]
        fit = [d for d in fit if d.serial == serial] or [d for d in fit if self.settings(d.serial)['direct'] in direct] or fit
        if not fit:
            raise ValueError('No dongle is set up for %s. Change this in Settings.' % role)
        return fit[0], self.settings(fit[0].serial)

    @property
    def crop(self) -> str:
        """The edges that a scan cuts off, without looking for dongles again."""
        fit = [s for s in [d.serial for d in self.seen] or self.conf['dongles'] if self.settings(s)['use'] in ('both', 'scans')]
        return self.settings(fit[0] if fit else '')['crop']

    @property
    def days(self) -> str:
        """The last choice counts: from the page, or from the installer if that number changed since."""
        return str(self.conf['days'][0] if self.conf.get('days') else self.default_days)

    @property
    def outputs(self) -> str:
        return str(self.conf.get('outputs', OUTPUTS.best))

    @property
    def limits(self) -> list[int]:
        """How far a signal must stand out, for detect.py and analyse.py."""
        return [int(self.conf.get(k, SHARED[k].best)) for k in ('steady', 'short')]

    def common(self) -> dict[str, str]:
        """The settings for all dongles together."""
        steady, short = self.limits
        return {'days': self.days, 'outputs': self.outputs, 'steady': str(steady), 'short': str(short)}

    def judge(self, key: str, value: object) -> dict[str, str]:
        """Also a risk: fewer days, when that deletes files. It has a yes of its own, 'lost'."""
        j = judge(key, value)
        if key == 'outputs' and int(j['value']) < int(self.outputs) and self.older(int(j['value'])):
            return {**j, 'lost': 'yes', 'why': 'The tools saved files that are older than this. They are deleted soon after you save, and '
                    'cannot be brought back. Download what you want to keep first.'}
        return j

    def risky(self) -> bool:
        return bool(DAYS.risk(self.days) or OUTPUTS.risk(self.outputs)) or any(
            r.risk(self.settings(s)[k]) for s in self.conf['dongles'] for k, r in RULES.items())

    def describe(self) -> dict[str, Any]:
        """Everything the settings page shows."""
        known = {d.serial: d for d in self.seen}
        serials = list(known) + [s for s in self.conf['dongles'] if s not in known]
        rows = []
        for s in serials or ['']:
            v = self.settings(s)
            rows.append({'serial': s, 'product': known[s].product if s in known else '', 'here': s in known, 'name': v['name'],
                         'use': v['use'], 'values': {k: judge(k, v[k]) for k in RULES}})
        return {'dongles': rows, **{k: judge(k, v) for k, v in self.common().items()}, 'gains': ['auto', *GAINS]}

    def checked(self, serial: str, now: dict[str, str], q: dict[str, Any]) -> dict[str, str]:
        """The new values. Refuses a wrong one, and a risky one without a yes."""
        new: dict[str, str] = {}
        risks: dict[str, dict[str, str]] = {}
        values = {**(q.get('values') or {}), **shared(q)}
        now = {**now, **self.common()}
        sure = q.get('sure') or []
        for k, raw in values.items():
            j = self.judge(k, raw)
            if j['why'] and j['value'] != now[k] and ('lost' if 'lost' in j else k) not in sure:
                risks[k] = j
            new[k] = j['value']
        if new.get('bias') == 'on' and any(d.twin for d in self.seen if d.serial == serial):
            raise ValueError('Two dongles have the same serial number. Give one of them another number first, for example with '
                             'rtl_eeprom. Until then, the power on the aerial cable stays off.')
        if risks:
            raise NotSure(risks)
        return new

    def save(self, q: dict[str, Any]) -> None:
        """All or nothing. q: serial, name, use, values, those in SHARED, sure (the risky settings that got a yes)."""
        serial = str(q.get('serial', ''))
        if not self.seen:
            self.look()
        known = {d.serial for d in self.seen} | set(self.conf['dongles']) | ({''} if not self.seen else set())
        if serial not in known:
            raise ValueError('This dongle is not known. Look for dongles first.')
        now = self.settings(serial)
        new = self.checked(serial, now, q)
        use = str(q.get('use', now['use']))
        if use not in USES:
            raise ValueError('Choose what the dongle is for.')
        name = ' '.join(str(q.get('name', now['name'])).split())[:40] or now['name']
        days = new.pop('days', None)
        if days is not None and days != self.days:
            self.conf['days'] = [days, self.stamp]
        self.conf.update({k: new.pop(k, v) for k, v in self.common().items() if k != 'days'})
        self.conf['dongles'][serial] = {**now, **new, 'name': name, 'use': use}
        self.write()

    @staticmethod
    def test(d: Dongle) -> str:
        """Opens the dongle for a moment. Only when nothing else uses it."""
        try:
            r = subprocess.run(['timeout', '10', 'rtl_test', '-d', str(d.index), '-t'], capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired) as e:
            return 'The test did not run: %s' % type(e).__name__
        m = re.search(r'Found (.*?) tuner', r.stdout + r.stderr)
        return 'Works. Tuner: ' + m[1] if m else 'The dongle does not answer. Unplug it and plug it in again.'
