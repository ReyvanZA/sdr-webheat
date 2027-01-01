"""Mobile masts: what the tool shows, and what it never does."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helper import ROOT, App

sys.path.insert(0, str(ROOT / 'sdr-scan'))
import masts  # noqa: E402
import tools  # noqa: E402

# from the real program, with the recording of a real 4G mast that its makers supply
REAL = '''Detected the following cells:
DPX:TDD/FDD; A: #antenna ports C: CP type ; P: PHICH duration ; PR: PHICH resource type
DPX CID A      fc   freq-offset RXPWR C nRB P  PR CrystalCorrectionFactor
FDD 301 2 1815.3M         14.3k   -15 N 100 N one 1.0000078641114584777
'''
GSM = {'kind': '2G', 'cell': 12345, 'area': 100, 'country': 240, 'network': 8, 'strength': -60, 'mhz': 937.4}


def lines(a):
    return [x[2] for x in a.ask('tool')[1]['log']]


class Running(unittest.TestCase):
    def test_it_lists_a_4g_mast_once_and_gives_the_dongle_back(self):
        with App() as a:
            a.ask('settings', {'serial': '00000001', 'values': {'gain': '19.7', 'ppm': '5'}})
            self.assertEqual(a.ask('tool/start', {'id': 'masts'})[0], 200)
            a.until(lambda: len([c for c in a.commands() if '-s 796000000' in c]) >= 2, 'a second round')
            found = lines(a)
            self.assertEqual([x for x in found if 'mast' in x and 'cell' in x], ['4G mast, cell 301: 796 MHz, 10 MHz wide, strength -15 dB'])
            self.assertEqual(len([x for x in found if x.startswith('1 mast heard')]), 1)
            first = next(c for c in a.commands() if c.startswith('CellSearch'))
            self.assertEqual(first, 'CellSearch -i 0 -s 796000000 -n 2 -g 20')
            a.ask('tool/stop', {})
            self.assertEqual(a.ask('tool')[1]['running'], '')
            self.assertFalse([c for c in a.commands() if 'CLASH' in c])
            self.assertFalse(list(a.data.glob('commands.log.dongle*')))

    def test_the_advice_stays_the_same_after_you_follow_it(self):
        # CellSearch would apply a correction twice, and then find nothing or ask for 0
        with App() as a:             # its dongle is off by 4 ppm
            for ppm, said in (('0', 'Fill in 4 at'), ('4', 'correction of your dongle is right'), ('30', 'Fill in 4 at')):
                a.ask('settings', {'serial': '00000001', 'values': {'ppm': ppm}})
                a.ask('tool/start', {'id': 'masts'})
                a.until(lambda s=said: any(s in x for x in lines(a)), said)
                a.ask('tool/stop', {})
            self.assertFalse([c for c in a.commands() if c.startswith('CellSearch') and ' -c ' in c])

    def test_a_scan_can_start_right_after_it(self):
        with App() as a:
            a.ask('tool/start', {'id': 'masts'})
            a.until(lambda: any('cell 301' in x for x in lines(a)), 'a mast')
            a.ask('tool/stop', {})
            self.assertEqual(a.ask('start', {'band': '9', 'minutes': 2})[0], 200)
            a.scanning()
            self.assertFalse([c for c in a.commands() if 'CLASH' in c])

    def test_without_a_dongle_it_says_so(self):
        with App(FAKE_CRASH='1') as a:
            a.ask('tool/start', {'id': 'masts'})
            a.until(lambda: any('stopped by itself' in x for x in lines(a)), 'the message')
            self.assertIn('Error: usb_open error -3', lines(a))

    def test_it_never_gives_power(self):
        with App() as a:
            a.ask('settings', {'serial': '00000001', 'values': {'bias': 'on'}, 'sure': ['bias']})
            a.ask('tool/start', {'id': 'masts'})
            a.until(lambda: any('cannot put power' in x for x in lines(a)), 'the remark')


class Finding(unittest.TestCase):
    def test_the_table_of_the_real_program(self):
        m, = masts.table(REAL)
        self.assertEqual((m['cell'], m['mhz'], m['strength'], m['blocks'], round(m['ppm'])), (301, 1815.3, -15, 100, -8))
        self.assertEqual(masts.table('No LTE cells were found...\n'), [])

    def test_the_recordings_hold_every_channel(self):
        for first, last, count in ((925.2, 959.8, 174), (921.2, 924.8, 19)):
            got = {round(m + n * .2, 1) for m in masts.middles(first, last) for n in masts.USED}
            want = {round(first + n * .2, 1) for n in range(count)}
            self.assertEqual(max(want), last)
            self.assertFalse(want - got)

    def test_a_mast_shows_again_only_when_its_strength_changed(self):
        said = []
        rounds = iter([[GSM], [{**GSM, 'strength': -62}], [], [{**GSM, 'strength': -50}]])
        with mock.patch.object(masts, 'find_2g', lambda *_: next(rounds)), mock.patch.object(masts, 'tell', said.append), \
                mock.patch.object(masts, 'middles', lambda *_: [937]), self.assertRaises(StopIteration):
            masts.watch('2g', '0', 'auto', 0, Path('/'), [1, 2])
        self.assertEqual([x.get('strength', x.get('round')) for x in said], [-60, 1, 0, -50, 1])

    def test_the_recording_of_2g_never_stays(self):
        def program(command, **_):
            if command[0] == 'rtl_sdr':
                Path(command[-1]).write_bytes(b'x')
                self.assertEqual(command[1:9], ['-d', '1', '-f', '936900000', '-s', '2000000', '-n', '10000000'])
                return ''
            return 'CPU Features: AVX+\n' + json.dumps(GSM)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(masts, 'run', program):
            self.assertEqual(masts.find_2g('1', 'auto', 0, 937, Path(d)), [GSM])
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_the_recording_goes_away_after_stop_too(self):
        def program(command, **_):
            Path(command[-1]).write_bytes(b'x')
            sys.exit(0)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(masts, 'run', program):
            with self.assertRaises(SystemExit):
                masts.find_2g('0', 'auto', 0, 937, Path(d))
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_a_correction_on_the_edge_does_not_repeat(self):
        said = []
        rounds = iter([[{'kind': '4G', 'cell': 1, 'mhz': 796.0, 'strength': -9, 'ppm': x}] for x in (41.4, 41.6, 41.4, 47)])
        with mock.patch.object(masts, 'find_4g', lambda *_: next(rounds)), mock.patch.object(masts, 'tell', said.append), self.assertRaises(StopIteration):
            masts.watch('4g', '0', 'auto', 0, Path('/'), [796])
        self.assertEqual([x['ppm'] for x in said if 'round' in x], [41, 47])

    def test_it_never_follows_a_phone(self):
        # the scanner of gr-gsm also follows the channels that single phones get. Nothing here may use it or such parts
        text = (ROOT / 'sdr-scan/masts.py').read_text().replace('(grgsm_scanner)', '')
        for x in ('grgsm_', 'sdcch', 'tch_', 'immediate', 'decrypt', 'extract_cmc', 'socket'):
            self.assertNotIn(x, text.lower())


class Reading(unittest.TestCase):
    def test_2g_and_railway(self):
        self.assertEqual(tools.read_mast(json.dumps(GSM)), '2G mast of Telenor: 937.4 MHz, cell 12345, area 100, strength -60 dB')
        self.assertEqual(tools.read_mast(json.dumps({**GSM, 'mhz': 921.8, 'network': 21})), 'Railway mast of Trafikverket: 921.8 MHz, cell 12345, area 100, strength -60 dB')
        self.assertIn('2G mast of network 901-02: ', tools.read_mast(json.dumps({**GSM, 'country': 901, 'network': 2})))

    def test_the_frequency_correction(self):
        def said(**d):
            return tools.read_mast(json.dumps({'round': 2, 'kind': '4g', **d}))
        self.assertEqual(said(ppm=42, set=0), '2 masts heard in this round. Your dongle is off by 42 ppm. Fill in 42 at Frequency correction in Settings.')
        self.assertEqual(said(ppm=42, set=41), '2 masts heard in this round. The frequency correction of your dongle is right.')

    def test_other_text(self):
        self.assertIn('first choose a 4G band', tools.read_mast('{"round":0,"kind":"2g"}'))
        self.assertNotIn('4G', tools.read_mast('{"round":0,"kind":"4g"}'))
        self.assertEqual(tools.read_mast('Examining center frequency 796 MHz'), '')
        self.assertEqual(tools.read_mast('Error: no dongle'), 'Error: no dongle')


if __name__ == '__main__':
    unittest.main()
