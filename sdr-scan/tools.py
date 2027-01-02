"""Runs one receiving tool at a time and keeps its log.

The page can only name a tool, pick from fixed choices, and give a frequency as a number. No text from the page
ever reaches a command, and nothing here installs software.
"""
import base64
import binascii
import configparser
import csv
import json
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from collections import deque
from contextlib import suppress
from dataclasses import dataclass, field, replace
from functools import partial
from itertools import accumulate
from pathlib import Path
from typing import IO, Any, Callable, Iterable, NamedTuple, Protocol

from dongles import Dongle, Dongles, NotSure, judge

Settings = dict[str, str]
GAP = float(os.environ.get('SDR_PASS_GAP', '180'))     # seconds without picture data after which a satellite is gone. It can fade for a minute or two
LONG = 3600                                            # seconds of one satellite after which the pictures are made anyway. Some never go away
SILENT = float(os.environ.get('SDR_SILENT', '180'))    # seconds without a word. The start can take a while on a slow connection
SONDE = Path(os.environ.get('SDR_SONDE', '/opt/radiosonde_auto_rx/auto_rx'))   # where install.sh puts the balloon tracker
ORBITS, PATIENCE = str(Path(__file__).with_name('orbits.py')), float(os.environ.get('SDR_PATIENCE', '20'))   # seconds to wait for the orbits of satellites
LISTEN = os.environ.get('SDR_LISTEN', str(Path(__file__).with_name('listen.py')))   # the voice scanner
CHANNELS = str(Path(__file__).with_name('channels.py'))    # the fixed channels


class Scans(Protocol):
    """What the tools need from the scanner."""
    def busy(self) -> bool: ...
    def uses(self, d: Dongle) -> bool: ...
    def hold(self) -> None: ...
    def wait_free(self, stop: Callable[[], bool]) -> bool: ...
    def release(self, resume: bool) -> None: ...
    def pause(self) -> None: ...
    def free_dongle(self) -> None: ...


class Cell(NamedTuple):
    """One column of a result: its heading, the text, a smaller line below it, and what needs attention."""
    head: str
    text: str
    soft: str = ''
    warn: str = ''
    tone: str = ''                                  # how the page shows it: fire, care or soft


class Result(NamedTuple):
    """A message in plain words, for the panel above the output."""
    cells: tuple[Cell, ...]
    details: tuple[tuple[str, str], ...] = ()


GROUPS = ('General', 'Sensors and meters', 'Aircraft', 'Ships and emergency beacons', 'Weather balloons and satellites', 'Pagers, voice and amateur radio', 'Mobile networks', 'Broadcast')


@dataclass(frozen=True)
class Option:
    """A setting that only one tool has. The first choice is what it does when nobody chose."""
    key: str
    label: str
    choices: tuple[tuple[str, str, tuple[str, ...]], ...]   # value, what the page shows, and the arguments
    hint: str = ''

    def args(self, s: Settings) -> list[str]:
        return list(next((a for v, _, a in self.choices if v == s.get(self.key)), self.choices[0][2]))


@dataclass(frozen=True)
class Own:
    """A tool that can listen on frequencies of your own, inside its spots."""
    args: Callable[[list[int]], tuple[str, ...]]    # from Hz
    raster: float                                   # kHz between two channels. A scan with larger steps cannot tell which channel it is
    most: int = 1                                   # frequencies at the same time
    width: float = 0                                # MHz, the most between the lowest and the highest
    hint: str = ''
    ranges: tuple[tuple[float, float], ...] = ()    # MHz, when you may choose more than the spots
    span: bool = False                              # not single frequencies, but everything from the first to the second
    sweep: float = 0                                # MHz. Two frequencies are a range of at most this width, and the tool tries its channels in turn. 0 = it cannot


@dataclass(frozen=True)
class Output:
    """What a program with several kinds of output makes. Someone picks one, and then sees only the frequencies and settings of that one."""
    label: str
    freqs: tuple[tuple[str, tuple[str, ...]], ...]
    spots: tuple[tuple[float, float], ...]
    command: Callable[[Dongle, Settings, tuple[str, ...], Path], list[list[str]]]
    read: Callable[[str], str]
    result: Callable[[str, str], Result | None] | None = None
    options: tuple[Option, ...] = ()
    own: Own | None = None
    finish: float = 0
    suits: tuple[tuple[str, str], ...] = ()         # the keys of options, and the values that belong to this one. For the others it is the first choice


@dataclass(frozen=True)
class Tool:
    id: str
    title: str                                      # what it is for, in a few words: beside the name
    program: str                                    # its name on the page
    what: str
    flag: str                                       # for the install script
    freqs: tuple[tuple[str, tuple[str, ...]], ...]  # what the page shows, and the arguments
    needs: tuple[str, ...]                          # programs that must be there
    command: Callable[[Dongle, Settings, tuple[str, ...], Path], list[list[str]]] | None = None
    read: Callable[[str], str] = field(default=str.strip)
    port: int = 0                                   # its own page, 0 = none
    watch: Callable[[Path], list[tuple[str, str]]] | None = None   # reads what the tool writes in a file: (key, line)
    group: str = 'General'
    spots: tuple[tuple[float, float], ...] = ()     # MHz, from and to: where it can hear something. Empty = everywhere
    sdrpp: str = ''                                 # how it connects to SDR++, if it can
    power: bool = True                              # it can put power on the aerial cable
    once: bool = False                              # it repeats itself: the same line at most once a minute
    about: Callable[[str], str] | None = None       # with once: what a line is about, when the rest of it changes all the time
    own: Own | None = None
    options: tuple[Option, ...] = ()
    finish: float = 0                               # seconds that it may take to make its pictures after Stop. 0 = it makes none
    result: Callable[[str, str], Result | None] | None = None      # a line in plain words, from the line and where the tool listens
    change: Callable[[Result, Result | None], Result | None] | None = None   # for a tool that tells how things are now: what is new since the last result
    advice: tuple[tuple[str, str, str], ...] = ()   # what its makers or users advise: 'gain' or the key of an option, the value, and why
    bands: tuple[tuple[float, float, str, str], ...] = ()   # MHz, from and to, the key of an option, and its value there. Elsewhere it is the first choice

    keep: int = 500                                 # lines of the log
    discreet: Callable[[str], str] | None = None    # reads in place of `read` until someone chooses to see where they are
    live: bool = False                              # it sends sound to the page, and listens to the words in BUTTONS
    outputs: tuple[Output, ...] = ()                # when it has more than one. Their frequencies together are the list in freqs
    split: str = 'Output'                           # what the page calls the choice between them
    reader: Callable[[], Callable[[str], str]] | None = None       # makes a new `read` for each run, for a tool that says something once that counts for the lines after it

    def output(self, freq: int) -> int:
        """The output that has this number in the list of frequencies."""
        ends = accumulate(len(o.freqs) for o in self.outputs)
        return next((i for i, end in enumerate(ends) if freq < end), 0)

    def at(self, freq: int) -> 'Tool':
        """This tool as it works for one frequency of the list."""
        if not self.outputs:
            return self
        o = self.outputs[self.output(freq)]
        return replace(self, spots=o.spots, command=o.command, read=o.read, result=o.result, options=o.options, own=o.own, finish=o.finish)

    def ranges(self) -> tuple[tuple[float, float], ...]:
        """Where a frequency of your own may be."""
        return self.own.ranges or self.spots if self.own else ()

    def hears(self, mhz: float) -> bool:
        return any(lo <= mhz <= hi for lo, hi in self.ranges())

    def topic(self, line: str, text: str) -> str:
        """What may show at most once a minute."""
        return self.about(line) if self.about and text else text


DETECT = Option('detect', 'Finding signals', (
    ('standard', 'Standard', ()), ('adapt', 'Adapts to the noise', ('-Y', 'autolevel')),
    ('minmax', 'Adapts, and other detector for 868 MHz sensors', ('-Y', 'autolevel', '-Y', 'minmax'))), 'Try another one if you miss a sensor.')
ADAPT = Option('adapt', 'Gain that adapts', (('off', 'Off', ()), ('on', 'On', ('--adaptive-range',))), 'The program changes the gain by itself while it runs.')
AGC = Option('agc', 'Extra automatic gain (RTL AGC)', (('off', 'Off', ('off',)), ('on', 'On', ('on',))))
WIDTH = Option('width', 'Tuner bandwidth', (('auto', 'Automatic', ()), ('192', '192 kHz', ('-a', '192K'))), 'Narrow keeps out strong signals beside the ships.')
FLEX, POCSAG = ('-a', 'FLEX'), ('-a', 'POCSAG512', '-a', 'POCSAG1200', '-a', 'POCSAG2400')
PAGERS = Option('kind', 'Kind of messages', (('all', 'FLEX and POCSAG', FLEX + POCSAG), ('flex', 'FLEX only', FLEX), ('pocsag', 'POCSAG only', POCSAG)))
VOICE = Option('kind', 'Digital mode', (
    ('auto', 'DMR, P25 and YSF, by itself', ('-ft',)), ('dmr', 'DMR without a base station', ('-fs',)), ('dpmr', 'dPMR', ('-fm',)), ('nxdn48', 'NXDN, 6.25 kHz', ('-fi',)),
    ('nxdn96', 'NXDN, 12.5 kHz', ('-fn',)), ('dstar', 'D-STAR', ('-fd',)), ('m17', 'M17', ('-fz',))), 'NXDN, dPMR, D-STAR and M17 are only found when you choose them.')
RDS = Option('names', 'Names of the kinds of program', (('world', 'Europe and most countries (RDS)', ()), ('america', 'North America (RBDS)', ('-u',))))


SIGNAL = Option('signal', 'Kind of signal', (('72k', 'Standard (72k)', ('meteor_m2-x_lrpt',)), ('80k', 'Faster (80k)', ('meteor_m2-x_lrpt_80k',))),
                'For 137 MHz only. Meteor satellites normally use the standard one.')
SPEEDS = {'600': 'inmarsat_aero_6', '1200': 'inmarsat_aero_12', '10500': 'inmarsat_aero_105'}
SPEED = Option('speed', 'Speed of the messages', (('auto', 'As usual for this frequency', ()), *((k, k + ' bit/s', (v,)) for k, v in SPEEDS.items())), 'Change it only for a frequency of your own.')
PASSES = Option('passes', 'When a satellite has passed', (('next', 'Make the pictures, and listen for the next one', ()), ('stop', 'Wait until I choose Stop', ())),
                'With pictures after each pass, you can leave it on all day. The daily scan waits then. Of a satellite that stays, the pictures come every hour.')
GAPS = Option('gaps', 'Black lines in the picture', (('keep', 'Leave them', ()), ('fill', 'Also make a picture with them filled in', ('--fill_missing', 'true'))),
              'They appear where the signal was lost for a moment.')


NAMES = Option('names', 'What to show', (('count', 'How many questions, and which kinds', ()), ('names', 'Also which aircraft are asked (experimental)', ('names',))),
               'For the second choice, it first learns from your dongle. That takes about a minute, and there must be a radar that it hears well.')
MODE = Option('mode', 'Kind of sound', (('auto', 'As usual for these frequencies', ()), ('am', 'AM', ('am',)), ('fm', 'FM, narrow', ('fm',)), ('wfm', 'FM, wide channels', ('wfm',))),
              'Aircraft use AM, and ships FM with wide channels. Most others use narrow FM.')
PLAY = Option('play', 'What to play', (('voice', 'Only voices', ()), ('all', 'Every signal', ('-a',))),
              'Only voices: it stays silent until it hears that someone talks, which takes about a second. Then it plays the call from the start.')
SYSTEMS = Option('systems', 'Satellites', (('gps', 'GPS', ()), ('both', 'GPS and Galileo', ('1B',))), 'With Galileo it can use more satellites, but the computer has about three times as much work.')
PLACE = Option('place', 'Your position', (('hide', 'Hide it, and only say that it was found', ()), ('show', 'Show it', ())),
               'It is the exact place of your aerial. Hidden, it is also not in a picture that you take of this page. Your choice stays until you change it.')
LIVE = {'squelch': range(6, 41), 'clean': range(3)}      # what the page can change while the scanner runs: dB above the noise, and noise reduction
WAIT = Option('wait', 'When the voice stops', (('1', 'Wait 1 second, then go on', ('-w', '1')), ('0', 'Go on at once', ('-w', '0.2')), ('4', 'Wait 4 seconds for an answer', ('-w', '4'))))
BUTTONS = ('hold', 'go', 'next', 'skip')             # all that the page can tell the voice scanner while it runs
SQUELCH = (6, 10, 20, 0)                             # dB above the noise, for a fixed channel. 0 = always open
MOST, TOGETHER, TUNER = 16, 2.3, (24, 1766)          # fixed channels at the same time, and MHz: between the lowest and the highest, and where each can be


def _gain(s: Settings, flag: str, auto: tuple[str, ...] = ()) -> list[str]:
    return list(auto) if s['gain'] == 'auto' else [flag, s['gain']]


def _ppm(s: Settings) -> list[str]:
    return [] if s['ppm'] == '0' else ['-p', s['ppm']]


def _rtl433(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    bias = ['-t', 'biastee=1'] if s['bias'] == 'on' else []
    return [['rtl_433', '-d', str(d.index), *f, *_gain(s, '-g'), *_ppm(s), *bias, *DETECT.args(s), '-F', 'json']]


def _dump1090(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    return [['dump1090-fa', '--device', str(d.index), *_gain(s, '--gain', ('--gain', '-10')), '--ppm', s['ppm'],
             *ADAPT.args(s), '--quiet', '--write-json', str(tmp), '--write-json-every', '5']]


def _ais(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    return [['AIS-catcher', '-d:%d' % d.index, '-gr', 'TUNER', s['gain'], 'RTLAGC', *AGC.args(s), 'BIASTEE', s['bias'], *_ppm(s),
             *WIDTH.args(s), '-N', '8100', '-o', '5']]


def _pager(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    bias = ['-T'] if s['bias'] == 'on' else []
    return [['rtl_fm', '-d', str(d.index), *f, '-M', 'fm', '-s', '22050', *_gain(s, '-g'), *_ppm(s), *bias, '-'],
            ['multimon-ng', '-q', '-t', 'raw', *PAGERS.args(s), '-']]


def _acars(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    return [['acarsdec', '-e', '--output', 'json:file', '-g', '-10' if s['gain'] == 'auto' else s['gain'], '-p', s['ppm'],
             '-B', '1' if s['bias'] == 'on' else '0', '--rtlsdr', str(d.index), *f]]


def _meters(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    hz, *kind = f
    # wmbusmeters throws away what starts with the name of a channel on 169 MHz (N1a to N1f). C1 has the same contents after it
    names = [['sed', '-u', 's/^N1[a-f];/C1;/']] if '-N' in kind else []
    return [['rtl_sdr', '-d', str(d.index), '-f', hz, '-s', '1600000', *_gain(s, '-g'), *_ppm(s), '-'], ['rtl_wmbus', '-f', *kind], *names,
            ['wmbusmeters', '--useconfig=%s' % tmp]]


HEARD = 'Heard'                           # the name of every meter that has none


def write_meters(meters: list[dict[str, str]], tmp: Path) -> None:
    """The settings of wmbusmeters. In files, so that the keys are not in the list of running programs."""
    (tmp / 'wmbusmeters.conf').write_text('loglevel=normal\ndevice=stdin:rtlwmbus\nformat=json\nignoreduplicates=true\n')
    (tmp / 'wmbusmeters.d').mkdir()
    # all the others. A list that starts with a star and leaves out the ones that have a name
    rest = ','.join(['*', *('!' + m['id'] for m in meters)])
    for m in [*meters, {'name': HEARD, 'id': rest, 'key': ''}]:
        (tmp / 'wmbusmeters.d' / ('meter-' + m['id'].split(',')[0].replace('*', 'all'))).write_text('name=%s\nid=%s\nkey=%s\ndriver=auto\n' % (m['name'], m['id'], m['key']))


def check_beacons(d: Dongle, seen: list[Dongle]) -> None:
    if not seen:
        raise ValueError('The dongles cannot be listed now, and this tool must know that there is only one. Try again.')
    if len(seen) > 1 or d.index:      # it resets every dongle that it finds, and then takes the first
        raise ValueError('This tool works only when there is only one dongle, because it resets all of them. Unplug the other one first.')


def check_voice(d: Dongle, seen: list[Dongle]) -> None:
    # it takes the number 1 for the serial number 00000001 too
    if any(x.index != d.index and x.serial.split(' (')[0] == '%08d' % d.index for x in seen):
        raise ValueError('This tool cannot tell your dongles apart, because another one has the serial number %08d. Choose the other dongle '
                         'under Configuration, or give that one a name such as SDR1.' % d.index)


LOW = {'hfdl': ('q',)}               # tools below 24 MHz, and the setting for direct sampling that they need


def check_hfdl(s: Settings) -> None:
    if s['direct'] not in LOW['hfdl']:             # rtl_sdr, which listens for dumphfdl, knows only that input
        raise ValueError('This tool listens below 24 MHz, and this dongle is not set up for that. If it is an RTL-SDR Blog V3, open Settings and set '
                         'Direct sampling to "On, RTL-SDR Blog V3". Otherwise, choose another dongle under Configuration.')


PLAIN = re.compile(r'[A-Za-z0-9_.-]+')     # a serial number that fits in the address that voracious wants


def check_navigation(d: Dongle, seen: list[Dongle]) -> None:
    """voracious counts the dongles in an order of its own, so only the serial number tells it which one. With one dongle, nothing can go wrong."""
    if len(seen) != 1 and (d.twin or not PLAIN.fullmatch(d.serial)):
        raise ValueError('This tool finds a dongle by its serial number, and that does not tell yours apart. Give each dongle a number of its own first, such as SDR1.')


def check_radar(s: Settings) -> None:
    if abs(int(s['ppm'])) > 200:
        raise ValueError('This tool can correct the frequency by at most 200 ppm. Change Frequency correction in Settings, or choose another dongle.')


def check_gnss(d: Dongle, seen: list[Dongle]) -> None:
    # without a usable serial number it gets the count, and it looks for a dongle with that as its serial number first
    if not _by_serial(d) and any(x.index != d.index and x.serial.split(' (')[0] == str(d.index) for x in seen):
        raise ValueError('This tool cannot tell your dongles apart, because another one has the serial number %d. Give that one a name such as SDR1.' % d.index)


def _by_serial(d: Dongle) -> bool:
    return not d.twin and bool(PLAIN.fullmatch(d.serial))


def check_satellites(d: Dongle, seen: list[Dongle]) -> None:
    # it finds a dongle by its serial number only
    if d.twin or (not d.serial and len(seen) > 1):
        raise ValueError('This tool cannot tell your dongles apart. Give one of them another serial number first, such as SDR1.')


def tell_apart(d: Dongle) -> None:
    """The balloon tracker finds a dongle by its serial number. Refuse when that can be the wrong one."""
    if d.twin:         # it finds a dongle by its serial number, and may reset the wrong one
        raise ValueError('Two dongles have the same serial number. Give one of them another number first.')
    if d.mixed:        # rtl_fm would open the other dongle
        raise ValueError('This tool cannot tell your dongles apart, because the serial number %s looks like a count. Choose the other dongle '
                         'under Configuration, or give this one a number such as SDR%s.' % (d.serial, d.index + 1))


def _sondes(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    c = configparser.RawConfigParser(comment_prefixes=('#',), inline_comment_prefixes=None, strict=False)
    c.read_string((SONDE / 'station.cfg.example').read_text())
    for part, key, value in (
            ('sdr', 'sdr_type', 'RTLSDR'), ('sdr', 'sdr_quantity', '1'), ('sdr_1', 'device_idx', d.serial or '0'), ('sdr_1', 'ppm', s['ppm']),
            ('sdr_1', 'gain', '-1' if s['gain'] == 'auto' else s['gain']), ('sdr_1', 'bias', str(s['bias'] == 'on')),
            ('search_params', 'min_freq', '400.05'), ('search_params', 'max_freq', '406.0'),
            ('search_params', 'only_scan', '[%s]' % ', '.join(f)),
            # it sends nothing to other computers
            ('sondehub', 'sondehub_enabled', 'False'), ('habitat', 'upload_listener_position', 'False'), ('aprs', 'aprs_enabled', 'False'),
            ('oziplotter', 'payload_summary_enabled', 'False'), ('email', 'email_enabled', 'False'), ('mqtt', 'mqtt_enabled', 'False'),
            ('logging', 'per_sonde_log', 'True'), ('web', 'web_port', '5000'), ('web', 'web_control', 'False')):
        if not c.has_section(part):
            c.add_section(part)
        c.set(part, key, value)
    with open(tmp / 'station.cfg', 'w') as out:
        c.write(out)
    (tmp / 'log').mkdir()
    return [['radiosonde-auto-rx', '-c', str(tmp / 'station.cfg'), '-l', str(tmp / 'log')]]


def _fm(d: Dongle, s: Settings, f: tuple[str, ...], rate: str, *more: str) -> list[str]:
    bias = ['-T'] if s['bias'] == 'on' else []
    return ['rtl_fm', '-d', str(d.index), *f, '-M', 'fm', '-s', rate, *more, *_gain(s, '-g'), *_ppm(s), *bias, '-']


def _rds(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    return [_fm(d, s, f, '171k', '-l', '0', '-A', 'std', '-F', '9'), ['redsea', '--input', 'mpx', '-r', '171k', *RDS.args(s)]]


def _vdl2(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    return [['dumpvdl2', '--rtlsdr', str(d.index), *_gain(s, '--gain'), '--correction', s['ppm'], '--bias', '1' if s['bias'] == 'on' else '0',
             '--output', 'decoded:json:file:path=-', *f]]


def _hfdl(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    # dumphfdl can open a dongle itself, but the driver of Ubuntu 24.04 (SoapyRTLSDR 0.3.3) tunes before it chooses the
    # input, and the tuner cannot go this low. So rtl_sdr does it. Its -D is the input of an RTL-SDR Blog V3
    khz = [int(x) for x in f]
    mid = (min(khz) + max(khz)) / 2
    return [['rtl_sdr', '-D', '-d', str(d.index), '-f', '%d' % (mid * 1000), '-s', '250000', *_ppm(s), '-'],
            ['dumphfdl', '--iq-file', '-', '--sample-format', 'CU8', '--sample-rate', '250000', '--centerfreq', '%.1f' % mid,
             '--output', 'decoded:json:file:path=-', *f]]


def _aprs(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    """Dire Wolf can also send, and opens ports for other programs. Here it does neither."""
    conf = tmp / 'direwolf.conf'
    conf.write_text('ADEVICE stdin null\nARATE 24000\nCHANNEL 0\nMYCALL N0CALL\nMODEM 1200\nAGWPORT 0\nKISSPORT 0\nDNSSD 0\n')
    return [_fm(d, s, f, '24000'), ['direwolf', '-c', str(conf), '-t', '0', '-r', '24000', '-n', '1', '-b', '16', '-']]


def _lora(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    # its help names --ppm, but it refuses it. So ask for the frequency at which this dongle really hears the channel
    hz = '%d' % round(float(f[0]) * 1e6 / (1 + int(s['ppm']) / 1e6))
    return [['rtl_lora', '-d', str(d.index), '--center-freq', hz, *f[1:], '--input-rate', '1024k', *_gain(s, '-g'),
             *(['-T'] if s['bias'] == 'on' else [])]]


def _beacons(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    # json: it never tries to send mail by itself
    return [['dec406_scan', '406.0M', '406.1M', '-1' if s['gain'] == 'auto' else '%.0f' % float(s['gain']), s['ppm'],
             '--alert-delivery', 'json', '--json', '-']]


def _voice(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    # gain 0 is automatic here. null: no sound, the computer may not have a sound card
    gain = '0' if s['gain'] == 'auto' else '%d' % max(1, round(float(s['gain'])))
    scan = []
    if len(f) > 1:
        # -Y goes through this list, and -t 0 is about a second for each channel. It stays while it hears something. With -Z it says where it is
        (tmp / 'channels.csv').write_text('channel,frequency\n' + ''.join('%d,%s\n' % x for x in enumerate(f, 1)))
        scan = ['-C', str(tmp / 'channels.csv'), '-Y', '-t', '0', '-Z']
    return [['dsd-fme', *VOICE.args(s), '-i', 'rtl:%d:%s:%s:%s:12' % (d.index, f[0], gain, s['ppm']), *scan, '-o', 'null']]


def _navigation(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    # it accepts a frequency correction and then ignores it. So ask for the frequency at which this dongle really hears the beacon
    mhz = '%.6f' % (float(f[0]) / (1 + int(s['ppm']) / 1e6))
    who = '?serial=%s&' % d.serial if PLAIN.fullmatch(d.serial) else '0?'
    # a beacon sends its name about every 10 seconds, so then nearly every line has it
    return [['voracious', 'rtlsdr://%sgain=%s&bias_tee=false' % (who, s['gain']), '--vor-freq', mhz, '--window', '10']]


def _uat(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    # dump978 can open a dongle itself, but only through a driver that counts dongles in its own way. So rtl_sdr does it
    return [['rtl_sdr', '-d', str(d.index), '-f', '978000000', '-s', '2083334', *_gain(s, '-g'), *_ppm(s), '-'],
            ['dump978-fa', '--stdin', '--format', 'CU8', '--json-stdout', '--raw-stdout']]


def _radar(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    return [[sys.executable, str(Path(__file__).with_name('radar.py')), str(d.index), s['gain'], s['ppm'], str(tmp), *NAMES.args(s)]]


# GPS and Galileo on 1575.42 MHz. The numbers are those of its makers, for 2 million samples a second. It can also write files with
# the position, answer on a port and ask a server for help: here it does none of that
GNSS = '''[GNSS-SDR]
GNSS-SDR.internal_fs_sps=2000000
GNSS-SDR.SUPL_gps_enabled=false
GNSS-SDR.telecommand_enabled=false
SignalSource.implementation=Osmosdr_Signal_Source
SignalSource.item_type=gr_complex
SignalSource.sampling_frequency=2000000
SignalSource.freq=%d
SignalSource.AGC_enabled=%s
SignalSource.gain=%s
SignalSource.osmosdr_args=rtl=%s,bias=%d
SignalConditioner.implementation=Pass_Through
SignalConditioner.item_type=gr_complex
Channels.in_acquisition=1
TelemetryDecoder_1C.implementation=GPS_L1_CA_Telemetry_Decoder
Observables.implementation=Hybrid_Observables
PVT.implementation=RTKLIB_PVT
PVT.positioning_mode=Single
PVT.iono_model=Broadcast
PVT.trop_model=Saastamoinen
PVT.output_rate_ms=1000
PVT.display_rate_ms=60000
PVT.output_enabled=false
PVT.flag_rtcm_server=false
PVT.flag_nmea_tty_port=false
PVT.flag_rtcm_tty_port=false
PVT.enable_monitor=false
Channels_1C.count=8
Acquisition_1C.implementation=GPS_L1_CA_PCPS_Acquisition
Acquisition_1C.item_type=gr_complex
Acquisition_1C.pfa=0.01
Acquisition_1C.doppler_max=10000
Acquisition_1C.doppler_step=250
Acquisition_1C.blocking=false
Tracking_1C.implementation=GPS_L1_CA_DLL_PLL_Tracking
Tracking_1C.item_type=gr_complex
Tracking_1C.pll_bw_hz=40
Tracking_1C.dll_bw_hz=4
'''
GALILEO = '''Channels_1B.count=8
Acquisition_1B.implementation=Galileo_E1_PCPS_Ambiguous_Acquisition
Acquisition_1B.item_type=gr_complex
Acquisition_1B.pfa=0.0000002
Acquisition_1B.doppler_max=10000
Acquisition_1B.doppler_step=125
Acquisition_1B.blocking=false
Tracking_1B.implementation=Galileo_E1_DLL_PLL_VEML_Tracking
Tracking_1B.item_type=gr_complex
Tracking_1B.pll_bw_hz=15
Tracking_1B.dll_bw_hz=0.75
TelemetryDecoder_1B.implementation=Galileo_E1B_Telemetry_Decoder
'''


def _gnss(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    # it has no setting for a frequency correction. So ask for the frequency at which this dongle really hears the satellites
    hz = round(int(f[0]) / (1 + int(s['ppm']) / 1e6))
    auto = s['gain'] == 'auto'
    conf = tmp / 'gnss-sdr.conf'
    conf.write_text(GNSS % (hz, str(auto).lower(), '0' if auto else s['gain'], d.serial if _by_serial(d) else d.index, s['bias'] == 'on')
                    + (GALILEO if SYSTEMS.args(s) else ''))
    # its own log would hold the position. 3: only what makes it stop
    return [['gnss-sdr', '--config_file=%s' % conf, '--log_dir=%s' % tmp, '--minloglevel=3']]


GRID = {'am': 25e3 / 3, 'fm': 6250, 'wfm': 12500}      # Hz from one channel to the next, in a range of your own


def _span(f: list[int]) -> tuple[str, ...]:
    def part(*bands: tuple[float, float]) -> float:
        return sum(max(0, min(f[1], hi * 1e6) - max(f[0], lo * 1e6)) for lo, hi in bands) / (f[1] - f[0])
    mode = 'am' if part((108, 137), (138, 144), (225, 380)) > .5 else 'wfm' if part((156, 162.05)) > .5 else 'fm'
    return '%d:%d' % (f[0] // 25000 * 25000, f[1]), mode


SOUNDS = {'am': 'AM, 8 kHz wide', 'fm': 'Narrow FM, 12.5 kHz wide', 'wfm': 'FM for wide channels, 17 kHz wide'}       # as MODES in listen.py


def sound_kind(s: Settings, f: tuple[str, ...]) -> str:
    return (MODE.args(s) or [f[1]])[0]


def _scanner(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    mode = sound_kind(s, f)
    where = f[0] if f[0].count(':') == 2 else '%s:%.6f' % (f[0], GRID[mode])
    return [[sys.executable, LISTEN, '-d', str(d.index), '-f', where, '-m', mode, '-l', str(s['squelch']), '-n', str(s['clean']), *WAIT.args(s), *PLAY.args(s), *(['-x', s['skipped']] if s['skipped'] else []), *_gain(s, '-g'), *_ppm(s),
             *(['-T'] if s['bias'] == 'on' else [])]]


BESIDE = 60_000           # Hz. waving-z hears nothing when it is tuned exactly to a signal, so it listens this far below it


def _zwave(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    return [['rtl_sdr', '-d', str(d.index), '-f', str(int(f[0]) - BESIDE), '-s', '1024000', *_gain(s, '-g'), *_ppm(s), '-'],
            ['wave-in', '-u', '-s', '1024000']]


def _safety(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    # raw: the signal itself, and not the sound of it. inmarsat.py finds the channel in it, and starts stdcdec
    bias = ['-T'] if s['bias'] == 'on' else []
    return [['rtl_fm', '-d', str(d.index), *f, '-M', 'raw', '-s', '48000', '-F', '9', *_gain(s, '-g'), *_ppm(s), *bias, '-'],
            [sys.executable, str(Path(__file__).with_name('inmarsat.py'))]]


def _channels(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    # the recordings are beside tmp, because tmp is emptied at each start
    return [[sys.executable, CHANNELS, '-d', str(d.index), '-g', s['gain'], *_ppm(s), str(tmp / 'channels.json'), str(tmp.with_name('recordings'))]]


def write_channels(channels: list[dict[str, Any]], tmp: Path) -> None:
    (tmp / 'channels.json').write_text(json.dumps([{**c, 'hz': round(c['mhz'] * 1e6)} for c in channels]))


def _masts(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    return [[sys.executable, str(Path(__file__).with_name('masts.py')), f[0], str(d.index), s['gain'], s['ppm'], str(tmp), *f[1:]]]

# Amateur satellites: name, catalogue number, MHz, and kHz to receive when 48 is not enough. All were marked as active by SatNOGS in September 2026.
# Satellites that send the same way on the same frequency are one choice. A saved choice is a place in the sorted list
# in gr-satellites 5.5, the version of Debian 13 and Ubuntu 24.04
READY = '''AO-73 (FUNcube-1) 39444 145.935; CAS-6 44881 145.89; DELFI-n3xt 39428 145.87; FloripaSat-1 44885 145.9; ITASAT 1 43786 145.86; JY1-Sat (FUNcube-6) 43803 145.84;
NanosatC-BR1 40024 145.865; UKube-1 (FUNcube-2) 40074 145.84; AISAT 40054 437.25; AO-27 22825 436.795; BUGSAT-1 40014 437.445; CubeBel-2 57175 436.99; CUBEBUG-2 (LO-74)
39440 437.445; CUBESX-HSE-3 (RS42S) 57178 436.57; Eaglet-I 43790 435.2; Eaglet-I 43790 435.8; ESEO (FUNcube-4) 43792 437; FloripaSat-1 44885 436.1; GOMX-1 39430 437.25; KUZGTU-1 (RS47S) 57217 437.1; LilacSat-2 40908 437.2; LilacSat-2 40908 437.225; Luojia-1 43485 437.25; MIMAN 52900 436.5; MinXSS
2 43758 437.25 96; MONITOR-3 (RS58S) 57180 435.29; MONITOR-4 (RS57S) 57182 436.08; NETSAT (1 to 4) 46506 435.6; NORBI 46494 436.7; O/OREOS 37224 437.305; POLYITAN-1 40042
437.675; RANDEV 52898 436.029; S-NET (A to D) 43188 435.95; SALSAT 46495 435.95; Sharjahsat-1 55104 437.325; SNIPE-1 56749 435.45; SNIPE-2 56745 436; SNIPE-4 56744 437.8;
SNUGLITE 43784 437.275; STEP-CUBELAB-II 52897 437.485; Suomi 100 43804 437.775; SVYATOBOR-1 (RS60S) 57187 437.875; Taurus-1 44530 435.84; TIGRISAT 40043 435; UmKA-1 57172
437.625; UNISAT-6 40012 437.421; UNISAT-7 47945 437.425; UWE-3 39446 437.384; UWE-4 43880 435.6; VIZARD-METEO (RS38S) 57189 437.825; XW-3 50466 435.725; ZACUBE-1 39417
437.356'''
# launched later. That version can read these signals, but does not know the satellites: what they send, and how to read the content.
# Left out, because it cannot: GEOSCAN with frames of 74 bytes, and Mobitex, which needs a part that Debian and Ubuntu do not have
NEWER = (
    ('AFSK 1200 AX.25, af_carrier: 1700, deviation: 300', 'ax25', 'LAPAN-A2 (IO-86) 40931 145.825'),
    ('FSK 9600 AX.25 G3RUH; FSK 19200 AX.25 G3RUH', 'ax25', 'AEPEX 68506 437.325 96'),
    ('AFSK 1145 AX.25, af_carrier: 1700, deviation: 600', 'ax25', 'AHMAT-1 (RS41S) 57206 437.05'),
    ('BPSK 9600 CCSDS Concatenated, precoding: differential, RS basis: conventional, frame size: 223', 'unknown', 'ASRTU-1 (AO-123) 61781 435.4'),
    ('AFSK 1200 AX.25, af_carrier: 1700, deviation: 600', 'ax25', 'AVION (RS24S) 57195 435.615; MONITOR-2 (RS39S) 57184 435.815'),
    ('FSK 9600 AX.25 G3RUH', 'ax25', 'BISONSAT 40974 437.375; CroCube 62394 436.775; GRBBeta 60237 436.785; SONATE-2 59112 437.025; INHA-RoSAT 66653 437.665; '
     'GO-32 25397 435.225; GO-32 25397 435.325'),
    ('FSK 2400 AX100 ASM+Golay; FSK 9600 AX100 ASM+Golay; FSK 38400 AX100 ASM+Golay', 'unknown', 'CATSAT 60246 437.185 192'),
    ('FSK 9600 FORESAIL-1', 'unknown', 'FORESAIL-1P 66778 437.125'),
    ('FSK 9600 AX100 ASM+Golay', 'unknown', 'FRONTIERSAT 69015 436.15'),
    ('AFSK 1143 AX.25, af_carrier: 1714, deviation: 571', 'ax25', 'GALAPAGOS-UTE-SWSU 67279 437.05'),
    ('FSK 1250 MRC-100 RA, frame size: 126; FSK 2500 MRC-100 RA, frame size: 126; FSK 5000 MRC-100 RA, frame size: 126; FSK 12500 MRC-100 RA, frame size: 126', 'unknown', 'HUNITY 66670 437.39 96'),
    ('FSK 2400 USP; FSK 4800 USP; FSK 9600 USP', 'ax25', 'HYPERVIEW-1G (RS66S) 61772 436.54; SAKHACUBE-CHOLBON (RS18S) 67290 437.35'),
    ('FSK 9600 AX100 ASM+Golay', 'csp', 'INNOCUBE 62616 435.95'),
    ('BPSK 9600 AX.25 G3RUH', 'ax25', 'JINJUSAT-1B 63210 435.185; TEVEL2 (1 to 9) 63217 436.4'),
    ('FSK 1200 AX100 ASM+Golay; FSK 2400 AX100 ASM+Golay; FSK 4800 AX100 ASM+Golay', 'csp', 'NUSHSAT-1 63211 436.2'),
    ('AFSK 1200 SALSAT, af_carrier: 1500, deviation: -300, fm_deviation: 10000', 'snet', 'OOV-Cube 60240 435.95'),
    ('FSK 2400 USP; FSK 9600 USP', 'ax25', 'QMR-KWT-2 (RS95S) 67291 436.95'),
    ('FSK 9600 AX.25', 'ax25', 'ROBUSTA-3A 60243 436.75'),
    ('FSK 4800 AX100 ASM+Golay; FSK 9600 AX100 ASM+Golay', 'csp', 'UND ROADS (1 and 2) 64535 435.4'),
)


def _cubesats() -> tuple[tuple[str, tuple[str, ...]], ...]:
    """The list for the page, and for each: number, Hz, samples per second, and for a newer one its signals and content."""
    out: list[tuple[str, tuple[str, ...]]] = []
    for signals, content, names in (('', '', READY), *NEWER):
        for one in ' '.join(names.split()).split('; '):
            m = re.fullmatch(r'(.+) (\d+) (4\d\d(?:\.\d+)?|14\d\.\d+)(?: (\d+))?', one)
            assert m, one
            out.append(('%s, %s MHz' % (m[1], m[3]), (m[2], '%d' % round(float(m[3]) * 1e6), (m[4] or '48') + '000', signals, content)))
    first = 'AO-73'                                 # the one to start with. Then the 145 MHz band, and then 435 MHz
    return tuple(sorted(out, key=lambda x: (not x[0].startswith(first), x[1][1] > '2', x[0].casefold())))


CUBESATS = _cubesats()
ROOM = Option('room', 'Shift of the frequency', (('wide', 'Follow most of a pass', ('--deviation', '10000', '--fm-deviation', '10000')), ('narrow', 'Only the middle of a pass, for weaker signals', ())),
              'The frequency of a satellite shifts while it passes. Narrow hears weaker signals, but loses them when they shift more than about 4 kHz.')


def _cubesat(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    """gr_satellites can send what it hears to databases, together with a place. Its own default for that is yes, so it gets a home where it is no."""
    who, hz, rate, signals, content = f
    # Without a choice, GNU Radio first tries a kind of memory whose address another thread can take. This one needs /dev/shm, which systemd always makes
    (tmp / '.gnuradio' / 'prefs').mkdir(parents=True)
    (tmp / '.gnuradio' / 'prefs' / 'vmcircbuf_default_factory').write_text('gr::vmcircbuf_mmap_shm_open_factory')
    (tmp / '.gr_satellites').mkdir()
    (tmp / '.gr_satellites' / 'config.ini').write_text('[Groundstation]\ncallsign =\nlatitude = 0\nlongitude = 0\nsubmit_tlm = no\n')
    if signals:
        about = ['name: Satellite', 'norad: ' + who, 'data:', '  &it Content:' + (' unknown' if content == 'unknown' else '\n    telemetry: ' + content), 'transmitters:']
        for one in signals.split('; '):
            (kind, speed, frame), *more = one.split(', ')[0].split(' ', 2), *one.split(', ')[1:]
            about += ['  %s %s:' % (speed, kind), '    frequency: ' + hz, '    modulation: ' + kind, '    baudrate: ' + speed, '    framing: ' + frame, *('    ' + x for x in more), '    data:', '    - *it']
        who = str(tmp / 'satellite.yml')
        Path(who).write_text('\n'.join(about) + '\n')
    return [_fm(d, s, ('-f', hz), rate, '-M', 'raw'),      # the last -M counts
            ['env', 'HOME=%s' % tmp, 'GR_SATELLITES_SUBMIT_TLM=0', 'PYTHONUNBUFFERED=1', 'gr_satellites', who, '--rawint16', '/dev/stdin', '--iq', '--samp_rate', rate,
             '--use_agc', '--ignore_unknown_args', *ROOM.args(s)]]


def _sigfox(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    return [['rtl_sdr', '-d', str(d.index), '-f', '%.0f' % (float(f[0]) * 1e6), '-s', '250000', *_gain(s, '-g'), *_ppm(s), '-'],
            [sys.executable, str(Path(__file__).with_name('sigfox.py')), *f]]


def _satdump(d: Dongle, s: Settings, rate: str = '1024000') -> list[str]:
    gain = ['--agc', 'true'] if s['gain'] == 'auto' else ['--gain', s['gain']]
    return ['--source', 'rtlsdr', *(['--source_id', d.serial] if d.serial else []), '--samplerate', rate, *gain,
            '--ppm_correction', s['ppm'], '--bias', 'true' if s['bias'] == 'on' else 'false']


def _satellites(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    hz, rate, *kind = f
    return [['satdump', 'live', *(kind or SIGNAL.args(s)), str(tmp), *_satdump(d, s, rate), '--frequency', hz, *GAPS.args(s), '--finish_processing', 'true']]


def _orbcomm(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    return [[sys.executable, str(Path(__file__).with_name('orbcomm.py')), str(tmp), *_satdump(d, s), '--frequency', *f]]


def _inmarsat(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    return [[sys.executable, str(Path(__file__).with_name('satmessages.py')), str(tmp), f[1], f[0], str(d.index), *_satdump(d, s)]]


def _aero(d: Dongle, s: Settings, f: tuple[str, ...], tmp: Path) -> list[list[str]]:
    hz, pipeline, *own = f
    return _inmarsat(d, s, (hz, *(SPEED.args(s) if own else ()), pipeline), tmp)


UNITS = {'temperature_C': ('temperature', ' °C'), 'temperature_F': ('temperature', ' °F'), 'humidity': ('humidity', '%'),
         'pressure_kPa': ('pressure', ' kPa'), 'pressure_hPa': ('pressure', ' hPa'), 'wind_avg_km_h': ('wind', ' km/h'),
         'rain_mm': ('rain', ' mm'), 'channel': ('channel', ''), 'id': ('number', '')}
HIDDEN = {'time', 'model', 'mic', 'mod', 'protocol', 'type'}


def read_sensor(line: str) -> str:
    try:
        d = json.loads(line)
    except ValueError:                   # start-up text: keep only what helps
        return line.strip() if any(w in line.lower() for w in ('tuned', 'error', 'no supported', 'usb', 'found')) else ''
    if not isinstance(d, dict) or 'model' not in d:
        return ''
    out = []
    for k, v in d.items():
        if k == 'battery_ok':
            out.append(''.join(battery(v)) or 'battery %s' % v)
        elif k not in HIDDEN:
            name, unit = UNITS.get(k, (k.replace('_', ' '), ''))
            out.append('%s %s%s' % (name, v, unit))
    return '%s: %s' % (d['model'], ', '.join(out))


# how rtl_433 names a value: the end is its unit
ENDS = (('_ug_m3', ' µg/m³'), ('_km_h', ' km/h'), ('_mi_h', ' mph'), ('_mm_h', ' mm/h'), ('_in_h', ' in/h'), ('_m_s', ' m/s'), ('_deg', '°'), ('_hPa', ' hPa'),
        ('_kPa', ' kPa'), ('_PSI', ' psi'), ('_kWh', ' kWh'), ('_lux', ' lux'), ('_ppm', ' ppm'), ('_pct', '%'), ('_mm', ' mm'), ('_cm', ' cm'), ('_in', ' in'),
        ('_m3', ' m³'), ('_mV', ' mV'), ('_C', ' °C'), ('_F', ' °F'), ('_V', ' V'), ('_W', ' W'), ('_A', ' A'))
WORDS = {'temperature': '', 'wind_avg': 'wind', 'wind_max': 'gusts', 'wind_dir': 'wind direction', 'uvi': 'UV index', 'co2': 'CO2', 'pm2_5': 'fine dust', 'setpoint': 'set to', 'cmd': 'button code'}
KINDS = {'motion': 'motion sensor', 'contact': 'door or window contact', 'keyfob': 'remote on a key ring', 'glass': 'glass sensor', 'heat': 'heat sensor', 'freeze': 'frost sensor',
         'smoke': 'smoke sensor', 'panic': 'panic button'}
FLAGS = {'opened': ('closed', 'open'), 'contact_open': ('closed', 'open'), 'reed_open': ('magnet contact closed', 'magnet contact open'), 'closed': ('open', 'closed'), 'open': ('', 'open'), 'motion': ('', 'motion'), 'alarm': ('', 'alarm'), 'tamper': ('', 'tampered with'),
         'tampered': ('', 'tampered with'), 'water': ('', 'water found'), 'detect_wet': ('', 'water found'), 'leaking': ('', 'water found'), 'leak_detected': ('dry', 'water found'), 'fast_leak': ('', 'leaks fast'), 'smoke': ('', 'smoke found'),
         'heartbeat': ('', 'sign of life')}
STATES = {'close': 'closed', 'opened': 'open'}
# of no use to a reader. They stay in the details
TECHNICAL = re.compile(r'id|channel|battery_ok|raw.*|.*_raw|flags?\d*|unknown\d*|.*counter|seq(uence.*|_.*)?|msg.*|message_type|repeat|code|data|payload|test|radio_clock|version|firmware|len|secret_knock|relay|'
                       r'tristate|encrypted|maybe_.*')


def sensor_word(k: str, v: object, d: dict[str, Any]) -> str | None:
    """A value that is a word or a yes or no, '' when it says nothing, None when it is another kind of value."""
    if k in FLAGS and v in (0, 1):
        return FLAGS[k][int(bool(v))]
    if k in ('subtype', 'state', 'event'):
        if d.get('type') == 'TPMS' or not isinstance(v, str):       # a code that only its maker knows
            return ''
        return (KINDS if k == 'subtype' else STATES).get(v.lower(), v.lower())
    return sensor_part(k, v, d)


def sensor_part(k: str, v: object, d: dict[str, Any]) -> str | None:
    if k == 'button' and v in (0, 1) and {'temperature_C', 'temperature_F'} & d.keys():       # a sensor with one button
        return 'button pressed' if v else ''
    if k == 'alert':
        said = str(v).lower().removeprefix('alert ').rstrip(' !')
        return '' if said == 'normal' else 'alert: ' + said
    if re.fullmatch(r'switch\d+', k):
        return '' if v == 'CLOSED' else 'switch %s %s' % (k[6:], str(v).lower())
    return '' if k == 'cmd' and 'state' in d else None


def sensor_number(k: str, v: object, d: dict[str, Any]) -> str:
    """A value with its name and unit."""
    end, unit = next((e for e in ENDS if k.endswith(e[0])), ('', '%' if k in ('humidity', 'moisture') else ''))
    name, number = k.removesuffix(end), float(v) if isinstance(v, (int, float)) else None
    name = 'tyre pressure' if name == 'pressure' and d.get('type') == 'TPMS' else WORDS.get(name, name.replace('_', ' '))
    also = ' (%.1f °C)' % ((number - 32) / 1.8) if unit == ' °F' and number is not None else ''
    return ('%s %s%s%s' % (name, v if number is None else '%.10g' % number, unit, also)).strip()


def sensor_values(d: dict[str, Any]) -> list[str]:
    """What a sensor says, in plain words and without doubles."""
    out: dict[str, None] = {}
    for k, v in d.items():
        if k in HIDDEN or TECHNICAL.fullmatch(k) or isinstance(v, (dict, list)) or v in (None, ''):
            continue
        word = sensor_word(k, v, d)
        out[sensor_number(k, v, d) if word is None else word] = None
    return [x for x in out if x]


def battery(level: object) -> tuple[str, str]:
    """In words, and as a warning. Most sensors know only good or low, some send a level from 0 to 1."""
    if not isinstance(level, (int, float)):
        return '', ''
    if 0 < level < 1:
        text = 'battery %.0f%%' % (level * 100)
        return ('', text) if level <= 0.1 else (text, '')
    return ('battery good', '') if level else ('', 'battery low')


def sensor_result(line: str, where: str) -> Result | None:
    try:
        d = json.loads(line)
    except ValueError:
        return None
    if not isinstance(d, dict) or not isinstance(d.get('model'), str):
        return None
    good, low = battery(d.get('battery_ok'))
    text = ', '.join([*sensor_values(d), *([good] if good else [])]) or ('' if low else 'heard, no values')
    who = ', '.join('%s %s' % (n, d[k]) for k, n in (('id', 'number'), ('channel', 'channel')) if k in d)
    return Result((Cell('Sensor', d['model'], first_up(who)), Cell('Message', first_up(text), warn=low)), (('As received', read_sensor(line)[:4000]),))


def first_up(text: str) -> str:
    return text[:1].upper() + text[1:]


# the lines of multimon-ng, in its older and newer forms
FLEX_LINE = re.compile(r'FLEX(?:\||: ).*?[| ]\[?(\d{9,10}(?: \d{9,10})*)\]?[| ](ALN|NUM|TON|UNK)(?:[| ](.*))?')
POCSAG_LINE = re.compile(r'POCSAG\d+: Address: +(\d+|-) +Function: +(?:\d|-) *(?:(Numeric|Alpha|Skyper): *(.*))?')
PAGER_KINDS = {'ALN': 'Text', 'Alpha': 'Text', 'Skyper': 'Text', 'NUM': 'Number', 'TON': 'Number', 'Numeric': 'Number', 'UNK': 'Not known'}
GROUP_CALLS = range(2029568, 2029584)               # FLEX uses these to reach several pagers at once. They are no pager themselves
CALL_OUTS = '169.65 MHz'                            # emergency services. Only there these meanings hold
AMATEURS = '439.9875 MHz'                           # DAPNET, the pagers of radio amateurs
NEWS = {4520: ('News', 2), 4512: ('Name of a news group', 3)}   # its pager numbers for news, and how many characters before the text are for the pager itself
NEWS_LINE = re.compile(r'POCSAG\d+: Address: +(\d+) +Function: +\d +Alpha:   (.*)')
GERMAN = str.maketrans('[\\]{|}~', 'ÄÖÜäöüß')         # this network sends these letters in the place of brackets
SERVICES = {'B': 'Fire service', 'A': 'Ambulance', 'P': 'Police', 'M': 'Military police', 'D': 'Defence', 'S': 'Several services'}
URGENCY = {'A1': 'Life may be in danger', 'A2': 'Urgent, no direct danger to life', 'B': 'Planned, not urgent'}
FIRE = re.compile(r'(?:P|(?i:prio)) ?([1-5])(?: ([A-Z]{3})-(\d{1,4}))? (.+)')
AMBULANCE = re.compile(r'(A[0-2]|B[12]?) (?:((?:\d{5} )+)(?=\D))?(.+)')
LAST = re.compile(r'(.*?\S)\s+(?:: *|(?!Tel)[A-Z][a-z]{2}: *)?(\d{5,6}(?: \d{5,6})*)')


def pager_parts(line: str) -> tuple[list[int], str, str] | None:
    """The numbers of the pagers, the kind of message and its text. None: this line is no message."""
    flex, pocsag = FLEX_LINE.fullmatch(line), POCSAG_LINE.fullmatch(line)
    m = flex or pocsag
    if not m:
        return None
    numbers = [int(x) for x in m[1].split() if x != '-']
    if flex:
        numbers = [n for n in numbers if n not in GROUP_CALLS] or numbers
    return numbers, *pager_text(m[2] or 'TON', m[3] or '')


def pager_text(kind: str, raw: str) -> tuple[str, str]:
    text = ' '.join(re.sub(r'<[A-Z]{2,3}>', ' ', raw).split())
    if not text and kind == 'TON':
        return 'Beep', 'No text, only a beep'
    return PAGER_KINDS[kind], text or 'No text'


def amateur_news(line: str) -> tuple[str, str] | None:
    """The kind and the text of news in DAPNET, which is sent with each letter one further in the alphabet."""
    m = NEWS_LINE.fullmatch(line)
    if not m or int(m[1]) not in NEWS:
        return None
    kind, skip = NEWS[int(m[1])]
    text = re.sub(r'<[A-Z]{2,3}>', ' ', m[2][skip:].replace('<DEL>', '\x7f'))
    return kind, ' '.join(''.join(chr(ord(c) - 1) for c in text).split()) or 'No text'


class Names(NamedTuple):
    """The list of your own: who has a pager, and what the words in a message mean. Words are in small letters."""
    pagers: dict[tuple[str, int], str]              # flex or pocsag, and the number. The same number is another pager in the other network
    places: dict[tuple[str, ...], str]
    kinds: dict[tuple[str, ...], str]


WORD = re.compile(r'[^\W_]+')
MOST_WORDS = 8                                      # in one line of the list


def read_names(text: str) -> Names:
    """Each line: flex or pocsag (a pager), place or kind, then what is in the message, then what to show."""
    if '\ufffd' in text:
        raise ValueError('The file has letters that cannot be read. Save it as UTF-8.')
    out = Names({}, {}, {})
    for n, line in enumerate(text.removeprefix('\ufeff').splitlines(), 1):
        if line.strip() and not line.startswith('#'):
            try:                          # one line at a time: a quote that never ends stays on its own line
                add_name(out, [x.strip() for x in next(csv.reader([line], strict=True))])
            except (ValueError, csv.Error) as e:
                raise ValueError('Line %d: %s.' % (n, e)) from e
    if not any(out):
        raise ValueError('This list is empty.')
    return out


def add_name(names: Names, row: list[str]) -> None:
    if len(row) != 3 or row[0].lower() not in ('flex', 'pocsag', 'place', 'kind'):
        raise ValueError('write it as place,TSTVIL,Testville. The first word is flex, pocsag, place or kind')
    what, sent, show = row[0].lower(), row[1], row[2]
    if not show.isprintable() or not 1 <= len(show) <= 100:
        raise ValueError('the text to show must have 1 to 100 characters')
    if what in ('flex', 'pocsag'):
        if not re.fullmatch('[0-9]{1,10}', sent):
            raise ValueError('the number of a pager has only digits, at most 10')
        names.pagers[what, int(sent)] = show
        return
    words = tuple(w.casefold() for w in WORD.findall(sent))
    if not 1 <= len(words) <= MOST_WORDS:
        raise ValueError('the part in the message must have 1 to %d words' % MOST_WORDS)
    (names.places if what == 'place' else names.kinds)[words] = show


def spotted(text: str, known: dict[tuple[str, ...], str], capital: bool = False) -> list[str]:
    """What the list knows in this text, in order. The longest goes first, and no word counts twice. capital: a word in small letters is no name."""
    words, found, taken = WORD.findall(text), {}, set[int]()
    for size in range(MOST_WORDS, 0, -1):
        for i in range(len(words) - size + 1):
            part, here = words[i:i + size], set(range(i, i + size))
            show = known.get(tuple(w.casefold() for w in part))
            if show and not taken & here and (not capital or any(w[0].isupper() for w in part)):
                found[i] = show
                taken |= here
    return list(dict.fromkeys(found[i] for i in sorted(found)))


def or_not(head: str, text: str) -> Cell:
    return Cell(head, text) if text else Cell(head, 'No %s found' % head.lower(), tone='soft')


def named(text: str, names: Names) -> tuple[Cell, Cell]:
    """The kind and the place in a message. The place comes after the street, which can have the name of another place."""
    return or_not('Kind', ', '.join(spotted(text, names.kinds))), or_not('Place', ''.join(spotted(text, names.places, True)[-1:]))


def who_has(line: str, numbers: list[int], names: Names | None) -> tuple[str, str]:
    """The names for these pagers, at most three, and each number with its name."""
    net = 'flex' if line.startswith('FLEX') else 'pocsag'
    known = {n: names.pagers[net, n] for n in numbers if (net, n) in names.pagers} if names else {}
    who = list(dict.fromkeys(known[n] for n in numbers if n in known))
    return ', '.join(who[:3]) + (' and %d more' % (len(who) - 3) if len(who) > 3 else ''), ', '.join('%07d' % n + (' (%s)' % known[n] if n in known else '') for n in numbers)


def how_many(numbers: list[int]) -> str:
    return '1 pager' if len(numbers) == 1 else '%d pagers' % len(numbers)


def pager_result(line: str, where: str, names: Names | None = None) -> Result | None:
    line = line.strip()
    parts = pager_parts(line)
    if not parts:
        return None
    numbers, kind, text = parts
    count = how_many(numbers)
    if where.startswith(AMATEURS):
        return amateur_result(line, numbers, kind, text, count)
    who, each = who_has(line, numbers, names)
    everything = (('Pagers', each), ('As received', line[:4000]))
    if where == CALL_OUTS:
        (service, urgency, message), details = call_out(text)
        more = named(message.text, names) if names else ()
        return Result((service, urgency, *more, message, Cell('Sent to', who or count, count if who else '')), (*details, *everything))
    pager, last = pager_cell(numbers, count), Cell('Kind', kind)
    if not names:
        return Result((pager, Cell('Message', text), last), everything if len(numbers) > 3 else ())
    about, place = named(text, names)
    return Result((Cell('Pager', who, pager.text) if who else pager, place, Cell('Message', text), last if about.tone else about), everything if len(numbers) > 3 else ())


def pager_cell(numbers: list[int], count: str) -> Cell:
    return Cell('Pager', count if len(numbers) > 3 else ', '.join('%07d' % n for n in numbers) or 'Not known')


def amateur_result(line: str, numbers: list[int], kind: str, text: str, count: str) -> Result:
    news = amateur_news(line)
    kind, text = news or (kind, text)
    everything = (('Pagers', ', '.join('%07d' % n for n in numbers)), ('As received', line[:4000]))
    return Result((pager_cell(numbers, count), Cell('Message', text.translate(GERMAN)), Cell('Kind', kind)), everything if len(numbers) > 3 else everything[1:] if news else ())


def call_out(text: str) -> tuple[tuple[Cell, Cell, Cell], tuple[tuple[str, str], ...]]:
    """The parts of a message of emergency services. What does not fit the pattern stays as it was sent."""
    details: list[tuple[str, str]] = []
    fire, care = FIRE.fullmatch(text), AMBULANCE.fullmatch(text)
    if fire:
        service, urgency, rest = SERVICES.get((fire[2] or ' ')[0], 'Not known'), Cell('Urgency', 'Priority ' + fire[1]), fire[4]
        if fire[2]:
            details.append(('Radio channel', '%s-%s' % (fire[2], fire[3]) + (' (%s)' % service if fire[2][0] in SERVICES else '')))
    elif care:
        service, urgency, rest = 'Ambulance', Cell('Urgency', care[1], URGENCY.get(care[1], '')), care[3]
        if care[2]:
            details.append(('Ambulance number', ', '.join(care[2].split())))
    else:
        return (Cell('Service', 'Not known'), Cell('Urgency', 'Not given', tone='soft'), Cell('Message', text)), ()
    last = LAST.fullmatch(rest)
    if last:
        rest = last[1]
        details.append(('Units' if service == 'Fire service' else 'Number at the end', last[2]))      # a fire service ends with the units that it sends. The others have no such rule that we know
    tone = {'Fire service': 'fire', 'Ambulance': 'care'}.get(service, '')
    return (Cell('Service', service, tone=tone), urgency, Cell('Message', rest)), tuple(details)


def read_ship(line: str) -> str:
    try:
        d = json.loads(line)
    except ValueError:
        return line.strip()
    if not isinstance(d, dict) or 'mmsi' not in d:
        return ''
    out = [str(d.get('shipname') or 'Ship %s' % d['mmsi']).strip()]
    if isinstance(d.get('speed'), (int, float)):
        out.append('%.0f km/h' % (d['speed'] * 1.852))
    if d.get('destination'):
        out.append('to ' + str(d['destination']).strip())
    return ', '.join(out)


def read_acars(line: str) -> str:
    try:
        d = json.loads(line)
    except ValueError:
        return line.strip() if any(w in line.lower() for w in ('error', 'fail', 'unable', 'no supported')) else ''
    if not isinstance(d, dict):
        return ''
    who = ', '.join(str(x).strip() for x in ('flight %s' % d['flight'] if d.get('flight') else '', d.get('tail') or '') if x)
    text = ' '.join(str(d.get('text') or '').split())
    return '%s: %s' % (who or 'Ground station', text) if text else ''


def _object(line: str) -> dict[str, Any] | None:
    """A line of JSON, or None when it is something else, such as the text at the start."""
    try:
        d = json.loads(line)
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


# what an aircraft message is about, by its label. Only labels with a known use that is the same everywhere
LABELS = {'5U': 'Asks for the weather', '5Z': 'Message for the airline', 'A3': 'Departure clearance', 'A9': 'Airport information', 'B3': 'Asks for departure clearance',
          'B4': 'Confirms departure clearance', 'B9': 'Asks for airport information'}
FLIGHT_POSITION = re.compile(r'POS([NS])(\d\d)(\d{3})([EW])(\d{3})(\d{3}),(\w*),([0-2]\d[0-5]\d)\d\d,(\d{2,3}),(\w*),(?:([0-2]\d[0-5]\d)\d\d)?,(\w*),([MP])(\d{1,2}),(\d{3})(\d{2,3})(?:,.*|/.*)?')
FLIGHT_FORECAST = re.compile(r'PRG/(?:.*/)?DT([A-Z]{4}),(\w*), *\d*,([0-2]\d[0-5]\d)\d\d(?:[,/].*)?')
FLIGHT_NAMED = re.compile(r'POS UTC \d{6},DEP ([A-Z]{4}),DES ([A-Z]{4}),(.*)')
OCEAN_ASK = re.compile(r'/\w{4,7}\.OC1/RCL \d+ \w+-(\w+)/([0-2]\d[0-5]\d) M(\d{3})F(\d{3}) ?(?:-RMK/(.*))?')
OCEAN_CLEAR = re.compile(r'/\w{4,7}\.OC1/CL([XA]) .*?CLRD TO (\w+) VIA (.+) FM (\w+)/([0-2]\d[0-5]\d) MNTN F(\d{3}) M(\d{3})\b.* END OF MESSAGE')
TRAFFIC_CONTROL = re.compile(r'/?\w{4,7}\.(ADS[A-Z0-9.-]{7})((?:[0-9A-F]{2})+)')
PLACE_REPORTS = (7, 9, 10, 18, 19, 20)              # the reports that start with a place. 9 is for an emergency
ACCURACY = ('', '30', '15', '8', '4', '1', '0.25', '0.05')      # of a place, in nautical miles. The first: the aircraft lost its position
About = tuple[str, str, tuple[tuple[str, str], ...]]        # what a message is about, the message, and details


def clock(hhmm: str) -> str:
    return hhmm[:2] + ':' + hhmm[2:]


def feet(level: str) -> str:
    return format(int(level) * 100, ',') + ' ft'


def acars_position(text: str) -> About | None:
    m = FLIGHT_POSITION.fullmatch(text)
    if not m:
        return None
    lat, lon = (int(m[a]) + int(m[a + 1]) / 600 for a in (2, 5))      # degrees, minutes and tenths of a minute
    place = '%.3f, %.3f' % (-lat if m[1] == 'S' else lat, -lon if m[4] == 'W' else lon)
    out = '%s at %s, %s.' % ('Passed ' + m[7] if m[7] else place, clock(m[8]), feet(m[9]))
    if m[10]:
        out += ' Next %s%s%s.' % (m[10], ' at ' + clock(m[11]) if m[11] else '', ', then ' + m[12] if m[12] else '')
    return 'Position report', '%s %s%d °C, wind %s° at %d knots' % (out, '-' if m[13] == 'M' else '', int(m[14]), m[15], int(m[16])), (('Position', place),)


def acars_forecast(text: str) -> About | None:
    m = FLIGHT_FORECAST.fullmatch(text)
    return ('Arrival forecast', '%s%s, expected at %s' % (m[1], ', runway ' + m[2] if m[2] else '', clock(m[3])), ()) if m else None


def acars_named(text: str) -> About | None:
    m = FLIGHT_NAMED.fullmatch(text)
    if not m:
        return None
    values = dict(x.split(' ', 1) for x in m[3].split(',') if ' ' in x)
    more = [before + format(int(values[k]), ',') + unit for k, before, unit in (('ALT', '', ' ft'), ('GS', 'ground speed ', ' knots')) if values.get(k, '').isdecimal()]
    return 'Position report', 'From %s to %s%s' % (m[1], m[2], '. ' + ', '.join(more) if more else ''), ()


def acars_ocean(text: str) -> About | None:
    ask, clear = OCEAN_ASK.fullmatch(text), OCEAN_CLEAR.fullmatch(text)
    if ask:
        said = 'From %s at %s, %s, Mach %.2f' % (ask[1], clock(ask[2]), feet(ask[4]), int(ask[3]) / 100)
        return 'Asks to cross the ocean', said + ('. Remark: ' + ask[5] if ask[5] else ''), ()
    if clear:       # from the ground with an X. The aircraft sends the same back with an A
        about = 'Permission to cross the ocean' if clear[1] == 'X' else 'Confirms the permission to cross the ocean'
        return about, 'To %s, from %s at %s, %s, Mach %.2f' % (clear[2], clear[4], clock(clear[5]), feet(clear[6]), int(clear[7]) / 100), (('Route', clear[3]),)
    return None


def whole(text: str) -> str:
    """The message without the check number at its end. '' when it has none or it is wrong, so the message is damaged."""
    body, end = text[:-4], text[-4:]
    if body.startswith('/'):                        # to and from air traffic control: the number counts from what follows the address
        said = body.partition('.')[2].encode()
        number = '%04X' % (binascii.crc_hqx(said, 0xffff) ^ 0xffff)
    else:                                           # from the computer of the aircraft: other sums, and the digits the other way around
        n = 0xffff
        for byte in body.encode():
            n ^= byte
            for _ in range(8):
                n = n >> 1 ^ 0x8408 if n & 1 else n >> 1
        number = ('%04X' % (n ^ 0xffff))[::-1]
    return body if end == number else ''


def acars_place(text: str) -> About | None:
    """The place that an aircraft sends to air traffic control. A damaged one fails its check, and is no place."""
    m = TRAFFIC_CONTROL.fullmatch(text.replace(' ', ''))
    if not m:
        return None
    data = bytes.fromhex(m[2])
    if len(data) < 13 or data[0] not in PLACE_REPORTS or binascii.crc_hqx(m[1].encode() + data, 0xffff) != 0x1d0f:
        return None
    bits = int.from_bytes(data[1:11], 'big')
    accuracy = ACCURACY[bits >> 1 & 7]
    if not accuracy:
        return None
    lat, lon, height = (((bits >> at) + (1 << n - 1)) % (1 << n) - (1 << n - 1) for at, n in ((59, 21), (38, 21), (22, 16)))      # with a sign
    about = 'Emergency position for air traffic control' if data[0] == 9 else 'Position for air traffic control'
    return about, '%.3f, %.3f at %s ft' % (lat * 180 / 2**20, lon * 180 / 2**20, format(height * 4, ',')), (('Accuracy', 'within %s nautical miles' % accuracy),)


def acars_about(raw: str, label: str, block: str) -> About:
    text = ' '.join(raw.split())
    sent = re.sub(r'\r?\n', '\r\n', raw)          # the check number counts the line ends as they were sent
    sound = ' '.join(whole(re.sub(r'^(?:- )?(?:#M\dB)?', '', sent)).split())
    found = acars_named(text) or acars_position(sound) or acars_forecast(sound) or acars_ocean(sound)
    # a request from the ground looks the same as a place. Only an aircraft numbers its messages with a digit
    if not found and (label == 'B6' or block.isdecimal()):
        found = acars_place(text)
    return found or (LABELS.get(label, 'Not known'), text, ())


def acars_result(line: str, where: str) -> Result | None:
    d = _object(line)
    text = str(d.get('text') or '').strip() if d else ''
    if not d or not text:
        return None
    flight, tail, label = (str(d.get(k) or '').strip() for k in ('flight', 'tail', 'label'))
    about, message, details = acars_about(text, label, str(d.get('block_id') or ''))
    return Result((Cell('Aircraft', flight or tail or 'Not known', tail if flight else ''), Cell('About', about), Cell('Message', message)),
                  (*details, *((('Label', label),) if label else ()), ('As received', text[:4000])))


def _trouble(line: str) -> str:
    return line.strip() if any(w in line.lower() for w in ('error', 'fail', 'unable', 'no supported', 'not found')) else ''


def read_rds(line: str) -> str:
    d = _object(line)
    if d is None:
        return _trouble(line)
    if d.get('ps'):
        return 'Station: ' + ', '.join(str(x).strip() for x in (d['ps'], d.get('prog_type')) if x)
    return 'Text: ' + str(d['radiotext']).strip() if d.get('radiotext') else ''


# how well voracious follows a beacon, from 0 to 1. Noise and other signals stay below 0.01, a beacon in the noise gives about 0.15
CLEAR, FAIR = .9, .4


UNNAMED = 'Name not heard yet'


def _beacon(d: dict[str, Any]) -> tuple[str, int, str] | None:
    """The name, the direction and the signal: good, weak, or '' when there is no clear beacon. None: this is something else.
    It prints a direction every time, also when there is no beacon. Then that direction means nothing."""
    try:
        lock, where = float(d['signal_quality']['lock_quality']), float(d['radial_deg'])
        if not lock >= FAIR:
            return '', 0, ''
        return str(d.get('ident') or ''), round(where) % 360, 'good' if lock >= CLEAR else 'weak'
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def read_navigation(line: str) -> str:
    d = _object(line)
    if d is None:
        return _trouble(line)
    b = _beacon(d)
    if not b:
        return ''
    return 'Beacon%s: direction %d° from the beacon, %s signal' % (b[0] and ' ' + b[0], b[1], b[2]) if b[2] else 'No clear beacon'


def navigation_result(line: str, where: str) -> Result | None:
    b = _beacon(_object(line) or {})
    if not b:
        return None
    if not b[2]:
        return Result((Cell('Beacon', 'None', tone='soft'), Cell('Direction', ''), Cell('Signal', '', warn='no clear beacon')))
    return Result((Cell('Beacon', b[0] or UNNAMED), Cell('Direction', '%d°' % b[1], 'From the beacon to you'), Cell('Signal', first_up(b[2]))))


def navigation_change(new: Result, old: Result | None) -> Result | None:
    """What to show after old, or None when nothing really changed: the direction always moves a little, and not every line has the name."""
    if not old:
        return new
    (name, to, signal), (name0, to0, signal0) = new.cells, old.cells
    moved = bool(to.text and to0.text) and abs((int(to.text[:-1]) - int(to0.text[:-1]) + 180) % 360 - 180) > 5
    if name.text == UNNAMED and to0.text and not moved:          # still the same beacon
        name = name0
    return Result((name, to, signal)) if moved or (name, signal) != (name0, signal0) else None


def read_vdl2(line: str) -> str:
    d = _object(line)
    if d is None:
        return _trouble(line)
    for part in ('vdl2', 'avlc'):
        d = d.get(part)
        if not isinstance(d, dict):
            return ''
    a, src = d.get('acars'), d.get('src')
    if isinstance(a, dict) and a.get('msg_text'):       # the same kind of message as acarsdec reads
        return read_acars(json.dumps({'flight': a.get('flight'), 'tail': str(a.get('reg') or '').lstrip('.'), 'text': a['msg_text']}))
    if isinstance(src, dict) and src.get('type') == 'Aircraft':
        return 'Aircraft %s: heard, without a message' % src.get('addr')
    return ''


# the ground stations of HFDL, from the list that comes with dumphfdl
STATIONS = {1: 'San Francisco, California', 2: 'Molokai, Hawaii', 3: 'Reykjavik, Iceland', 4: 'Riverhead, New York', 5: 'Auckland, New Zealand', 6: 'Hat Yai, Thailand',
            7: 'Shannon, Ireland', 8: 'Johannesburg, South Africa', 9: 'Barrow, Alaska', 10: 'Muan, South Korea', 11: 'Albrook, Panama', 13: 'Santa Cruz, Bolivia',
            14: 'Krasnoyarsk, Russia', 15: 'Al Muharraq, Bahrain', 16: 'Agana, Guam', 17: 'Canary Islands, Spain'}
LOGONS = {0x8f: 'asks for a connection', 0xbf: 'asks for a connection', 0x4f: 'asks to go on with its connection', 0x9f: 'is connected', 0x5f: 'is connected again',
          0x3f: 'ends its connection', 0x2f: 'was refused a connection'}


def _part(d: object, *keys: str) -> Any:
    """What is inside these parts of a message, or None."""
    for k in keys:
        d = d.get(k) if isinstance(d, dict) else None
    return d


def hfdl_station(at: object) -> str:
    return 'Ground station ' + STATIONS.get(_part(at, 'id'), 'number %s' % _part(at, 'id'))


def hfdl_position(d: object) -> str:
    lat, lon = _part(d, 'pos', 'lat'), _part(d, 'pos', 'lon')
    if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)) or abs(lat) > 90 or abs(lon) >= 180:      # 180: not known
        return ''
    return 'at %.3f, %.3f' % (lat, lon)


def read_hfdl(line: str) -> str:
    d = _object(line)
    if d is None:
        return _trouble(line)
    d = d.get('hfdl')
    if _part(d, 'spdu', 'src'):           # each ground station sends one every 32 seconds: a sign that the reception works
        return hfdl_station(_part(d, 'spdu', 'src')) + ': heard'
    link, data = _part(d, 'lpdu'), _part(d, 'lpdu', 'hfnpdu')
    a, icao, kind = _part(data, 'acars'), _part(link, 'ac_info', 'icao'), _part(link, 'type', 'id')
    if _part(a, 'msg_text'):              # the same kind of message as acarsdec reads
        return read_acars(json.dumps({'flight': a.get('flight'), 'tail': str(a.get('reg') or '').lstrip('.'), 'text': a['msg_text']}))
    place, flight = hfdl_position(data), str(_part(data, 'flight_id') or '').strip()
    if place:
        who = 'flight ' + flight if flight else 'Aircraft %s' % (_part(link, 'src', 'ac_info', 'icao') or 'without a flight number')
        return '%s: %s' % (who, place)
    return 'Aircraft %s: %s' % (icao, LOGONS[kind]) if icao and kind in LOGONS else ''


def read_aprs(line: str) -> str:
    m = re.match(r'\[\d+[^\]]*\] ([^>\s]+)>[^:]*:(.*)', line)
    if m:
        return '%s: %s' % (m[1], ''.join(c for c in m[2] if c.isprintable()).strip())
    return line.strip() if re.match(r'[NS] \d\d ', line) else ''     # the position, in degrees and minutes


def read_lora(line: str) -> str:
    d = _object(line)
    if d is None:
        return _trouble(line)
    try:
        raw = base64.b64decode(str(d['packet']), validate=True)
        db = float(d['snr_db'])
    except (KeyError, TypeError, ValueError, binascii.Error):
        return ''
    text = raw.removeprefix(b'<\xff\x01').decode('utf-8', 'replace').strip()      # the start of an APRS message
    if text and all(c.isprintable() and c != '\ufffd' for c in text):
        return 'Text, %.1f dB: %s' % (db, text)
    return 'Packet of %d bytes, %.1f dB: %s' % (len(raw), db, raw[:24].hex(' ')) if raw else ''


def _place(at: object) -> list[str]:
    try:
        return ['at %.5f, %.5f' % (at['lat'], at['lon'])]   # type: ignore[index]
    except (KeyError, TypeError):         # the beacon does not know it
        return []


def read_beacon(line: str) -> str:
    d = _object(line)
    if d is None:                         # it also prints technical lines about every failed try
        return line.strip() if line.startswith('ERROR') else ''
    if d.get('event') != 'frame':
        return {'rejected': 'A signal that could not be read', 'error': 'The receiver stopped'}.get(str(d.get('event')), '')
    test = any(d.get(k) for k in ('self_test', 'test_protocol', 'orbitography'))
    out = [str(d[k]) for k in ('country_name', 'beacon_type_name', 'protocol_name') if d.get(k)] + _place(d.get('position'))
    return '%s: %s' % ('TEST signal of a beacon' if test else 'Beacon', ', '.join(out) or 'no details')


URGENT = ('Routine', 'Safety', 'Urgency', 'Distress')
TO_SHIPS = {0x00: 'message to all ships', 0x04: 'warning for an area', 0x11: 'message about the service', 0x13: 'coastal warning', 0x14: 'distress alert',
            0x24: 'warning for an area', 0x31: 'warning or forecast for a sea region', 0x34: 'search and rescue', 0x44: 'search and rescue', 0x73: 'chart correction'}
OCEANS = ('Atlantic, west', 'Atlantic, east', 'Pacific', 'Indian Ocean')


def read_safety(line: str) -> str:
    d = _object(line)
    if d is None:
        return line.strip() if 'error' in line.lower() else ''
    if 'more' in d:
        return str(d['more'])
    if 'text' not in d:
        return safety_state(d)
    return '%s: %s, number %d%s\n%s' % (URGENT[d['urgent']], TO_SHIPS[d['kind']], d['number'], '' if d['whole'] else ', not complete', d['text'])


def safety_state(d: dict[str, Any]) -> str:
    if d.get('state') == 'signal':
        return 'Signal found, %d dB above the noise.' % d['db'] + (' That is weak: parts of messages can be missing.' if d['db'] < 6 else '')
    if d.get('state') == 'reading':
        here = 'Reading the satellite of this region: %s. ' % OCEANS[d['satellite']]
        return here + ('This is a channel for single ships, and those messages do not show. Check the frequency correction of your dongle.' if d['channel'] == 2 else 'Messages show here when they are sent.')
    return {'lost': 'The signal is gone. It goes on looking.',
            'none': 'No signal yet. It goes on looking. You need an aerial for 1.5 GHz with an amplifier, pointed at the satellite.'}.get(str(d.get('state')), '')


def read_voice(line: str) -> str:
    t = ' '.join(re.sub(r'\x1b\[[0-9;]*m', '', line).split())
    if 'no sync' in t or not any(w in t for w in ('Sync:', 'TGT', 'SRC', 'SLOT')):
        return _trouble(t)
    t = re.sub(r'^.*?Sync: [+-]?', '', t)
    return re.sub(r'\s*\|\s*VC\d*\*?.*$', '', t).strip(' |')       # the count of the voice parts, new in every line


def voice_reader() -> Callable[[str], str]:
    """In a range, DSD-FME says where it goes, and then what it hears there. So put the two together."""
    where = ''

    def read(line: str) -> str:
        nonlocal where
        if m := re.search(r'Tuning to (\d+) Hz', line):
            where = '%.10g MHz: ' % (int(m[1]) / 1e6)
            return ''
        text = read_voice(line)
        return where + text if text and not _trouble(text) else text
    return read


# what a Z-Wave message is about, by the number of its command class
HOME = {0x00: 'checks the connection', 0x01: 'sets up the network', 0x20: 'on or off', 0x25: 'switch', 0x26: 'dimmer or blinds', 0x30: 'sensor', 0x31: 'sensor', 0x32: 'energy meter',
        0x40: 'thermostat', 0x43: 'thermostat', 0x5b: 'button', 0x62: 'door lock', 0x70: 'settings', 0x71: 'alarm', 0x80: 'battery', 0x84: 'wakes up', 0x98: 'encrypted', 0x9f: 'encrypted'}
SWITCHES = (0x20, 0x25, 0x26)


def _whole_zwave(b: bytes) -> bytes:
    """The message without its check number, b'' when it is damaged. waving-z itself knows only the check of the slow devices.
    It also makes bytes out of noise, and about 1 in 256 of those passes that one. So the numbers in it must be possible too."""
    b = b[:b[7]] if 10 <= len(b) and 10 <= b[7] <= len(b) else b''
    if len(b) > 10 and not binascii.crc_hqx(b, 0x1d0f):       # the fast ones, such as 869.85 MHz
        return b[:-2]
    n = 0xff
    for x in b:
        n ^= x
    return b[:-1] if b and not n and 1 <= b[4] <= 232 and b[5] & 15 in (1, 2, 3) else b''


def _switched(said: bytes, dims: bool) -> str:
    """What a message to or from a switch says: 1 sets it, 2 asks for it and 3 is the answer. A plain switch is on with any number but 0."""
    if said[:1] == b'\x02':
        return ', asks how it is set'
    if len(said) < 2 or said[0] not in (1, 3) or 99 < said[1] < 255:
        return ''
    return ', %s %s' % ('set to' if said[0] == 1 else 'is', 'off' if not said[1] else '%d%%' % said[1] if dims and said[1] < 255 else 'on')


def _zwave_about(b: bytes) -> str:
    kind, body = b[5] & 15, b[9:]
    if kind == 3:
        return 'message received'
    if kind != 1 or b[5] & 128 or not body:      # several devices, or passed on by others: the message starts later, so its kind is not known
        return 'passed on by other devices' if b[5] & 128 else 'not known'
    return HOME.get(body[0], 'not known (kind %02X)' % body[0]) + (_switched(body[1:], body[0] != 0x25) if body[0] in SWITCHES else '')


def read_zwave(line: str) -> str:
    """waving-z prints the bytes of each message, and then a line of its own about them, which is of no use for the fast devices."""
    if not re.fullmatch(r'(?:[0-9a-f]{2} ?)+', line.strip()):
        return _trouble(line)
    b = _whole_zwave(bytes.fromhex(line))
    if not b:
        return ''
    to = 'several devices' if b[5] & 15 == 2 else 'all devices' if b[8] == 255 else 'device %d' % b[8]
    return 'Network %s, device %d to %s: %s' % (b[:4].hex().upper(), b[4], to, _zwave_about(b))


METER_UNITS = {'m3': 'm³', 'm3h': 'm³ per hour', 'kwh': 'kWh', 'kw': 'kW', 'c': '°C', 'mj': 'MJ', 'gj': 'GJ', 'w': 'W', 'v': 'V', 'a': 'A', 'bar': 'bar',
               'hca': 'units', 'rh': '% humidity', 'counter': ''}


def read_meter_text(line: str) -> str:
    m = re.search(r'no key to decrypt.* from id: (\w+)', line)
    if m:
        return 'Meter %s: heard, but its readings are encrypted. You can fill in its key under Configuration.' % m[1]
    m = re.search(r'decryption key.* from id: (\w+)', line)
    if m:
        return 'Meter %s: the key does not fit. Check it under Configuration, then start again.' % m[1]
    m = re.search(r'\(meter\) (.+?): meter detection could not find driver', line)
    return '%s: this kind of meter is not known. It cannot be read.' % m[1] if m else ''


def _meter_name(d: dict[str, Any]) -> str:
    if d['name'] != HEARD:
        return str(d['name'])
    return 'Meter %s' % d.get('id') + (' (%s)' % d['media'] if d.get('media') else '')


def read_meter(line: str) -> str:
    try:
        d = json.loads(line)
    except ValueError:
        return read_meter_text(line)
    if not isinstance(d, dict) or 'name' not in d:
        return ''
    out = []
    for k, v in d.items():
        name, _, unit = k.rpartition('_')
        if isinstance(v, (int, float)) and name and unit in METER_UNITS and k != 'rssi_dbm':
            out.append(('%s %s %s' % (name.replace('_', ' '), v, METER_UNITS[unit])).strip())
    if d.get('status') and d['status'] != 'OK':
        out.append('status ' + str(d['status']))
    return '%s: %s' % (_meter_name(d), ', '.join(out) or 'heard, but without a reading')


# who has a mast, by the number of its country and network: large networks in Europe and some of its railways. Another one shows its number
NETWORKS = {(country, int(n)): name for country, names in {
    202: '1 Cosmote, 4 OSE, 5 Vodafone, 10 Nova', 204: '4 Vodafone, 8 KPN, 10 KPN, 16 Odido, 20 Odido, 21 ProRail', 206: '1 Proximus, 2 Infrabel, 10 Orange, 20 Base',
    208: '1 Orange, 10 SFR, 15 Free, 20 Bouygues', 214: '1 Vodafone, 3 Orange, 4 Yoigo, 7 Movistar', 216: '1 Yettel, 30 Telekom, 70 One', 219: '1 Telekom, 2 Telemach, 10 A1',
    222: '1 TIM, 10 Vodafone, 30 RFI, 50 Iliad, 88 WindTre', 226: '1 Vodafone, 3 Telekom, 5 Digi, 10 Orange', 228: '1 Swisscom, 2 Sunrise, 3 Salt, 6 SBB',
    230: '1 T-Mobile, 2 O2, 3 Vodafone, 98 SZ', 231: '1 Orange, 2 Telekom, 3 4ka, 6 O2, 99 ZSR', 232: '1 A1, 3 Magenta, 5 Drei, 91 OBB',
    234: '10 O2, 12 Network Rail, 13 Network Rail, 15 Vodafone, 20 Three, 30 EE', 238: '1 TDC, 2 Telenor, 6 3, 20 Telia, 23 Banedanmark', 240: '1 Telia, 2 3, 7 Tele2, 8 Telenor, 21 Trafikverket',
    242: '1 Telenor, 2 Telia, 14 Ice, 20 Bane NOR, 21 Bane NOR', 244: '5 Elisa, 12 DNA, 91 Telia', 246: '1 Telia, 2 Bite, 3 Tele2, 5 LTG', 247: '1 LMT, 2 Tele2, 5 Bite', 248: '1 Telia, 2 Elisa, 3 Tele2',
    260: '1 Plus, 2 T-Mobile, 3 Orange, 6 Play, 35 PKP', 262: '1 Telekom, 2 Vodafone, 3 O2, 7 O2, 10 DB', 268: '1 Vodafone, 3 NOS, 6 MEO', 270: '1 Post, 77 Tango, 99 Orange',
    272: '1 Vodafone, 2 Three, 3 Eir', 284: '1 A1, 3 Vivacom, 5 Yettel', 293: '10 SZ, 40 A1, 41 Telekom, 70 Telemach'}.items() for n, name in (x.split(' ', 1) for x in names.split(', '))}
WIDTHS = {6: '1.4', 15: '3', 25: '5', 50: '10', 75: '15', 100: '20'}      # of a 4G mast: blocks, and the same in MHz


def read_mast(line: str) -> str:
    d = _object(line)
    if d is None:
        return line.strip() if 'error' in line.lower() else ''
    if 'round' in d:
        return mast_round(d)
    if d.get('kind') == '4G':
        return '4G mast, cell %d: %g MHz, %s MHz wide, strength %d dB' % (d['cell'], d['mhz'], WIDTHS.get(d['blocks'], '?'), d['strength'])
    if d.get('kind') != '2G':
        return ''
    who = NETWORKS.get((d['country'], d['network']), 'network %d-%02d' % (d['country'], d['network']))
    return '%s mast of %s: %.1f MHz, cell %d, area %d, strength %d dB' % ('Railway' if d['mhz'] < 925 else '2G', who, d['mhz'], d['cell'], d['area'], d['strength'])


def mast_round(d: dict[str, Any]) -> str:
    """What the tool says after each round that differs from the one before."""
    if not d['round']:
        return 'No masts heard in this round. It goes on searching.' + (
            '' if d['kind'] == '4g' else ' If you expected some, first choose a 4G band: that shows if the frequency correction of your dongle is right.')
    out = '%s heard in this round.' % ('1 mast' if d['round'] == 1 else '%d masts' % d['round'])
    if 'ppm' in d:
        fits = abs(d['ppm'] - d['set']) < 2
        out += ' The frequency correction of your dongle is right.' if fits else ' Your dongle is off by %d ppm. Fill in %d at Frequency correction in Settings.' % (d['ppm'], d['ppm'])
    return out


def sigfox_text(d: dict[str, Any]) -> str:
    """What a Sigfox device sent: the codes as they came, because every maker uses a format of its own."""
    return 'One bit: %d' % d['bit'] if 'bit' in d else d['data'] or 'Empty'


def read_sigfox(line: str) -> str:
    d = _object(line)
    if d is None:
        return _trouble(line)
    if 'device' not in d:
        return ''
    return 'Device %s, number %d: %s, on %.3f MHz, %d dB' % (d['device'], d['number'], sigfox_text(d), d['mhz'], d['strength'])


def sigfox_result(line: str, where: str) -> Result | None:
    d = _object(line)
    if not d or 'device' not in d:
        return None
    return Result((Cell('Device', d['device']), Cell('Message', sigfox_text(d), 'Number %d' % d['number']), Cell('Frequency', '%.3f MHz' % d['mhz'])),
                  (('Strength', '%d dB above the noise' % d['strength']), ('Asks for an answer', 'Yes' if d['asks'] else 'No')))


SCANNED = {'voice': 'voice, {db} dB', 'heard': 'the voice stopped after {seconds} seconds', 'short': 'a short call, about 1 second', 'lock': 'frequency locked',
           'free': 'lock off, scanning on', 'next': 'next. It comes back in the scan', 'skip': 'skipped, out of the scan'}


def read_scanner(line: str) -> str:
    """What stays in the log. The page gets the rest at once, see Air."""
    d = _object(line) if not line.startswith('{"sound"') else {}
    if d is None:
        return line.strip()
    if 'dull' in d:
        return '%.10g MHz: %s. It goes on' % (d['dull'], 'the voice stopped, but the signal stays' if d['had'] else 'a signal without a voice')
    for k, text in SCANNED.items():
        if k in d:
            return '%.10g MHz: %s' % (d[k], text.format(db=d.get('db'), seconds=max(1, round(d.get('seconds', 0)))))
    return ''


def read_channels(line: str) -> str:
    """What stays in the log. The page gets the sound and who talks at once, see Air."""
    d = _object(line) if not line.startswith('{"sound"') else {}
    if d is None:
        return line.strip()
    if 'call' in d:
        return '%s: call started' % d['call']
    if 'ended' in d:
        n = max(1, round(d['seconds']))
        return '%s: call of %d second%s%s' % (d['ended'], n, 's' * (n > 1), ', saved' if d['saved'] else ', not saved' if d['record'] else '')
    return ''


def read_sonde(line: str) -> str:
    m = re.match(r'\S+ \S+ (INFO|WARNING|ERROR|CRITICAL):(.*)', line)
    if not m:
        return ''
    text = m[2].split(' - ')[-1].strip()
    if m[1] in ('ERROR', 'CRITICAL'):
        return text
    seen = re.search(r'Detected new (\S+) sonde on ([\d.]+) MHz', text)
    if seen:
        return 'Weather balloon found: type %s on %s MHz' % (seen[1], seen[2])
    return {'Running frequency scan.': 'Searching from 400.05 to 406 MHz', 'RX Timed out.': 'The signal of the balloon is gone'}.get(text, '')


DATA, NO_DATA, NOISE = 'Receiving picture data', 'No picture data now', 'Signal to noise: '
SATDUMP = re.compile(r'(?:\x1b\[[\d;]*m)*\[[^\]]*\] *(?:\x1b\[[\d;]*m)*\((\w)\) (.*?)(?:\x1b\[[\d;]*m)*\s*')


def read_satellite(line: str) -> str:
    """How the reception goes. SatDump tells much more, but of no use to a reader."""
    m = SATDUMP.fullmatch(line)
    if not m:
        return ''
    kind, text = m.groups()
    if kind == 'E':
        if 'TLE' in text:                # also in the line for each picture that it skips then
            return 'The orbits of the satellites could not be updated. Some extra pictures need them.' if 'updating' in text else ''
        if re.match('CPU Does|Error loading', text):     # parts for other receivers, which it can do without
            return ''
        return 'No dongle found.' if text.startswith('Could not find a handler') else text
    strength = re.search(r'SNR : (-?[\d.]+)dB', text)
    if strength:
        return NOISE + '%.0f dB' % float(strength[1])
    if 'Deframer : ' in text:            # some kinds also count the frames
        return DATA if re.search(r'Deframer : SYNCED\b', text) else NO_DATA
    if text.startswith('Name  : '):
        return 'Satellite: ' + text[8:]
    return 'Making the pictures' if text.startswith('Writing images') else ''


FM = range(103, 120)                 # the satellites of the second generation, which are called FM103 to FM119. SatDump adds 70 to the number that a satellite sends, which is right only for these


def _orbcomm_said(line: str) -> tuple[str, str, str, str] | None:
    """The satellite, what it is above, its height and its channels. None: this is something else."""
    d = _object(line)
    if not d or 'satellite' not in d:
        return None
    n, lat, lon = d['satellite'], d['lat'], d['lon']
    where = '%.1f° %s, %.1f° %s' % (abs(lat), 'N' if lat >= 0 else 'S', abs(lon), 'E' if lon >= 0 else 'W')
    return 'FM%d' % n if n in FM else 'number %d' % (n - 70), where, '%d km high' % d['km'], ' and '.join('%.10g' % x for x in d['mhz']) + ' MHz'


def read_orbcomm(line: str) -> str:
    said = _orbcomm_said(line)
    if said:
        return 'Satellite %s: above %s, %s, heard on %s' % said
    return read_satellite(line) if SATDUMP.fullmatch(line) else line.strip()


def orbcomm_result(line: str, where: str) -> Result | None:
    said = _orbcomm_said(line)
    return Result((Cell('Satellite', first_up(said[0])), Cell('Above', said[1], said[2]), Cell('Heard on', said[3]))) if said else None


def read_inmarsat(line: str) -> str:
    d = _object(line)
    if d is None:
        return read_satellite(line) if SATDUMP.fullmatch(line) else _trouble(line)
    if 'strength' in d:
        if d['strength'] is None:
            return 'No signal yet. Aim the aerial at the satellite. This looks again every few seconds.'
        return 'Signal found, %.0f dB, %d Hz from where it should be' % (d['strength'], d['off'])
    return ': '.join(x for x in (str(d.get('aircraft') or d.get('priority') or ''), ' '.join(str(d.get('text', '')).split())) if x)


TONES = {'Distress': 'fire', 'Urgency': 'care'}


def ship_result(line: str, where: str) -> Result | None:
    d = _object(line)
    if not d or 'priority' not in d:
        return None
    text, service, level = (str(d.get(k, '')) for k in ('text', 'service', 'priority'))
    about = service.partition(', ')[2] or service
    return Result((Cell('Urgency', level, tone=TONES.get(level, '')), Cell('About', about), Cell('Message', ' '.join(text.split()))), (('As received', text[:4000]),))


def aero_result(line: str, where: str) -> Result | None:
    d = _object(line)
    return acars_result(json.dumps({**d, 'tail': d.get('aircraft')}), where) if d and 'aircraft' in d else None


CUBESAT_BYTES = re.compile(r"""(.*?)(b(?:'.*'|".*"))(?: \(total \d+\))?""")


def _bytes(text: str) -> str:
    """b'..' as text when it is text, else as numbers, with the text that is in them."""
    try:
        plain = text[2:-1].encode('ascii').decode('unicode_escape')      # one character for each byte
    except ValueError:
        return text
    if re.fullmatch(r'[ -~]*[\r\n\0]*', plain):
        return plain.rstrip('\r\n\0')
    words = '   as text: ' + re.sub('[^ -~]', '.', plain) if re.search('[ -~]{6}', plain) else ''
    return ' '.join('%02x' % ord(x) for x in plain) + words


def read_cubesat(line: str) -> str:
    """One line of what gr_satellites prints. It gives a packet as a list of names and values, or as numbers when it does not know the content."""
    line = line.rstrip()
    m = re.fullmatch(r'-> Packet from (.*)|\(\(transmitter \. (.*)\)\)', line)
    if m:
        return 'Packet received: ' + (m[1] or m[2])
    if re.search(r' :(?:warning|info|debug): |^Warning: unknown arguments|^\*+(?: VERBOSE PDU.*)?$|^pdu vector contents|^ *(?:List)?Container: *$|^ *(?:ch|extension|reserved) = ', line):
        return ''
    m = re.fullmatch(r'pdu length = +(\d+) bytes', line)
    if m:
        return '%s bytes, as numbers and as text:' % m[1]
    m = re.fullmatch(r'([0-9a-f]{4}): ((?:[0-9a-f]{2} ?)+)', line)
    if m:
        return '%s  %-47s  %s' % (m[1], m[2].strip(), ''.join(chr(x) if 32 <= x < 127 else '.' for x in bytes.fromhex(m[2])))
    line = re.sub(r" = (?:List)?Container: *$", ':', line)
    line = re.sub(r"u'(.*)' \(total \d+\)$", r'\1', line)
    m = CUBESAT_BYTES.fullmatch(line)
    return m[1] + _bytes(m[2]) if m else line


NAV_MESSAGE = re.compile(r'(?:New )?(GPS|Galileo) .*from satellite \w+ PRN (\w+).* with CN0=([\d.e+]+) dB-Hz')
POSITION = re.compile(r'Position at .* using (\d+) observations is Lat = (-?[\d.]+) \[deg\], Long = (-?[\d.]+) \[deg\], Height = (-?[\d.]+) \[m\]')
UNHEALTHY = re.compile(r'Satellite (GPS|Galileo) PRN (\w+).* not used for navigation')

GNSS_SAYS = (('First position fix', 'Position found. It shows once a minute'), ('Wrong rtlsdr device', 'No dongle found.'),
             ('Current receiver time: 3 min 0 s', 'Listening for 3 minutes now. Still no satellites? Then the aerial may not see the sky, or an active aerial gets no power.'))


PLACED = 'Position: '                     # how a line with the place of the aerial starts. The page looks for it too


def read_gnss(line: str) -> str:
    """Only satellites that sent a message that came in whole. It also starts to follow many that are not there."""
    line = re.sub(r'\x1b\[[\d;]*m', '', line).strip()
    lost = re.match('O+(?!smo)', line)          # the driver prints an O, without a new line, for each part that came too fast
    return gnss_line(line[lost.end():] if lost else line) or ('The computer is too slow: a part of the signal was lost.' if lost else '')


def gnss_line(line: str) -> str:
    if m := NAV_MESSAGE.fullmatch(line):
        return '%s satellite %s: heard, %s signal' % (m[1], m[2], strength(float(m[3])))
    if m := POSITION.fullmatch(line):
        return PLACED + '%s, %s, height %.0f m, with %s satellites' % (m[2], m[3], float(m[4]), m[1])
    if m := UNHEALTHY.fullmatch(line):
        return '%s satellite %s: says that it is out of use, so it does not count' % (m[1], m[2])
    return next((text for start, text in GNSS_SAYS if line.startswith(start)), '') or _trouble(line)


def strength(db: float) -> str:
    return 'strong' if db >= 43 else 'good' if db >= 36 else 'weak'


def read_gnss_discreet(line: str) -> str:
    """The same, without where you are."""
    text = read_gnss(line)
    if text.startswith(PLACED):
        return 'Position known,' + text.rpartition(',')[2]
    if text.startswith('Position found'):
        return 'Position found. It stays hidden, until you choose Show it at Your position'
    return '' if re.search('Lat|Long', line) else text           # a broken line can still hold it


def watch_sondes(tmp: Path) -> list[tuple[str, str]]:
    """The last position of each balloon, from the file that the tracker keeps for it."""
    out = []
    for f in (tmp / 'log').glob('*_sonde.log'):
        # time, number, frame, latitude, longitude, height, climb, speed, direction, temperature, humidity, pressure, type, MHz
        x = f.read_text(errors='replace').rstrip('\n').split('\n')[-1].split(',')
        if len(x) < 14 or x[1] == 'serial':
            continue
        climb, temp = float(x[6]), float(x[9])
        out.append((x[1], '%s: %s m high, %s at %.0f m/s, %.0f km/h%s' % (
            x[1], '{:,.0f}'.format(float(x[5])), 'rising' if climb >= 0 else 'falling', abs(climb), float(x[7]) * 3.6,
            ', %.0f °C' % temp if temp > -273 else '')))
    return out


def watch_aircraft(tmp: Path) -> list[tuple[str, str]]:
    return read_aircraft((tmp / 'aircraft.json').read_text())


def read_aircraft(text: str) -> list[tuple[str, str]]:
    """dump1090's list of aircraft: (key, line), only those with a flight number or a height."""
    out = []
    for a in json.loads(text).get('aircraft', []):
        name, height, speed = str(a.get('flight') or '').strip(), a.get('alt_baro'), a.get('gs')
        if not name and not isinstance(height, (int, float)):
            continue
        s = [name or 'Aircraft ' + str(a.get('hex'))]
        if isinstance(height, (int, float)):
            s.append('{:,.0f} m high'.format(height * .3048))
        elif height == 'ground':
            s.append('on the ground')
        if isinstance(speed, (int, float)):
            s.append('%.0f km/h' % (speed * 1.852))
        out.append((str(a.get('hex')), ', '.join(s)))
    return out


EMERGENCIES = {'general': 'emergency', 'medical': 'medical emergency', 'nordo': 'radio failure', 'unlawful': 'unlawful interference', 'downed': 'aircraft down'}
CALLED: dict[str, str] = {}         # the names of aircraft on 978 MHz. They send it only now and then
UAT_KINDS = {'vehicle': 'Vehicle', 'fixed_beacon': 'Beacon'}


def read_uat(line: str) -> str:
    """A line of dump978: JSON for an aircraft, or a raw message. A raw one with a + comes from a station on the ground."""
    d = _object(line)
    if d is None:
        if line.startswith('+'):
            return 'A station on the ground sends weather and traffic. This tool does not show what is in it.'
        return line.strip() if re.search('error|exception', line, re.I) else ''
    name, where = uat_name(d), uat_where(d)
    if 'address' not in d or not (name or where):
        return ''
    out = ['%s (%s)' % (name, d['address']) if name else '%s %s' % (UAT_KINDS.get(str(d.get('address_qualifier')), 'Aircraft'), d['address']), where]
    if isinstance(d.get('ground_speed'), (int, float)):
        out.append('%.0f km/h' % (d['ground_speed'] * 1.852))
    out.append(EMERGENCIES.get(str(d.get('emergency')), ''))
    return ', '.join(filter(None, out))


def uat_name(d: dict[str, Any]) -> str:
    """Also when it came with an earlier message."""
    who, name = str(d.get('address')), str(d.get('callsign') or '').strip()
    if len(CALLED) > 5000:
        CALLED.clear()
    if name:
        CALLED[who] = name
    return CALLED.get(who, '')


def uat_where(d: dict[str, Any]) -> str:
    height = d.get('pressure_altitude', d.get('geometric_altitude'))
    if d.get('airground_state') == 'ground':
        return 'on the ground'
    return '{:,.0f} m high'.format(height * .3048) if isinstance(height, (int, float)) else ''


def uat_about(line: str) -> str:
    """An aircraft tells where it is every second. An emergency is news at once."""
    d = _object(line)
    return line[:1] if d is None else '%s %s' % (d.get('address'), EMERGENCIES.get(str(d.get('emergency')), ''))


def read_radar(line: str) -> str:
    """What radar.py tells."""
    d = _object(line)
    if d is None:
        return line.strip() if 'error' in line.lower() else ''
    if 'step' in d:
        return RADAR_STEPS[d['step']].format(**d)
    if 'aircraft' in d:
        return 'Aircraft %s is asked by radar' % str(d['aircraft']).lower()
    if 'modes' not in d:
        return ''
    if not d['modes']:
        return 'No radar heard. It goes on listening.'
    kinds = [text % '{:,}'.format(d['modes'][k]) for k, text in RADAR_KINDS if d['modes'].get(k)]
    who = '. Number of the radar: ' + ', '.join(d['radars']) if d['radars'] else ''
    return 'Radar heard: {:,} questions in {} seconds ({}){}'.format(sum(d['modes'].values()), d['seconds'], '; '.join(kinds), who)


RADAR_STEPS = {'record': 'Recording {seconds} seconds of radar, to learn from', 'learn': 'Learning from the recording', 'ready': 'Ready. From now on it also shows which aircraft are asked.',
               'broken': 'The learning did not work, so it only counts: {why}',
               'weak': 'It did not hear a radar well enough to learn from, so it only counts. Try another place for the aerial, or another gain, and start again.'}
RADAR_KINDS = (('s', '%s Mode S, to single aircraft or for their address'), ('a', '%s Mode A, for the code'), ('c', '%s Mode C, for the height'))


def _hz(f: list[int]) -> tuple[str, ...]:
    return tuple(map(str, f))


def _mhz(f: list[int]) -> tuple[str, ...]:
    return tuple('%.3f' % (x / 1e6) for x in f)


def _flag(f: list[int]) -> tuple[str, ...]:
    return ('-f', str(f[0]))


# the channels of VOR beacons. Below 112 MHz they share the band with landing beams, which have the odd tenths
NAVIGATION = tuple(x / 100 for x in range(10800, 11800, 5) if x >= 11200 or x // 10 % 2 == 0)


def _sensor_hz(f: list[int]) -> tuple[str, ...]:
    return ('-f', str(f[0]), *(('-s', '1024k') if f[0] > 800e6 else ()))      # as in the choices of the list: sensors up there use a wider signal


def _band(name: str, khz: str) -> tuple[str, tuple[str, ...]]:
    f = tuple(khz.split())
    return '%g to %g MHz%s' % (int(f[0]) / 1000, int(f[-1]) / 1000, name), f


# the channels of the ground stations, in groups that the dongle hears at the same time. The first is the one to start with
HFDL = (_band(', day and night', '8825 8834 8843 8885 8886 8894 8912 8921 8927 8936 8939 8942 8948 8957 8977'),
        _band(', mostly at night', '2941 2944 2986 2992 2998 3007 3016'), _band(', mostly at night', '4654 4660 4681 4687'),
        _band(', mostly at night', '5502 5508 5514 5529 5538 5544 5547 5583 5589 5622 5652 5655'),
        _band(', mostly at night', '6529 6532 6535 6559 6565 6589 6596 6619 6628 6646 6652 6661 6712'),
        _band(', day and night', '10027 10030 10060 10063 10066 10081 10084 10087 10093'), _band(', mostly by day', '11306 11312 11318 11321 11327 11348 11354 11384 11387'),
        _band(', mostly by day', '13264 13270 13276 13303 13312 13315 13321 13324 13342 13351'), _band(', mostly by day', '17901 17912 17916 17919 17922 17928 17934 17958 17967 17985'),
        _band(', mostly by day', '21928 21931 21934 21937 21949 21955 21982 21990 21997'))
AUTO = 'Automatic is the standard setting of its makers.'
# channels of the aircraft messages for each satellite, by speed, and where the satellite is. From the list of a listener
# (thebaldgeek.github.io/L-Band.html). They change now and then, so a frequency of your own is possible
AERO = (('98° W', {'10500': (1546.005, 1546.02, 1546.0625, 1546.0775),
                   '1200': (1545.075,),
                   '600': (1545.05, 1545.06, 1545.065, 1545.08, 1545.085, 1545.09, 1545.1, 1545.17, 1545.175)}),
        ('54° W', {'10500': (1546.055, 1546.07),
                   '600': (1545.025, 1545.03, 1545.035, 1545.04)}),
        ('25° E', {'10500': (1546.0125, 1546.0275),
                   '1200': (1545.125,),
                   '600': (1545.12, 1545.13)}),
        ('83° E', {'10500': (1546.0361, 1546.086, 1546.1012, 1546.1167),
                   '600': (1545.0768, 1545.0817, 1545.0868, 1545.1564, 1545.1615, 1545.1819)}),
        ('143.5° E', {'10500': (1546.005, 1546.035, 1546.055, 1546.07, 1546.085),
                      '1200': (1545.07,),
                      '600': (1545.025, 1545.03, 1545.035, 1545.04, 1545.045, 1545.055, 1545.095, 1545.135, 1545.14, 1545.145, 1545.15, 1545.155, 1545.18, 1545.21)}))


def _own_aero(f: list[int]) -> tuple[str, ...]:
    near = min((abs(mhz * 1e6 - f[0]), speed) for _, all_ in AERO for speed, channels in all_.items() for mhz in channels)
    return str(f[0]), SPEEDS[near[1] if near[0] < 1000 else '600' if f[0] < 1546000000 else '10500'], 'own'


SATELLITES = (
    Output('Weather pictures', (
        ('137.9 MHz, Meteor', ('137900000', '1024000')), ('137.1 MHz, Meteor', ('137100000', '1024000')),
        ('1700 MHz, Meteor, sharper, with a dish', ('1700000000', '2400000', 'meteor_hrpt')), ('1701.3 MHz, MetOp, sharper, with a dish', ('1701300000', '2560000', 'metop_ahrpt')),
        ('1694.1 MHz, GOES, all day, with a dish', ('1694100000', '2400000', 'goes_hrit')), ('1691 MHz, Elektro-L, all day, with a dish', ('1691000000', '1024000', 'elektro_lrit'))),
           ((137.04, 137.16), (137.84, 137.96), (1690.8, 1691.2), (1693.5, 1694.7), (1698.8, 1702.6)), _satellites, read_satellite, options=(PASSES, SIGNAL, GAPS), finish=900),
    Output('Orbcomm satellite positions', (('137.2 to 137.8 MHz, all channels', ('137500000',)),), ((137.2, 137.8),), _orbcomm, read_orbcomm, orbcomm_result),
    Output('Safety messages for ships (Inmarsat-C)', (
        ('1537.7 MHz, western Atlantic, satellite at 98° W', ('1537700000', 'inmarsat_std_c')), ('1541.45 MHz, eastern Atlantic, satellite at 54° W', ('1541450000', 'inmarsat_std_c')),
        ('1537.1 MHz, Indian Ocean, satellite at 25° E', ('1537100000', 'inmarsat_std_c')), ('1541.45 MHz, Pacific, satellite at 143.5° E', ('1541450000', 'inmarsat_std_c'))),
           ((1537, 1542),), _inmarsat, read_inmarsat, ship_result),
    Output('Messages for aircraft (Inmarsat Aero)', tuple(('%.10g MHz, %s bit/s, satellite at %s' % (mhz, speed, place), ('%.0f' % (mhz * 1e6), SPEEDS[speed])) for place, all_ in AERO for speed, channels in all_.items() for mhz in channels),
           ((1545, 1547),), _aero, read_inmarsat, aero_result, (SPEED,), Own(_own_aero, 2.5)),
)

MOST_VOICE, STEP = 200, 6250                          # DSD-FME takes at most 200 channels. Hz between two that it tries: it hears nothing that is 6.25 kHz beside it


def _sweep(f: list[int]) -> tuple[str, ...]:
    """One frequency, or all channels from the first to the second."""
    return tuple(map(str, sorted({*range(f[0], f[-1], STEP), f[-1]})))


def _set(name: str, text: str) -> tuple[str, tuple[str, ...]]:
    """Some channels in turn, as one choice of the list."""
    f = [round(float(x) * 1e6) for x in text.split()]
    return '%s, %.10g to %.10g MHz' % (name, min(f) / 1e6, max(f) / 1e6), tuple(map(str, f))


def _each(rows: str) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """One choice for each channel: '145.375 calling; 145.51 calling'."""
    split = [x.strip().partition(' ') for x in rows.split(';')]
    return tuple(('%s MHz%s' % (f, ', ' + name if name else ''), (str(round(float(f) * 1e6)),)) for f, _, name in split)


def _parts(*bands: tuple[int, int]) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """A band in ranges of 1 MHz: more channels do not fit in one search."""
    return tuple(('%d to %d MHz' % (x, x + 1), _sweep([x * 10**6, (x + 1) * 10**6])) for lo, hi in bands for x in range(lo, hi))


def _voices(label: str, freqs: tuple[tuple[str, tuple[str, ...]], ...], spots: tuple[tuple[float, float], ...], ranges: tuple[tuple[float, float], ...], kind: str = '') -> Output:
    hint = 'In a range, it tries a channel every 6.25 kHz, for about a second each: 1 MHz takes almost 3 minutes. A signal that never stops keeps it there.'
    return Output(label, freqs, spots, _voice, read_voice, options=(VOICE,), own=Own(_sweep, 12.5, hint=hint, ranges=ranges, sweep=1.2), suits=(('kind', kind),) if kind else ())


PMR = tuple('%.5f' % (446.00625 + i * .0125) for i in range(16))
ABOARD = tuple('%.10g' % (x + i * .0125) for x in (457.525, 467.525) for i in range(5))                          # ITU-R M.1174-4
RAILWAY = ('159.81', '159.93', '160.05', *('%.10g' % (160.185 + i * .015) for i in range(93)))                   # channel 2 to 97
HAM2 = '145.375 calling, Europe, Africa and Middle East; 144.6125 calling, United Kingdom; 145.51 calling (DMR), Americas; 145.79 calling (DMR), Americas; ' \
       '144.675 calling, New Zealand; 144.8 calling, Australia; 145.3 calling, Japan'
HAM70 = '433.45 calling, Europe, Africa and Middle East; 438.6125 calling, United Kingdom; 441 calling (DMR), Americas; 446.5 calling (DMR), Americas; 446.075 calling (DMR), Americas; ' \
        '432.8 calling, New Zealand; 433.3 calling, Japan; 439.2 calling, Australia'
SAFETY = '769.24375 769.14375 769.64375 770.14375 770.64375 769.74375 770.24375 770.99375 770.89375 770.39375 770.49375 769.89375 769.99375 769.39375 769.49375 770.74375 ' \
         '773.25625 773.10625 773.60625 774.10625 774.60625 773.75625 774.25625 774.85625 774.50625 774.00625 774.35625 773.50625 773.85625 773.00625 773.35625 774.75625'   # the 700 MHz part of NIFOG


def _only(rows: str) -> str:
    """The frequencies of such a list, without the names."""
    return ' '.join(x.split()[0] for x in rows.split(';'))


# The signals of the index that can hold digital voice, under the same names. In the spots, no two overlap: a signal on a scan belongs to one of them.
# They leave out 862 to 869 MHz, where most signals outside the Americas are of small devices. You can still choose it
VOICES = (
    _voices('Amateur 70 cm', (*_each(HAM70), _set('All calling channels', _only(HAM70)), *_parts((430, 440))), ((430, 433.05), (433.29, 433.31), (433.44, 433.46), (434.79, 440)), ((420, 450),)),
    _voices('Walkie-talkies (PMR446)', (_set('All 16 channels', ' '.join(PMR)), *_each('; '.join(PMR))), ((446, 446.2),), ((446, 446.2),), 'dmr'),
    _voices('Amateur 2 m', (*_each(HAM2), _set('All calling channels', _only(HAM2)), *_parts((144, 148))), ((144, 146),), ((144, 148),)),
    _voices('Radios on board ships', (_set('All 10 channels', ' '.join(ABOARD)), *_each('; '.join(ABOARD))), ((457.51, 457.59), (467.51, 467.59)), ((457.5, 457.6), (467.5, 467.6)), 'dmr'),
    _voices('Land mobile, 2 m band', (*_parts((146, 156), (162, 174)),
                                      _set('Company channels, North America', '151.505 151.5125 151.625 151.7 151.76 154.5275 158.4 158.4075'),
                                      _set('Light licence, United Kingdom', '164.05 164.0625 169.0875 169.3125 173.05 173.0625 173.0875'),
                                      _set('Freenet, Germany', '149.025 149.0375 149.05 149.0875 149.1 149.1125')),
            ((146, 159.8), (161.57, 161.9), (162.1, 169.4), (169.8, 174)), ((146, 174),)),
    _voices('Land mobile, 70 cm band', (*_parts((406, 430), (440, 446), (446, 470)),
                                        _set('Company channels, North America', '464.5 464.55 469.5 469.55 467.85 467.875 467.9 467.925'),
                                        _set('Light licence, United Kingdom', '449.3125 449.4 449.475')),
            ((406.1, 430), (440, 446), (446.2, 457.51), (457.59, 465.9), (466.3, 467.51), (467.59, 470)), ((406, 430), (440, 470))),
    _voices('Military and land mobile, 138 to 144 MHz', _parts((138, 144)), ((138, 144),), ((137, 144),)),
    _voices('Railway radio, North America', (_set('All 96 channels', ' '.join(RAILWAY)), *_each('; '.join('%s channel %d' % (f, i) for i, f in enumerate(RAILWAY, 2)))),
            ((159.8, 161.57),), ((159.8, 161.57),), 'nxdn48'),
    _voices('Emergency services and companies, 700 to 900 MHz', (_set('All national channels, United States', SAFETY), *_each('769.24375 calling; 773.25625 second calling'),
                                                                 *_parts((769, 775), (851, 869), (935, 941))), ((769, 775), (851, 862), (935, 941)), ((764, 776), (851, 869), (935, 941))),
    _voices('Another frequency', _parts((380, 400)), (), ((136, 174), (380, 470), (764, 776), (851, 869), (935, 941))))


def joined(bands: list[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    """Bands that touch become one."""
    out = bands[:1]
    for lo, hi in bands[1:]:
        out[-1:] = [(out[-1][0], hi)] if lo <= out[-1][1] else [out[-1], (lo, hi)]
    return tuple(out)


def voice_moved(mine: dict[str, Any]) -> None:
    """Settings from before there were signal types: then the list had 433.45 MHz and the 16 channels of walkie-talkies."""
    labels, n, mhz = [f for o in VOICES for f, _ in o.freqs], mine.get('freq', 0), mine.get('mhz')
    if mhz:
        at = next((i for i, o in enumerate(VOICES) if o.own and any(lo <= mhz[0] <= hi for lo, hi in (o.spots or o.own.ranges))), 0)
        mine['freq'] = sum(len(o.freqs) for o in VOICES[:at])
    elif isinstance(n, int) and 1 <= n <= len(PMR):
        mine['freq'] = labels.index(PMR[n - 1] + ' MHz')
    mine['types'] = True              # an older version drops this when it saves, so going back and forth works too


TOOLS = {t.id: t for t in (
    Tool('webrx', 'Live receiver', 'OpenWebRX+', 'Listen live and see the signals move.', 'openwebrx', (), ()),
    Tool('rtl433', 'Sensors and remotes', 'rtl_433', 'Reads weather sensors, doorbells and other small devices.', 'rtl433', (
        ('433.92 MHz', ('-f', '433.92M')), ('868.3 MHz', ('-f', '868.3M', '-s', '1024k')),
        ('433.92 and 868.3 MHz, in turn', ('-f', '433.92M', '-f', '868.3M', '-H', '60', '-s', '1024k')),
        ('315 MHz, North America and Japan', ('-f', '315M')), ('345 MHz, North America', ('-f', '345M')), ('915 MHz, North America', ('-f', '915M', '-s', '1024k'))), ('rtl_433',), _rtl433, read_sensor,
         group='Sensors and meters', spots=((314.8, 315.2), (319.3, 319.7), (344.8, 345.2), (433.05, 434.79), (867.8, 868.8), (902, 928)), own=Own(_sensor_hz, 100), options=(DETECT,), result=sensor_result,
         advice=(('gain', 'auto', AUTO + ' A user of long standing found a fixed gain worse.'), ('detect', 'adapt', 'Users advise this when messages are missed.'))),
    Tool('aircraft', 'Aircraft', 'dump1090', 'Lists the aircraft near you, with height and speed.', 'dump1090', (
        ('1090 MHz', ()),), ('dump1090-fa',), _dump1090, watch=watch_aircraft, group='Aircraft', spots=((1088, 1092),),
         options=(ADAPT,), advice=(('adapt', 'on', 'Its makers turn this on in their own package. It sets the gain so that the noise stays low.'),)),
    Tool('uat', 'Small aircraft', 'dump978', 'Lists small aircraft near you that use 978 MHz (UAT), with height and speed. This is in use in North America.', 'dump978', (
        ('978 MHz', ()),), ('dump978-fa', 'rtl_sdr'), _uat, read_uat, group='Aircraft', spots=((977, 979),), power=False, once=True, about=uat_about),
    Tool('radar', 'Questions of radar', 'dump1030', 'Hears the radar on the ground that asks aircraft who they are, and counts its questions. The answers of the aircraft are on 1090 MHz.', 'dump1030', (
        ('1030 MHz', ()),), ('dump1030', 'dump1030-learn', 'rtl_sdr'), _radar, read_radar, group='Aircraft', spots=((1029, 1031),), power=False, options=(NAMES,)),
    Tool('ships', 'Ships', 'AIS-catcher', 'Shows ships and barges near you, with a map.', 'ais-catcher', (
        ('161.975 and 162.025 MHz', ()),), ('AIS-catcher',), _ais, read_ship, 8100, group='Ships and emergency beacons',
         spots=((161.95, 162.05),), options=(AGC, WIDTH), advice=tuple((k, v, 'Its makers advise to start with this.') for k, v in (('gain', 'auto'), ('agc', 'on'), ('width', '192')))),
    Tool('pagers', 'Pagers and data', 'multimon-ng', 'Reads pager messages.', 'multimon-ng', (
             ('169.65 MHz', ('-f', '169.65M')), ('439.9875 MHz, radio amateurs (DAPNET)', ('-f', '439.9875M'))), ('multimon-ng', 'rtl_fm'), _pager,
         group='Pagers, voice and amateur radio', spots=((148.3, 148.9), (152, 153.5), (157.7, 158.8), (169.4, 169.8), (439.98, 439.995), (454, 454.5), (465.9, 466.3), (929, 932)),
         own=Own(_flag, 12.5), options=(PAGERS,), bands=((1, 1800, 'kind', 'all'),), result=pager_result),
    Tool('sondes', 'Weather balloons', 'radiosonde_auto_rx', 'Finds weather balloons and follows them on a map.', 'radiosonde', (('400.05 to 406 MHz', ()),), ('radiosonde-auto-rx',), _sondes, read_sonde, 5000, watch_sondes,
         group='Weather balloons and satellites', spots=((400.05, 406),), own=Own(_mhz, 10, 5, 6, 'It then no longer searches, and misses balloons on other frequencies.')),
    Tool('satellites', 'Satellites', 'SatDump', 'Receives satellites. First choose the output that you want: pictures of the earth, where Orbcomm satellites are, or messages for ships or '
         'aircraft. Then you see the frequencies for it.', 'satdump', tuple(f for o in SATELLITES for f in o.freqs), ('satdump', 'rtl_sdr'), group='Weather balloons and satellites',
         spots=tuple(x for o in SATELLITES for x in o.spots), options=tuple(x for o in SATELLITES for x in o.options), outputs=SATELLITES),
    Tool('cubesats', 'Amateur satellites', 'gr-satellites', 'Reads the data of one small satellite of radio amateurs or a university: choose it under Configuration. It shows packets while that satellite '
         'passes over, which takes about 10 minutes. Many satellites give readable values, others only numbers.', 'gr-satellites', CUBESATS, ('gr_satellites', 'rtl_fm'), _cubesat, read_cubesat,
         group='Weather balloons and satellites', spots=((145.8, 146), (435, 438)), options=(ROOM,), keep=20000),     # one packet can take 200 lines, and a pass has many
    Tool('gnss', 'GPS and Galileo', 'GNSS-SDR', 'Finds navigation satellites (GPS and Galileo), and works out from them where your aerial is. It needs an aerial for GPS that sees the sky. '
         'The first position takes a minute or more.', 'gnss-sdr', (('1575.42 MHz', ('1575420000',)),), ('gnss-sdr',), _gnss, read_gnss, group='Weather balloons and satellites',
         spots=((1574.4, 1576.45),), once=True, options=(SYSTEMS, PLACE), discreet=read_gnss_discreet,
         advice=(('gain', '38.6', 'Its makers use 40 dB with a dongle.'),)),
    Tool('meters', 'Water and heat meters', 'wmbusmeters', 'Reads the meters that it hears. You can give a meter a name, or the '
         'key that it needs.', 'wmbusmeters', (
             ('868.95 MHz', ('868625000', '-s')),
             # the makers advise to tune just above the channels
             ('169.41, 169.42, 169.43, 169.44, 169.46 and 169.47 MHz', ('169500000', '-N', '169500000'))), ('wmbusmeters', 'rtl_wmbus', 'rtl_sdr'), _meters, read_meter,
         group='Sensors and meters', spots=((169.4, 169.475), (868.9, 869)), power=False, advice=(('gain', 'auto', AUTO),)),
    Tool('acars', 'Aircraft messages', 'acarsdec', 'Reads short messages between aircraft and airlines (ACARS).', 'acarsdec', (
             ('Europe: 131.525, 131.55, 131.725 and 131.825 MHz', ('131.525', '131.550', '131.725', '131.825')),
             ('America: 130.025, 130.425, 130.45 and 131.55 MHz', ('130.025', '130.425', '130.450', '131.550'))), ('acarsdec',), _acars, read_acars,
         group='Aircraft', spots=((129.1, 131.9),), result=acars_result, own=Own(_mhz, 25, 8, 2)),
    Tool('vdl2', 'Aircraft data link', 'dumpvdl2', 'Reads the newer kind of messages between aircraft and airlines (VDL2).', 'dumpvdl2', (
        ('136.975 MHz', ('136975000',)),
        ('136.725, 136.775, 136.875 and 136.975 MHz', ('136725000', '136775000', '136875000', '136975000'))), ('dumpvdl2',), _vdl2, read_vdl2,
         group='Aircraft', spots=((136.6, 137),), once=True, own=Own(_hz, 25, 8, 2),
         advice=(('gain', '38.6', 'Its maker advises about 40 dB, and not the highest gain.'),)),
    Tool('hfdl', 'Long-range aircraft', 'dumphfdl', 'Reads messages and positions of aircraft far away, also above the oceans (HFDL, on shortwave). Needs an RTL-SDR Blog V3 '
         'and a long wire or a loop aerial.', 'dumphfdl', HFDL, ('dumphfdl', 'rtl_sdr'), _hfdl, read_hfdl, group='Aircraft', power=False, once=True,
         spots=tuple((int(f[0]) / 1000 - .001, int(f[-1]) / 1000 + .003) for _, f in HFDL),
         advice=(('gain', 'auto', 'It makes no difference here: below 24 MHz, the dongle does not use its gain.'),)),
    Tool('navigation', 'Navigation beacons', 'voracious', 'Reads the radio beacons that aircraft navigate by (VOR): the name of a beacon, and in which direction from it you are. '
         'Choose a beacon under Configuration.', 'voracious', tuple(('%.2f MHz' % x, ('%.2f' % x,)) for x in NAVIGATION), ('voracious',), _navigation, read_navigation,
         group='Aircraft', spots=((108, 117.975),), power=False, result=navigation_result, change=navigation_change),
    Tool('beacons', 'Emergency beacons', 'dec406', 'Reads the beacons that ships, aircraft and hikers use in an emergency. They are rare: it can be '
         'silent for days.', 'dec406', (('406.0 to 406.1 MHz', ()),), ('dec406_scan',), _beacons, read_beacon,
         group='Ships and emergency beacons', spots=((406, 406.1),), power=False),
    Tool('safety', 'Ship safety messages', 'stdcdec', 'Reads the weather, warnings and distress alerts that satellites send to all ships (Inmarsat-C). Needs an aerial for 1.5 GHz with an amplifier, '
         'and a free view of the satellite. Messages to single ships do not show.', 'stdcdec', (
             ('1537.1 MHz, Indian Ocean', ('-f', '1537.1M')), ('1537.7 MHz, Atlantic west', ('-f', '1537.7M')), ('1541.45 MHz, Atlantic east or Pacific', ('-f', '1541.45M'))),
         ('stdc_decoder', 'stdc_parser', 'rtl_fm'), _safety, read_safety, group='Ships and emergency beacons', spots=((1537.09, 1537.11), (1537.69, 1537.71), (1541.44, 1541.46))),
    Tool('lora', 'LoRa packets', 'rxx_lora', 'Shows packets of LoRa devices, such as Meshtastic. Most are encrypted: you then see only their size and '
         'first bytes.', 'rxx-lora', (
             ('Meshtastic LongFast, 869.525 MHz', ('869.525', '--bw', '250k', '-s', '11', '-w', '0x2b')),
             ('Meshtastic MediumFast, 869.525 MHz', ('869.525', '--bw', '250k', '-s', '9', '-w', '0x2b')),
             ('LoRaWAN, 868.1 MHz, short range (SF7)', ('868.1', '--bw', '125k', '-s', '7', '-w', '0x34')),
             ('LoRaWAN, 868.1 MHz, long range (SF12)', ('868.1', '--bw', '125k', '-s', '12', '-w', '0x34')),
             ('APRS positions, 433.775 MHz', ('433.775', '--bw', '125k', '-s', '12', '-w', '0x12'))),
         ('rtl_lora',), _lora, read_lora, group='Sensors and meters', spots=((433.7, 433.85), (868, 868.2), (869.4, 869.65))),
    Tool('zwave', 'Smart home devices', 'waving-z', 'Shows which smart home devices talk to each other (Z-Wave), such as switches, sensors and thermostats. Many messages are encrypted: '
         'you then see only which devices sent them.', 'waving-z', (
             ('868.4 MHz, Europe', ('868400000',)), ('869.85 MHz, Europe, newer devices', ('869850000',)), ('908.4 MHz, North America', ('908400000',)),
             ('916 MHz, North America, newer devices', ('916000000',)), ('921.4 MHz, Australia and New Zealand', ('921400000',)),
             ('919.8 MHz, Australia and New Zealand, newer devices', ('919800000',)), ('865.2 MHz, India', ('865200000',))),
         ('wave-in', 'rtl_sdr'), _zwave, read_zwave, group='Sensors and meters', power=False,
         spots=tuple((x - .1, x + .1) for x in (865.2, 868.4, 869.85, 908.4, 916, 919.8, 921.4))),
    Tool('sigfox', 'Sigfox devices', 'Sigfox receiver', 'Reads the short messages of Sigfox devices, such as sensors and trackers: the number of the device and what it sent, as codes. '
         'The receiver is part of this app. It takes the place of renard-phy, which only reads recordings.', '', (
             ('868.13 MHz: Europe, Middle East and Africa', ('868.13', '100', '600')), ('902.2 MHz: North America and Brazil', ('902.2', '600')),
             ('920.8 MHz: rest of Latin America, Asia and Pacific', ('920.8', '600')), ('923.2 MHz: Japan', ('923.2', '100', '600')),
             ('923.3 MHz: South Korea', ('923.3', '100', '600')), ('865.2 MHz: India', ('865.2', '100', '600')), ('868.8 MHz: Russia', ('868.8', '100', '600'))),
         ('rtl_sdr',), _sigfox, read_sigfox, group='Sensors and meters',
         spots=((865.1, 865.3), (868.03, 868.23), (868.7, 868.9), (902.1, 902.3), (920.7, 920.9), (923.1, 923.4)), power=False, result=sigfox_result),
    Tool('voice', 'Digital voice', 'DSD-FME', 'Shows which digital voice signals are on the air (DMR and others), and their numbers. It plays no sound. First choose the signal type: then you see its channels or ranges. In a range, it tries each channel for about a second.',
         'dsd-fme', tuple(f for o in VOICES for f in o.freqs), ('dsd-fme',), group='Pagers, voice and amateur radio', spots=joined(sorted(x for o in VOICES for x in o.spots)),
         options=(VOICE,), bands=((446, 446.2, 'kind', 'dmr'),), outputs=VOICES, split='Signal type', reader=voice_reader, sdrpp='sound on TCP port 7355, tuning on port 4532', power=False, once=True),
    Tool('scanner', 'Voice scanner', 'Voice scanner', 'Goes across a range, stops where someone talks and plays it in your browser. When the voice stops, it goes on.', '', (
        ('118 to 137 MHz, aircraft', ('118000000:137000000:8333.333333', 'am')), ('156 to 162 MHz, ships and ports', ('156000000:162000000:25000', 'wfm')),
        ('446 to 446.2 MHz, walkie-talkies', ('446006250:446193750:12500', 'fm')), ('26.965 to 27.405 MHz, CB radio', ('26965000:27405000:10000', 'fm')),
        ('144 to 146 MHz, radio amateurs', ('144000000:146000000:12500', 'fm')), ('430 to 440 MHz, radio amateurs', ('430000000:440000000:12500', 'fm')),
        ('146 to 156 MHz, two-way radio', ('146000000:156000000:6250', 'fm')), ('440 to 470 MHz, two-way radio', ('440000000:470000000:6250', 'fm')),
        ('225 to 380 MHz, military aircraft', ('225000000:380000000:25000', 'am'))), ('rtl_test',), _scanner, read_scanner,
         group='Pagers, voice and amateur radio', spots=((26.965, 27.405), (118, 137), (144, 162), (225, 380), (430, 470)),
         own=Own(_span, 6.25, 2, 200, 'A wider range takes longer to go across.', ((24, 1766),), span=True), options=(MODE, PLAY, WAIT), bands=((1, 1800, 'mode', 'auto'),), live=True),
    Tool('channels', 'Fixed channels', 'RTLSDR-Airband', 'Listens to a few fixed channels at the same time, plays them in your browser and records the calls. The channels must be close together.', 'channels', (),
         ('rtl_airband',), _channels, read_channels, group='Pagers, voice and amateur radio', spots=((26.965, 27.405), (118, 137), (144, 162), (225, 380), (430, 470)), power=False, live=True),
    Tool('aprs', 'Amateur radio positions', 'Dire Wolf', 'Reads positions and short messages of radio amateurs (APRS).', 'direwolf', (
        ('144.8 MHz, Europe', ('-f', '144.8M')), ('144.39 MHz, North America', ('-f', '144.39M'))), ('direwolf', 'rtl_fm'), _aprs, read_aprs,
         group='Pagers, voice and amateur radio', spots=((144.38, 144.4), (144.79, 144.81)), sdrpp='sound over UDP, for example port 7355'),
    Tool('masts', 'Mobile masts', 'LTE-Cell-Scanner and gr-gsm', 'Lists the masts of mobile networks and of the railways near you. It reads only what a mast tells every phone, '
         'never calls or data. It cannot read 5G.', 'masts', (
             ('4G around 800 MHz: 796, 806 and 816 MHz', ('4g', '796', '806', '816')), ('4G around 700 MHz: 763, 773 and 783 MHz', ('4g', '763', '773', '783')),
             ('4G around 1400 MHz: 1459.5, 1462, 1474.5, 1482 and 1487 MHz', ('4g', '1459.5', '1462', '1474.5', '1482', '1487')),
             ('2G, 925.2 to 959.8 MHz', ('2g', '925.2', '959.8')), ('Railway (GSM-R), 921.2 to 924.8 MHz', ('2g', '921.2', '924.8'))),
         ('CellSearch', 'grgsm_scanner', 'rtl_sdr'), _masts, read_mast, group='Mobile networks', spots=((758, 788), (791, 821), (921, 960), (1452, 1492)), power=False),
    Tool('rds', 'Radio station text', 'redsea', 'Reads the name and the text that an FM station sends along (RDS). Choose a station under Configuration.',
         'redsea', tuple(('%.1f MHz' % (i / 10), ('-f', '%.1fM' % (i / 10))) for i in range(875, 1081)), ('redsea', 'rtl_fm'), _rds, read_rds,
         group='Broadcast', spots=((87.5, 108),), once=True, options=(RDS,)),
)}


def checked_meter(m: dict[str, Any], old: dict[str, str]) -> dict[str, str]:
    name, number, key = ' '.join(str(m['name']).split()), re.sub(r'\s', '', str(m['id'])), m.get('key')
    key = old.get(str(m.get('was') or number), '') if key is None else re.sub(r'\s', '', str(key)).upper()
    if not re.fullmatch(r'[\w -]{1,30}', name):
        raise ValueError('Give each meter a name of at most 30 letters and numbers.')
    if not re.fullmatch(r'[0-9]{8}', number):
        raise ValueError('%s: the number must have 8 digits. You find it on the meter.' % name)
    if not re.fullmatch(r'([0-9A-F]{32})?', key):
        raise ValueError('%s: the key must have 32 characters, 0 to 9 and A to F. Leave it empty if there is none.' % name)
    return {'name': name, 'id': number, 'key': key}


def checked_channel(c: dict[str, Any]) -> dict[str, Any]:
    name, mhz = ' '.join(str(c['name']).split()), c['mhz']
    if not 0 < len(name) <= 30 or not name.isprintable():
        raise ValueError('Give each channel a name of at most 30 characters.')
    if type(mhz) not in (int, float) or not TUNER[0] <= mhz <= TUNER[1]:      # also refuses what is not a real number
        raise ValueError('%s: fill in a frequency from %d to %d MHz.' % (name, *TUNER))
    if c['mode'] not in ('am', 'fm') or type(c['squelch']) is not int or c['squelch'] not in SQUELCH or type(c['record']) is not bool:
        raise ValueError('%s: choose one of the values in the list.' % name)
    return {'name': name, 'mhz': round(float(mhz), 5), 'mode': c['mode'], 'squelch': c['squelch'], 'record': c['record']}


def checked_channels(rows: object, seen: object, old: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """seen: the frequencies that the page showed, so that it never deletes a channel that it did not know."""
    if seen != [c['mhz'] for c in old]:
        raise ValueError('The channels were changed in another window. Close this one and open it again.')
    if not isinstance(rows, list) or not all(isinstance(c, dict) for c in rows) or len(rows) > MOST:
        raise ValueError('Fill in at most %d channels.' % MOST)
    if not rows:
        raise ValueError('Add at least one channel.')
    out = [checked_channel(c) for c in rows]
    check_together(out)
    return out


def check_together(out: list[dict[str, Any]]) -> None:
    """Can it listen to all of these channels at the same time?"""
    at = [c['mhz'] for c in out]
    if len(set(at)) < len(at):
        raise ValueError('Two channels have the same frequency.')
    if len({c['name'].lower() for c in out}) < len(out):
        raise ValueError('Two channels have the same name.')
    if max(at) - min(at) > TOGETHER + 1e-9:
        raise ValueError('The channels can be at most %g MHz apart, because the dongle hears them at the same time. Remove one that is too far away from the others.' % TOGETHER)


def together(channels: list[dict[str, Any]]) -> str:
    """What the fixed channels are, in a few words."""
    at = [c['mhz'] for c in channels]
    if len(at) < 2:
        return '1 channel, %.10g MHz' % at[0] if at else ''
    return '%d channels, %.10g to %.10g MHz' % (len(at), min(at), max(at))


def checked_span(out: list[float], most: float) -> None:
    if len(out) != 2 or out[1] - out[0] < .05:
        raise ValueError('Fill in where the range starts and ends, such as 118 to 137. It must be at least 0.05 MHz wide.')
    if out[1] - out[0] > most:
        raise ValueError('The range can be at most %g MHz wide.' % most)


def checked_sweep(t: Tool, out: list[float], most: float) -> None:
    if out[-1] - out[0] > most + 1e-9 or not any(lo <= out[0] and out[-1] <= hi for lo, hi in t.ranges()):
        raise ValueError('Fill in one frequency, or a range of at most %g MHz inside %s MHz.' % (most, ' or '.join('%g to %g' % x for x in t.ranges())))


def checked_together(out: list[float], own: Own) -> None:
    """Can it listen on all of these at the same time?"""
    if len(out) > own.most:
        raise ValueError('Fill in at most %d. More at the same time is not possible.' % own.most)
    if own.width and out[-1] - out[0] > own.width:
        raise ValueError('The frequencies can be at most %g MHz apart, because the dongle hears them at the same time.' % own.width)


def checked_mhz(t: Tool, values: object) -> list[float]:
    """Frequencies of your own. Only numbers, and only where the tool can hear something."""
    if not isinstance(values, list) or {type(x) for x in values} - {int, float}:
        raise ValueError('Fill in a range in MHz, such as 118 to 137.' if t.own and t.own.span else 'Fill in a frequency in MHz, such as 169.65.')
    if not t.own:
        raise ValueError('Choose a frequency from the list.')
    if not all(t.hears(x) for x in values):       # also refuses what is not a real number
        raise ValueError('This tool can listen on %s MHz.' % ', '.join('%g to %g' % x for x in t.ranges()))
    out = sorted({round(float(x), 5) for x in values})
    checked_shape(t, t.own, out)
    return out


def checked_shape(t: Tool, own: Own, out: list[float]) -> None:
    if own.span:
        checked_span(out, own.width)
    elif own.sweep and len(out) == 2:
        checked_sweep(t, out, own.sweep)
    else:
        checked_together(out, own)


def about_own(t: Tool) -> dict[str, Any] | None:
    """What the page must know of a frequency of your own."""
    return {**{k: getattr(t.own, k) for k in ('raster', 'most', 'width', 'hint', 'span', 'sweep')}, 'ranges': t.ranges()} if t.own else None


def listens(t: Tool, c: dict[str, Any]) -> str:
    """What was chosen in the configuration c, for the page."""
    t = t.at(c['freq'])
    if c['mhz'] and t.own and (t.own.span or t.own.sweep and len(c['mhz']) == 2):
        return '%.10g to %.10g MHz' % tuple(c['mhz'])
    if c['mhz']:
        return ', '.join('%.10g' % x for x in c['mhz']) + ' MHz'
    return t.freqs[c['freq']][0] if t.freqs else ''


def frequency(t: Tool, c: dict[str, Any]) -> tuple[str, ...]:
    """The arguments for what was chosen in the configuration c."""
    t = t.at(c['freq'])
    if t.own and c['mhz']:
        return t.own.args([round(x * 1e6) for x in c['mhz']])
    return t.freqs[c['freq']][1] if t.freqs else ()


def checked_options(t: Tool, values: object, old: dict[str, str]) -> dict[str, str]:
    if values is None:
        return old
    if not isinstance(values, dict):
        raise ValueError('Unknown setting')
    known = {o.key: [v for v, _, _ in o.choices] for o in t.options}
    if any(k not in known or v not in known[k] for k, v in values.items()):
        raise ValueError('Choose one of the values in the list.')
    return {**old, **values}


def checked_gain(value: object, old: str, sure: object) -> str:
    """'' = the gain of the dongle, from Settings. A risky one needs a yes, as in Settings."""
    if value is None or value == '':
        return old if value is None else ''
    j = judge('gain', value)
    if j['why'] and j['value'] != old and not (isinstance(sure, list) and 'gain' in sure):
        raise NotSure({'gain': j})
    return j['value']


def as_wanted(t: Tool, s: Settings) -> Tool:
    """The position stays out of the output, until someone chose to see it."""
    if t.reader:
        return replace(t, read=t.reader())
    return replace(t, read=t.discreet) if t.discreet and s['place'] != 'show' else t


class Busy(ValueError):
    """A scan uses the dongle, and nobody said that it may stop."""


class Air:
    """Passes on what a live tool says, to every page that listens."""
    MOST = 10

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.pages: list[queue.Queue[str]] = []
        self.state = ''                   # the last line that is no sound, for a page that comes in later
        self.open = False

    def passing(self, out: Iterable[str]) -> Iterable[str]:
        with self.lock:
            self.open, self.state = True, ''
        try:
            for line in out:
                self.send(line)
                yield line
        finally:
            self.end()

    def send(self, line: str) -> None:
        with self.lock:
            if '"state"' in line:
                self.state = line
            for q in self.pages:
                try:
                    q.put_nowait(line)
                except queue.Full:        # a slow connection: better a gap than a delay that grows
                    pass

    def end(self) -> None:
        with self.lock:
            self.open = False
            for q in self.pages:
                while q.full():
                    q.get_nowait()
                q.put_nowait('')

    def join(self) -> queue.Queue[str]:
        """Every line from now on. An empty one: the tool stopped."""
        q: queue.Queue[str] = queue.Queue(60)
        with self.lock:
            if not self.open:
                raise ValueError('This tool is not running.')
            if len(self.pages) >= self.MOST:
                raise ValueError('Too many pages are listening.')
            self.pages.append(q)
            if self.state:
                q.put_nowait(self.state)
        return q

    def leave(self, q: queue.Queue[str]) -> None:
        with self.lock:
            self.pages.remove(q)


class Reception:
    """What SatDump says every 10 seconds, all day. Keeps the log short, and knows when a satellite is gone."""

    def __init__(self) -> None:
        self.state, self.first, self.heard, self.told = '', 0.0, 0.0, 0.0
        self.line = time.time()           # when it last said something

    def worth(self, text: str, now: float) -> bool:
        """Is this line news?"""
        if text in (DATA, NO_DATA):
            self.heard = now if text == DATA else self.heard
            self.first = self.first or self.heard
            fresh, self.state = text != self.state, text
            return fresh
        if text.startswith(NOISE):        # means nothing without a satellite
            fresh = self.state == DATA and now - self.told >= 60
            self.told = now if fresh else self.told
            return fresh
        return True

    def gone(self, now: float) -> bool:
        return 0 < self.heard < now - GAP or 0 < self.first < now - LONG


class Pictures:
    """What a tool received, in a folder for each time that it ran. outputs.py deletes the old ones."""
    FREE = 3e9                            # bytes. More than the logs of the scans need, so that those stay

    def __init__(self, folder: Path):
        self.folder = folder

    def files(self, run: str) -> list[str]:
        return sorted(str(f.relative_to(self.folder / run)) for f in (self.folder / run).rglob('*.png'))

    def kept(self, run: str) -> bool:
        """Worth keeping: pictures, or else the data that should have become pictures."""
        try:
            return bool(self.files(run)) or any(f.stat().st_size for f in (self.folder / run).rglob('*.cadu'))
        except OSError:                   # it is being deleted now, because it is too old
            return False

    def names(self) -> list[str]:
        """Newest first."""
        return sorted((f.name for f in self.folder.glob('*') if f.is_dir()), reverse=True)

    def runs(self, busy: str) -> list[dict[str, Any]]:
        """busy: the run that is not ready yet."""
        return [{'name': n, 'files': self.files(n)} for n in self.names() if n != busy and self.kept(n)]

    def new(self, run: str) -> Path:
        for old in self.names():          # left behind with nothing in it, when the computer stopped halfway
            if not self.kept(old):
                shutil.rmtree(self.folder / old, ignore_errors=True)
        (self.folder / run).mkdir(parents=True)
        return self.folder / run

    def done(self, run: str) -> int:
        """How many pictures it made. An empty run does not stay."""
        if not self.kept(run):
            shutil.rmtree(self.folder / run, ignore_errors=True)
            return 0
        if not self.files(run):           # only data: no reason to let pictures go
            return 0
        for old in reversed([x for x in self.names() if x != run]):      # the oldest first
            if shutil.disk_usage(self.folder).free < self.FREE:
                shutil.rmtree(self.folder / old, ignore_errors=True)
        return len(self.files(run))

    def find(self, run: str, name: str) -> Path | None:
        """A picture, only when it is in the list. Without a name: the folder."""
        there = run in self.names() and (name in self.files(run) if name else self.kept(run))
        return self.folder / run / name if there else None

    def pack(self, run: str, out: IO[bytes]) -> None:
        with zipfile.ZipFile(out, 'w') as z:
            for f in sorted((self.folder / run).rglob('*')):
                if f.is_file():
                    z.write(f, '%s/%s' % (run, f.relative_to(self.folder / run)))


COUNTERS = re.compile(r"\b(?:repeat|counter|seq\w*|sequence \w+) [^,')]*|\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d")


def repeats(found: Result, heard: dict[str, float], now: float) -> bool:
    """The same message within 3 seconds. heard: when each was last heard. Counters and times in it do not count."""
    for k in [k for k, v in heard.items() if now - v >= 3]:
        del heard[k]
    same = COUNTERS.sub('', str(found))
    again, heard[same] = same in heard, now
    return again


def fresh(t: Tool, line: str, where: str, heard: dict[str, float], shown: Result | None, now: float) -> Result | None:
    """The result of a line, or None when it says nothing new. shown: the last result."""
    found = t.result(line, where) if t.result else None
    if found and t.change:
        return t.change(found, shown)
    return None if found and repeats(found, heard, now) else found


LONGEST = 7000                                      # characters in a line of the log. A large packet of a satellite fits


class Tools:
    def __init__(self, conf: dict[str, Any], write: Callable[[], None], dongles: Dongles, scans: Scans, live: str, data: Path):
        self.conf, self.write, self.dongles, self.scans, self.live, self.data = conf, write, dongles, scans, live, data
        conf.setdefault('tools', {})
        was = conf['tools'].get('scanner', {}).get('options', {}).get('level')      # the first version had three choices
        if 'voice' in conf['tools'] and 'types' not in conf['tools']['voice']:
            voice_moved(conf['tools']['voice'])
        conf.setdefault('clean', 1)
        conf.setdefault('skipped', [])     # MHz. Channels that the voice scanner leaves out, until someone puts them back
        conf.setdefault('squelch', {'weak': 8, 'strong': 20}.get(was, 12))
        self.lock = threading.RLock()
        self.logs: dict[str, deque[tuple[int, str, str]]] = {}        # for each tool, of its last run: number, time, text
        self.found: dict[str, deque[tuple[int, str, Result]]] = {}    # the same for the results. They stay when the log moves on
        self.count = 0
        self.id = ''
        self.last = ''                    # the tool that ran last
        self.holds = False                # this tool made the scans wait
        self.used: object = None          # the settings that the tool started with
        self.kind = ''                    # the kind of sound of the live tool that runs
        self.stops = 0                    # how often someone asked to stop
        self.asked = True                 # and whether the daily scan should go on then
        self.again = threading.Lock()     # one restart at a time
        self.keep = False                 # it starts again at once, so the scans wait on
        self.serial = ''                  # the dongle that it started with
        self.using = -1                   # the number of its dongle
        self.resume = True
        self.ending = threading.Event()
        self.procs: list[subprocess.Popen[str]] = []
        self.list = data / 'pager-list.csv'
        self.pictures = Pictures(data / 'pictures')
        self.now = ''                     # the folder in there that a tool fills now
        self.allowed = 0.                 # seconds that it may take to finish that
        self.passes = 0                   # since it was started
        self.goes_on = False              # after a satellite has passed
        self.passed = False               # a satellite is gone: make its pictures, and then listen for the next one
        self.air = Air()                  # the sound of a live tool
        self.mark = ''                    # in the environment of everything that the tool starts
        self.worker: threading.Thread | None = None

    def installed(self, t: Tool) -> bool:
        return bool(self.live) if t.id == 'webrx' else all(shutil.which(p) for p in t.needs)

    def config(self, t: Tool) -> dict[str, Any]:
        mine = self.conf['tools'].get(t.id)
        if mine is None:              # never set up: what its makers advise. The gain stays that of Settings until someone chooses a band on the page
            mine = {'options': {k: v for k, v, _ in t.advice if k != 'gain'}}
        freq = mine.get('freq', 0)
        out: dict[str, Any] = {'dongle': str(mine.get('dongle', '')), 'freq': freq if isinstance(freq, int) and 0 <= freq < max(1, len(t.freqs)) else 0,
               'mhz': list(mine.get('mhz', [])), 'gain': str(mine.get('gain', '')),
               'chosen': {o.key: mine.get('options', {}).get(o.key, o.choices[0][0]) for o in t.options}}
        out['listens'] = listens(t, out)
        if t.id == 'meters':          # the page learns that there is a key, never the key itself
            out['meters'] = [{'name': m['name'], 'id': m['id'], 'key': bool(m['key'])} for m in self.meters()]
        if t.id == 'channels':
            out['channels'] = self.channels()
            out['listens'] = together(out['channels'])
        if t.id == 'pagers':
            out['list'] = self.conf.get('pager_list')
        return out

    def set_list(self, text: object) -> None:
        """The list with names for the pagers: the whole file, or None to remove it. It counts from the next start."""
        if text is None:
            with self.lock:
                self.conf['pager_list'] = None
                self.write()
                self.list.unlink(missing_ok=True)
            return
        if not isinstance(text, str):
            raise ValueError('Choose a file.')
        names = read_names(text)
        with self.lock:                   # two windows at once: the file and what the page says about it stay together
            new = self.list.with_suffix('.new')
            try:
                new.write_text(text, encoding='utf8')
                new.replace(self.list)
            except OSError as e:
                with suppress(OSError):
                    new.unlink()
                raise ValueError('The list could not be saved: %s.' % e.strerror) from e
            self.conf['pager_list'] = {'pagers': len(names.pagers), 'places': len(names.places), 'kinds': len(names.kinds), 'id': uuid.uuid4().hex}
            self.write()

    def with_names(self, t: Tool) -> Tool:
        """The pager tool, reading with the list of your own."""
        if t.id != 'pagers' or not self.conf.get('pager_list'):
            return t
        try:
            return replace(t, result=partial(pager_result, names=read_names(self.list.read_text(encoding='utf8'))))
        except (OSError, ValueError) as e:
            self.say('Your list cannot be read, so names and places do not show. Load it again. (%s)' % e)
            return t

    def channels(self) -> list[dict[str, Any]]:
        return list(self.conf['tools'].get('channels', {}).get('channels', []))

    def meters(self) -> list[dict[str, str]]:
        return list(self.conf['tools'].get('meters', {}).get('meters', []))

    def checked_meters(self, rows: object, seen: object) -> list[dict[str, str]]:
        """key: 32 characters, '' for none, or None to keep the key that is there. was: the number before a correction.
        seen: the numbers that the page showed, so that it never deletes a meter that it did not know."""
        if isinstance(seen, list) and sorted(map(str, seen)) != sorted(m['id'] for m in self.meters()):
            raise ValueError('The meters were changed in another window. Close this one and open it again.')
        old = {m['id']: m['key'] for m in self.meters()}
        out: list[dict[str, str]] = []
        if not isinstance(rows, list) or len(rows) > 20:
            raise ValueError('Fill in at most 20 meters.')
        for m in rows:
            row = checked_meter(m, old)
            if row['id'] in {x['id'] for x in out}:
                raise ValueError('%s: this number is there twice.' % row['name'])
            out.append(row)
        return out

    def set_config(self, q: dict[str, Any]) -> None:
        """All or nothing. q: id, dongle, freq or mhz, gain, options, sure, and meters or channels with seen. Without gain or options, the old ones stay."""
        t, dongle = self.find(str(q['id'])), str(q.get('dongle', ''))
        n = int(str(q.get('freq', 0)))
        if not 0 <= n < max(1, len(t.freqs)):
            raise ValueError('Choose a frequency from the list.')
        if dongle and dongle not in {d.serial for d in self.dongles.seen} | set(self.dongles.conf['dongles']):
            raise ValueError('This dongle is not known.')
        old = self.config(t)
        mine = {'dongle': dongle, 'freq': n, 'mhz': checked_mhz(t.at(n), q['mhz']) if q.get('mhz') else [], 'options': checked_options(t, q.get('options'), old['chosen']),
                'gain': checked_gain(q.get('gain'), old['gain'], q.get('sure'))}
        mine.update(self.checked_rows(t, q))
        self.conf['tools'][t.id] = mine
        self.write()
        if t.discreet and self.config(t)['chosen']['place'] != 'show':      # also what it said before
            with self.lock:
                self.logs[t.id] = deque((x for x in self.logs.get(t.id, ()) if not x[2].startswith(PLACED)), maxlen=500)

    def checked_rows(self, t: Tool, q: dict[str, Any]) -> dict[str, Any]:
        """What some tools keep besides. For a list that someone fills in on the page: without one, the old list stays."""
        if t.id == 'meters':
            return {'meters': self.meters() if q.get('meters') is None else self.checked_meters(q['meters'], q.get('seen'))}
        if t.id == 'voice':
            return {'types': True}        # see voice_moved
        if t.id == 'channels':
            return {'channels': self.channels() if q.get('channels') is None else checked_channels(q['channels'], q.get('seen'), self.channels())}
        return {}

    @staticmethod
    def find(tool: str) -> Tool:
        if tool not in TOOLS:
            raise ValueError('Unknown tool')
        return TOOLS[tool]

    def state(self, after: int = 0, of: str = '') -> dict[str, Any]:
        """of: the tool whose log to give, '' for the one that ran last."""
        with self.lock:
            return {'running': self.id, 'finishing': self.finishing(), 'last': self.last, 'count': self.count, 'log': [x for x in self.logs.get(of or self.last, ()) if x[0] > after],
                    'results': [x for x in self.found.get(of or self.last, ()) if x[0] > after],
                    'live': self.live, 'squelch': self.conf['squelch'], 'clean': self.conf['clean'], 'skipped': self.conf['skipped'], 'keep': self.dongles.outputs, 'tools': [self.describe(t) for t in sorted(TOOLS.values(), key=lambda t: GROUPS.index(t.group))]}

    def heard_as(self, t: Tool) -> str:
        """The kind of sound and the bandwidth that belong to the saved settings."""
        c = self.config(t)
        return SOUNDS[sound_kind(c['chosen'], frequency(t, c))] if t.id == 'scanner' else ''

    def shown(self, t: Tool, now: Tool) -> list[dict[str, Any]] | None:
        """The pictures for the page. With another output, only the ones that are there already."""
        if not now.finish and not t.outputs:
            return None
        return self.pictures.runs(self.now) or ([] if now.finish else None)

    def describe(self, t: Tool) -> dict[str, Any]:
        now = t.at(self.config(t)['freq'])
        return {'id': t.id, 'title': t.title, 'program': t.program, 'what': t.what, 'flag': t.flag, 'freqs': [f[0] for f in t.freqs],
                'port': t.port, 'keep': t.keep, 'group': t.group, 'spots': t.spots, 'sdrpp': t.sdrpp, 'split': t.split, 'installed': self.installed(t), 'advice': t.advice, 'bands': t.bands, 'results': bool(now.result), 'live': t.live, 'kind': self.kind if self.id == t.id else self.heard_as(t), 'pictures': self.shown(t, now), 'waits': self.id == t.id and self.used != self.wanted(t),
                'own': about_own(now), 'outputs': [{'label': o.label, 'freqs': [i for i in range(len(t.freqs)) if t.outputs[t.output(i)] is o], 'options': [x.key for x in o.options], 'spots': o.spots, 'suits': o.suits,
                                                    'own': about_own(replace(t, spots=o.spots, own=o.own))} for o in t.outputs],
                'options': [{'key': o.key, 'label': o.label, 'hint': o.hint, 'choices': [c[:2] for c in o.choices]} for o in t.options], **self.config(t)}

    def say(self, text: str, found: Result | None = None) -> None:
        if text:
            with self.lock:
                self.count += 1
                now = time.strftime('%H:%M:%S')
                self.logs[self.last].append((self.count, now, text if len(text) <= LONGEST else text[:LONGEST] + ' ... (cut off)'))
                if found:
                    self.found[self.last].append((self.count, now, found))

    def check(self, t: Tool, d: Dongle) -> None:
        """What a tool needs, before a scan stops for it."""
        if t.id == 'sondes':
            tell_apart(d)
        if t.id == 'channels' and not self.channels():
            raise ValueError('Add a channel under Configuration first.')
        if t.id == 'beacons':
            check_beacons(d, self.dongles.seen)
        if t.id == 'hfdl':
            check_hfdl(self.dongles.settings(d.serial))
        if t.id == 'radar':
            check_radar(self.dongles.settings(d.serial))
        if t.id == 'navigation':
            check_navigation(d, self.dongles.seen)
        if t.id == 'voice':
            check_voice(d, self.dongles.seen)
        if t.id == 'satellites':
            check_satellites(d, self.dongles.seen)
        if t.id == 'gnss':
            check_gnss(d, self.dongles.seen)

    def start(self, tool: str, stop_scan: bool) -> None:
        with self.lock:
            t = self.find(tool)
            if self.finishing():
                raise ValueError('%s is still making its pictures. Try again when it is done.' % self.find(self.id).program)
            if self.id:
                raise ValueError('Another tool is running: %s. Stop it first.' % self.find(self.id).program)
            if not self.installed(t):
                raise ValueError('%s is not installed.' % t.program)
            c = self.config(t)
            d, s = self.dongles.pick('tools', c['dongle'], LOW.get(t.id, ()))
            s = {**s, **c['chosen'], 'squelch': self.conf['squelch'], 'clean': self.conf['clean'], 'skipped': ','.join('%.5f' % x for x in self.conf['skipped']), 'gain': c['gain'] or s['gain'], 'listens': c['listens']}
            self.check(t, d)
            self.using = d.index          # first claim it, then look: a scan that starts now does the same
            self.holds = self.scans.uses(d)
            if self.holds and not stop_scan and self.scans.busy():
                self.using, self.holds = -1, False
                raise Busy('A scan is using the dongle.')
            self.id, self.last, self.resume, self.serial = t.id, t.id, True, d.serial
            self.used, self.kind = self.wanted(t), self.heard_as(t)
            self.logs[t.id], self.found[t.id] = deque(maxlen=t.keep), deque(maxlen=500)
            self.ending.clear()
            if self.holds:
                self.scans.hold()
            self.worker = threading.Thread(target=self.run, args=(t.at(c['freq']), d, s, frequency(t, c)), daemon=True)
            self.worker.start()

    def finishing(self) -> bool:
        """Someone stopped the tool that runs, and it still makes its pictures."""
        return bool(self.now) and self.ending.is_set()

    def wanted(self, t: Tool) -> object:
        """The saved settings that count when this tool starts."""
        c = self.config(t)
        s = self.dongles.settings(self.serial)
        return c, self.meters() if t.id == 'meters' else None, [s[k] for k in ('ppm', 'bias', 'gain', *(('direct',) if t.id == 'hfdl' else ())) if k != 'gain' or not c['gain']]

    def restart(self, tool: str, stop_scan: bool) -> None:
        """Starts the tool again with what was saved since. Scans that wait for it wait on, so none starts in between."""
        stops = self.stops
        with self.again:
            self.start_again(tool, stop_scan, stops)

    def start_again(self, tool: str, stop_scan: bool, stops: int) -> None:
        with self.lock:
            if self.stops != stops:       # someone pressed Stop while this waited for its turn
                return
            t = self.find(tool)
            if self.id not in ('', t.id):  # '': it stopped by itself in the meantime
                raise ValueError('Another tool is running: %s. Stop it first.' % self.find(self.id).program)
            d, _ = self.dongles.pick('tools', self.config(t)['dongle'], LOW.get(t.id, ()))
            self.check(t, d)              # what cannot work leaves the tool as it is
            if not self.holds and not stop_scan and self.scans.uses(d) and self.scans.busy():
                raise Busy('A scan is using the dongle.')
            kept = self.keep = self.holds
        try:
            self.end(True)
            with self.lock:
                if self.stops == stops:   # else someone pressed Stop in the meantime, and that wins
                    self.start(tool, stop_scan or kept)
        finally:
            with self.lock:
                self.keep = False
                if kept and not self.holds:       # it did not start, or it uses another dongle now
                    self.scans.release(self.stops == stops or self.asked)

    def run(self, t: Tool, d: Dongle, s: Settings, freq: tuple[str, ...]) -> None:
        try:
            if self.holds:
                self.say('Waiting for the dongle')
                if not self.scans.wait_free(self.ending.is_set):
                    if not self.ending.is_set():
                        self.say('The scan did not stop in time. Try again.')
                    return
            self.say('Starting ' + t.program)
            t = self.with_names(t)
            if t.command is None:
                self.say('Ready. Open OpenWebRX+ to listen.')
                self.ending.wait()
                self.scans.free_dongle()
                return
            tmp = self.data / 'tool'
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir(mode=0o700)
            self.prepare(t, tmp)
            if s['bias'] == 'on' and not t.power:
                self.say('This tool cannot put power on the aerial cable. It listens without.')
            command = t.command
            if t.finish:
                self.goes_on, self.passes, self.allowed = s['passes'] == 'next', 0, t.finish
                self.receive(lambda out: self.follow(t, command(d, self.still(t, d, s), freq, out), out, s))
            else:
                self.follow(t, command(d, s, freq, tmp), tmp, s)
        except Exception as e:           # whatever happens, the scans get the dongle back
            self.say('Something went wrong: %s' % e)
        finally:
            self.halt()
            self.say('Stopped')
            with self.lock:
                self.now = ''
                holds, self.holds, self.id, self.using = self.holds, False, '', -1
                if holds and not self.keep:
                    self.scans.release(self.resume)

    def prepare(self, t: Tool, tmp: Path) -> None:
        """The lists that someone filled in, for the program to read."""
        if t.id == 'meters':
            write_meters(self.meters(), tmp)
        if t.id == 'channels':
            write_channels(self.channels(), tmp)

    def still(self, t: Tool, d: Dongle, s: Settings) -> Settings:
        """Hours can go by between two passes. So look again at the dongle, and at the power on its cable."""
        if self.passes:
            seen = self.dongles.look()
            now = next((x for x in seen if x.serial == d.serial), None)
            if not seen:                  # the list can fail where a tool still works, as when it starts
                return {**s, 'bias': 'off'}
            if not now or now.index != d.index:
                raise ValueError('the dongle was unplugged or moved. Start the tool again.')
            self.check(t, now)
        self.passes += 1
        return {**s, 'bias': 'on' if s['bias'] == self.dongles.settings(d.serial)['bias'] == 'on' else 'off'}

    def receive(self, listen: Callable[[Path], None]) -> None:
        """A folder with pictures for each time that the program runs, until someone stops it."""
        while True:
            self.passed, self.now = False, time.strftime('%Y-%m-%d_%H%M%S')
            try:
                listen(self.pictures.new(self.now))
            finally:
                self.clear()
                n = self.pictures.done(self.now)
            if n:
                self.say('%d picture%s ready' % (n, 's' * (n > 1)))
            elif self.pictures.kept(self.now):
                self.say('It received data, but no pictures came out. You can download the data.')
            elif self.passed or self.ending.is_set():       # else it broke, and the satellite is not to blame
                self.say('No pictures this time. ' + ('There was a signal, but it was too weak, or held no whole picture.' if self.passed else 'The signal was too weak, or no satellite passed over.'))
            if self.ending.is_set() or not self.passed:
                return

    def follow(self, t: Tool, commands: list[list[str]], tmp: Path, s: Settings) -> None:
        self.mark, where = uuid.uuid4().hex, s['listens']
        if t.finish:                      # only for pictures
            commands = [[*c, '--tle_override', self.orbits()] for c in commands]
        if self.ending.is_set():          # stopped while it got the orbits
            return
        self.launch(t, commands)
        threading.Thread(target=self.sweep_after, args=(self.procs[-1], self.mark), daemon=True).start()
        if self.ending.is_set():          # stopped while it was starting
            return
        self.catch_up(t, s)
        if t.watch:
            threading.Thread(target=self.look_at, args=(t.watch, tmp), daemon=True).start()
        self.say('Listening' + (' on ' + where if where else ''))
        assert self.procs[-1].stdout
        self.relay(as_wanted(t, s), self.procs[-1].stdout, where)
        if not self.ending.is_set() and not self.passed:
            self.say('%s stopped by itself. Is the dongle plugged in?' % t.program)

    def launch(self, t: Tool, commands: list[list[str]]) -> None:
        """Each program reads what the one before it writes."""
        feed = None
        # some tools keep files in their home folder, and the one of this user does not always exist
        env = {**os.environ, 'HOME': str(self.data), 'SDR_TOOL': self.mark}
        first = {True: subprocess.PIPE, False: subprocess.DEVNULL}[t.live]      # a live tool takes words from the page
        for i, c in enumerate(commands):
            last = i == len(commands) - 1
            p = subprocess.Popen(c, stdin=feed or first, stdout=subprocess.PIPE, text=last, errors='replace' if last else None,
                                 stderr=subprocess.STDOUT if last else subprocess.DEVNULL, env=env)
            if feed:
                feed.close()
            feed = p.stdout
            self.procs.append(p)

    def orbits(self) -> str:
        """The file for SatDump. Without a file of ours, it would get the orbits by itself, and wait for ever when the site does not answer."""
        file = self.data / 'orbits.txt'
        if not file.exists():
            file.touch()                  # an empty one will do: then it only makes fewer pictures
        with self.lock:
            p = subprocess.Popen([sys.executable, ORBITS, str(file)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True)
            self.procs.append(p)          # so Stop ends it
            if self.ending.is_set():      # stopped just before
                p.terminate()
        try:
            fresh = p.wait(PATIENCE) == 0
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
            fresh = False
        with self.lock:
            self.procs.remove(p)
        if not fresh and not self.ending.is_set():
            self.say('celestrak.org gave no new orbits. Some extra pictures need them.')
        return str(file)

    def relay(self, t: Tool, out: Iterable[str], where: str) -> None:
        told: dict[str, float] = {}       # for a tool that repeats itself
        heard: dict[str, float] = {}      # a sensor sends each message a few times in a row
        shown: Result | None = None       # the last result
        sky = self.reception(t) if t.finish else None
        for line in self.air.passing(out) if t.live else out:
            text, now = t.read(line), time.time()
            if sky and not self.news(t, sky, text, now):
                continue
            if t.once:
                told = {k: v for k, v in told.items() if now - v < 60}
                what = t.topic(line, text)
                if what in told:
                    continue
                told[what] = now
            found = fresh(t, line, where, heard, shown, now)
            shown = found or shown
            self.say(text, found)

    def reception(self, t: Tool) -> Reception:
        sky = Reception()
        threading.Thread(target=self.listen_for_life, args=(t, sky, self.procs[-1], self.mark), daemon=True).start()
        return sky

    def listen_for_life(self, t: Tool, sky: Reception, p: subprocess.Popen[str], mark: str) -> None:
        """SatDump says something every 10 seconds, but goes silent and stays when its dongle is gone."""
        while p.poll() is None and not self.ending.wait(1) and not self.passed:
            if time.time() - sky.line > SILENT:
                self.say('%s gets nothing from the dongle any more.' % t.program)
                p.terminate()             # it still makes the pictures of what it had
                self.wait_for(p, t.finish, mark)

    def look_at(self, watch: Callable[[Path], list[tuple[str, str]]], tmp: Path) -> None:
        told: dict[str, float] = {}       # aircraft or balloon: when it was last in the log
        while not self.ending.wait(5 if told else 1) and self.procs and self.procs[-1].poll() is None:
            try:
                rows = watch(tmp)
            except (OSError, ValueError):  # not written yet, or halfway
                continue
            for key, line in rows:
                if time.time() - told.get(key, 0) > 60:
                    told[key] = time.time()
                    self.say(line)

    def news(self, t: Tool, sky: Reception, text: str, now: float) -> bool:
        fresh, sky.line = sky.worth(text, now), now
        if self.goes_on and sky.gone(now):
            self.next_pass(t)
        return fresh

    def next_pass(self, t: Tool) -> None:
        """The satellite is gone. The program makes its pictures when it is asked to stop."""
        with self.lock:
            if self.passed or self.ending.is_set():
                return
            self.passed = True
            self.procs[-1].terminate()
        threading.Thread(target=self.wait_for, args=(self.procs[-1], t.finish, self.mark), daemon=True).start()

    def halt(self) -> None:
        self.ending.set()
        self.clear()

    def clear(self) -> None:
        for p in self.procs:
            if p.poll() is None:
                p.terminate()
        for p in self.procs:
            try:
                p.wait(8)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
        self.procs = []
        self.sweep(self.mark)

    def sweep_after(self, p: subprocess.Popen[str], mark: str) -> None:
        p.wait()
        self.sweep(mark)

    @staticmethod
    def sweep(mark: str) -> None:
        """Ends programs that a tool started and left behind. They would keep the dongle, and the log open."""
        want = ('SDR_TOOL=' + mark).encode()
        for f in Path('/proc').glob('[0-9]*/environ') if mark else ():
            try:
                if want in f.read_bytes().split(b'\0'):
                    os.kill(int(f.parent.name), signal.SIGKILL)
            except OSError:               # gone, or of somebody else
                pass

    @staticmethod
    def channel(mhz: object) -> float:
        if type(mhz) not in (int, float) or not 0 < float(str(mhz)) < 1e4:
            raise ValueError('Unknown frequency')
        return round(float(str(mhz)), 5)

    def tell(self, word: object, mhz: object = None) -> None:
        """Lock, continue, next or skip: for the voice scanner."""
        if word not in BUTTONS:
            raise ValueError('Unknown request')
        with self.lock:
            if word == 'skip' and len(self.conf['skipped']) >= 1000:
                raise ValueError('There are 1000 skipped channels. Put some back first.')
            self.pass_on(str(word) if word == 'go' else '%s %.5f' % (word, self.channel(mhz)))
            if word == 'skip' and self.channel(mhz) not in self.conf['skipped']:
                self.conf['skipped'] = sorted([*self.conf['skipped'], self.channel(mhz)])
                self.write()

    def put_back(self, mhz: object) -> None:
        """Skipped channels that may be heard again: one, or all."""
        with self.lock:
            back = list(self.conf['skipped']) if mhz == 'all' else [self.channel(mhz)]
            self.conf['skipped'] = [x for x in self.conf['skipped'] if x not in back]
            self.write()
            if self.id == 'scanner' and self.procs:
                for x in back:
                    self.pass_on('back %.5f' % x)

    def set_live(self, what: object, value: object) -> None:
        """The squelch or the noise reduction, for now and for later."""
        if not isinstance(what, str) or what not in LIVE or type(value) is not int or value not in LIVE[what]:
            raise ValueError('Unknown choice')
        with self.lock:
            self.conf[what] = value
            self.write()
            if self.id == 'scanner' and self.procs:
                self.pass_on('%s %d' % (what, value))

    def catch_up(self, t: Tool, s: Settings) -> None:
        """What someone changed while the live tool waited for the dongle."""
        if t.id != 'scanner':
            return
        with self.lock:
            late = ['%s %d' % (k, self.conf[k]) for k in LIVE if self.conf[k] != s[k]]
            for x in s['skipped'].split(',') if s['skipped'] else []:
                if float(x) not in self.conf['skipped']:
                    late.append('back ' + x)
            for word in late:
                self.pass_on(word)

    def pass_on(self, word: str) -> None:
        """To the voice scanner."""
        with self.lock:
            procs = self.procs            # another list takes its place when the tool stops
            p = procs[-1] if self.id == 'scanner' and procs else None
            if not p or not p.stdin or p.poll() is not None:
                raise ValueError('The voice scanner is not running.')
            try:
                p.stdin.write('%s\n' % word)
                p.stdin.flush()
            except OSError:               # it stops just now
                raise ValueError('The voice scanner is not running.') from None

    def stop(self, resume: bool) -> None:
        with self.lock:
            self.stops, self.asked = self.stops + 1, resume
            slow = bool(self.now)
            if slow and self.holds and not resume:
                self.scans.pause()        # now, and not when the pictures are ready: someone may turn the scan on before that
                resume = self.asked = True
        self.end(resume, wait=not slow)

    def end(self, resume: bool, wait: bool = True) -> None:
        """wait: until it has stopped. Making pictures can take minutes, and the page does not wait for that."""
        with self.lock:
            w, self.resume = self.worker if self.id else None, resume
            self.ending.set()
            for p in self.procs:
                if p.poll() is None:
                    p.terminate()
            limit = self.allowed if self.now else 0
            mark, last = self.mark, self.procs[-1] if self.now and self.procs else None
        if w and wait:
            w.join(limit or 10)
            if w.is_alive():              # it does not listen to a friendly request
                self.sweep(mark)
                w.join(20)
        elif last:
            threading.Thread(target=self.wait_for, args=(last, limit, mark), daemon=True).start()

    def wait_for(self, p: subprocess.Popen[str], limit: float, mark: str) -> None:
        """Time to make the pictures, but not for ever."""
        try:
            p.wait(limit)
        except subprocess.TimeoutExpired:
            self.say('Making the pictures took too long. Some can be missing.')
            self.sweep(mark)
