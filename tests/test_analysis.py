"""The analysis of one band or signal, asked for on 31 December 2026. Logs are written here, so the right answer is known."""
import datetime
import gzip
import json
import os
import random
import unittest

from helper import App

DAY = datetime.datetime(2026, 5, 4)
CARRIER, BURST, NEAR = 445.05, 446.05, 460.05     # MHz: always there, comes and goes, and one in another band


def log(path, start, lines, on, sec=60, lo=430, hi=470, skip=(), dip=0, extra=lambda mhz: 0):
    """Steps of 100 kHz, one line per sec seconds. on(i): is BURST on the air during line i? extra(mhz): dB more, such as noise that is higher there"""
    rnd = random.Random(2)
    with gzip.open(path, 'wt') as g:
        for i in range(lines):
            if i in skip:
                continue
            t = (start + datetime.timedelta(seconds=sec * (i + 1))).strftime('%Y-%m-%d, %H:%M:%S')     # written at the end of the line
            for a in range(lo, hi, 2):
                v = [-20 + rnd.random() + extra(a + (k + .5) / 10) - (dip if k in (0, 19) else 0) + (15 if abs(a + (k + .5) / 10 - CARRIER) < .01 else 0)
                     + (20 if on(i) and abs(a + (k + .5) / 10 - BURST) < .01 else 0)
                     + (20 if i % 2 and abs(a + (k + .5) / 10 - NEAR) < .01 else 0) for k in range(20)]
                g.write(', '.join([t, str(a * 10**6), str((a + 2) * 10**6), '100000', '10', *('%.2f' % x for x in v)]) + '\n')


class Analysis(unittest.TestCase):
    def ask(self, a, name, lo, hi):
        code, r = a.ask('analysis/%s.png?lo=%s&hi=%s' % (name, lo, hi))
        self.assertEqual(code, 200, r)
        return r

    def put(self, a, name, *rest, **more):
        log(a.data / 'kept' / (name + '.csv.gz'), *rest, **more)
        (a.data / 'maps' / (name + '.png')).write_bytes(b'x')

    def test_time_on_air_per_quarter_and_each_time_that_it_was_heard(self):
        with App() as a:    # 06:00 to 08:00. On air 06:30 to 06:40, and 07:15 to 07:16
            self.put(a, 'Test_1', DAY.replace(hour=6), 120, lambda i: 30 <= i < 40 or i == 75)
            r = self.ask(a, 'Test_1', 446, 446.2)
            got = {i: b[:2] for i, b in enumerate(r['blocks']) if b}
            self.assertEqual(got, {24: [900, 0], 25: [900, 0], 26: [900, 600], 27: [900, 0], 28: [900, 0], 29: [900, 60], 30: [900, 0], 31: [900, 0]})
            self.assertEqual([(t[0][11:], t[1][11:], t[2], t[4], t[5]) for t in r['times']],
                             [('06:30:00', '06:40:00', 600, None, False), ('07:15:00', '07:16:00', 60, 2100, False)])
            self.assertFalse(r['steady'])
            self.assertGreater(r['blocks'][26][3], -1)      # the peak
            self.assertLess(r['blocks'][24][3], -17)

    def test_a_steady_signal_does_not_hide_what_comes_and_goes(self):
        with App() as a:
            self.put(a, 'Test_1', DAY, 60, lambda i: 10 <= i < 20)
            both = self.ask(a, 'Test_1', 445, 446.2)        # the carrier is in it, and is left out
            self.assertEqual((sum(b[1] for b in both['blocks'] if b), both['steady']), (600, False))
            self.assertGreater(both['share'], 0)
            self.assertEqual([b[4] for b in both['blocks'] if b], [900] * 4)            # but the page can say that it is always on
            alone = self.ask(a, 'Test_1', 445, 445.1)
            self.assertEqual((sum(b[1] for b in alone['blocks'] if b), alone['steady'], alone['count'], alone['times'][0][5]), (3600, True, 1, True))
            self.assertEqual(sum(b[4] for b in alone['blocks'] if b), 0)                # nothing was left out
            empty = self.ask(a, 'Test_1', 440, 442)
            self.assertEqual(sum(b[4] for b in empty['blocks'] if b), 0)
            self.assertEqual((empty['count'], empty['times']), (0, []))

    def test_a_constant_signal_that_stops_is_not_always_on(self):
        with App() as a:    # a station that is off in the last quarter of an hour
            self.put(a, 'Test_1', DAY, 120, lambda i: i < 105)
            r = self.ask(a, 'Test_1', 445.9, 448)
            self.assertEqual(([b[4] for b in r['blocks'] if b], r['steady'], r['count']), ([900] * 7 + [0], False, 0))

    def test_each_band_has_its_own_noise_floor(self):
        with App() as a:    # the noise is 9 dB higher from 430 MHz on, and a block of masts is 15 dB above that
            self.put(a, 'Test_1', DAY, 60, lambda i: 10 <= i < 20, lo=330, hi=530, extra=lambda mhz: 9 * (mhz > 430) + 15 * (480 < mhz < 505))
            low, high = self.ask(a, 'Test_1', 350, 352), self.ask(a, 'Test_1', 450, 452)
            self.assertAlmostEqual(low['floor'], -19.8, delta=.5)
            self.assertAlmostEqual(high['floor'], -10.8, delta=.5)
            for r in (low, high):                           # only noise
                self.assertEqual((r['steady'], r['share'], r['count']), (False, 0, 0))
            self.assertEqual(self.ask(a, 'Test_1', 446, 446.2)['times'][0][2], 600)     # what comes and goes is still heard
            self.assertTrue(self.ask(a, 'Test_1', 445, 445.1)['steady'])                # and so is a steady signal in the higher noise
            masts = self.ask(a, 'Test_1', 482, 503)
            self.assertTrue(masts['steady'])
            self.assertAlmostEqual(masts['floor'], -10.8, delta=.5)                     # not the level of the masts

    def test_weather_satellites_are_not_on_air_because_the_noise_is_higher_there(self):
        with App() as a:    # the example of the owner. DAB at 225 to 228 MHz is close to the end of the scan, and is a signal
            self.put(a, 'Test_1', DAY, 30, lambda i: False, lo=70, hi=230, extra=lambda mhz: 9 * min(1, max(0, (mhz - 126) / 8)) + 20 * (225 < mhz < 228))
            weather, dab = self.ask(a, 'Test_1', 137, 138), self.ask(a, 'Test_1', 225.1, 227.9)
            self.assertEqual((weather['steady'], weather['count']), (False, 0))
            self.assertAlmostEqual(weather['floor'], -10.8, delta=.5)
            self.assertEqual((dab['steady'], dab['count']), (True, 1))
            self.assertAlmostEqual(self.ask(a, 'Test_1', 122, 124)['floor'], -19.8, delta=.5)       # just before the rise it is still low
            self.assertAlmostEqual(dab['floor'], -10.8, delta=.5)

    def test_noise_that_rises_at_once_is_no_signal_and_masts_near_the_edge_are(self):
        with App() as a:
            self.put(a, 'Test_1', DAY, 30, lambda i: False, lo=70, hi=230, extra=lambda mhz: 9 * (mhz > 134))
            for lo in (132, 133, 134, 135, 136, 137):
                r = self.ask(a, 'Test_1', lo, lo + 1)
                self.assertEqual((r['steady'], r['share']), (False, 0), lo)
            self.put(a, 'Test_2', DAY, 30, lambda i: False, lo=790, hi=822, extra=lambda mhz: 20 * any(c + .5 < mhz < c + 9.5 for c in (791, 801, 811)))
            self.assertEqual([self.ask(a, 'Test_2', lo + 1, lo + 9)['share'] for lo in (791, 801, 811)], [1, 1, 1])

    def test_a_log_that_cannot_be_read_is_not_tried_again_and_again(self):
        with App() as a:
            (a.data / 'signals').mkdir(exist_ok=True)
            self.put(a, 'Test_1', DAY, 30, lambda i: False)
            (a.data / 'kept' / 'Test_1.csv.gz').write_bytes(b'broken')
            old = json.dumps({'sweeps': 30, 'start': str(DAY), 'end': str(DAY), 'lo': 430, 'hi': 470, 'step': .1, 'signals': []})
            (a.data / 'signals' / 'Test_1.json').write_text(old)
            for _ in range(3):
                self.assertEqual(a.ask('signals/Test_1.png')[1]['sweeps'], 30)      # the old list stays
            self.assertEqual((a.data / 'signals' / 'Test_1.json').read_text(), old)
            self.assertLessEqual((a.data / 'app.log').read_text().count('Traceback'), 1)

    def test_a_signal_at_the_end_of_a_scan_stands_out(self):
        with App() as a:
            self.put(a, 'Test_1', DAY, 30, lambda i: False, lo=430, hi=470, extra=lambda mhz: 20 * (mhz < 434) + 20 * (mhz > 467))
            self.assertEqual([self.ask(a, 'Test_1', lo, lo + 2)['steady'] for lo in (430.5, 450, 467.5)], [True, False, True])

    def test_an_interrupted_scan_does_not_count_the_gap(self):
        with App() as a:    # lines 20 to 39 are missing, and it was on just before and after
            self.put(a, 'Test_1', DAY, 60, lambda i: 18 <= i < 42, skip=range(20, 40))
            r = self.ask(a, 'Test_1', 446, 446.2)
            self.assertEqual(sum(b[0] for b in r['blocks'] if b), 40 * 60)
            self.assertEqual([(t[2], t[4], t[5]) for t in r['times']], [(120, None, True), (120, None, True)])

    def test_a_day_plan_adds_its_scans_and_shows_what_was_not_scanned(self):
        with App() as a:
            for hour, lo, hi in ((0, 430, 470), (6, 100, 140), (12, 430, 470)):
                name = 'daily-%d-to-%d-MHz_2026-05-04_%02d00' % (lo, hi, hour)
                self.put(a, name, DAY.replace(hour=hour), 60, lambda i: 10 <= i < 20, lo=lo, hi=hi)
            (a.data / 'maps' / 'daily-Plan_2026-05-04.png').write_bytes(b'x')
            r = self.ask(a, 'daily-Plan_2026-05-04', 446, 446.2)
            self.assertEqual([i for i, b in enumerate(r['blocks']) if b], [0, 1, 2, 3, 48, 49, 50, 51])
            self.assertEqual((r['scans'], [t[0][11:] for t in r['times']]), (2, ['00:10:00', '12:10:00']))
            self.assertEqual(self.ask(a, 'daily-100-to-140-MHz_2026-05-04_0600', 446, 446.2)['scans'], 0)

    def test_it_agrees_with_the_list_of_signals(self):
        with App(FAKE_SECONDS='1') as a:
            a.ask('start', {'band': '9', 'minutes': 2})
            m = a.until(lambda: not a.state()['job'] and a.state()['maps'], 'the map')[0]
            found = a.ask('signals/' + m['name'])[1]['signals']
            self.assertTrue(found)
            for s in found:
                r = self.ask(a, m['name'][:-4], s['lo'], s['hi'])
                self.assertEqual(r['steady'], s['kind'] == 'always')
                if s['kind'] == 'burst':
                    self.assertEqual(r['count'], s['times'])

    def test_it_agrees_at_the_edge_of_a_wide_scan(self):
        with App() as a:    # the dongle hears less at the edges of each part; without a correction that hides the signal
            log(a.data / 'raw' / 'Wide_1.csv.gz', DAY, 40, lambda i: 10 <= i < 20 or i == 30, lo=444, hi=700, dip=16)
            a.stop()
            a.start()       # a log that was cut short is finished at the start
            m = a.until(lambda: a.state()['maps'], 'the map')[0]
            s = next(s for s in a.ask('signals/' + m['name'])[1]['signals'] if s['lo'] <= BURST <= s['hi'])
            r = self.ask(a, 'Wide_1', s['lo'], s['hi'])
            self.assertEqual((r['count'], sum(b[1] for b in r['blocks'] if b)), (s['times'], s['seen'] * 60))
            self.assertAlmostEqual(max(t[3] for t in r['times']), s['db'], delta=.5)

    def test_the_page_knows_which_scans_have_a_log(self):
        with App() as a:    # also the newest one, and the one that runs now
            self.put(a, 'Test_1', DAY, 10, lambda i: False)
            self.assertEqual([m['log'] for m in a.state()['maps']], [True])
            (a.data / 'kept' / 'Test_1.csv.gz').rename(a.data / 'raw' / 'Test_1.csv.gz')
            self.assertEqual([(m['log'], m['raws']) for m in a.state()['maps']], [(True, [])])
            (a.data / 'raw' / 'Test_1.csv.gz').unlink()
            self.assertEqual([m['log'] for m in a.state()['maps']], [False])

    def test_wrong_questions_get_a_plain_answer(self):
        with App() as a:
            self.put(a, 'Test_1', DAY, 4, lambda i: False)
            self.assertEqual([self.ask(a, 'Test_1', 446, 446.2)[k] for k in ('scans', 'short')], [0, 1])
            for q in ('', '?lo=446', '?lo=447&hi=446', '?lo=1;ls&hi=3', '?lo=nan&hi=inf', '?lo=100&hi=9000', '?lo=--clip&hi=3'):
                self.assertEqual(a.ask('analysis/Test_1.png' + q)[0], 400, q)
            self.assertEqual(a.ask('analysis/Nothing.png?lo=1&hi=2')[0], 404)
            (a.data / 'kept' / 'Test_1.csv.gz').unlink()      # an old log goes, its map stays
            code, r = a.ask('analysis/Test_1.png?lo=446&hi=446.2')
            self.assertEqual(code, 400)
            self.assertIn('raw log', r['error'])

    def test_it_waits_for_nothing_and_changes_nothing_while_a_scan_runs(self):
        with App() as a:
            self.put(a, 'Test_1', DAY, 60, lambda i: 10 <= i < 20)
            before = (a.data / 'kept' / 'Test_1.csv.gz').read_bytes()
            a.ask('start', {'band': '9', 'minutes': 10})
            a.scanning()
            self.assertEqual(self.ask(a, 'Test_1', 446, 446.2)['count'], 1)
            self.assertEqual(a.state()['job']['phase'], 'scanning')
            self.assertEqual((a.data / 'kept' / 'Test_1.csv.gz').read_bytes(), before)
            self.assertEqual(json.dumps(a.commands()).count('rtl_power'), 1)


class Limits(unittest.TestCase):
    """The two settings for what counts as a signal, asked for on 2 January 2027."""
    WEAK, FAINT = 450.05, 455.05        # MHz: always there, 5 dB above the noise. And for 5 lines, 6 dB above it

    def put(self, a):
        log(a.data / 'kept' / 'Test_1.csv.gz', DAY, 60, lambda i: False, extra=lambda mhz: 5 * (abs(mhz - self.WEAK) < .01))
        text = gzip.open(a.data / 'kept' / 'Test_1.csv.gz', 'rt').read().splitlines()
        for i, line in enumerate(text):
            p = line.split(', ')
            if p[2] == '454000000' and '00:10:00' < p[1] <= '00:15:00':
                text[i] = ', '.join(p[:16] + ['-13.50'] + p[17:])
        with gzip.open(a.data / 'kept' / 'Test_1.csv.gz', 'wt') as g:
            g.write('\n'.join(text) + '\n')
        (a.data / 'maps' / 'Test_1.png').write_bytes(b'x')

    def found(self, a):
        return {s['mhz']: s['kind'] for s in a.ask('signals/Test_1.png')[1]['signals'] if s['mhz'] in (self.WEAK, self.FAINT)}

    def heard(self, a):
        return [a.ask('analysis/Test_1.png?lo=%s&hi=%s' % (f - .05, f + .05))[1]['count'] for f in (self.WEAK, self.FAINT)]

    def test_lower_values_find_weaker_signals_also_in_an_old_scan(self):
        with App() as a:
            (a.data / 'signals').mkdir(exist_ok=True)
            self.put(a)
            old = a.data / 'signals' / 'Test_1.json'        # as an older version of the app left it: no limits in it
            old.write_text(json.dumps({'sweeps': 60, 'start': str(DAY), 'end': str(DAY), 'lo': 430, 'hi': 470, 'step': .1, 'signals': []}))
            os.utime(old, (10**9, 10**9))
            now = a.ask('settings')[1]
            self.assertEqual([(now[k]['value'], now[k]['best']) for k in ('steady', 'short')], [('6', '6'), ('7', '7')])
            self.assertEqual((self.found(a), self.heard(a)), ({}, [0, 0]))
            self.assertTrue(a.ask('signals/Test_1.png')[1]['signals'], 'the old list was made again')
            self.assertEqual(a.ask('settings', {'serial': now['dongles'][0]['serial'], 'steady': '4', 'short': '5'})[0], 200)
            self.assertEqual((self.found(a), self.heard(a)), ({self.WEAK: 'always', self.FAINT: 'burst'}, [1, 1]))
            self.assertEqual(old.stat().st_mtime, 10**9, 'the order of the scans stays')
            a.stop()
            a.start()
            self.assertEqual([a.ask('settings')[1][k]['value'] for k in ('steady', 'short')], ['4', '5'])

    def test_all_lists_are_made_again_and_one_without_a_log_stays(self):
        with App() as a:
            (a.data / 'signals').mkdir(exist_ok=True)
            self.put(a)
            one, gone = a.data / 'signals' / 'Test_1.json', a.data / 'signals' / 'Gone_1.json'
            for f in (one, gone):
                f.write_text(json.dumps({'sweeps': 60, 'start': str(DAY), 'end': str(DAY), 'lo': 430, 'hi': 470, 'step': .1, 'signals': []}))
            before = gone.read_bytes()
            a.ask('settings', {'serial': a.ask('settings')[1]['dongles'][0]['serial'], 'steady': '5'})
            a.until(lambda: json.loads(one.read_text()).get('limits') == [5, 7], 'the list to be made again')     # nobody opened it
            self.assertEqual(gone.read_bytes(), before)

    def test_wrong_values_are_refused(self):
        with App() as a:
            serial = a.ask('settings')[1]['dongles'][0]['serial']
            for k, wrong in (('steady', '3'), ('steady', '13'), ('short', '4'), ('short', '16'), ('short', 'x; ls'), ('steady', '6.5')):
                self.assertEqual(a.ask('settings', {'serial': serial, k: wrong})[0], 400, (k, wrong))
            self.assertEqual([a.ask('settings')[1][k]['value'] for k in ('steady', 'short')], ['6', '7'])


if __name__ == '__main__':
    unittest.main()
