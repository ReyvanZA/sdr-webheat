"""Faults that the reviewer found, each as a test."""
import json
import time
import unittest

from helper import App


def phase(a):
    return (a.state()['job'] or {}).get('phase')


class Review(unittest.TestCase):
    def test_a_tool_asks_too_when_the_dongle_of_the_scan_got_another_role(self):
        for dongles in ('00000001', '00000001,00000002'):
            with App(FAKE_DONGLES=dongles) as a:
                a.ask('daily', {'on': True})
                a.scanning()
                self.assertEqual(a.ask('settings', {'serial': '00000001', 'use': 'tools'})[0], 200)
                a.ask('tool/config', {'id': 'rtl433', 'dongle': '00000001'})
                self.assertEqual(a.ask('tool/start', {'id': 'rtl433'})[0], 409)
                self.assertEqual(phase(a), 'scanning')
                self.assertEqual(a.ask('tool/start', {'id': 'rtl433', 'stop_scan': True})[0], 200)
                a.until(lambda: any('Listening' in x[2] for x in a.ask('tool')[1]['log']), 'the tool')
                self.assertFalse([c for c in a.commands() if 'CLASH' in c])

    def test_two_dongles_with_one_serial_number_are_kept_apart_and_get_no_power(self):
        with App(FAKE_DONGLES='00000001') as a:
            self.assertEqual(a.ask('settings', {'serial': '00000001', 'values': {'bias': 'on'}, 'sure': ['bias']})[0], 200)
            a.stop()
            a.env['FAKE_DONGLES'] = '00000001,00000001'
            a.start()
            d = a.ask('settings?look')[1]['dongles']
            self.assertEqual([x['here'] for x in d], [True, True])
            self.assertEqual([x['values']['bias']['value'] for x in d], ['off', 'off'])
            code, r = a.ask('settings', {'serial': d[1]['serial'], 'values': {'bias': 'on'}, 'sure': ['bias']})
            self.assertEqual(code, 400)
            self.assertIn('same serial number', r['error'])
            self.assertEqual(a.ask('settings', {'serial': d[0]['serial'], 'use': 'tools'})[0], 200)
            a.ask('daily', {'on': True})
            a.scanning()
            c = next(c for c in a.commands() if c.startswith('rtl_power'))
            self.assertIn('-d 1', c)
            self.assertNotIn(' -T', c)

    def test_the_number_of_days_from_the_installer_counts_until_the_page_changes_it(self):
        days = lambda: a.ask('settings')[1]['days']['value']
        with App(SDR_KEEP_DAYS='180') as a:
            a.ask('settings', {'serial': '00000001', 'name': 'Attic', 'days': '180'})
            a.stop()
            a.env['SDR_KEEP_DAYS'] = '5000'          # the installer ran again, with another number
            a.start()
            self.assertEqual(days(), '5000')
            self.assertEqual(a.ask('settings', {'serial': '00000001', 'days': '90'})[0], 200)
            a.stop()
            a.start()
            self.assertEqual(days(), '90')           # an update without a new number keeps the choice of the page
            a.stop()
            a.env['SDR_KEEP_DAYS'] = '400'
            a.start()
            self.assertEqual(days(), '400')

    def test_the_signal_list_is_there_when_the_map_appears(self):
        with App(FAKE_SECONDS='1') as a:
            a.ask('start', {'band': '9', 'minutes': 2})
            m = a.until(lambda: a.state()['maps'], 'the map')[0]
            self.assertGreater(a.ask('signals/' + m['name'])[1]['sweeps'], 0)

    def test_the_current_map_stays_the_daily_scan_and_an_interrupted_range_is_not_finished(self):
        with App() as a:
            a.ask('plan', {'mode': 'aerial', 'length': 500, 'scans': 1, 'ranges': [[88, 108]], 'now': True})
            a.scanning()
            time.sleep(1)
            a.ask('stop', {})
            a.until(lambda: not a.state()['job'] and a.state()['maps'], 'the daily map')
            self.assertEqual([x['state'] for x in a.state()['slots']], ['waiting'])
            a.stop()
            a.env['FAKE_SECONDS'] = '1'
            a.start()
            a.ask('start', {'band': '9', 'minutes': 2})
            a.until(lambda: len(a.state()['maps']) == 2 and not a.state()['job'], 'the second map')
            self.assertTrue(a.state()['current'].startswith('daily-'))

    def test_a_map_with_two_gains_does_not_claim_one(self):
        with App() as a:
            a.ask('daily', {'on': True})
            a.scanning()
            time.sleep(1)
            a.ask('stop', {})
            m = a.until(lambda: not a.state()['job'] and a.state()['maps'], 'the map')[0]
            self.assertEqual(m['gain'], '29.7')
            a.ask('settings', {'serial': '00000001', 'values': {'gain': '20.7'}})
            a.ask('daily', {'on': True})
            a.until(lambda: phase(a) == 'scanning' and sum(c.startswith('rtl_power') for c in a.commands()) == 2, 'the scan')
            self.assertIsNone(json.loads((a.data / 'maps' / m['name'].replace('.png', '.json')).read_text())['gain'])

    def test_direct_sampling_is_not_used_after_it_is_turned_off(self):
        with App() as a:
            a.ask('settings', {'serial': '00000001', 'values': {'direct': 'on'}, 'sure': ['direct']})
            self.assertEqual(a.ask('plan', {'mode': 'one', 'band': 'custom', 'low': 5, 'high': 12, 'now': True})[0], 200)
            self.assertIn(' -D', a.until(lambda: [c for c in a.commands() if c.startswith('rtl_power')], 'the scan')[0])
            a.ask('stop', {})
            a.until(lambda: not a.state()['job'], 'the scan to stop')
            a.ask('settings', {'serial': '00000001', 'values': {'direct': 'off'}})
            self.assertEqual(a.ask('plan', {'mode': 'one', 'band': 'custom', 'low': 5, 'high': 12})[0], 400)
            a.ask('daily', {'on': True})
            a.until(lambda: 'irect sampling' in a.state()['msg'], 'the message')
            self.assertEqual(sum(c.startswith('rtl_power') for c in a.commands()), 1)


class Tester(unittest.TestCase):
    """Faults that the acceptance tester found."""

    def test_a_finished_range_stays_visible_while_the_next_one_runs(self):
        with App() as a:
            a.ask('plan', {'mode': 'aerial', 'length': 500, 'scans': 2, 'ranges': [[88, 108], [430, 440]], 'now': True})
            a.scanning()
            running = a.state()['job']['map']
            day = running.split('_')[1]
            done = 'daily-Other_%s_9999.png' % day          # a range of today that was finished earlier
            (a.data / 'maps' / done).write_bytes(b'x')
            self.assertEqual(a.state()['current'], done)
            time.sleep(1)
            a.ask('stop', {})
            a.until(lambda: any(m['name'] == running for m in a.state()['maps']), 'the picture')
            self.assertEqual(a.state()['current'], running)

    def test_a_single_scan_does_not_hide_or_stop_the_daily_scan(self):
        with App() as a:
            a.ask('daily', {'on': True})
            a.scanning()
            time.sleep(1)
            a.ask('start', {'band': '9', 'minutes': 2})
            a.until(lambda: phase(a) == 'scanning' and a.state()['job']['kind'] == 'manual', 'the single scan')
            a.until(lambda: a.state()['current'].startswith('daily-'), 'the daily map')
            a.ask('stop', {})
            a.until(lambda: phase(a) == 'scanning' and a.state()['job']['kind'] == 'daily', 'the daily scan to go on')
            self.assertFalse(a.state()['paused'])
            a.ask('stop', {})
            a.until(lambda: a.state()['paused'] and not a.state()['job'], 'the daily scan to stop')


class SecondRound(unittest.TestCase):
    """What the reviewer found in the fixes."""

    def test_days_from_the_first_build_still_count_and_an_old_choice_never_returns(self):
        def days():
            return a.ask('settings')[1]['days']['value']
        with App(SDR_KEEP_DAYS='180') as a:
            for old in ('5', '365'):
                a.stop()
                conf = json.loads((a.data / 'settings.json').read_text()) if (a.data / 'settings.json').exists() else {}
                (a.data / 'settings.json').write_text(json.dumps({**conf, 'days': old}))
                a.start()
                self.assertEqual(days(), old)
            a.ask('settings', {'serial': '00000001', 'days': '30'})
            for installer in ('365', '180'):
                a.stop()
                a.env['SDR_KEEP_DAYS'] = installer
                a.start()
                self.assertEqual(days(), installer)
            a.ask('settings', {'serial': '00000001', 'days': '30'})
            a.stop()
            a.env['SDR_KEEP_SINCE'] = '1790000000'      # the installer got --keep-days 180, the same number again
            a.start()
            self.assertEqual(days(), '180')

    def test_no_aerial_power_when_the_dongles_cannot_be_listed(self):
        with App(FAKE_DONGLES='A,B') as a:
            a.ask('settings', {'serial': 'B', 'values': {'bias': 'on'}, 'sure': ['bias']})
            a.ask('tool/config', {'id': 'rtl433', 'dongle': 'B'})
            a.stop()
            a.env['FAKE_DONGLES'] = ''
            a.start()
            a.ask('tool/start', {'id': 'rtl433'})
            c = a.until(lambda: [c for c in a.commands() if c.startswith('rtl_433')], 'the tool')[0]
            self.assertNotIn('biastee', c)

    def test_power_stays_off_after_one_of_two_equal_dongles_leaves(self):
        with App(FAKE_DONGLES='A') as a:
            a.ask('settings', {'serial': 'A', 'values': {'bias': 'on'}, 'sure': ['bias']})
            for now in ('A,A', 'A'):
                a.stop()
                a.env['FAKE_DONGLES'] = now
                a.start()
                self.assertEqual(a.ask('settings?look')[1]['dongles'][0]['values']['bias']['value'], 'off')

    def test_a_single_scan_never_takes_the_dongle_of_a_running_tool(self):
        with App(FAKE_DONGLES='A,B') as a:
            a.ask('settings', {'serial': 'A', 'use': 'scans'})
            a.ask('settings', {'serial': 'B', 'use': 'tools'})
            self.assertEqual(a.ask('tool/start', {'id': 'rtl433'})[0], 200)
            a.until(lambda: any('Listening' in x[2] for x in a.ask('tool')[1]['log']), 'the tool')
            a.ask('settings', {'serial': 'A', 'use': 'tools'})
            a.ask('settings', {'serial': 'B', 'use': 'scans'})
            a.ask('start', {'band': '9', 'minutes': 2})
            a.until(lambda: 'A tool is using' in a.state()['msg'], 'the message')
            self.assertFalse([c for c in a.commands() if c.startswith('rtl_power') or 'CLASH' in c])

    def test_an_old_dongle_error_goes_away_when_the_scan_works_again(self):
        with App() as a:
            lock = a.data / 'commands.log.dongle0'
            lock.touch()                                     # the stand-in thinks that something else has the dongle
            a.ask('daily', {'on': True})
            a.until(lambda: 'in use or not found' in a.state()['msg'], 'the message')
            lock.unlink()
            a.ask('daily', {'on': True})
            a.scanning()
            (a.data / 'settings.json').exists()
            a.until(lambda: not a.state()['msg'] and phase(a) == 'scanning', 'the message to go')
