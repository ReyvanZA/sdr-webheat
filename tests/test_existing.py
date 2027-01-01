"""What the app did before the harness, at its outer edges. It must keep doing this."""
import gzip
import time
import unittest

from helper import App


def phase(a):
    return (a.state()['job'] or {}).get('phase')


class Existing(unittest.TestCase):
    def test_band_scan_makes_a_map_with_levels_and_signals(self):
        with App(FAKE_SECONDS='1') as a:
            code, _ = a.ask('start', {'band': '9', 'minutes': 2, 'comment': 'Attic'})
            self.assertEqual(code, 200)
            m = a.until(lambda: not a.state()['job'] and a.state()['maps'], 'the map')[0]
            self.assertTrue(m['title'].startswith('FM radio, '))
            self.assertEqual(m['comment'], 'Attic')
            self.assertEqual(m['levels'][0][0], 'Whole scan')
            self.assertAlmostEqual(m['levels'][0][1], -19.5, delta=.4)   # noise is -20 to -19
            self.assertIn('FM radio', [x[0] for x in m['levels']])
            s = a.ask('signals/' + m['name'])[1]
            self.assertIn('always', [x['kind'] for x in s['signals']])
            self.assertEqual(a.ask('full/' + m['name'])[1][:8], b'\x89PNG\r\n\x1a\n')
            self.assertEqual(a.ask('maps/' + m['name'] + '?v=even')[0], 200)

    def sweeps(self, a):
        """The lines that are on the disk now, in the log of the scan that runs."""
        n = 0
        for f in (a.data / 'raw').glob('*.csv.gz'):
            try:
                with gzip.open(f, 'rt') as g:
                    for line in g:
                        n += line.startswith('20') and line.endswith('\n')
            except EOFError:
                pass
        return n

    def test_what_is_measured_is_on_the_disk_at_once(self):
        """Or the first picture of a daily scan has nothing to show, and a restart loses it."""
        with App() as a:
            self.assertEqual(a.ask('plan', {'mode': 'one', 'band': 'custom', 'low': 25, 'high': 170, 'now': True})[0], 200)
            a.scanning()
            a.until(lambda: self.sweeps(a) >= 20, 'the log', 4)
            self.assertEqual(phase(a), 'scanning')
            before = self.sweeps(a)
            a.stop()
            a.start()
            a.until(lambda: a.state()['maps'], 'the picture after the restart', 15)
            self.assertGreaterEqual(self.sweeps(a), before)

    def test_quick_lines_are_on_the_disk_at_once_too(self):
        with App() as a:
            self.assertEqual(a.ask('plan', {'mode': 'one', 'band': 'custom', 'low': 144, 'high': 144.2, 'now': True})[0], 200)
            a.scanning()
            a.until(lambda: self.sweeps(a) >= 22, 'the log', 5)   # the last ones come every .3 seconds, without a pause

    def test_a_scan_tries_again_soon_when_there_was_nothing_to_draw_yet(self):
        with App(SDR_FIRST_DRAW='1', FAKE_LATE='4') as a:
            a.ask('daily', {'on': True})
            a.scanning()
            time.sleep(2)
            self.assertFalse(a.state()['maps'])
            a.until(lambda: a.state()['maps'], 'the picture', 15)
            self.assertEqual(phase(a), 'scanning')

    def test_daily_scan_starts_stops_and_resumes(self):
        with App() as a:
            a.ask('daily', {'on': True})
            a.scanning()
            a.ask('stop', {})
            a.until(lambda: not a.state()['job'], 'the scan to stop')
            self.assertTrue(a.state()['paused'])
            a.ask('daily', {'on': True})
            a.scanning()
            self.assertFalse(a.state()['paused'])

    def test_a_daily_scan_that_is_stopped_for_today_can_be_turned_off(self):
        with App() as a:
            a.ask('daily', {'on': True})
            a.scanning()
            a.ask('tool/start', {'id': 'rtl433', 'stop_scan': True})
            a.ask('tool/stop', {'resume': False})
            a.until(lambda: a.state()['paused'] and not a.state()['job'], 'the pause')
            self.assertEqual(a.ask('tool/start', {'id': 'rtl433'})[0], 200)
            scans = len([c for c in a.commands() if c.startswith('rtl_power')])
            self.assertEqual(a.ask('daily', {'on': False})[0], 200)
            self.assertTrue(a.state()['held'])                   # the tool goes on
            a.ask('tool/stop', {'resume': True})
            a.stop()
            a.start()                                            # also after a restart
            time.sleep(1.5)
            s = a.state()
            self.assertEqual((s['daily'], s['paused'], s['job']), (False, False, None))
            self.assertEqual(len([c for c in a.commands() if c.startswith('rtl_power')]), scans)

    def test_wide_scan_leaves_out_the_crop_that_crashes_rtl_power(self):
        with App() as a:
            a.ask('daily', {'on': True})
            a.scanning()
            c = next(x for x in a.commands() if x.startswith('rtl_power'))
            self.assertIn('-f 37000000:1700000000:100000', c)
            self.assertNotIn('-c', c.split())

    def test_wrong_input_is_refused(self):
        with App() as a:
            self.assertEqual(a.ask('start', {'band': '9', 'minutes': 7})[0], 400)
            self.assertEqual(a.ask('start', {'band': 'custom', 'low': '10', 'high': '20', 'minutes': 2})[0], 400)
            self.assertEqual(a.ask('start', b'band=9', 'application/x-www-form-urlencoded')[0], 415)
            self.assertEqual(a.ask('maps/../settings.json')[0], 404)


if __name__ == '__main__':
    unittest.main()
