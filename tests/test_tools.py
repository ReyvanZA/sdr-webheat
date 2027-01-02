"""The three tools of round two: weather balloons, meters and aircraft messages."""
import json
import stat
import subprocess
import sys
import time
import unittest
import urllib.request

from helper import ROOT, App

sys.path.insert(0, str(ROOT / 'sdr-scan'))
import tools  # noqa: E402

KEY = '00112233445566778899AABBCCDDEEFF'


def lines(a):
    return [x[2] for x in a.ask('tool')[1]['log']]


class Meters(unittest.TestCase):
    def test_it_reads_every_meter_and_uses_the_names_and_keys_that_you_give(self):
        with App() as a:
            self.assertEqual(a.ask('tool/start', {'id': 'meters'})[0], 200)
            c = a.until(lambda: [c for c in a.commands() if c.startswith('METER')], 'the meter settings')
            self.assertEqual(c, ['METER name=Heard id=* key= driver=auto '])
            a.ask('tool/stop', {})
            a.log.unlink()
            a.ask('tool/config', {'id': 'meters', 'meters': [{'name': 'Water', 'id': '12345678', 'key': KEY.lower()}]})
            self.assertEqual(a.ask('tool/start', {'id': 'meters'})[0], 200)
            c = a.until(lambda: [c for c in a.commands() if c.startswith('METER')], 'the meter settings')
            self.assertEqual(c, ['METER name=Water id=12345678 key=%s driver=auto ' % KEY, 'METER name=Heard id=*,!12345678 key= driver=auto '])

    def test_on_169_mhz_all_six_channels_reach_the_program_that_reads_the_meters(self):
        with App() as a:
            self.assertEqual(a.ask('tool/config', {'id': 'meters', 'freq': 1, 'mhz': [], 'meters': []})[0], 200)
            self.assertEqual(a.ask('tool/start', {'id': 'meters'})[0], 200)
            a.until(lambda: any(c.startswith('wmbusmeters') for c in a.commands()), 'the tool')
            self.assertIn('-f 169500000 -s 1600000', next(c for c in a.commands() if c.startswith('rtl_sdr')))
            self.assertIn('rtl_wmbus -f -N 169500000', a.commands())
            # wmbusmeters throws away a line that starts with the name of a channel, and says nothing
            a.until(lambda: {'Meter 1000000%d (water): total 1 m³' % n for n in range(6)} <= set(lines(a)), 'a meter on every channel')

    def test_on_868_mhz_it_works_as_before(self):
        with App() as a:
            a.ask('tool/start', {'id': 'meters'})
            a.until(lambda: any(c.startswith('wmbusmeters') for c in a.commands()), 'the tool')
            self.assertIn('-f 868625000 -s 1600000', next(c for c in a.commands() if c.startswith('rtl_sdr')))
            self.assertIn('rtl_wmbus -f -s', a.commands())

    def test_a_key_is_never_sent_to_the_page_and_never_in_a_command(self):
        with App() as a:
            a.ask('tool/config', {'id': 'meters', 'meters': [{'name': 'Heat', 'id': '12345678', 'key': KEY}]})
            r = a.ask('tool/config', {'id': 'meters', 'meters': [{'name': 'Heat 2', 'id': '12345678', 'key': None}]})[1]   # None keeps the key
            self.assertEqual(next(t for t in r['tools'] if t['id'] == 'meters')['meters'], [{'name': 'Heat 2', 'id': '12345678', 'key': True}])
            for x in (r, a.ask('tool')[1], a.state(), a.ask('settings')[1]):
                self.assertNotIn(KEY, json.dumps(x))
            self.assertIn(KEY, (a.data / 'settings.json').read_text())
            self.assertEqual(stat.S_IMODE((a.data / 'settings.json').stat().st_mode), 0o600)
            a.ask('tool/start', {'id': 'meters'})
            a.until(lambda: any(c.startswith('wmbusmeters') for c in a.commands()), 'the tool')
            self.assertFalse([c for c in a.commands() if KEY in c and not c.startswith('METER')])
            self.assertEqual(stat.S_IMODE((a.data / 'tool').stat().st_mode), 0o700)

    def test_wrong_meters_are_refused_with_a_clear_message(self):
        good = {'name': 'Water', 'id': '12345678', 'key': ''}
        with App() as a:
            for change, text in (({'id': '1234'}, '8 digits'), ({'key': 'abc'}, '32 characters'), ({'name': 'a\nkey=1'}, 'letters and numbers'),
                                 ({'name': ''}, 'letters and numbers'), ({'id': '1234567\n'}, '8 digits')):
                code, r = a.ask('tool/config', {'id': 'meters', 'meters': [{**good, **change}]})
                self.assertEqual(code, 400, change)
                self.assertIn(text, r['error'])
            self.assertIn('twice', a.ask('tool/config', {'id': 'meters', 'meters': [good, good]})[1]['error'])
            self.assertEqual(a.ask('tool/config', {'id': 'meters', 'meters': 'x'})[0], 400)


    def test_a_corrected_number_keeps_its_key_and_spaces_are_fine(self):
        with App() as a:
            a.ask('tool/config', {'id': 'meters', 'meters': [{'name': 'Heat', 'id': '1234 5678', 'key': KEY}], 'seen': []})
            r = a.ask('tool/config', {'id': 'meters', 'meters': [{'name': 'Heat', 'id': '12345679', 'was': '12345678', 'key': None}], 'seen': ['12345678']})[1]
            self.assertEqual(next(t for t in r['tools'] if t['id'] == 'meters')['meters'], [{'name': 'Heat', 'id': '12345679', 'key': True}])
            self.assertIn(KEY, (a.data / 'settings.json').read_text())

    def test_a_second_window_cannot_delete_a_meter_that_it_did_not_show(self):
        with App() as a:
            a.ask('tool/config', {'id': 'meters', 'meters': [{'name': 'Heat', 'id': '12345678', 'key': KEY}], 'seen': []})
            code, r = a.ask('tool/config', {'id': 'meters', 'meters': [{'name': 'Water', 'id': '87654321', 'key': ''}], 'seen': []})
            self.assertEqual(code, 400)
            self.assertIn('another window', r['error'])
            self.assertIn('12345678', (a.data / 'settings.json').read_text())

    def test_a_meter_that_needs_a_key_says_so(self):
        self.assertEqual(tools.read_meter('{"name":"Heard","id":"87654321","media":"water","total_m3":5}'), 'Meter 87654321 (water): total 5 m³')
        self.assertIn('its key', tools.read_meter('(wmbus) WARNING! no key to decrypt payload! Permanently ignoring telegrams from id: 88888888 mfct: (APA)'))


class Balloons(unittest.TestCase):
    def test_nothing_is_shared_and_the_dongle_is_named(self):
        with App(FAKE_DONGLES='A,B') as a:
            a.ask('settings', {'serial': 'B', 'use': 'tools', 'values': {'ppm': '7'}})
            a.ask('settings', {'serial': 'A', 'use': 'scans'})
            a.ask('tool/start', {'id': 'sondes'})
            c = json.loads(a.until(lambda: [c for c in a.commands() if c.startswith('SONDE')], 'the settings')[0][6:])
            self.assertEqual((c['sdr_1']['device_idx'], c['sdr_1']['ppm'], c['sdr_1']['gain'], c['sdr_1']['bias']), ('B', '7', '29.7', 'False'))
            self.assertEqual({c['sondehub']['sondehub_enabled'], c['aprs']['aprs_enabled'], c['oziplotter']['payload_summary_enabled'],
                              c['habitat']['upload_listener_position'], c['web']['web_control']}, {'False'})
            self.assertEqual(c['aprs']['station_beacon_icon'], '/`')
            a.until(lambda: 'Weather balloon found: type RS41 on 402.500 MHz' in lines(a), 'the balloon')

    def test_a_serial_number_that_the_radio_software_reads_as_an_index_is_refused(self):
        for dongles, chosen, code in (('00000001,00000002', '00000001', 400), ('00000001,00000002', '00000002', 200), ('77771111,1', '1', 200),
                                      ('0x1,A', '0x1', 400), ('00000001', '00000001', 200)):
            with App(FAKE_DONGLES=dongles) as a:
                a.ask('settings?look')
                a.ask('tool/config', {'id': 'sondes', 'dongle': chosen})
                self.assertEqual(a.ask('tool/start', {'id': 'sondes'})[0], code, (dongles, chosen))

    def test_after_stop_nothing_is_left_that_keeps_the_dongle(self):
        with App() as a:
            a.ask('daily', {'on': True})
            a.scanning()
            for _ in range(2):
                self.assertEqual(a.ask('tool/start', {'id': 'sondes', 'stop_scan': True})[0], 200)
                a.until(lambda: any(x.startswith('S1234567') for x in lines(a)), 'a position')
                a.ask('tool/stop', {'resume': True})
                (a.data / 'commands.log.dongle0').unlink(missing_ok=True)     # the stand-in was killed, so it could not do this
                a.until(lambda: (a.state()['job'] or {}).get('phase') == 'scanning', 'the scan to resume')
                time.sleep(.5)
                self.assertFalse([c for c in a.commands() if 'CLASH' in c])


class Address(unittest.TestCase):
    def test_behind_a_proxy_the_page_learns_the_address_of_this_computer(self):
        with App() as a:
            self.assertEqual(a.ask('tool')[1]['address'], '')
            here = subprocess.run(['hostname', '-I'], capture_output=True, text=True).stdout.split()
            if not here:
                self.skipTest('no network')
            r = urllib.request.Request('http://%s:%d/tool' % (here[0], a.port), headers={'x-forwarded-proto': 'https'})
            self.assertEqual(json.loads(urllib.request.urlopen(r).read())['address'], here[0])


if __name__ == '__main__':
    unittest.main()
