"""Small aircraft on 978 MHz, and the radar on 1030 MHz."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helper import ROOT, App

sys.path.insert(0, str(ROOT / 'sdr-scan'))
import radar  # noqa: E402
import tools  # noqa: E402

# from the real programs. dump978: a message that its makers supply, sent through the whole chain. dump1030: a simulated radar
UAT = {'address': 'a66ef1', 'address_qualifier': 'adsb_icao', 'airground_state': 'airborne', 'ground_speed': 118, 'pressure_altitude': 1000}
ALL_CALL = '  [P6] 56 Bit spr=4.67 us lock=1.00 margin=0.53/0.09 df=-5.9 kHz Q=201 cov=0.67 p6min=0.03 p6snr=14.3 dB rho=0.91 HEX=58280000000000 UF=11 PR=0 II=5 APx=AAAC07 SMP=83201 MONO=1.5'
ONE = '  [P6] 56 Bit spr=4.67 us Q=201 HEX=20005000000000 UF=4 AA=ABC124 %s PC=0 RR=0 DI=0 SD=0x5000 II=5 APx=BFC101 SMP=83201 MONO=1.5'


def lines(a):
    return [x[2] for x in a.ask('tool')[1]['log']]


def configure(a, tool, **q):
    code, r = a.ask('tool/config', {'id': tool, 'dongle': '', 'freq': 0, **q})
    assert code == 200, r


class Running(unittest.TestCase):
    def test_small_aircraft_once_a_minute_and_the_dongle_comes_back(self):
        with App() as a:
            a.ask('settings', {'serial': '00000001', 'values': {'gain': '19.7', 'ppm': '5', 'bias': 'on'}, 'sure': ['bias']})
            self.assertEqual(a.ask('tool/start', {'id': 'uat'})[0], 200)
            a.until(lambda: any('TEST12' in x for x in lines(a)), 'an aircraft')
            a.until(lambda: len(a.commands()) >= 2, 'the commands')
            self.assertIn('rtl_sdr -d 0 -f 978000000 -s 2083334 -g 19.7 -p 5 -', a.commands())
            self.assertTrue(any('cannot put power' in x for x in lines(a)))
            a.ask('tool/stop', {})
            found = lines(a)
            self.assertEqual([x for x in found if 'abc123' in x], ['TEST12 (abc123), 305 m high, 219 km/h'])
            self.assertEqual(len([x for x in found if 'station on the ground' in x]), 1)
            self.assertEqual(a.ask('start', {'band': '9', 'minutes': 2})[0], 200)
            a.scanning()
            self.assertFalse([c for c in a.commands() if 'CLASH' in c])

    def test_radar_counts_without_a_recording(self):
        with App(SDR_RADAR_FIRST='1') as a:
            a.ask('settings', {'serial': '00000001', 'values': {'gain': '19.7', 'ppm': '5'}})
            self.assertEqual(a.ask('tool/start', {'id': 'radar'})[0], 200)
            a.until(lambda: any('Radar heard: 6 questions' in x for x in lines(a)), 'the count')
            self.assertIn('dump1030 --device 0 --gain 19.7 --ppm 5 --sample-rate 2400000 --msgs --continuous', a.commands())
            self.assertFalse([c for c in a.commands() if c.startswith('rtl_sdr')])
            a.ask('tool/stop', {})
            self.assertFalse(list(a.data.glob('commands.log.dongle*')))

    def test_radar_learns_and_then_names_the_aircraft(self):
        with App(SDR_RADAR_FIRST='1') as a:
            configure(a, 'radar', options={'names': 'names'})
            a.ask('tool/start', {'id': 'radar'})
            a.until(lambda: 'Aircraft abc123 is asked by radar' in lines(a), 'an aircraft')
            self.assertTrue(any(x.endswith('. Number of the radar: II 5') for x in lines(a)))
            self.assertFalse((a.data / 'tool' / 'recording').exists())
            a.ask('tool/stop', {})
            self.assertFalse([c for c in a.commands() if 'CLASH' in c])

    def test_without_a_strong_radar_it_says_so_and_still_counts(self):
        with App(SDR_RADAR_FIRST='1', FAKE_NO_RADAR='Keine gueltigen P6-Kandidaten; Kanaldatei wurde nicht geschrieben.') as a:
            configure(a, 'radar', options={'names': 'names'})
            a.ask('tool/start', {'id': 'radar'})
            a.until(lambda: any('Radar heard' in x for x in lines(a)), 'the count')
            self.assertTrue(any('not hear a radar well enough' in x for x in lines(a)))
            self.assertFalse([c for c in a.commands() if '--chan ' in c and c.startswith('dump1030 ')])

    def test_a_failure_in_the_learning_is_not_blamed_on_the_radar(self):
        with App(SDR_RADAR_FIRST='1', FAKE_NO_RADAR='MemoryError') as a:
            configure(a, 'radar', options={'names': 'names'})
            a.ask('tool/start', {'id': 'radar'})
            a.until(lambda: 'The learning did not work, so it only counts: MemoryError' in lines(a), 'the reason')

    def test_radar_refuses_a_correction_that_dump1030_cannot_make(self):
        with App() as a:
            a.ask('settings', {'serial': '00000001', 'values': {'ppm': '300'}, 'sure': ['ppm']})
            code, r = a.ask('tool/start', {'id': 'radar'})
            self.assertEqual((code, '200 ppm' in r['error']), (400, True))
            self.assertEqual(a.commands(), [])

    def test_without_a_dongle_both_say_so(self):
        for tool in ('uat', 'radar'):
            with App(FAKE_CRASH='1') as a:
                a.ask('tool/start', {'id': tool})
                a.until(lambda a=a: any('stopped by itself' in x for x in lines(a)), 'the message')
                self.assertEqual('Error: dump1030 cannot open the dongle' in lines(a), tool == 'radar')


class Counting(unittest.TestCase):
    def setUp(self):
        self.said = []
        p = mock.patch.object(radar, 'tell', self.said.append)
        p.start()
        self.addCleanup(p.stop)

    def test_it_counts_the_kinds_and_shows_only_what_came_by_more_than_once(self):
        h = radar.Heard()
        for text in ('Mode A                                 t=1.0 us dt', 'Mode C All-Call                        t=2.0 us dt', 'Mode S                                 t=3.0 us dt',
                     '  Mode A:                                       7', '  Mode S:            3', ALL_CALL, ALL_CALL, ALL_CALL, ALL_CALL.replace('II=5', 'II=9'), ONE % '*', ONE % '*',
                     (ONE % '?').replace('ABC124', 'ABC999'), (ONE % '*').replace('ABC124', 'FFFFFF')):
            h.line(text)
        h.news(10)
        self.assertEqual(self.said, [{'seconds': 10, 'modes': {'a': 1, 'c': 1, 's': 1}, 'radars': ['II 5']}, {'aircraft': 'ABC124'}])

    def test_silence_is_news_only_once(self):
        h = radar.Heard()
        for _ in range(3):
            h.news(60)
        h.line('Mode A     t=1.0 us')
        h.news(60)
        h.news(60)
        self.assertEqual([sum(x['modes'].values()) for x in self.said], [0, 1, 0])

    def test_the_recording_goes_away_after_stop_too(self):
        def program(command, **_):
            Path(command[-1]).write_bytes(b'x')
            sys.exit(0)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(radar, 'run', program):
            with self.assertRaises(SystemExit):
                radar.learn('0', [], '0', Path(d))
            self.assertEqual(list(Path(d).iterdir()), [])


class Reading(unittest.TestCase):
    def setUp(self):
        tools.CALLED.clear()

    def test_small_aircraft(self):
        def said(**d):
            return tools.read_uat(json.dumps({**UAT, **d}))
        self.assertEqual(said(), 'Aircraft a66ef1, 305 m high, 219 km/h')
        self.assertEqual(said(callsign='TEST12', emergency='medical'), 'TEST12 (a66ef1), 305 m high, 219 km/h, medical emergency')
        self.assertEqual(said(address='a00001', airground_state='ground', address_qualifier='vehicle', emergency='none', ground_speed=None), 'Vehicle a00001, on the ground')
        self.assertEqual(tools.read_uat('{"address":"a00002"}'), '')           # nothing known yet
        self.assertEqual([tools.read_uat(x) for x in ('!program=dump978-fa;', '-00a66ef1;rs=1;', '[]')], [''] * 3)
        self.assertIn('station on the ground', tools.read_uat('+3514c952;rs=3;'))

    def test_the_name_stays_and_an_emergency_shows_at_once(self):
        def about(**d):
            return tools.uat_about(json.dumps({**UAT, **d}))
        self.assertEqual(about(), about(pressure_altitude=1100, emergency='none', callsign='TEST12'))
        self.assertEqual(len({about(), about(emergency='general'), tools.uat_about('+35;')}), 3)
        tools.read_uat(json.dumps({**UAT, 'callsign': 'TEST12'}))
        self.assertEqual(tools.read_uat(json.dumps(UAT)), 'TEST12 (a66ef1), 305 m high, 219 km/h')

    def test_radar(self):
        self.assertEqual(tools.read_radar('{"seconds":60,"modes":{"s":1200,"a":30},"radars":[]}'),
                         'Radar heard: 1,230 questions in 60 seconds (1,200 Mode S, to single aircraft or for their address; 30 Mode A, for the code)')
        self.assertEqual(tools.read_radar('{"seconds":60,"modes":{},"radars":[]}'), 'No radar heard. It goes on listening.')
        self.assertEqual([tools.read_radar(x) for x in ('Kanal geladen', 'Error: x')], ['', 'Error: x'])


if __name__ == '__main__':
    unittest.main()
