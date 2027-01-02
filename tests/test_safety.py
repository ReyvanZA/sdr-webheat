"""Ship safety messages (Inmarsat-C): finding the signal, putting messages together, and what never shows."""
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

import numpy as np

import inmarsat_signal as sea
from helper import FAKES, ROOT, App

sys.path.insert(0, str(ROOT / 'sdr-scan'))
import inmarsat  # noqa: E402
import tools  # noqa: E402

A, B, AREA = 0xB1, 0xB2, 0x31


def packet(half, number, text, n=1, more='0', kind=AREA, form=0):
    return {'packetDescriptor': half, 'payload': {'presentation': form, 'data': text},
            'packetVars': {'messageType': str(kind), 'messageId': str(number), 'packetNo': str(n), 'continuation': more, 'priority': '1'}}


def told(call, *a):
    """What it prints."""
    with mock.patch.object(inmarsat, 'tell') as t:
        call(*a)
    return [c.kwargs for c in t.call_args_list]


class Signal(unittest.TestCase):
    def test_it_finds_and_reads_a_signal_that_is_off_drifts_and_is_weak(self):
        sent = np.random.default_rng(3).integers(0, 2, 12000)
        for hz, db in ((-10500, 12), (0, 8), (2600, 7), (9800, 20)):
            x = sea.wave(sent, hz, db, drift=2, clock=50e-6)
            found = inmarsat.find(x[:inmarsat.SEARCH])
            self.assertAlmostEqual(found, hz, delta=5)
            b = inmarsat.Bits(found)
            got = np.concatenate([b(x[i:i + 24000]) for i in range(0, len(x) - 23999, 24000)])
            wrong = min(abs(way - np.mean(got[4000:10000] != sent[4000 + k:10000 + k])) for k in range(-6, 3) for way in (0, 1))
            self.assertLess(wrong, .003, (hz, db))
            self.assertAlmostEqual(b.snr, db, delta=1.2)

    def test_noise_silence_and_a_steady_tone_are_no_signal(self):
        n = np.arange(inmarsat.SEARCH)
        tone = 300 * np.exp(2j * np.pi * 1000 / 48000 * n)
        for k in range(8):
            self.assertIsNone(inmarsat.find(sea.noise(2, seed=k)))
            self.assertIsNone(inmarsat.find(sea.noise(2, seed=k) + tone / 2 ** k))
        self.assertIsNone(inmarsat.find(np.zeros(inmarsat.SEARCH, complex)))
        x = sea.wave(np.random.default_rng(3).integers(0, 2, 2500), -4000, 12)[:inmarsat.SEARCH]
        self.assertAlmostEqual(inmarsat.find(x + tone), -4000, delta=5)

    def test_it_says_what_it_hears_and_goes_on_looking(self):
        sent = np.random.default_rng(3).integers(0, 2, 12000)
        x = np.concatenate([sea.noise(21), sea.wave(sent, 500, 10), sea.noise(6), sea.wave(sent, -7000, 16)])
        r = inmarsat.Receiver(mock.Mock())
        said = told(lambda: [r.hear(x[i:i + 24000]) for i in range(0, len(x) - 23999, 24000)])
        self.assertEqual([s['state'] for s in said], ['none', 'signal', 'lost', 'signal'])
        self.assertAlmostEqual(said[1]['db'], 10, delta=1)
        self.assertAlmostEqual(said[3]['db'], 16, delta=1)


class Messages(unittest.TestCase):
    def setUp(self):
        self.m, self.now = inmarsat.Messages(), 0.

    def add(self, *a, **k):
        self.now += 1
        return self.m.add(packet(*a, **k), self.now)

    def test_parts_of_two_messages_come_mixed_and_in_any_order(self):
        for x in ((A, 1, 'one ', 1, '1'), (A, 2, 'two '), (B, 1, 'goes ', 1, '1'), (B, 1, 'here', 2)):
            out = self.add(*x)
        self.assertEqual((out['whole'], out['text']), (False, 'one goes  [...] here'))
        self.assertEqual(self.add(B, 2, 'ends')['text'], 'two ends')

    def test_a_repeat_shows_only_when_it_fills_something_in(self):
        self.add(A, 1, 'one ', 1, '1')
        self.add(B, 1, 'two ', 1, '1')
        for _ in range(3):                     # the same piece is missing each time
            self.add(A, 1, 'one ', 1, '1')
            out = self.add(B, 1, 'four', 2)
            self.assertEqual(out and out['text'], 'one two  [...] four' if _ == 0 else None)
        whole = self.add(A, 1, 'three ', 2)
        self.assertEqual((whole['whole'], whole['text']), (True, 'one two three four'))
        for x in ((A, 1, 'one ', 1, '1'), (B, 1, 'two ', 1, '1'), (A, 1, 'three ', 2), (B, 1, 'four', 2)):
            self.assertIsNone(self.add(*x))
        self.add(A, 1, 'a new one ')           # the numbers start again after a while
        self.assertEqual(self.add(B, 1, 'with this number')['text'], 'a new one with this number')

    def test_a_message_is_forgotten_after_half_a_day(self):
        self.add(A, 1, 'x ')
        self.assertTrue(self.add(B, 1, 'y'))
        self.now += 13 * 3600
        self.m.late(self.now)
        self.assertEqual(self.add(B, 1, 'y')['text'], '[...] y')

    def test_a_message_without_an_end_shows_after_five_minutes(self):
        self.add(A, 1, 'start ', 1, '1')
        self.assertEqual(self.m.late(self.now + 200), [])
        self.assertEqual([(x['whole'], x['text']) for x in self.m.late(self.now + 400)], [(False, 'start  [...]')])
        self.assertEqual(self.m.late(self.now + 900), [])

    def test_only_messages_to_all_ships(self):
        for kind in range(256):
            self.add(A, kind, 'secret', kind=kind)
            self.assertEqual(bool(self.add(B, kind, 'text', kind=kind)), kind in tools.TO_SHIPS, hex(kind))
        self.assertFalse({0x02, 0x23, 0x33, 0x72} & tools.TO_SHIPS.keys())        # FleetNET

    def test_data_that_is_no_text_does_not_show_as_letters(self):
        self.add(A, 1, 'x#~', form=7)
        self.assertIsNone(self.add(B, 1, '$(1f)', form=7))

    def test_lines_of_stdcdec(self):
        self.assertEqual(inmarsat.clean('SECURITE  \n\nWIND (10) KNOTS\n\n\n\n\n\nPART (2)\n\n'), 'SECURITE\nWIND (10) KNOTS\n\nPART (2)')

    def test_a_long_message_comes_in_parts_and_loses_nothing(self):
        for text in ('word ' * 400, 'x' * 1500, '\n'.join('line %d' % i for i in range(300))):
            p = inmarsat.pieces(text)
            self.assertTrue(len(p) > 2 and all(0 < len(x) <= inmarsat.ROOM for x in p))
            self.assertEqual(''.join(p).replace('\n', ''), text.replace('\n', ''))
            # and with the longest heading, it still fits in a line of the output
            for kind in tools.TO_SHIPS:
                said = told(inmarsat.show, {'kind': kind, 'number': 65535, 'urgent': 3, 'whole': False, 'text': text})
                self.assertLess(max(len(tools.read_safety(json.dumps(x))) for x in said), 500)


class Lines(unittest.TestCase):
    def test_what_the_output_says(self):
        def read(**d):
            return tools.read_safety(json.dumps(d))
        self.assertEqual(read(kind=0x14, number=9, urgent=3, whole=True, text='MAYDAY'), 'Distress: distress alert, number 9\nMAYDAY')
        self.assertEqual(read(kind=AREA, number=9, urgent=1, whole=False, text='A [...]'), 'Safety: warning or forecast for a sea region, number 9, not complete\nA [...]')
        self.assertEqual(read(more='the rest'), 'the rest')
        self.assertEqual(read(state='signal', db=9), 'Signal found, 9 dB above the noise.')
        self.assertIn('weak', read(state='signal', db=3))
        self.assertIn('Atlantic, east', read(state='reading', satellite=1, channel=1))
        self.assertIn('single ships', read(state='reading', satellite=1, channel=2))
        self.assertIn('aerial', read(state='none'))
        self.assertIn('goes on looking', read(state='lost'))
        self.assertEqual([tools.read_safety(x) for x in ('text at the start', 'OSError: no')], ['', 'OSError: no'])

    def test_both_lists_of_kinds_agree(self):
        self.assertEqual(inmarsat.TO_ALL, set(tools.TO_SHIPS))


class Running(unittest.TestCase):
    def test_it_shows_messages_for_all_ships_and_no_mail_and_ends_everything(self):
        with App() as a:
            a.ask('settings', {'serial': '00000001', 'values': {'gain': '19.7', 'ppm': '5', 'bias': 'on'}, 'sure': ['bias']})
            a.ask('tool/config', {'id': 'safety', 'freq': 2})
            self.assertEqual(a.ask('tool/start', {'id': 'safety'})[0], 200)
            want = 'Safety: warning or forecast for a sea region, number 7\nSECURITE\nTEST REGION GALE WARNING\nWIND 8'
            a.until(lambda: want in [x[2] for x in a.ask('tool')[1]['log']], 'the message')
            self.assertIn('rtl_fm -d 0 -f 1541.45M -M raw -s 48000 -F 9 -g 19.7 -p 5 -T -', a.commands())
            # a program that breaks on a damaged message starts again
            count = len([c for c in a.commands() if c.startswith('stdc_parser')])
            subprocess.run(['pkill', '-f', str(FAKES / 'stdc_parser')], check=True)
            a.until(lambda: len([c for c in a.commands() if c.startswith('stdc_parser')]) > count, 'the program to start again')
            a.ask('tool/stop', {})
            log = a.ask('tool')[1]['log']
            self.assertEqual(len([x for x in log if x[2] == want]), 1)
            self.assertNotRegex(json.dumps(log), 'PRIVATE|FLEETNET|PAID')
            self.assertNotEqual(subprocess.run(['pgrep', '-f', str(FAKES / 'stdc_')], stdout=subprocess.DEVNULL).returncode, 0)

    def test_it_ends_with_the_dongle(self):
        r = subprocess.run([sys.executable, str(ROOT / 'sdr-scan/inmarsat.py')], input=bytes(300000), capture_output=True, timeout=20,
                           env={**os.environ, 'PATH': '%s:%s' % (FAKES, os.environ['PATH']), 'FAKE_LOG': '/dev/null'})
        self.assertEqual((r.returncode, r.stderr), (0, b''))


if __name__ == '__main__':
    unittest.main()
