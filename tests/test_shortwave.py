"""Below 24 MHz with an RTL-SDR Blog V3: the scans, and the tool for aircraft far away."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from helper import ROOT, App

sys.path.insert(0, str(ROOT / 'sdr-scan'))
import detect  # noqa: E402
import heatmap  # noqa: E402
import shortwave  # noqa: E402
import tools  # noqa: E402

V3 = {'serial': '00000001', 'values': {'direct': 'q'}}


class Radio:
    """A dongle that hears one steady station in noise."""

    def __init__(self, station, loud=20.):
        self.station, self.loud, self.hz, self.rng = station, loud, 0, np.random.default_rng(1)

    def tune(self, hz):
        self.hz = hz

    def read(self, size):
        n = size // 2
        x = self.rng.normal(0, 3, n) + 1j * self.rng.normal(0, 3, n)
        if abs(self.station - self.hz) < shortwave.RATE / 2:
            x += self.loud * np.exp(2j * np.pi * (self.station - self.hz) * np.arange(n) / shortwave.RATE)
        return np.stack([x.real, x.imag], 1).__add__(127.5).round().clip(0, 255).astype(np.uint8).tobytes()


def one_line(radio, lo, hi, step, crop=.3):
    whole, plan = shortwave.parts(lo, hi, step, crop)
    return plan, shortwave.sweep(radio, whole, plan, 0)


class Scan(unittest.TestCase):
    def test_a_station_shows_at_its_own_frequency(self):
        for station in (600e3, 5.0e6, 8.927e6, 11.9e6):
            plan, found = one_line(Radio(station), .5e6, 12e6, 5e3)
            f = np.concatenate([p.low + (np.arange(p.steps) + .5) * p.size for p in plan])
            level = np.concatenate([10 * np.log10(m) for _, m in found])
            self.assertLess(abs(f[level.argmax()] - station), 2 * plan[0].size, station)
            self.assertGreater(level.max() - np.median(level), 30)
            self.assertLess(np.sort(level)[-8] - np.median(level), 6, 'only there')

    def test_the_parts_cover_the_range_without_holes(self):
        for lo, hi, step, crop in ((.5e6, 24e6, 1e3, .3), (.5e6, 28.8e6, 100e3, 0), (5e6, 5.1e6, 1e3, .7), (8.8e6, 9e6, 5e3, .5)):
            whole, plan = shortwave.parts(lo, hi, step, crop)
            self.assertEqual(plan[0].low, lo)
            for a, b in zip(plan, plan[1:]):
                self.assertAlmostEqual(a.low + a.steps * a.size, b.low, 3)
            last = plan[-1]
            self.assertGreaterEqual(last.low + last.steps * last.size, hi - 1)
            self.assertLess(last.low + last.steps * last.size, hi + len(plan) * 2 * last.size + 1)
            self.assertLessEqual(last.size, step)
            self.assertLessEqual(last.steps, whole)

    def test_the_levels_are_on_the_scale_of_rtl_power(self):
        # rtl_power: 10 log10 of |FFT of 256 times the sample, divided by the number of steps| squared, divided by the sample rate
        plan, found = one_line(Radio(0, 0), 8e6, 9e6, 5e3)
        self.assertAlmostEqual(float(np.mean(10 * np.log10(found[0][1]))), 10 * np.log10(65536 * 18 / 1024 / 2.8e6), delta=.5)

    def test_the_lines_make_a_map_with_the_signal_in_it(self):
        tmp = Path(tempfile.mkdtemp())
        out = list(shortwave.lines(Radio(8.927e6), 5e6, 12e6, 5e3, .3, 1, 4))
        rows = [[*x.split(', ')] for x in out]
        hops = len({r[2] for r in rows})
        for i, r in enumerate(rows):                       # as if each line took 10 seconds
            r[1] = '12:%02d:%02d' % divmod(i // hops * 10, 60)
        (tmp / 'a.csv').write_text(''.join(', '.join(r) + '\n' for r in rows))
        self.assertGreater(heatmap.render(str(tmp / 'a.csv'), str(tmp / 'a.png'))['sweeps'], 1)
        f = [x['mhz'] for x in detect.find(str(tmp / 'a.csv'))['signals']]
        self.assertTrue(any(abs(x - 8.927) < .01 for x in f), f)

    def test_the_setting_chooses_the_program_and_only_below_24_mhz(self):
        low = {'band': 'custom', 'low': 5, 'high': 12, 'minutes': 2}
        with App() as a:
            self.assertEqual(a.ask('start', low)[0], 400)
            self.assertEqual(a.ask('settings', V3)[0], 200)        # no risk: nothing can break, so no question
            self.assertEqual(a.ask('start', low)[0], 200)
            c = a.until(lambda: [c for c in a.commands() if c.startswith('shortwave ')], 'the scan')[0]
            self.assertIn('-f 5000000:12000000:', c)
            self.assertNotIn('-D', c.split())
            a.ask('stop', {})
            a.until(lambda: not a.state()['job'] and a.state()['maps'], 'the map')
            a.ask('start', {'band': '9', 'minutes': 2})
            c = a.until(lambda: [c for c in a.commands() if c.startswith('rtl_power ')], 'the scan above 24 MHz')[0]
            self.assertNotIn('-D', c.split())


    def test_with_two_dongles_the_right_one_scans_each_range(self):
        with App(FAKE_DONGLES='00000001,SDR2') as a:
            low = {'band': 'custom', 'low': 5, 'high': 12, 'minutes': 2}
            code, r = a.ask('start', low)
            self.assertEqual(code, 400)
            self.assertIn('direct sampling', r['error'])
            a.ask('settings', {**V3, 'serial': 'SDR2'})
            for q, want in ((low, 'shortwave '), ({'band': '9', 'minutes': 2}, 'rtl_power ')):
                self.assertEqual(a.ask('start', q)[0], 200)
                c = a.until(lambda w=want: [c for c in a.commands() if c.startswith(w)], want)[0]
                self.assertIn(' -d %d ' % (want == 'shortwave '), c)
                a.ask('stop', {})
                a.until(lambda: not a.state()['job'], 'the stop')
            self.assertEqual(a.ask('tool/start', {'id': 'hfdl'})[0], 200)
            self.assertIn('-D -d 1 ', a.until(lambda: [c for c in a.commands() if c.startswith('rtl_sdr ')], 'the tool')[0])

    def test_the_dongle_gets_the_right_input_before_it_is_tuned_and_is_closed_after(self):
        calls = []

        class Library:
            def __getattr__(self, name):
                def call(*args):
                    calls.append((name[7:], *(x.value if hasattr(x, 'value') else x for x in args[1:])))
                    if name == 'rtlsdr_read_sync':
                        args[3]._obj.value = args[2]
                    return -1 if name == 'rtlsdr_reset_buffer' and self.broken else 0
                return call
        lib = Library()
        lib.broken = False
        with mock.patch('ctypes.CDLL', lambda _: lib), mock.patch('ctypes.util.find_library', lambda _: 'x'), mock.patch('builtins.print'):
            shortwave.main('-f 5000000:6000000:5000 -i 1 -e 1 -d 1 -g 29.7 -p 5 -T -c 0.3 -'.split())
            names = [c[0] for c in calls]
            self.assertEqual(calls[:5], [('open', 1), ('set_direct_sampling', 2), ('set_freq_correction', 5), ('set_bias_tee', 1), ('set_sample_rate', 2800000)])
            self.assertLess(names.index('reset_buffer'), names.index('set_center_freq'))
            self.assertEqual((names[-1], names.count('close')), ('close', 1))
            calls.clear()
            lib.broken = True
            with self.assertRaises(OSError):
                shortwave.main('-f 5000000:6000000:5000 -'.split())
            self.assertIn(('set_bias_tee', 0), calls)
            self.assertEqual(calls[-1][0], 'close')


class Aircraft(unittest.TestCase):
    def start(self, a):
        return a.ask('tool/start', {'id': 'hfdl'})

    def test_it_needs_the_input_of_a_v3_and_says_so(self):
        with App() as a:
            for v in ('off', 'on'):
                a.ask('settings', {'serial': '00000001', 'values': {'direct': v}, 'sure': ['direct']})
                code, r = self.start(a)
                self.assertEqual(code, 400)
                self.assertIn('RTL-SDR Blog V3', r['error'])
            self.assertFalse([c for c in a.commands() if c.startswith('rtl_sdr')])

    def test_a_scan_goes_on_when_the_tool_cannot_start(self):
        with App() as a:
            a.ask('daily', {'on': True})
            a.scanning()
            self.assertEqual(a.ask('tool/start', {'id': 'hfdl', 'stop_scan': True})[0], 400)
            self.assertEqual(a.state()['job']['phase'], 'scanning')

    def test_it_listens_shows_text_and_gives_the_dongle_back(self):
        with App() as a:
            a.ask('settings', {**V3, 'values': {'direct': 'q', 'ppm': '5'}})
            a.ask('daily', {'on': True})
            a.scanning()
            self.assertEqual(self.start(a)[0], 409)                # a scan runs: it asks first
            self.assertEqual(a.ask('tool/start', {'id': 'hfdl', 'stop_scan': True})[0], 200)
            lines = lambda: [x[2] for x in a.ask('tool')[1]['log']]     # noqa: E731
            a.until(lambda: 'flight XX1234: at -31.500, 12.250' in lines() and 'Ground station Johannesburg, South Africa: heard' in lines(), 'the text')
            c = next(c for c in a.commands() if c.startswith('rtl_sdr '))
            self.assertEqual(c, 'rtl_sdr -D -d 0 -f 8901000 -s 250000 -p 5 -')
            n = len(a.commands())
            a.ask('tool/stop', {'resume': True})
            a.until(lambda: any(c.startswith('rtl_power') for c in a.commands()[n:]), 'the scan to go on')
            self.assertFalse([c for c in a.commands() if 'CLASH' in c])

    def test_every_group_of_channels_fits_in_what_the_dongle_hears(self):
        for name, f in tools.HFDL:
            khz = [int(x) for x in f]
            self.assertEqual(khz, sorted(khz), name)
            self.assertLessEqual(khz[-1] - khz[0], 200, name)      # of 250 kHz, the edges are weak

    def test_what_it_sends_becomes_text(self):
        gs, ac = {'type': 'Ground station', 'id': 8}, {'type': 'Aircraft', 'id': 23, 'ac_info': {'icao': '00A1B2'}}
        data = {'type': {'id': 13}, 'src': ac, 'dst': gs}
        for d, want in (
                ({'spdu': {'src': gs}}, 'Ground station Johannesburg, South Africa: heard'),
                ({'spdu': {'src': {'id': 99}}}, 'Ground station number 99: heard'),
                ({'lpdu': {**data, 'hfnpdu': {'flight_id': 'XX1234', 'pos': {'lat': -31.5, 'lon': 12.25}}}}, 'flight XX1234: at -31.500, 12.250'),
                ({'lpdu': {**data, 'hfnpdu': {'flight_id': '      ', 'pos': {'lat': -31.5, 'lon': 12.25}}}}, 'Aircraft 00A1B2: at -31.500, 12.250'),
                ({'lpdu': {**data, 'hfnpdu': {'flight_id': 'XX1234', 'pos': {'lat': 180, 'lon': 180}}}}, ''),
                ({'lpdu': {**data, 'hfnpdu': {'acars': {'reg': '.ZS-TST', 'flight': 'XX1234', 'msg_text': 'A\r\nB'}}}}, 'flight XX1234, ZS-TST: A B'),
                ({'lpdu': {'type': {'id': 0x8f}, 'src': ac, 'ac_info': {'icao': '00A1B2'}}}, 'Aircraft 00A1B2: asks for a connection'),
                ({'lpdu': {'err': True}}, ''), ({'lpdu': data}, ''), ({}, ''), ('x', ''), (None, '')):
            self.assertEqual(tools.read_hfdl(json.dumps({'hfdl': d})), want, d)
        self.assertEqual(tools.read_hfdl('Unable to initialize input'), 'Unable to initialize input')
        self.assertEqual(tools.read_hfdl('[1, 2]'), '')
        self.assertEqual(tools.read_hfdl('dumphfdl 1.7.0'), '')

    def test_apply_counts_the_input_of_the_dongle(self):
        with App() as a:
            a.ask('settings', V3)
            self.start(a)
            waits = lambda: next(t for t in a.ask('tool')[1]['tools'] if t['id'] == 'hfdl')['waits']     # noqa: E731
            self.assertFalse(waits())
            a.ask('settings', {'serial': '00000001', 'values': {'direct': 'off'}})
            self.assertTrue(waits())


if __name__ == '__main__':
    unittest.main()
