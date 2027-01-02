"""SatDump as one tool: the output comes first, and the messages of Inmarsat satellites."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from helper import ROOT, App

sys.path.insert(0, str(ROOT / 'sdr-scan'))
import satmessages  # noqa: E402
import known  # noqa: E402
import tools  # noqa: E402

T = tools.TOOLS['satellites']
SHIPS, AIRCRAFT = (next(i for i, (_, f) in enumerate(T.freqs) if kind in f[-1]) for kind in ('std_c', 'aero'))


def tool(a):
    return next(t for t in a.ask('tool')[1]['tools'] if t['id'] == 'satellites')


def seen(a):
    return a.ask('tool?after=0&of=satellites')[1]


def log(a):
    return [x[2] for x in seen(a)['log']]


def signal(off, speed, db, seconds=1):
    n, r = satmessages.RATE * seconds, np.random.default_rng(2)
    x = np.repeat(r.choice([-1, 1], n * speed // satmessages.RATE + 1), satmessages.RATE // speed + 1)[:n] * np.exp(2j * np.pi * (satmessages.OFF + off) / satmessages.RATE * np.arange(n))
    level = (10 ** (db / 10) * 2 * 100 * speed / satmessages.RATE) ** .5
    return (np.stack([x.real, x.imag], 1) * level + r.normal(127.4, 10, (n, 2))).clip(0, 255).astype(np.uint8).tobytes()


class Outputs(unittest.TestCase):
    def test_each_output_has_its_own_frequencies_and_settings(self):
        with App() as a:
            t = tool(a)
            self.assertEqual(sorted(i for o in t['outputs'] for i in o['freqs']), list(range(len(t['freqs']))), 'every frequency belongs to one output')
            self.assertEqual([(len(o['freqs']), o['options'], bool(o['own'])) for o in t['outputs'][:3]], [(6, ['passes', 'signal', 'gaps'], False), (1, [], False), (4, [], False)])
            self.assertEqual((t['outputs'][3]['options'], t['outputs'][3]['own']['ranges']), (['speed'], [[1545, 1547]]))

    def test_the_old_settings_still_mean_the_same(self):
        self.assertEqual([f for f, _ in T.freqs[:2]], ['137.9 MHz, Meteor', '137.1 MHz, Meteor'])

    def test_a_frequency_of_your_own_only_where_the_output_has_it(self):
        with App() as a:
            self.assertEqual(a.ask('tool/config', {'id': 'satellites', 'freq': AIRCRAFT, 'mhz': [1546.0225], 'options': {'speed': '10500'}})[0], 200)
            for freq, mhz in ((AIRCRAFT, 1537.7), (AIRCRAFT, '1546'), (0, 137.5), (SHIPS, 1537.7)):
                self.assertEqual(a.ask('tool/config', {'id': 'satellites', 'freq': freq, 'mhz': [mhz]})[0], 400, (freq, mhz))
            self.assertEqual(a.ask('tool/config', {'id': 'satellites', 'freq': len(T.freqs)})[0], 400)

    def test_the_signal_index_links_to_the_tool_and_not_to_a_website(self):
        names = [k.name for k in known.INDEX if 'satellites' in k.tools]
        for name in ('Weather satellites, pictures (Meteor)', 'Weather satellites, 1.7 GHz', 'Orbcomm satellites', 'Safety messages for ships (Inmarsat-C)', 'Aircraft messages by satellite (Inmarsat Aero)'):
            self.assertIn(name, names)
        self.assertNotIn('SatDump', known.SITES)
        self.assertFalse([k.name for k in known.INDEX if 'SatDump' in k.links])

    def test_dish_frequencies_get_their_own_kind_of_signal_and_speed(self):
        with App() as a:
            for freq, parts in ((2, ('live meteor_hrpt ', '--samplerate 2400000', '--frequency 1700000000')), (3, ('live metop_ahrpt ', '--samplerate 2560000', '--frequency 1701300000')),
                                (4, ('live goes_hrit ', '--samplerate 2400000', '--frequency 1694100000')), (5, ('live elektro_lrit ', '--samplerate 1024000', '--frequency 1691000000'))):
                a.ask('tool/config', {'id': 'satellites', 'freq': freq})
                a.ask('tool/start', {'id': 'satellites'})
                a.until(lambda: 'Receiving picture data' in log(a), 'the signal')
                c = [c for c in a.commands() if c.startswith('satdump')][-1]
                for part in parts:
                    self.assertIn(part, c)
                a.ask('tool/stop', {})
                a.until(lambda: not a.ask('tool')[1]['running'], 'the pictures')


class Messages(unittest.TestCase):
    def start(self, a, freq, **more):
        self.assertEqual(a.ask('tool/config', {'id': 'satellites', 'freq': freq, **more})[0], 200)
        self.assertEqual(a.ask('tool/start', {'id': 'satellites'})[0], 200)

    def test_a_warning_for_ships(self):
        with App() as a:
            self.start(a, SHIPS)
            r = a.until(lambda: seen(a)['results'], 'the message')
            self.assertEqual([c[:2] for c in r[0][2][0]], [['Urgency', 'Urgency'], ['About', 'SAR Coordination to a Circular Area'], ['Message', 'PAN PAN MADE UP VESSEL OVERDUE.']])
            self.assertTrue([x for x in log(a) if x.startswith('Signal found, ')], log(a))
            self.assertNotIn('SUBSCRIBERS', ' '.join(log(a)))
            self.assertNotIn('CRC', ' '.join(log(a)))
            c, = [c for c in a.commands() if c.startswith('satdump')]
            self.assertIn('live inmarsat_std_c ', c)
            hz = int(c.split('--frequency ')[1].split()[0])
            self.assertLess(abs(hz - 1537700400), 100, 'tuned to where the signal is')
            self.assertEqual(len(seen(a)['results']), 1, 'a repeated message shows once')
            a.ask('tool/stop', {})
            self.assertEqual(a.ask('tool')[1]['running'], '')
            self.assertNotIn('CLASH', ' '.join(a.commands()))

    def test_messages_of_aircraft_at_a_frequency_of_your_own(self):
        with App() as a:
            self.start(a, AIRCRAFT, mhz=[1545.0725], options={'speed': '1200'})
            r = a.until(lambda: seen(a)['results'], 'the message')
            self.assertEqual(r[0][2][0][0][:2], ['Aircraft', 'N0CALL'])
            self.assertIn('live inmarsat_aero_12 ', ' '.join(a.commands()))

    def test_without_a_signal_it_says_so_and_goes_on(self):
        with App(FAKE_NO_PASS='1') as a:
            self.start(a, SHIPS)
            a.until(lambda: any(x.startswith('No signal yet') for x in log(a)), 'the line')
            self.assertEqual(a.ask('tool')[1]['running'], 'satellites')
            a.ask('tool/stop', {})
            self.assertEqual(a.ask('tool')[1]['running'], '')
            self.assertFalse([c for c in a.commands() if c.startswith('satdump')])

    def test_stop_gives_the_dongle_to_a_scan_at_once(self):
        with App() as a:
            self.start(a, SHIPS)
            a.until(lambda: seen(a)['results'], 'the message')
            a.ask('tool/stop', {})
            self.assertEqual(a.ask('start', {'band': '9', 'minutes': 2})[0], 200)
            a.scanning()
            self.assertEqual(a.ask('tool/start', {'id': 'satellites'})[0], 409, 'it asks before it stops a scan')
            self.assertNotIn('CLASH', ' '.join(a.commands()))

    def test_aerial_power_is_only_on_when_it_was_chosen(self):
        with App() as a:
            self.start(a, SHIPS)
            a.until(lambda: seen(a)['results'], 'the message')
            a.ask('tool/stop', {})
            a.ask('settings')
            a.ask('settings', {'serial': '00000001', 'use': 'both', 'values': {'bias': 'on'}, 'sure': ['bias']})
            a.ask('tool/start', {'id': 'satellites'})
            a.until(lambda: sum(c.startswith('satdump') for c in a.commands()) > 1, 'the second run')
            looks = [c for c in a.commands() if c.startswith('rtl_sdr') and ' -p ' in c]
            self.assertEqual([' -T' in c for c in looks], [False, True])
            self.assertEqual(['--bias true' in c for c in a.commands() if c.startswith('satdump')], [False, True])


class Again(unittest.TestCase):
    A, B = ('Made, Up', '00000001'), ('Made, Up', '00000002')

    def test_a_number_that_means_another_dongle(self):
        a, b = self.A, self.B
        for before, now, want in (([a], [a], False), ([a], [b, a], True), ([a], [], True), ([a, b], [a], False), ([b, a], [a], True), ([a], [a, a], True), ([], [], False), ([], [a], True)):
            before, now = ([(str(i), *x) for i, x in enumerate(dongles)] for dongles in (before, now))
            self.assertEqual(satmessages.moved(before, now, '0'), want, (before, now))

    def test_it_never_looks_with_a_dongle_that_took_the_number(self):
        lists = iter([[('0', *self.A)], [('0', *self.A)], [('0', *self.B), ('1', *self.A)]])
        with mock.patch.object(satmessages, 'listed', lambda: next(lists)), mock.patch.object(satmessages, 'look', return_value=None) as look, mock.patch.object(satmessages.signal, 'signal'), mock.patch('builtins.print'):
            with self.assertRaisesRegex(SystemExit, 'unplugged or moved'):
                satmessages.main('/x', 'inmarsat_std_c', 1537700000, '0', ['--bias', 'true'])
        self.assertEqual(look.call_count, 1)

    def test_it_looks_again_when_the_signal_is_gone(self):
        with App(FAKE_LOST='1', SDR_LOST='2') as a:
            a.ask('tool/config', {'id': 'satellites', 'freq': SHIPS})
            a.ask('tool/start', {'id': 'satellites'})
            a.until(lambda: sum(x.startswith('Signal found') for x in log(a)) > 1, 'the second look')
            self.assertEqual(a.ask('tool')[1]['running'], 'satellites')
            a.ask('tool/stop', {})
            self.assertNotIn('CLASH', ' '.join(a.commands()))


class Speed(unittest.TestCase):
    def test_a_channel_of_the_list_keeps_its_speed(self):
        d, s = tools.Dongle(0, '1', '', False, False), {'speed': '1200', 'gain': 'auto', 'ppm': '0', 'bias': 'off'}
        speed = lambda f, s: tools._aero(d, s, f, Path('/x'))[0][3]  # noqa: E731
        self.assertEqual(speed(T.freqs[AIRCRAFT][1], s), 'inmarsat_aero_105')
        own = lambda hz: T.at(AIRCRAFT).own.args([hz])  # noqa: E731
        self.assertEqual(speed(own(1546000000), s), 'inmarsat_aero_12')
        for hz, want in ((1545125000, '12'), (1545300000, '6'), (1546500000, '105')):
            self.assertEqual(speed(own(hz), {**s, 'speed': 'auto'}), 'inmarsat_aero_' + want)


class Find(unittest.TestCase):
    def test_it_finds_a_signal_beside_its_channel(self):
        for off, speed, db in ((0, 1200, 8), (-1700, 1200, 6), (2200, 600, 8), (1500, 5250, 8)):
            found = satmessages.find(signal(off, speed, db), speed)
            self.assertIsNotNone(found, (off, speed))
            self.assertLess(abs(found[0] - off), 120, (off, speed))

    def test_noise_a_thin_line_and_nothing_are_no_signal(self):
        noise = np.random.default_rng(3).normal(127.4, 10, satmessages.RATE * 2)
        tone = np.exp(2j * np.pi * satmessages.OFF / satmessages.RATE * np.arange(satmessages.RATE))
        line = noise + np.stack([tone.real, tone.imag], 1).ravel() * 5
        for speed in satmessages.WIDTH.values():
            for name, data in (('noise', noise), ('line', line)):
                self.assertIsNone(satmessages.find(data.clip(0, 255).astype(np.uint8).tobytes(), speed), (name, speed))
        self.assertIsNone(satmessages.find(b'', 1200))


class Files(unittest.TestCase):
    def test_damaged_files_go_and_the_rest_is_read(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / 'ACARS'
            folder.mkdir()
            (folder / '1.json').write_text(json.dumps({'plane_reg': '.N0CALL', 'label': 'H1', 'message': 'TEST'}))
            (folder / '2.json').write_text('{"plane_reg": ')
            (folder / '3.json').write_text('[]')
            (folder / '4.json').write_text('{"message": "NO SENDER"}')
            m = satmessages.Messages(Path(d))
            self.assertEqual(m.take(), [{'aircraft': 'N0CALL', 'label': 'H1', 'text': 'TEST'}])
            self.assertEqual(sorted(f.name for f in folder.iterdir()), ['2.json', '3.json', '4.json'], 'they may not be ready')
            for f in folder.iterdir():
                os.utime(f, (1, 1))
            self.assertEqual((m.take(), list(folder.iterdir())), ([], []))


if __name__ == '__main__':
    unittest.main()
