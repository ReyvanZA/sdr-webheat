"""What must never go wrong. Approved by the owner on 30 December 2026. Change this only with the owner's approval."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from helper import ROOT, App  # noqa: E402

BIAS = {'serial': '00000001', 'values': {'bias': 'on'}}


def values(a):
    return {k: v['value'] for k, v in a.ask('settings')[1]['dongles'][0]['values'].items()}


class Never(unittest.TestCase):
    def test_1_aerial_power_never_turns_on_without_a_clear_yes(self):
        with App() as a:
            self.assertEqual(values(a)['bias'], 'off')
            for sure in ({}, {'sure': []}, {'sure': ['gain']}):
                code, body = a.ask('settings', {**BIAS, **sure})
                self.assertEqual(code, 409)
                self.assertIn('damage', body['risks']['bias']['why'])
                self.assertEqual(values(a)['bias'], 'off')
            a.ask('daily', {'on': True})
            a.scanning()
            self.assertFalse(any('-T' in c.split() for c in a.commands()))
            a.ask('stop', {})
            a.until(lambda: not a.state()['job'], 'the scan to stop')
            self.assertEqual(a.ask('settings', {**BIAS, 'sure': ['bias']})[0], 200)
            n = len(a.commands())
            a.ask('daily', {'on': True})
            a.until(lambda: any('-T' in c.split() for c in a.commands()[n:]), 'a scan with aerial power')
            self.assertTrue(a.state()['caution'])

    def test_2_a_risky_setting_is_never_saved_without_are_you_sure(self):
        with App() as a:
            for key, value, best in (('gain', '49.6', '29.7'), ('ppm', '300', '0'), ('crop', '70', '30'), ('direct', 'on', 'off')):
                code, body = a.ask('settings', {'serial': '00000001', 'values': {key: value}})
                self.assertEqual((code, body['risks'][key]['best']), (409, best))
                self.assertEqual(values(a)[key], best)
            code, body = a.ask('settings', {'serial': '00000001', 'days': 2})
            self.assertEqual((code, body['risks']['days']['best']), (409, '180'))
            # one risky value stops the safe ones beside it too
            a.ask('settings', {'serial': '00000001', 'values': {'ppm': '12', 'gain': '49.6'}})
            self.assertEqual(values(a)['ppm'], '0')
            for key, value in (('gain', '99'), ('gain', '29.7; reboot'), ('ppm', 'x'), ('ppm', '5000'), ('bias', 'yes'), ('bias', True), ('new', '1')):
                self.assertEqual(a.ask('settings', {'serial': '00000001', 'values': {key: value}, 'sure': [key]})[0], 400, (key, value))

    def test_3_a_tool_never_stops_a_running_scan_without_asking(self):
        with App() as a:
            a.ask('daily', {'on': True})
            a.scanning()
            code, body = a.ask('tool/start', {'id': 'rtl433'})
            self.assertEqual((code, body['busy']), (409, True))
            self.assertEqual(a.ask('tool/start', {'id': 'rtl433', 'stop_scan': 'yes'})[0], 409)
            time.sleep(1)
            self.assertEqual(a.state()['job']['phase'], 'scanning')
            self.assertFalse(any(c.startswith('rtl_433') for c in a.commands()))

    def test_4_scans_and_tools_never_use_one_dongle_at_the_same_time(self):
        with App() as a:
            a.ask('daily', {'on': True})
            a.scanning()
            for tool in ('rtl433', 'aircraft', 'ships', 'pagers'):
                self.assertEqual(a.ask('tool/start', {'id': tool, 'stop_scan': True})[0], 200, tool)
                a.until(lambda: any('Listening' in x[2] for x in a.ask('tool')[1]['log']), tool + ' to listen')
                self.assertEqual(a.ask('start', {'band': '9', 'minutes': 2})[0], 400)
                a.ask('daily', {'on': True})                      # must wait for the tool
                self.assertEqual(a.ask('tool/start', {'id': 'webrx', 'stop_scan': True})[0], 400)
                time.sleep(.7)
                self.assertNotEqual((a.state()['job'] or {}).get('phase'), 'scanning')   # drawing the map is fine
                a.ask('tool/stop', {'resume': True})
                a.until(lambda: (a.state()['job'] or {}).get('phase') == 'scanning', 'the scan to resume')
                time.sleep(.3)
            self.assertFalse([c for c in a.commands() if 'CLASH' in c])

    def test_4_two_dongles_work_side_by_side_and_each_keeps_its_own(self):
        with App(FAKE_DONGLES='00000001,00000002') as a:
            a.ask('settings?look')
            self.assertEqual(a.ask('settings', {'serial': '00000001', 'use': 'scans'})[0], 200)
            self.assertEqual(a.ask('settings', {'serial': '00000002', 'use': 'tools', 'values': {'ppm': '7'}})[0], 200)
            a.ask('daily', {'on': True})
            a.scanning()
            self.assertEqual(a.ask('tool/start', {'id': 'rtl433'})[0], 200)   # nothing to ask: the scan goes on
            c = a.until(lambda: [c for c in a.commands() if c.startswith('rtl_433')], 'rtl_433')[0]
            self.assertIn('-d 1', c)
            self.assertIn('-p 7', c)
            self.assertIn('-d 0', next(c for c in a.commands() if c.startswith('rtl_power')))
            self.assertEqual(a.state()['job']['phase'], 'scanning')
            # the tool's dongle may not be given to the scans while the tool runs
            a.ask('settings', {'serial': '00000001', 'use': 'tools'})
            a.ask('settings', {'serial': '00000002', 'use': 'scans'})
            a.ask('stop', {})
            a.ask('daily', {'on': True})
            time.sleep(1)
            self.assertFalse([c for c in a.commands() if 'CLASH' in c])

    def test_5_the_daily_scan_can_always_resume_after_a_tool(self):
        for env in ({}, {'FAKE_CRASH': '1'}):
            with App(**env) as a:
                a.ask('daily', {'on': True})
                a.scanning()
                a.ask('tool/start', {'id': 'rtl433', 'stop_scan': True})
                if env:                                           # the tool dies by itself
                    a.until(lambda: any('stopped by itself' in x[2] for x in a.ask('tool')[1]['log']), 'the tool to stop')
                else:
                    a.until(lambda: any('Listening' in x[2] for x in a.ask('tool')[1]['log']), 'the tool')
                    a.ask('tool/stop', {'resume': False})
                    a.until(lambda: a.state()['paused'], 'the pause')
                    a.ask('tool/start', {'id': 'rtl433'})
                    a.ask('tool/stop', {'resume': True})
                a.until(lambda: (a.state()['job'] or {}).get('phase') == 'scanning', 'the scan to resume')

    def test_6_an_update_never_loses_maps_logs_or_the_plan(self):
        old = json.loads((ROOT / 'tests' / 'old-settings.json').read_text())
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            for x in ('maps', 'kept', 'raw'):
                (d / x).mkdir()
            (d / 'settings.json').write_text(json.dumps(old))
            (d / 'maps' / 'FM-radio_2026-12-28_201000.png').write_bytes(b'png')
            (d / 'maps' / 'FM-radio_2026-12-28_201000.json').write_text(json.dumps({
                'title': 'FM radio, 2026-12-28 20:10', 'comment': 'Attic', 'levels': [['Whole scan', -19.5, .6, -19.9], ['FM radio', -19.5, .6, -19.9]]}))
            (d / 'kept' / 'FM-radio_2026-12-28_201000.csv.gz').write_bytes(b'log')
            with App(data=d) as a:
                s = a.state()
                m = next(m for m in s['maps'] if m['name'] == 'FM-radio_2026-12-28_201000.png')
                self.assertEqual((m['title'], m['comment'], m['raws']), ('FM radio, 2026-12-28 20:10', 'Attic', ['FM-radio_2026-12-28_201000.csv.gz']))
                self.assertEqual(a.ask('raw/FM-radio_2026-12-28_201000.csv.gz')[1], b'log')
                self.assertTrue(s['daily'])
                self.assertEqual(s['form'], old['form'])
                self.assertEqual([p['label'] for p in s['next']['plan']], [p['label'] for p in old['next']['plan']])
                self.assertEqual(a.ask('settings', {'serial': '00000001', 'values': {'ppm': '3'}})[0], 200)
                a.stop()
                a.start()
                self.assertEqual(a.state()['form'], old['form'])
                self.assertEqual(values(a)['ppm'], '3')

    def test_7_the_page_never_installs_software_or_runs_a_typed_command(self):
        evil = '; touch %s' % (Path(tempfile.gettempdir()) / 'sdr-evil')
        with App() as a:
            for path, body in (('tool/start', {'id': evil}), ('tool/start', {'id': '../rtl_433'}), ('tool/config', {'id': 'rtl433', 'freq': evil}),
                               ('tool/config', {'id': 'rtl433', 'freq': 99}), ('tool/config', {'id': 'rtl433', 'dongle': evil}),
                               ('settings', {'serial': evil}), ('settings', {'serial': '00000001', 'values': {'gain': evil}, 'sure': ['gain']}),
                               ('start', {'band': '9', 'minutes': 2, 'step': evil}), ('settings/check', {'key': evil, 'value': 1})):
                self.assertEqual(a.ask(path, body)[0], 400, (path, body))
            for path in ('install', 'tool/install', 'run'):
                self.assertEqual(a.ask(path, {})[0], 404)
            self.assertEqual(a.ask('settings', {'serial': '00000001', 'name': evil})[0], 200)      # a name is only text
            a.ask('tool/start', {'id': 'rtl433'})
            a.until(lambda: any('Listening' in x[2] for x in a.ask('tool')[1]['log']), 'the tool')
            self.assertFalse(any('touch' in c for c in a.commands()))
            self.assertFalse((Path(tempfile.gettempdir()) / 'sdr-evil').exists())
        code = ''.join(p.read_text() for p in (ROOT / 'sdr-scan').glob('*.py'))
        self.assertNotRegex(code, r'shell\s*=\s*True|os\.system|apt-get|eval\(')

    def test_8_only_old_logs_are_deleted(self):
        with App() as a:
            kept = a.data / 'kept'
            for name, days in (('old', 8), ('new', 6)):
                (kept / (name + '.csv.gz')).write_bytes(b'x')
                os.utime(kept / (name + '.csv.gz'), (time.time() - days * 86400,) * 2)
                (a.data / 'maps' / (name + '.png')).write_bytes(b'x')
                os.utime(a.data / 'maps' / (name + '.png'), (time.time() - days * 86400,) * 2)
            a.env['FAKE_SECONDS'] = '1'
            a.stop(); a.start()
            def scan():
                a.ask('start', {'band': '9', 'minutes': 2})
                a.until(lambda: a.state()['job'], 'the scan')
                a.until(lambda: not a.state()['job'], 'the end of the scan')
            scan()
            self.assertTrue((kept / 'old.csv.gz').exists())       # 180 days
            self.assertEqual(a.ask('settings', {'serial': '00000001', 'days': 7})[0], 200)
            scan()
            self.assertFalse((kept / 'old.csv.gz').exists())
            self.assertTrue((kept / 'new.csv.gz').exists())
            self.assertTrue((a.data / 'maps' / 'old.png').exists())  # pictures stay


if __name__ == '__main__':
    unittest.main()
