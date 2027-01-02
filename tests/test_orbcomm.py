"""Orbcomm satellites: what the tool shows of them, and how it ends."""
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from helper import ROOT, App

sys.path.insert(0, str(ROOT / 'sdr-scan'))
import known  # noqa: E402
import orbcomm  # noqa: E402
import tools  # noqa: E402

ORBCOMM = {'id': 'satellites', 'freq': 4}
LINE = 'Satellite FM114: above 45.0° N, 116.0° W, 715 km high, heard on '


def said(text, kind='I'):
    return '[23:36:01 - 01/01/2027] \x1b[32m(%s) %s\x1b[m\n' % (kind, text)


def channel(mhz, kind='I'):
    return said('Synchronization, Freq %f Mhz' % mhz, kind)


def place(number=114, lon=-116.0, lat=45.0, km=715.3):
    return said('SCID %d, Week Number 2043, Time Of Week 500694, Time 2019/03/08 19:04:36 - X 386369 Y 241635 Z 836599 - X -8363.663 Y -8372.149 Z -8368.991'
                ' - Lon %.1f, Lat %.1f, Alt %.1f - Az 317.9 El -51.9 Range 10906.9' % (number, lon, lat, km))


def log(a):
    return [x[2] for x in a.ask('tool?after=0&of=satellites')[1]['log']]


def start(a):
    assert a.ask('tool/config', ORBCOMM)[0] == 200
    return a.ask('tool/start', {'id': 'satellites'})


class OnThePage(unittest.TestCase):
    def test_a_satellite_shows_with_its_place_and_channels(self):
        with App() as a:
            self.assertEqual(start(a)[0], 200)
            a.until(lambda: LINE + '137.2875 and 137.7375 MHz' in log(a), 'both channels')
            self.assertEqual(sum(x.startswith('Satellite') for x in log(a)), 2, 'not every packet, only what is new')
            self.assertFalse([x for x in log(a) if 'curl' in x])
            r = a.ask('tool?after=0&of=satellites')[1]['results'][-1][2]
            self.assertEqual([c[:3] for c in r[0]], [['Satellite', 'FM114', ''], ['Above', '45.0° N, 116.0° W', '715 km high'], ['Heard on', '137.2875 and 137.7375 MHz', '']])
            c, = [c for c in a.commands() if c.startswith('satdump')]
            for part in ('live orbcomm_stx_auto_plotter ', '--source_id 00000001', '--frequency 137500000', '--gain 29.7', '--bias false'):
                self.assertIn(part, c)
            kept = a.data / 'tool' / 'orbcomm_stx_auto_plotter_plotter.frm'
            self.assertTrue(kept.is_symlink(), 'the raw data does not fill the disk')

    def test_stop_gives_the_dongle_to_a_scan_at_once(self):
        with App() as a:
            start(a)
            a.until(lambda: any(x.startswith(LINE) for x in log(a)), 'a satellite')
            a.ask('tool/stop', {})
            self.assertEqual(a.ask('tool')[1]['running'], '')
            self.assertEqual(a.ask('start', {'band': '9', 'minutes': 2})[0], 200)
            a.scanning()
            self.assertEqual(start(a)[0], 409, 'it asks before it stops a scan')
            self.assertNotIn('CLASH', ' '.join(a.commands()))

    def test_it_ends_when_the_dongle_gives_nothing_any_more(self):
        with App(SDR_SILENT='2') as a:          # the stand-in for SatDump hardly uses the processor, as the real one without a dongle
            start(a)
            a.until(lambda: a.ask('tool')[1]['running'] == '', 'the end')
            self.assertIn('SatDump gets nothing from the dongle any more.', log(a))
            self.assertFalse(list(a.data.glob('commands.log.dongle*')))

    def test_the_signal_index_names_this_tool(self):
        k = next(k for k in known.INDEX if k.name == 'Orbcomm satellites')
        self.assertEqual((k.tools, k.links), (('satellites',), ()))

    def test_dongles_with_one_number_are_refused(self):
        with App(FAKE_DONGLES='00000001,00000001') as a:
            code, r = start(a)
            self.assertNotEqual(code, 200)
            self.assertIn('number', r['error'])


class Sky(unittest.TestCase):
    def setUp(self):
        self.sky = orbcomm.Sky()

    def hear(self, now, mhz=137.25, **where):
        self.sky.read(channel(mhz), now)
        return self.sky.read(place(**where), now)

    def test_it_tells_once_a_minute_and_when_there_is_a_new_channel(self):
        self.assertIsNone(self.hear(1000), 'once can be a mistake')
        self.assertEqual(self.hear(1004), {'satellite': 114, 'lat': 45.0, 'lon': -116.0, 'km': 715, 'mhz': [137.25]})
        self.assertIsNone(self.hear(1008))
        self.assertIsNone(self.hear(1012, 137.3125))
        self.assertEqual(self.hear(1016, 137.3125)['mhz'], [137.25, 137.3125])
        self.assertIsNone(self.hear(1075))
        self.assertEqual(self.hear(1077, lat=46.0)['lat'], 46.0)

    def test_two_satellites_at_the_same_time(self):
        for now in (1000, 1004):
            one, two = self.hear(now), self.hear(now, 137.46, number=108, lat=-3.2, lon=7.0)
        self.assertEqual((one['satellite'], one['mhz'], two['satellite'], two['mhz'], two['lat']), (114, [137.25], 108, [137.46], -3.2))

    def test_a_channel_of_another_satellite_does_not_stay(self):
        for i in range(20):
            self.hear(1000 + i)
        self.hear(1030, 137.46)
        self.hear(1031, 137.46)
        self.assertEqual(self.hear(1100)['mhz'], [137.25])

    def test_a_satellite_that_changes_its_channel(self):
        for i in range(150):
            self.hear(1000 + i)
        for i in range(20):
            self.hear(1150 + i, 137.8)
        self.assertEqual(self.hear(1260, 137.8)['mhz'], [137.8])

    def test_a_new_pass_starts_again(self):
        self.hear(1000)
        self.hear(1004)
        self.assertIsNone(self.hear(9000, 137.8))
        self.assertEqual(self.hear(9004, 137.8)['mhz'], [137.8])

    def test_damaged_and_other_lines_say_nothing(self):
        self.assertIsNone(self.sky.read(place(), 1000), 'no channel yet')
        self.sky.read(channel(137.25, 'T'), 1000)       # the same packet, told by another part of SatDump
        self.assertEqual(self.sky.channel, 0)
        for _ in range(3):
            self.assertIsNone(self.hear(1000, km=5000.0))
            self.assertIsNone(self.sky.read(said('Channels 0 : 137.250000 Mhz, 137.225000 Mhz, '), 1000))


class Dongle(unittest.TestCase):
    def test_a_dongle_that_was_pulled_out(self):
        with tempfile.NamedTemporaryFile() as f:
            p = subprocess.Popen(['sleep', '30'], stdin=f)
            self.addCleanup(lambda: (p.kill(), p.wait()))
            self.assertFalse(orbcomm.unplugged(p.pid))
            with mock.patch.object(orbcomm.os, 'readlink', lambda _: '/dev/bus/usb/999/999'):
                self.assertTrue(orbcomm.unplugged(p.pid))
            self.assertLess(orbcomm.work(p.pid), 1)

    def test_satdump_ends_at_once_without_its_dongle(self):
        p = subprocess.Popen(['sleep', '30'])
        self.addCleanup(lambda: (p.kill(), p.wait()))
        with mock.patch.object(orbcomm, 'unplugged', lambda _: True), mock.patch('builtins.print') as told:
            orbcomm.guard(p)
        self.assertEqual(p.poll(), -15)
        told.assert_called_once()

    def test_a_busy_program_goes_on(self):
        p = subprocess.Popen([sys.executable, '-c', 'while True: pass'])
        self.addCleanup(lambda: (p.kill(), p.wait()))
        with mock.patch.object(orbcomm, 'SILENT', 1), mock.patch('builtins.print'):
            threading.Thread(target=orbcomm.guard, args=(p,), daemon=True).start()
            time.sleep(4)
            self.assertIsNone(p.poll())


class Words(unittest.TestCase):
    def test_lines_in_plain_words(self):
        for line, want in (
                ('{"satellite": 100, "lat": -1.26, "lon": 0.0, "km": 780, "mhz": [137.46]}', 'Satellite number 30: above 1.3° S, 0.0° E, 780 km high, heard on 137.46 MHz'),
                (said('Could not find a handler for source type : rtlsdr!', 'E'), 'No dongle found.'), (said('CPU Does not support AVX2. Extension plugin NOT loading!', 'E'), ''),
                ('SatDump gets nothing from the dongle any more.\n', 'SatDump gets nothing from the dongle any more.')):
            self.assertEqual(tools.read_orbcomm(line), want)
        self.assertIsNone(tools.orbcomm_result('SatDump stopped', ''))


if __name__ == '__main__':
    unittest.main()
