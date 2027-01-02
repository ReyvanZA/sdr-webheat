"""The features from the backlog of 30 December 2026."""
import datetime
import gzip
import json
import subprocess
import sys
import time
import unittest

from helper import ROOT, App
from test_analysis import log

PLAN = {'mode': 'aerial', 'ranges': [[670, 830], [970, 1130], [370, 530], [70, 230]], 'scans': 4, 'length': 500, 'buffer': 50, 'now': True}


class Features(unittest.TestCase):
    def test_step_size_is_shown_and_can_be_chosen(self):
        with App(FAKE_SECONDS='1') as a:
            s = a.state()
            self.assertEqual({b[1].split(' (')[0]: b[4] for b in s['bands'] if b[0] in '09'}, {'Full range': 100, 'FM radio': 10})
            a.ask('start', {'band': '9', 'minutes': 2, 'step': 5})
            m = a.until(lambda: not a.state()['job'] and a.state()['maps'], 'the map')[0]
            self.assertIn('-f 87500000:108000000:5000', a.commands()[0])
            self.assertEqual((m['step'], m['gain'], m['ranges']), (5, '29.7', [[87.5, 108]]))
            code, body = a.ask('start', {'band': '0', 'minutes': 2, 'step': 1})   # would fill memory and disk
            self.assertEqual(code, 400)
            self.assertIn('too small', body['error'])

    def test_current_map_shows_every_range_of_today(self):
        with App() as a:
            self.assertEqual(a.ask('plan', {**PLAN, 'step': 50})[0], 200)
            a.scanning()
            s = a.state()
            self.assertEqual([(x['lo'], x['hi'], x['from'], x['to']) for x in s['slots']], [
                (670, 830, '00:00', '06:00'), (970, 1130, '06:00', '12:00'), (370, 530, '12:00', '18:00'), (70, 230, '18:00', '00:00')])
            k = time.localtime().tm_hour // 6
            self.assertEqual([x['state'] for x in s['slots']], ['missed'] * k + ['running'] + ['later'] * (3 - k))
            self.assertEqual(s['job']['step'], 50)
            self.assertEqual(s['next']['choice'], 50)

    def test_a_scan_now_is_the_current_map_while_it_runs(self):
        with App() as a:
            a.ask('daily', {'on': True})
            a.scanning()
            a.ask('start', {'band': '9', 'minutes': 2})
            a.until(lambda: (a.state()['job'] or {}).get('kind') == 'manual', 'the band scan')
            self.assertTrue(a.state()['current'].startswith('FM-radio_'))

    def test_maps_are_sent_again_only_when_something_changed(self):
        with App(FAKE_SECONDS='1') as a:
            rev = a.state()['rev']
            self.assertIsNone(a.ask('state?rev=' + rev)[1]['maps'])
            a.ask('start', {'band': '9', 'minutes': 2})
            self.assertTrue(a.until(lambda: a.ask('state?rev=' + rev)[1]['maps'], 'the new map'))

    def test_tools_show_a_readable_log(self):
        with App() as a:
            want = {'rtl433': 'Test-Sensor: number 7, channel 1, temperature 7.4 °C, humidity 81%', 'ships': 'TEST BARGE, 14 km/h',
                    'aircraft': 'TEST123, 10,668 m high, 833 km/h', 'pagers': 'FLEX: test message',
                    'acars': 'flight XX1234, XX-TST: TEST MESSAGE', 'meters': 'Water: total 123.4 m³, flow temperature 12 °C',
                    'sondes': 'S1234567: 12,346 m high, rising at 5 m/s, 72 km/h, -40 °C'}
            a.ask('tool/config', {'id': 'meters', 'meters': [{'name': 'Water', 'id': '12345678', 'key': ''}]})
            for tool, line in want.items():
                self.assertEqual(a.ask('tool/start', {'id': tool})[0], 200)
                a.until(lambda: line in [x[2] for x in a.ask('tool')[1]['log']], tool + ': ' + line)
                a.ask('tool/stop', {'resume': False})
                self.assertEqual(a.ask('tool')[1]['running'], '')

    def test_a_tool_that_is_not_installed_cannot_start(self):
        with App() as a:
            t = {x['id']: x['installed'] for x in a.ask('tool')[1]['tools']}
            self.assertEqual(t, {'webrx': False, 'rtl433': True, 'aircraft': True, 'ships': True, 'pagers': True,
                                 'sondes': True, 'meters': True, 'acars': True, 'rds': True, 'vdl2': True, 'aprs': True, 'lora': True,
                                 'beacons': True, 'voice': True, 'scanner': True, 'satellites': True, 'cubesats': True, 'masts': True, 'hfdl': True,
                                 'navigation': True, 'zwave': True, 'uat': True, 'radar': True, 'safety': True, 'gnss': True, 'sigfox': True, 'channels': True})
            self.assertEqual(a.ask('tool/start', {'id': 'webrx'})[0], 400)

    def test_dongle_test_never_disturbs_a_scan(self):
        with App() as a:
            self.assertIn('Works', a.ask('settings/test', {'serial': '00000001'})[1]['result'])
            self.assertIn('Not found', a.ask('settings/test', {'serial': '123'})[1]['result'])
            a.ask('daily', {'on': True})
            a.scanning()
            self.assertIn('in use', a.ask('settings/test', {'serial': '00000001'})[1]['result'])

    def test_direct_sampling_opens_the_range_below_24_mhz_only(self):
        with App() as a:
            low = {'band': 'custom', 'low': 5, 'high': 12, 'minutes': 2}
            self.assertEqual(a.ask('start', low)[0], 400)
            a.ask('settings', {'serial': '00000001', 'values': {'direct': 'on'}, 'sure': ['direct']})
            a.ask('start', {'band': '9', 'minutes': 2})
            a.scanning()
            self.assertNotIn('-D', a.commands()[-1].split())
            a.ask('stop', {})
            a.until(lambda: not a.state()['job'], 'the stop')
            self.assertEqual(a.ask('start', low)[0], 200)
            a.until(lambda: '-D' in a.commands()[-1].split(), 'direct sampling')

    def test_each_scan_of_today_can_be_shown_on_its_own(self):
        with App() as a:
            a.ask('plan', {'mode': 'aerial', 'length': 500, 'scans': 2, 'ranges': [[88, 108], [430, 440]], 'now': True})
            a.scanning()
            name = a.state()['job']['map']
            self.assertEqual({s['map'] for s in a.state()['slots']}, {''})       # no pictures yet
            time.sleep(1)
            a.ask('stop', {})
            s = a.until(lambda: not a.state()['job'] and a.state()['parts'] and a.state(), 'the picture')
            self.assertEqual([p['name'] for p in s['parts']], [name])
            self.assertEqual([x['map'] for x in s['slots'] if x['map']], [name])
            self.assertTrue(s['parts'][0]['levels'])
            again = a.ask('state?rev=' + s['rev'])[1]
            self.assertEqual((again['maps'], again['parts']), (None, None))



class Times(unittest.TestCase):
    """When a scan started and stopped, asked for on 1 January 2027."""
    DAY = '2026-05-04'

    def put(self, a, name, hour, lines, side=None):
        """A map of a scan with one line a minute, and what detect.py found in its log."""
        raw = a.data / 'raw' / (name + '.csv.gz')
        log(raw, datetime.datetime.fromisoformat(self.DAY) + datetime.timedelta(hours=hour), lines, lambda i: False)
        found = subprocess.run([sys.executable, str(ROOT / 'sdr-scan' / 'detect.py'), str(raw)], capture_output=True, check=True).stdout
        raw.unlink()      # an old log is deleted, the times stay
        (a.data / 'signals').mkdir(exist_ok=True)
        (a.data / 'signals' / (name + '.json')).write_bytes(found)
        (a.data / 'maps' / (name + '.json')).write_text(json.dumps({'sec': 60, **(side or {})}))
        (a.data / 'maps' / (name + '.png')).write_bytes(b'x')

    def test_a_scan_has_the_times_of_its_first_and_last_line(self):
        with App() as a:
            a.ask('start', {'band': '9', 'minutes': 2})
            a.scanning()
            time.sleep(1)
            a.ask('stop', {})
            m = a.until(lambda: not a.state()['job'] and a.state()['maps'], 'the map')[0]
            with gzip.open(a.data / 'kept' / (m['name'][:-4] + '.csv.gz'), 'rt') as f:
                at = [datetime.datetime.strptime(x[:20], '%Y-%m-%d, %H:%M:%S') for x in f if x.strip()]
            self.assertEqual(m['times'], [str(t)[:16] for t in (at[0] - datetime.timedelta(seconds=m['sec']), at[-1])])

    def test_the_stop_is_right_when_the_computer_was_off_for_the_rest_of_the_day(self):
        a = App()
        raw = a.data / 'raw' / ('daily-430-to-470-MHz_%s_0600.csv.gz' % self.DAY)
        a.stop()
        log(raw, datetime.datetime.fromisoformat(self.DAY + ' 06:00'), 45, lambda i: False)     # no map yet: the power went off
        (a.data / 'maps' / (raw.name[:-7] + '.json')).write_text(json.dumps({'sec': 60, 'ranges': [[430, 470]]}))
        a.start()
        with a:
            m = a.until(lambda: a.state()['maps'], 'the map of that day')[0]
            self.assertEqual(m['times'], [self.DAY + ' 06:00', self.DAY + ' 06:45'])

    def test_a_map_whose_times_are_not_known_has_none(self):
        with App() as a:
            self.put(a, 'FM-radio_1', 15.5, 20)
            for name, found in (('Gone_1', None), ('Empty_1', 'null'), ('Broken_1', '{"start": ')):
                (a.data / 'maps' / (name + '.png')).write_bytes(b'x')
                if found:
                    (a.data / 'signals' / (name + '.json')).write_text(found)
            self.assertEqual({m['name']: m['times'] for m in a.state()['maps']},
                             {'FM-radio_1.png': [self.DAY + ' 15:30', self.DAY + ' 15:50'], 'Gone_1.png': [], 'Empty_1.png': [], 'Broken_1.png': []})

    def test_a_day_plan_lists_each_of_its_scans_in_time_order(self):
        with App() as a:
            name = 'daily-%s_' + self.DAY + '_%s'
            self.put(a, name % ('370-to-530-MHz', '0000'), 9, 30, {'ranges': [[370, 530]], 'step': 100})     # from a new plan, made at 9:00
            self.put(a, name % ('70-to-230-MHz', '0600'), 6, 45, {'ranges': [[70, 230]], 'step': 50})
            self.put(a, name % ('670-to-830-MHz', '0000'), 0, 10)            # so old that its range was not kept
            (a.data / 'maps' / ('daily-Plan_%s.png' % self.DAY)).write_bytes(b'x')
            (a.data / 'maps' / ('daily-Plan_%s.json' % self.DAY)).write_text(json.dumps({'title': 'Day plan', 'ranges': [[70, 230]]}))
            m, = a.state()['maps']
            self.assertEqual([(s['ranges'], s['step'], [t[11:] for t in s['times']]) for s in m['scans']], [
                ([[670, 830]], None, ['00:00', '00:10']), ([[70, 230]], 50, ['06:00', '06:45']), ([[370, 530]], 100, ['09:00', '09:30'])])
            self.assertEqual(m['times'], [self.DAY + ' 00:00', self.DAY + ' 09:30'])
            self.assertEqual(m['ranges'], [[670, 830], [70, 230], [370, 530]])


class Interval(unittest.TestCase):
    def start(self, a, **q):
        return a.ask('start', {'band': 'custom', 'low': 88, 'high': 108, 'minutes': 10, **q})

    def test_the_interval_can_be_chosen_and_is_shown_with_the_map(self):
        with App(FAKE_SECONDS='1') as a:
            self.assertEqual(self.start(a, interval=30)[0], 200)
            m = a.until(lambda: not a.state()['job'] and a.state()['maps'], 'the map')[0]
            self.assertEqual(m['sec'], 30)
            self.assertIn(' -i 30 ', a.commands()[-1])

    def test_automatic_is_what_it_was(self):
        for q, want in (({}, 10), ({'interval': 'auto'}, 10), ({'minutes': 720}, 36), ({'low': 37, 'high': 1700}, 60)):
            with App() as a:
                self.assertEqual(self.start(a, **q)[0], 200)
                self.assertIn(' -i %d ' % want, a.until(lambda: [c for c in a.commands() if c.startswith('rtl_power')], 'the scan')[0], q)

    def test_an_interval_that_does_not_fit_is_refused_with_the_reason(self):
        with App() as a:
            for q, text in (({'interval': 7}, 'from the list'), ({'interval': 'x'}, 'from the list'), ({'low': 37, 'high': 1700, 'interval': 10}, 'One pass'),
                            ({'minutes': 720, 'interval': 5}, 'lines'), ({'low': 370, 'high': 530, 'minutes': 180, 'step': 5, 'interval': 5}, 'lines')):
                code, r = self.start(a, **q)
                self.assertEqual(code, 400, q)
                self.assertIn(text, r['error'])

    def test_the_edges_of_the_scan_dongle_count_and_not_those_of_the_tool_dongle(self):
        with App(FAKE_DONGLES='A,B') as a:
            a.ask('settings', {'serial': 'A', 'use': 'tools', 'values': {'crop': '0'}, 'sure': ['crop']})
            a.ask('settings', {'serial': 'B', 'use': 'scans', 'values': {'crop': '50'}})
            a.stop()
            a.start()
            self.assertEqual(a.state()['crop'], 50)

    def test_a_pass_that_takes_longer_makes_the_interval_longer(self):
        with App() as a:
            a.ask('settings', {'serial': '00000001', 'values': {'crop': '70'}, 'sure': ['crop']})
            self.assertEqual(self.start(a, low=100, high=600)[0], 200)                  # 596 hops: about 22 seconds
            self.assertIn(' -i 23 ', a.until(lambda: [c for c in a.commands() if c.startswith('rtl_power')], 'the scan')[0])


if __name__ == '__main__':
    unittest.main()
