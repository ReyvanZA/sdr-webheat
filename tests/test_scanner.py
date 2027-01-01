"""The voice scanner: where it stops, what it plays, and the buttons."""
import base64
import ctypes
import importlib.machinery
import importlib.util
import json
import queue
import sys
import threading
import time
import unittest
import urllib.request
from unittest import mock

import numpy as np
from helper import FAKES, ROOT, App

sys.path.insert(0, str(ROOT / 'sdr-scan'))
import listen  # noqa: E402
import tools  # noqa: E402

loader = importlib.machinery.SourceFileLoader('radio', str(FAKES / 'radio'))
sys.dont_write_bytecode = True
radio = importlib.util.module_from_spec(importlib.util.spec_from_loader('radio', loader))
loader.exec_module(radio)
AIR, SEA = (118e6, 137e6, 25e3 / 3), (156e6, 162e6, 25e3)
ALWAYS = (0, 1e9)


class Over(Exception):
    pass


def run(stations, span, mode, seconds, press=(), least=12., wait=1., every=False, left=()):
    """What it tells in simulated time. stations: (Hz, kind, from, until). press: (second, word)."""
    r, words, out, todo = radio.Radio([(hz, kind, lambda t, a=a, b=b: a <= t < b) for hz, kind, a, b in stations]), queue.Queue(), [], list(press)

    def tell(**what):
        while todo and todo[0][0] <= r.now():
            words.put(todo.pop(0)[1])
        out.append((r.now(), what))
        if r.now() > seconds:
            raise Over
    with mock.patch.object(listen, 'tell', tell), mock.patch.object(listen.time, 'monotonic', lambda: 1000 + r.now()):
        scan = listen.Scan(r, listen.Plan(*span, listen.MODES[mode]), least, wait, words, every, left)
        try:
            while True:
                scan.round()
        except Over:
            return out


def told(out, key):
    return [x[key] for _, x in out if key in x]


def where(out, second):
    """What it was doing at that moment."""
    return [x for t, x in out if 'state' in x and t <= second][-1]


class Stops(unittest.TestCase):
    def test_it_stops_for_a_voice_plays_it_and_goes_on(self):
        out = run([(124.3e6, 'am', 2, 6), (132.85e6, 'am', 8, 12)], AIR, 'am', 15)
        self.assertEqual(told(out, 'heard'), [124.3, 132.85])
        self.assertEqual([where(out, t)['state'] for t in (1, 4, 7.5, 10, 14)], ['scan', 'on', 'scan', 'on', 'scan'])
        first = next(t for t, x in out if 'sound' in x)
        self.assertLess(first, 4, 'it found the voice within two seconds')
        self.assertFalse([t for t, x in out if 'sound' in x and 6.2 < t < 8], 'no noise when nobody talks')

    def test_after_a_short_call_it_waits_for_the_answer(self):
        out = run([(124.3e6, 'am', 2, 3), (124.3e6, 'am', 5, 9)], AIR, 'am', 8, wait=4.)
        self.assertEqual([where(out, t)['state'] for t in (2.8, 4.5, 7)], ['check', 'check', 'on'], 'it waits there')
        out = run([(124.3e6, 'am', 2, 3)], AIR, 'am', 6)
        self.assertEqual((told(out, 'short'), where(out, 3.6)['state'], where(out, 5)['state']), ([124.3], 'check', 'scan'))

    def test_a_signal_without_a_voice_holds_it_up_only_once(self):
        out = run([(120e6, 'tone', *ALWAYS), (124.3e6, 'am', 20, 24)], AIR, 'am', 26)
        self.assertEqual(told(out, 'dull'), [120.0])
        self.assertEqual(told(out, 'heard'), [124.3])

    def test_data_is_no_voice(self):
        out = run([(161.5e6, 'data', *ALWAYS), (156.8e6, 'fm', 4, 8)], SEA, 'wfm', 12)
        self.assertEqual((told(out, 'dull'), told(out, 'heard')), ([161.5], [156.8]))

    def test_noise_alone_never_stops_it(self):
        for span, mode in ((AIR, 'am'), ((430e6, 440e6, 6250), 'fm')):
            self.assertEqual({x['state'] for _, x in run([], span, mode, 15, least=8.) if 'state' in x}, {'scan'})

    def test_every_channel_of_every_range_can_be_heard(self):
        # also the ones on the edges of what the dongle hears at once
        for name, (where_, mode) in tools.TOOLS['scanner'].freqs:
            lo, hi, step = map(float, where_.split(':'))
            plan = listen.Plan(lo, hi, step, listen.MODES[mode])
            for hz in np.arange(lo, hi + 1, step):
                near = min(plan.middles, key=lambda m: abs(m - hz))
                self.assertLessEqual(abs(near - hz), listen.USED / 2 + step, (name, hz))
                self.assertGreaterEqual(abs(near - hz), step / 2 - 1, (name, hz, 'the dongle hears itself there'))

    def test_a_busy_neighbour_does_not_hide_a_channel(self):
        for span, mode, hz, kind in ((SEA, 'wfm', 156.8e6, 'fm'), ((446006250, 446193750, 12500), 'fm', 446.05625e6, 'fm'), (AIR, 'am', 124.3e6, 'am')):
            step = span[2]
            out = run([(hz, kind, 5, 9), (hz - step, 'tone', *ALWAYS), (hz + step, 'tone', *ALWAYS)], span, mode, 11)
            self.assertIn(round(hz / 1e6, 5), told(out, 'heard'), mode)

    def test_a_strong_voice_is_not_heard_on_the_channels_next_to_it(self):
        for span, mode, hz, kind in ((AIR, 'am', 118e6 + 156 * AIR[2], 'strong am'), (SEA, 'wfm', 156.8e6, 'strong fm'), ((446006250, 446193750, 12500), 'fm', 446.05625e6, 'strong fm')):
            mhz = round(hz / 1e6, 5)
            out = run([(hz, kind, *ALWAYS)], span, mode, 9, press=[(3, 'skip %s' % mhz)])
            self.assertEqual({x['mhz'] for _, x in out if 'mhz' in x}, {mhz}, (mode, 'after Skip'))
            calls = run([(hz, kind, a, a + 2) for a in (1, 5, 9)], span, mode, 13)
            self.assertEqual({x['mhz'] for _, x in calls if 'mhz' in x}, {mhz}, (mode, 'calls'))
            self.assertEqual(told(calls, 'heard'), [mhz] * 3, mode)

    def test_a_wide_signal_does_not_stop_it(self):
        r, p = np.random.default_rng(1), listen.Plan(*SEA, listen.MODES['wfm'])
        level = r.normal(1, .1, listen.BINS)
        level[900:1400] *= 1000                # 500 kHz
        self.assertEqual(p.busy(p.middles[1], level, 10), {})
        level[900:1400] /= 1000
        level[1100:1108] *= 1000
        self.assertEqual(len(p.busy(p.middles[1], level, 10)), 1)

    def test_two_voices_take_turns(self):
        out = run([(124.3e6, 'am', *ALWAYS), (124.6e6, 'am', *ALWAYS)], AIR, 'am', 12, press=[(3, 'skip 124.3')])
        self.assertEqual({x['mhz'] for _, x in out if 'mhz' in x}, {124.3, 124.6})


class Buttons(unittest.TestCase):
    def test_hold_stays_in_silence_and_continue_goes_on(self):
        out = run([(124.3e6, 'am', 1, 4), (124.3e6, 'am', 12, 15), (130e6, 'am', 6, 11), (130e6, 'am', 17, 20)], AIR, 'am', 22, press=[(2, 'hold 124.3'), (16, 'go')])
        self.assertEqual([where(out, t).get('mhz') for t in (3, 8, 13, 18)], [124.3, 124.3, 124.3, 130.0])
        self.assertEqual([(where(out, t)['hold'], where(out, t)['state']) for t in (3, 8, 13)], [(True, 'on'), (True, 'quiet'), (True, 'on')])
        self.assertFalse(where(out, 21)['hold'])

    def test_hold_just_after_the_end_goes_back(self):
        out = run([(124.3e6, 'am', 1, 4), (130e6, 'am', 7, 10)], AIR, 'am', 11, press=[(6, 'hold 124.3')])
        self.assertEqual((where(out, 5.9)['state'], where(out, 9)['mhz'], where(out, 9)['hold']), ('scan', 124.3, True))

    def test_hold_before_the_first_stop_does_nothing(self):
        self.assertFalse(where(run([], AIR, 'am', 3, press=[(1, 'hold 124.3')]), 3)['hold'])

    def test_a_button_counts_for_the_channel_that_the_page_showed(self):
        # it pressed 124.3 when the scanner had just stopped on 130
        two = [(124.3e6, 'am', 1, 4), (130e6, 'am', 6, 10)]
        out = run(two, AIR, 'am', 12, press=[(8, 'skip 124.3')])
        self.assertEqual((told(out, 'skip'), where(out, 9)['mhz'], told(out, 'heard')), ([124.3], 130.0, [124.3, 130.0]))
        out = run(two, AIR, 'am', 9.5, press=[(8, 'hold 124.3')])
        self.assertEqual((where(out, 9)['mhz'], where(out, 9)['hold']), (124.3, True))

    def test_skip_leaves_a_channel_out(self):
        out = run([(124.3e6, 'am', *ALWAYS)], AIR, 'am', 10, press=[(3, 'skip 124.3')])
        self.assertEqual((told(out, 'skip'), where(out, 9)['state']), ([124.3], 'scan'))

    def test_a_channel_that_was_skipped_before_stays_out_until_it_is_put_back(self):
        out = run([(124.3e6, 'am', *ALWAYS)], AIR, 'am', 9, press=[(4, 'back 124.3')], left=[124.3])
        self.assertEqual((where(out, 3.9)['state'], where(out, 8)['state']), ('scan', 'on'))

    def test_next_moves_on_and_the_channel_comes_back(self):
        out = run([(124.3e6, 'am', 1, 6), (124.3e6, 'am', 14, 20)], AIR, 'am', 18, press=[(4, 'next 124.3')])
        self.assertEqual([where(out, t)['state'] for t in (3.5, 5.5, 17)], ['on', 'scan', 'on'])
        with mock.patch.object(listen, 'REST', 5):
            out = run([(124.3e6, 'am', *ALWAYS)], AIR, 'am', 14, press=[(4, 'next 124.3')])
        self.assertEqual([where(out, t)['state'] for t in (7, 13)], ['scan', 'on'], 'also when it never stops')

    def test_skip_on_a_locked_signal_without_a_voice_says_only_that(self):
        out = run([(120e6, 'tone', *ALWAYS)], AIR, 'am', 12, press=[(1, 'hold 120'), (6, 'skip 120'), (8, 'back 120')])
        self.assertEqual(told(out, 'dull'), [120.0], 'only the second stop')
        self.assertEqual(where(out, 9)['mhz'], 120.0, 'it comes back at once')

    def test_the_log_follows_a_locked_frequency(self):
        out = run([(124.3e6, 'am', 1, 4), (124.3e6, 'am', 8, 11)], AIR, 'am', 15, press=[(3.5, 'hold 124.3'), (14, 'go')])
        self.assertEqual([next(iter(x)) for _, x in out if 'state' not in x and 'sound' not in x], ['voice', 'lock', 'heard', 'voice', 'heard', 'free'])
        self.assertEqual([round(x) for x in told(out, 'seconds')], [3, 3])


def heard_sound(out):
    """Seconds of sound that the page got."""
    return sum(len(base64.b64decode(x['sound'])) for _, x in out if 'sound' in x) / 2 / listen.SOUND


class Silence(unittest.TestCase):
    def test_noise_and_data_make_no_sound(self):
        busy = [(120e6, 'tone', *ALWAYS), (121e6, 'data', *ALWAYS), (133e6, 'tone', 2, 6)]
        out = run(busy, AIR, 'am', 12)
        self.assertEqual((heard_sound(out), {x['state'] for _, x in out if 'state' in x}), (0, {'scan', 'check'}))
        self.assertIsNone(where(out, 12)['last'], 'these were no stops for the page')
        self.assertGreater(heard_sound(run(busy, AIR, 'am', 12, every=True)), 3)

    def test_a_call_plays_from_its_start(self):
        out = run([(124.3e6, 'am', 1, 5)], AIR, 'am', 8)
        self.assertGreater(heard_sound(out), 3.7)
        first = next(t for t, x in out if 'sound' in x)
        self.assertLess(first, 3.2)
        before = [x for t, x in out if t <= first and x.get('mhz') == 124.3]
        self.assertEqual((before[0]['state'], before[-1]['state']), ('check', 'on'))

    def test_the_next_call_on_a_channel_plays_at_once_also_a_short_one(self):
        out = run([(124.3e6, 'am', 1, 4), (124.3e6, 'am', 7, 7.8)], AIR, 'am', 11)
        self.assertLess(next(t for t, x in out if 'sound' in x and t > 6), 7.5)

    def test_a_channel_that_lost_its_voice_is_silent_again(self):
        out = run([(124.3e6, 'am', 1, 4), (124.3e6, 'tone', 7, 11), (124.3e6, 'tone', 15, 20)], AIR, 'am', 20)
        self.assertEqual([x for t, x in out if 'sound' in x and t > 15], [])

    def test_hold_plays_everything(self):
        out = run([(120e6, 'tone', *ALWAYS)], AIR, 'am', 6, press=[(1, 'hold 120')])
        self.assertEqual((where(out, 5)['state'], where(out, 5)['hold']), ('on', True))
        self.assertGreater(heard_sound(out), 4)


class Tone(unittest.TestCase):
    """What the ear calls a voice. The first version took noise that is loud and soft in turns for one."""
    def judge(self, make, pieces=120):
        ear, n = listen.Ear(), listen.BLOCK * listen.CHUNK // 2 // listen.NARROW // 2
        return any([ear(make(np.arange(i * n, (i + 1) * n) / listen.SOUND)) for i in range(pieces)])

    def test_noise_that_wanders_or_crackles_is_no_voice(self):
        rng = np.random.default_rng(3)
        slow = lambda t: 10 ** (np.sin(2 * np.pi * 1.1 * t) * .5)                         # noqa: E731
        self.assertFalse(self.judge(lambda t: rng.normal(0, .1, len(t)) * slow(t)))
        self.assertFalse(self.judge(lambda t: rng.normal(0, .1, len(t)) * rng.choice([1, 5])))
        self.assertTrue(self.judge(lambda t: radio.voice(t) * .3 + rng.normal(0, .02, len(t))))

    def test_a_hum_is_no_voice(self):
        self.assertFalse(self.judge(lambda t: np.sign(np.sin(2 * np.pi * 100 * t)) * (1 + .6 * np.sin(2 * np.pi * 1.1 * t)) * .2))


class Hiss(unittest.TestCase):
    def test_noise_reduction_makes_the_pauses_softer_and_keeps_the_voice(self):
        rng, t = np.random.default_rng(4), np.arange(512 * 200) / listen.SOUND
        voice, noise = np.clip(radio.voice(t), -1, 1) * .3, rng.normal(0, .02, len(t))
        pause, out = np.clip(np.sin(2 * np.pi * 3.1 * t), 0, 1) == 0, []
        for much in range(3):
            clean = listen.Clean()
            out.append(np.concatenate([clean(x, much) for x in (voice + noise).reshape(-1, 512)]))
        late, size = listen.Clean.HOP, len(t) // 2
        np.testing.assert_allclose(out[0][late:], (voice + noise)[:-late], atol=1e-9, err_msg='off changes nothing')
        def part(x, when, shift=late):                     # the second half, without the delay
            return np.mean(x[size + shift:][:size - late][when[size:][:size - late]] ** 2)
        loud = [10 * np.log10(part(x, pause) / part(x, ~pause)) for x in out]
        self.assertLess(loud[1], loud[0] - 5)
        self.assertLess(loud[2], loud[1] - 2)
        self.assertGreater(part(out[2], ~pause) / part(voice, ~pause, 0), .5)


class Start(unittest.TestCase):
    def test_a_call_on_a_locked_frequency_starts_without_a_bang(self):
        for span, mode, hz, kind in ((AIR, 'am', 124.3e6, 'am'), (SEA, 'wfm', 156.8e6, 'fm')):
            for begin in (6, 6.02, 6.05):
                out = run([(hz, kind, 1, 3), (hz, kind, begin, 12)], span, mode, 9, press=[(2, 'hold %s' % (hz / 1e6))])
                got = [np.abs(np.frombuffer(base64.b64decode(x['sound']), '<i2')).max() for t, x in out if 'sound' in x and t > 5]
                self.assertGreater(len(got), 30, 'it plays')
                self.assertLess(max(got[:6]), 1.3 * max(got[6:]), (mode, begin))


class Squelch(unittest.TestCase):
    def test_it_works_while_it_scans(self):
        # the fake voice is about 35 dB above the noise
        out = run([(124.3e6, 'am', *ALWAYS)], AIR, 'am', 13, press=[(4, 'squelch 40'), (9, 'squelch 12')])
        self.assertEqual([where(out, t)['state'] for t in (3.5, 8, 12.5)], ['on', 'scan', 'on'])


class Sound(unittest.TestCase):
    def test_a_tone_comes_out_clean_without_seams(self):
        for mode, offset in (('am', 312500.), ('fm', -700000.), ('wfm', 6250.)):
            v, n = listen.Voice(offset, listen.MODES[mode]), listen.BLOCK * listen.CHUNK // 2
            t = np.arange(n * 12) / listen.RATE
            tone = np.sin(2 * np.pi * 1000 * t)
            x = (1 + .5 * tone if mode == 'am' else np.exp(1j * np.cumsum(tone) * 2 * np.pi * 1500 / listen.RATE)) * np.exp(2j * np.pi * offset * t) * 50
            out = np.concatenate([v(x[i:i + n].astype(np.complex64)) for i in range(0, len(x), n)])[2048:]
            self.assertEqual(len(out), 12 * 512 - 2048)
            p = np.abs(np.fft.rfft(out * np.hanning(len(out)))) ** 2
            at = round(1000 * len(out) / listen.SOUND)
            self.assertGreater(p[at - 3:at + 4].sum() / p.sum(), .999, mode)
            self.assertGreater(np.abs(out).max(), .25)


class Library:
    """Stands in for librtlsdr."""
    def __init__(self, silent=False):
        self.asked, self.stop, self.silent = [], threading.Event(), silent

    def __getattr__(self, name):
        def f(*a):
            self.asked.append((name.removeprefix('rtlsdr_'), *[getattr(x, 'value', x) for x in a[1:]]))
            return 0
        return f

    def rtlsdr_get_tuner_gains(self, _, out):
        for i, g in enumerate((0, 197, 297, 402) if out else ()):
            out[i] = g
        return 4

    def rtlsdr_read_async(self, _, take, __, count, size):
        data = (ctypes.c_ubyte * size)()
        while not self.stop.wait(.001):
            if not self.silent:
                take(data, size, None)

    def rtlsdr_cancel_async(self, _):
        self.stop.set()
        return 0


class Dongle(unittest.TestCase):
    def open(self, *args, **more):
        lib = Library(**more)
        with mock.patch('ctypes.CDLL', lambda _: lib), mock.patch('ctypes.util.find_library', lambda _: 'x'):
            return lib, listen.Live(*args)

    def test_it_sets_up_the_dongle_and_closes_it(self):
        lib, d = self.open(0, '28', 5, False)
        d.tune(124300000)
        d.fresh()
        self.assertEqual(len(d.read(4)), 4 * listen.CHUNK)
        d.close()
        for x in (('set_tuner_gain', 297), ('set_freq_correction', 5), ('set_bias_tee', 0), ('set_sample_rate', listen.RATE), ('set_center_freq', 124300000), ('close',)):
            self.assertIn(x, lib.asked)
        self.assertNotIn('set_direct_sampling', [x[0] for x in lib.asked])
        self.assertEqual(lib.asked[-1], ('close',))

    def test_a_dongle_that_is_pulled_out_ends_it(self):
        _, d = self.open(0, 'auto', 0, False, silent=True)
        with mock.patch.object(d.chunks, 'get', side_effect=queue.Empty), self.assertRaisesRegex(OSError, 'plugged in'):
            d.read(1)
        d.close()


def sound(a, count):
    """The first lines that a page gets."""
    with urllib.request.urlopen('http://127.0.0.1:%d/tool/sound' % a.port, timeout=20) as r:
        return [json.loads(r.readline()) for _ in range(count)]


class InTheApp(unittest.TestCase):
    def test_the_page_gets_the_sound_and_the_buttons_work(self):
        with App() as a:
            self.assertEqual(a.ask('tool/sound')[0], 409)
            self.assertEqual(a.ask('tool/tell', {'word': 'hold', 'mhz': 124.3})[0], 400)
            a.ask('tool/start', {'id': 'scanner'})
            a.until(lambda: any('124.3 MHz: voice' in x[2] for x in a.ask('tool')[1]['log']), 'the first voice')
            self.assertEqual(a.ask('tool/tell', {'word': 'hold', 'mhz': 124.3})[0], 200)
            a.until(lambda: any('124.3 MHz: frequency locked' in x[2] for x in a.ask('tool')[1]['log']), 'the line in the log')
            got = sound(a, 120)
            self.assertTrue(any(x.get('hold') and x.get('mhz') == 124.3 for x in got))
            pieces = [np.frombuffer(base64.b64decode(x['sound']), '<i2') for x in got if 'sound' in x]
            self.assertEqual({len(x) for x in pieces}, {512})
            self.assertGreater(np.abs(np.concatenate(pieces)).max(), 3000)
            for word in ('rm', '', None, ['hold'], 'hold\nskip'):
                self.assertEqual(a.ask('tool/tell', {'word': word, 'mhz': 124.3})[0], 400, word)
            for mhz in (None, '124.3', True, -1, [1], '1\nskip 1'):
                self.assertEqual(a.ask('tool/tell', {'word': 'skip', 'mhz': mhz})[0], 400, mhz)
            a.ask('tool/stop', {})
            self.assertEqual(a.ask('tool/sound')[0], 409)
            self.assertFalse(list(a.data.glob('commands.log.dongle*')))
            c, = [c for c in a.commands() if c.startswith('radio')]
            self.assertEqual(c, 'radio -d 0 -f 118000000:137000000:8333.333333 -m am -l 12 -n 1 -w 1 -g 29.7')

    def test_an_open_page_gets_the_end_when_the_tool_stops(self):
        with App() as a:
            a.ask('tool/start', {'id': 'scanner'})
            a.until(lambda: a.ask('tool')[1]['log'][-1][2].startswith('Listening'), 'the start')
            r = a.until(lambda: self.opened(a), 'the sound')
            a.ask('tool/stop', {})
            r.read()                      # comes back only when the app ends it
            r.close()

    @staticmethod
    def opened(a):
        try:
            return urllib.request.urlopen('http://127.0.0.1:%d/tool/sound' % a.port, timeout=20)
        except OSError:
            return None

    def test_a_range_of_your_own(self):
        with App() as a:
            def save(mhz, **options):
                return a.ask('tool/config', {'id': 'scanner', 'dongle': '', 'freq': 0, 'mhz': mhz, 'options': options})
            for wrong in ([118], [118, 125, 130], [118, 118.01], [100, 400], [10, 20], [1700, 1800]):
                self.assertEqual(save(wrong)[0], 400, wrong)
            self.assertEqual(save([125, 118.01], wait='4', play='all')[0], 200)
            t = next(t for t in a.ask('tool')[1]['tools'] if t['id'] == 'scanner')
            self.assertEqual(t['listens'], '118.01 to 125 MHz')
            a.ask('settings', {'serial': '00000001', 'values': {'gain': '29.7', 'ppm': '5'}})
            a.ask('tool/start', {'id': 'scanner'})
            a.until(lambda: any(c.startswith('radio') for c in a.commands()), 'the start')
            a.ask('tool/stop', {})
            self.assertEqual(a.commands()[-1], 'radio -d 0 -f 118000000:125000000:8333.333333 -m am -l 12 -n 1 -w 4 -a -g 29.7 -p 5')
            self.assertEqual(save([450, 455], mode='wfm')[0], 200)
            a.ask('tool/start', {'id': 'scanner'})
            a.until(lambda: '450000000:455000000:12500.000000 -m wfm' in a.commands()[-1], 'the other kind')

    def test_the_page_says_which_kind_of_sound_is_in_use(self):
        with App() as a:
            def kind():
                return next(t for t in a.ask('tool')[1]['tools'] if t['id'] == 'scanner')['kind']

            def save(**q):
                self.assertEqual(a.ask('tool/config', {'id': 'scanner', 'dongle': '', 'freq': 0, 'mhz': [], 'options': {}, **q})[0], 200)
            self.assertEqual(kind(), 'AM, 8 kHz wide')
            save(freq=1)
            self.assertEqual(kind(), 'FM for wide channels, 17 kHz wide')
            save(mhz=[440, 445])
            self.assertEqual(kind(), 'Narrow FM, 12.5 kHz wide')
            a.ask('tool/start', {'id': 'scanner'})
            save(options={'mode': 'am'})
            self.assertEqual(kind(), 'Narrow FM, 12.5 kHz wide', 'the new choice is not in use yet')
            a.ask('tool/stop', {})
            self.assertEqual(kind(), 'AM, 8 kHz wide')
        for name, text in tools.SOUNDS.items():
            self.assertAlmostEqual(float(text.split()[-3]), listen.MODES[name].half * 2 / 1000, delta=.5)

    def test_the_usual_kind_of_sound(self):
        for lo, hi, mode in ((118, 137, 'am'), (100, 140, 'am'), (138, 144, 'am'), (156, 162, 'wfm'), (144, 156, 'fm'), (450, 455, 'fm'), (230, 370, 'am')):
            self.assertEqual(tools._span([lo * 10**6, hi * 10**6])[1], mode, (lo, hi))

    def test_a_scan_waits_for_it_and_goes_on(self):
        with App() as a:
            a.ask('start', {'band': '9', 'minutes': 2})
            a.scanning()
            self.assertEqual(a.ask('tool/start', {'id': 'scanner'})[0], 409)
            self.assertEqual(a.ask('tool/start', {'id': 'scanner', 'stop_scan': True})[0], 200)
            a.until(lambda: any(c.startswith('radio') for c in a.commands()), 'the scanner')
            self.assertEqual(a.ask('start', {'band': '9', 'minutes': 2})[0], 400)
            a.ask('tool/stop', {})
            a.until(lambda: not a.state()['job'], 'the picture of the scan')
            self.assertEqual(a.ask('start', {'band': '9', 'minutes': 2})[0], 200)
            a.scanning()
            self.assertFalse([c for c in a.commands() if 'CLASH' in c])

    def test_the_squelch_is_kept_and_reaches_a_running_scanner(self):
        with App() as a:
            self.assertEqual(a.ask('tool')[1]['squelch'], 12)
            for wrong in (5, 41, '12', None, True, 12.5, [12]):
                self.assertEqual(a.ask('tool/live', {'what': 'squelch', 'value': wrong})[0], 400, wrong)
            self.assertEqual(a.ask('tool/live', {'what': 'squelch', 'value': 14})[1]['squelch'], 14)
            a.ask('tool/start', {'id': 'scanner'})
            a.until(lambda: any('124.3 MHz: voice' in x[2] for x in a.ask('tool')[1]['log']), 'the first voice')
            self.assertIn(' -l 14 ', [c for c in a.commands() if c.startswith('radio')][0])
            self.assertEqual(a.ask('tool/live', {'what': 'squelch', 'value': 40})[0], 200)
            time.sleep(3)
            self.assertEqual({x['state'] for x in sound(a, 12) if 'state' in x}, {'scan'})
            self.assertFalse(next(t for t in a.ask('tool')[1]['tools'] if t['id'] == 'scanner')['waits'], 'nothing to apply')
            a.ask('tool/stop', {})
            self.assertEqual(a.ask('tool')[1]['squelch'], 40)

    def test_what_changes_while_it_waits_for_the_dongle_counts(self):
        with App() as a:
            a.ask('tool/live', {'what': 'squelch', 'value': 40})
            a.ask('start', {'band': '9', 'minutes': 2})
            a.scanning()
            a.ask('tool/start', {'id': 'scanner', 'stop_scan': True})
            a.ask('tool/live', {'what': 'squelch', 'value': 12})
            a.until(lambda: any('124.3 MHz: voice' in x[2] for x in a.ask('tool')[1]['log']), 'the voice, which is weaker than 40 dB')
        s, sent = {'squelch': 12, 'clean': 1, 'skipped': '120.00000,124.30000'}, []
        t = tools.Tools({'squelch': 20, 'clean': 1, 'skipped': [120.0]}, lambda: None, mock.Mock(), mock.Mock(), '', a.data)
        with mock.patch.object(t, 'pass_on', sent.append):
            t.catch_up(tools.TOOLS['scanner'], s)
        self.assertEqual(sent, ['squelch 20', 'back 124.30000'])

    def test_noise_reduction_is_kept(self):
        with App() as a:
            self.assertEqual(a.ask('tool')[1]['clean'], 1)
            for what, value in (('clean', 3), ('clean', -1), ('clean', '1'), ('gain', 1), (['clean'], 1), (None, 1)):
                self.assertEqual(a.ask('tool/live', {'what': what, 'value': value})[0], 400, (what, value))
            self.assertEqual(a.ask('tool/live', {'what': 'clean', 'value': 2})[1]['clean'], 2)

    def test_skipped_channels_stay_until_you_put_them_back(self):
        with App() as a:
            a.ask('tool/start', {'id': 'scanner'})
            a.until(lambda: any('124.3 MHz: voice' in x[2] for x in a.ask('tool')[1]['log']), 'the first voice')
            self.assertEqual(a.ask('tool/tell', {'word': 'skip', 'mhz': 124.3})[1]['skipped'], [124.3])
            a.ask('tool/tell', {'word': 'skip', 'mhz': 120.0})
            a.ask('tool/stop', {})
            a.ask('tool/start', {'id': 'scanner'})
            c = a.until(lambda: [c for c in a.commands() if ' -x 120.00000,124.30000 ' in c], 'the list at the next start')
            self.assertTrue(c)
            for wrong in ('124.3', None, True, -1, 'rm'):
                self.assertEqual(a.ask('tool/back', {'mhz': wrong})[0], 400, wrong)
            self.assertEqual(a.ask('tool/back', {'mhz': 124.3})[1]['skipped'], [120.0])
            a.until(lambda: any('124.3 MHz: voice' in x[2] for x in a.ask('tool')[1]['log']), 'the voice again')
            self.assertEqual(a.ask('tool/back', {'mhz': 'all'})[1]['skipped'], [])

    def test_the_choice_of_the_first_version_counts(self):
        with App() as a:
            dongles, conf = mock.Mock(), {'tools': {'scanner': {'options': {'level': 'strong'}}}}
            tools.Tools(conf, lambda: None, dongles, mock.Mock(), '', a.data)
        self.assertEqual(conf['squelch'], 20)

    def test_without_a_dongle_it_says_so(self):
        with App(FAKE_CRASH='1') as a:
            a.ask('tool/start', {'id': 'scanner'})
            a.until(lambda: any('stopped by itself' in x[2] for x in a.ask('tool')[1]['log']), 'the message')
            self.assertTrue(any(x[2].startswith('Error: The dongle refused') for x in a.ask('tool')[1]['log']))

    def test_the_power_on_the_cable_follows_the_setting(self):
        with App() as a:
            a.ask('settings', {'serial': '00000001', 'values': {'bias': 'on'}, 'sure': ['bias']})
            a.ask('tool/start', {'id': 'scanner'})
            c = a.until(lambda: [c for c in a.commands() if c.startswith('radio')], 'the start')[0]
            self.assertIn(' -T', c)


if __name__ == '__main__':
    unittest.main()
