"""The decoders of round three, and what the page needs to match tools with a scan."""
import base64
import json
import sys
import unittest
from types import SimpleNamespace

from helper import ROOT, App

sys.path.insert(0, str(ROOT / 'sdr-scan'))
import tools  # noqa: E402

NEW = {'rds': 'redsea', 'vdl2': 'dumpvdl2', 'aprs': 'direwolf', 'lora': 'rtl_lora', 'beacons': 'dec406_scan', 'voice': 'dsd-fme', 'navigation': 'voracious', 'zwave': 'wave-in', 'gnss': 'gnss-sdr'}


def lines(a):
    return [x[2] for x in a.ask('tool')[1]['log']]


class NewTools(unittest.TestCase):
    def test_each_one_starts_shows_text_and_gives_the_dongle_back(self):
        expect = {'rds': 'Station: TEST FM, Pop music', 'vdl2': 'flight XX1234, XX-TST: TEST MESSAGE', 'aprs': 'N0CALL-9: Test position',
                  'lora': 'Text, 12.5 dB: Hello', 'beacons': 'TEST signal of a beacon: Exampleland, EPIRB, at 10.00000, 20.00000',
                  'navigation': 'Beacon ARL: direction 115° from the beacon, good signal',
                  'zwave': 'Network D6B26208, device 1 to device 7: switch, set to on',
                  'gnss': 'GPS satellite 20: heard, strong signal',
                  'voice': 'DMR [SLOT1] slot2 | Color Code=01'}
        with App() as a:
            for tool, text in expect.items():
                self.assertEqual(a.ask('tool/start', {'id': tool})[0], 200, tool)
                a.until(lambda t=text: t in lines(a), 'the text of ' + tool)
                self.assertTrue([c for c in a.commands() if c.startswith(NEW[tool] + ' ')], tool)
                a.ask('tool/stop', {})
                self.assertEqual(a.ask('tool')[1]['running'], '')
            self.assertFalse([c for c in a.commands() if 'CLASH' in c])

    def test_the_settings_of_the_dongle_reach_every_new_tool(self):
        want = {'rds': ('rtl_fm', '-g 19.7', '-p 5', '-T'), 'vdl2': ('dumpvdl2', '--gain 19.7', '--correction 5', '--bias 1'),
                'aprs': ('rtl_fm', '-g 19.7', '-p 5', '-T'), 'lora': ('rtl_lora', '-g 19.7', '--center-freq 869520652 ', '-T'),
                'beacons': ('dec406_scan', '406.1M 20 5'), 'voice': ('dsd-fme', ':20:5:12'),
                'navigation': ('voracious', 'rtlsdr://?serial=00000001&gain=19.7&bias_tee=false --vor-freq 107.999460'),
                'zwave': ('rtl_sdr', '-f 868340000 -s 1024000 -g 19.7 -p 5 -'),
                'gnss': ('GNSS', 'SignalSource.freq=1575412123 ', 'AGC_enabled=false SignalSource.gain=19.7 ', 'rtl=00000001,bias=1 ')}
        with App() as a:
            a.ask('settings', {'serial': '00000001', 'values': {'gain': '19.7', 'ppm': '5', 'bias': 'on'}, 'sure': ['bias']})
            for tool, (program, *parts) in want.items():
                a.ask('tool/start', {'id': tool})
                c = a.until(lambda p=program: [c for c in a.commands() if c.startswith(p + ' ')], tool)[-1]
                a.ask('tool/stop', {})
                for x in parts:
                    self.assertIn(x, c, tool)

    def test_a_tool_that_cannot_give_power_says_so(self):
        for tool in ('voice', 'navigation', 'zwave'):
            with App() as a:
                a.ask('settings', {'serial': '00000001', 'values': {'bias': 'on'}, 'sure': ['bias']})
                a.ask('tool/start', {'id': tool})
                a.until(lambda a=a: any('cannot put power' in x for x in lines(a)), 'the remark')

    def test_beacons_never_start_beside_a_second_dongle(self):
        # dec406 resets every dongle that it finds, and that would break a scan on the other one
        with App(FAKE_DONGLES='A,B') as a:
            code, r = a.ask('tool/start', {'id': 'beacons'})
            self.assertEqual(code, 400)
            self.assertIn('only one dongle', r['error'])
            self.assertFalse([c for c in a.commands() if c.startswith('dec406')])
        with self.assertRaises(ValueError):        # the list failed, so there can be two
            tools.check_beacons(tools.Dongle(0, ''), [])

    def test_voice_refuses_a_dongle_that_it_would_mix_up(self):
        # DSD-FME takes 1 for the serial number 00000001 as well as for the second dongle
        for dongles, chosen, code in (('00000001,B', 'B', 400), ('00000001,B', '00000001', 200), ('A,B', 'B', 200)):
            with App(FAKE_DONGLES=dongles) as a:
                a.ask('settings?look')
                a.ask('tool/config', {'id': 'voice', 'dongle': chosen})
                self.assertEqual(a.ask('tool/start', {'id': 'voice'})[0], code, (dongles, chosen))

    def test_navigation_takes_a_dongle_by_its_serial_number_or_refuses(self):
        # voracious counts the dongles in another order than the other tools, so a number could be the dongle of a scan
        for dongles, chosen, code, want in (('A,B', 'B', 200, 'rtlsdr://?serial=B&'), ('A,A', 'A', 400, ''), ('A,x&y', 'x&y', 400, ''), ('x&y', 'x&y', 200, 'rtlsdr://0?gain')):
            with App(FAKE_DONGLES=dongles) as a:
                a.ask('settings?look')
                a.ask('tool/config', {'id': 'navigation', 'dongle': chosen})
                self.assertEqual(a.ask('tool/start', {'id': 'navigation'})[0], code, (dongles, chosen))
                if want:
                    c = a.until(lambda a=a: [c for c in a.commands() if c.startswith('voracious')], 'the tool')
                    self.assertIn(want, c[0])
        with self.assertRaises(ValueError):        # the list failed, so there can be two
            tools.check_navigation(tools.Dongle(0, ''), [])

    def test_navigation_makes_room_for_a_scan_and_gives_the_dongle_back(self):
        with App() as a:
            a.ask('daily', {'on': True})
            a.scanning()
            self.assertEqual(a.ask('tool/start', {'id': 'navigation'})[0], 409)          # it asks first
            self.assertEqual(a.ask('tool/start', {'id': 'navigation', 'stop_scan': True})[0], 200)
            a.until(lambda: any(x.startswith('Beacon ARL') for x in lines(a)), 'the beacon')
            a.ask('tool/stop', {'resume': True})
            a.until(lambda: (a.state()['job'] or {}).get('phase') == 'scanning', 'the scan to resume')
            self.assertFalse([c for c in a.commands() if 'CLASH' in c])

    def test_smart_home_makes_room_for_a_scan_and_keeps_the_frequency_that_you_choose(self):
        with App() as a:
            a.ask('tool/config', {'id': 'zwave', 'freq': 1})
            a.ask('daily', {'on': True})
            a.scanning()
            self.assertEqual(a.ask('tool/start', {'id': 'zwave'})[0], 409)          # it asks first
            self.assertEqual(a.ask('tool/start', {'id': 'zwave', 'stop_scan': True})[0], 200)
            a.until(lambda: any(x.startswith('Network D6B26208') for x in lines(a)), 'the message')
            self.assertTrue([c for c in a.commands() if c.startswith('rtl_sdr') and '-f 869790000 ' in c])
            a.ask('tool/stop', {'resume': True})
            a.until(lambda: (a.state()['job'] or {}).get('phase') == 'scanning', 'the scan to resume')
            self.assertFalse([c for c in a.commands() if 'CLASH' in c])

    def test_the_position_tool_opens_no_ports_and_cannot_send(self):
        with App() as a:
            a.ask('tool/start', {'id': 'aprs'})
            conf = a.until(lambda: (a.data / 'tool' / 'direwolf.conf').read_text() if (a.data / 'tool' / 'direwolf.conf').exists() else '', 'its settings')
            for x in ('AGWPORT 0', 'KISSPORT 0', 'ADEVICE stdin null'):
                self.assertIn(x, conf)

    def test_the_place_of_the_aerial_shows_only_when_someone_asks_for_it(self):
        with App() as a:
            a.ask('tool/start', {'id': 'gnss'})
            a.until(lambda: 'Position known, with 5 satellites' in lines(a), 'the position')
            self.assertIn('Position found. It stays hidden, until you choose Show it at Your position', lines(a))
            everything = json.dumps(a.ask('tool')[1]) + json.dumps(a.state()) + (a.data / 'app.log').read_text()
            for part in ('10.1', '30.1', '73.5', '74 m', '64.3'):
                self.assertNotIn(part, everything)
            a.ask('tool/stop', {})
            self.assertEqual(a.ask('tool/config', {'id': 'gnss', 'options': {'place': 'show'}})[0], 200)
            a.ask('tool/start', {'id': 'gnss'})
            a.until(lambda: 'Position: 10.123456, -30.123456, height 74 m, with 5 satellites' in lines(a), 'the position in full')
            a.ask('tool/stop', {})
            # hidden again after it was shown: what is there already goes too
            self.assertEqual(a.ask('tool/config', {'id': 'gnss', 'options': {'place': 'hide'}})[0], 200)
            self.assertNotIn('10.1', json.dumps(a.ask('tool')[1]))
            self.assertIn('GPS satellite 20: heard, strong signal', lines(a))
            for f in a.data.rglob('*'):
                self.assertFalse(f.is_file() and '10.123' in f.read_text(errors='replace'), f)

    def test_the_satellite_tool_runs_for_a_user_without_a_home_folder(self):
        with App(HOME='/proc/no-home') as a:
            a.ask('tool/start', {'id': 'gnss'})
            a.until(lambda: 'GPS satellite 20: heard, strong signal' in lines(a), 'a satellite')

    def test_the_satellite_tool_writes_and_sends_no_position(self):
        with App() as a:
            a.ask('tool/start', {'id': 'gnss'})
            c = a.until(lambda: [c for c in a.commands() if c.startswith('GNSS ')], 'its settings')[0]
            for x in ('PVT.output_enabled=false', 'flag_rtcm_server=false', 'enable_monitor=false', 'SUPL_gps_enabled=false', 'telecommand_enabled=false', 'rtl=00000001,bias=0 '):
                self.assertIn(x, c)
            self.assertNotIn('1B', c)
            self.assertIn('--minloglevel=3', next(c for c in a.commands() if c.startswith('gnss-sdr ')))
            a.ask('tool/stop', {})
            a.ask('tool/config', {'id': 'gnss', 'gain': 'auto', 'options': {'systems': 'both'}})
            a.ask('tool/start', {'id': 'gnss'})
            c = a.until(lambda: [c for c in a.commands() if c.startswith('GNSS ')][1:], 'the second start')[0]
            self.assertIn('Channels_1B.count=8', c)
            self.assertIn('AGC_enabled=true', c)

    def test_the_satellite_tool_takes_the_right_dongle_or_refuses(self):
        # a serial number that it cannot use becomes a count, and it takes that for a serial number when there is one
        for dongles, chosen, code, want in (('A,B', 'B', 200, 'rtl=B,'), ('A,x&y', 'x&y', 200, 'rtl=1,'), ('1,x&y', 'x&y', 400, ''), ('A,A', 'A (2)', 200, 'rtl=1,')):
            with App(FAKE_DONGLES=dongles) as a:
                a.ask('settings?look')
                self.assertEqual(a.ask('tool/config', {'id': 'gnss', 'dongle': chosen})[0], 200)
                self.assertEqual(a.ask('tool/start', {'id': 'gnss'})[0], code, (dongles, chosen))
                if want:
                    self.assertIn(want, a.until(lambda a=a: [c for c in a.commands() if c.startswith('GNSS ')], 'the tool')[0])

    def test_a_line_that_repeats_all_the_time_does_not_fill_the_log(self):
        with App() as a:
            a.ask('tool/start', {'id': 'voice'})
            a.until(lambda: len([c for c in lines(a) if 'DMR' in c]) >= 1, 'a line')
            a.until(lambda: 'Second call' in ' '.join(lines(a)) or len(lines(a)) >= 3, 'more', 5)
            import time
            time.sleep(1.5)            # the stand-in repeats every 0.3 seconds
            self.assertEqual(len([c for c in lines(a) if 'DMR' in c]), 1)


class Reading(unittest.TestCase):
    def test_radio_text(self):
        self.assertEqual(tools.read_rds('{"pi":"0xD3C2","group":"2A","radiotext":"A song by a band","tp":false}'), 'Text: A song by a band')
        self.assertEqual(tools.read_rds('{"pi":"0xD3C2","group":"3A"}'), '')

    def test_aircraft_data(self):
        self.assertEqual(tools.read_vdl2('{"vdl2":{"avlc":{"src":{"addr":"4845F2","type":"Aircraft"},"frame_type":"S"}}}'), 'Aircraft 4845F2: heard, without a message')
        self.assertEqual(tools.read_vdl2('{"vdl2":{"avlc":{"src":{"addr":"10AB12","type":"Ground station"}}}}'), '')
        self.assertEqual(tools.read_vdl2('[]'), '')

    def test_smart_home(self):
        home = 'd6 b2 62 08 01 '

        def slow(rest):                # as the example of its makers: with the check number of 1 byte
            b = bytes.fromhex(home + rest)
            n = 0xff
            for x in b:
                n ^= x
            return tools.read_zwave((b + bytes([n])).hex(' ') + ' ')
        who = 'Network D6B26208, device 1 to '
        self.assertEqual(tools.read_zwave('d6 b2 62 08 01 41 03 0d 07 25 01 ff 63 '), who + 'device 7: switch, set to on')
        self.assertEqual(slow('41 03 0d 07 25 01 00'), who + 'device 7: switch, set to off')
        self.assertEqual(slow('41 03 0d 07 26 03 32'), who + 'device 7: dimmer or blinds, is 50%')
        self.assertEqual(slow('41 03 0d 07 25 03 32'), who + 'device 7: switch, is on')
        self.assertEqual(slow('41 03 0c 07 25 02'), who + 'device 7: switch, asks how it is set')
        self.assertEqual(slow('41 03 0d ff 20 01 ff'), who + 'all devices: on or off, set to on')
        self.assertEqual(slow('03 03 0a 07'), who + 'device 7: message received')
        self.assertEqual(slow('41 03 0d 07 9f 03 11'), who + 'device 7: encrypted')
        self.assertEqual(slow('41 03 0d 07 ee 03 11'), who + 'device 7: not known (kind EE)')
        self.assertEqual(slow('42 03 0d 07 25 01 ff'), who + 'several devices: not known')
        self.assertEqual(slow('c1 03 0d 07 25 01 ff'), who + 'device 7: passed on by other devices')     # what follows is the way it went
        for damaged in ('41 03 0e 07 25 01 ff', '4f 03 0d 07 25 01 ff'):      # longer than what came, and a kind that does not exist
            self.assertEqual(slow(damaged), '')

    def test_fast_smart_home_devices_have_another_check_number(self):
        # CRC-16/SPI-FUJITSU, as in ITU-T G.9959. Worked out bit by bit here, and its known answer for 123456789 is E5CC
        def check(b):
            n = 0x1d0f
            for x in b:
                n ^= x << 8
                for _ in range(8):
                    n = (n << 1 ^ 0x1021 if n & 0x8000 else n << 1) & 0xffff
            return n.to_bytes(2, 'big')
        self.assertEqual(check(b'123456789').hex(), 'e5cc')
        b = bytes.fromhex('d6b262080141030e072501ff')
        good = b + check(b)
        self.assertEqual(tools.read_zwave(good.hex(' ')), 'Network D6B26208, device 1 to device 7: switch, set to on')
        self.assertEqual(tools.read_zwave((good + b'\x5a\x11').hex(' ')), tools.read_zwave(good.hex(' ')))      # noise after the message
        other = b[:5] + b'\x45' + b[6:]           # a kind that the app does not know, but undamaged
        self.assertEqual(tools.read_zwave((other + check(other)).hex(' ')), 'Network D6B26208, device 1 to device 7: not known')
        for i in range(len(good)):
            self.assertEqual(tools.read_zwave((good[:i] + bytes([good[i] ^ 4]) + good[i + 1:]).hex(' ')), '', i)

    def test_what_is_no_smart_home_message_stays_out(self):
        for line in ('', '92 90 46 ', '00 ' * 20, 'ff ' * 20, '[x] HomeId: d6b26208, SourceNodeId: 1', '[ ] ', 'Sampling at 1024000 S/s.'):
            self.assertEqual(tools.read_zwave(line), '', line)
        self.assertEqual(tools.read_zwave('No supported devices found.'), 'No supported devices found.')

    def test_navigation_satellites(self):
        # lines of the real program, with another place
        for line, text in (
                ('New GPS NAV message received in channel 0: subframe 2 from satellite GPS PRN 01 (Block IIF) with CN0=50 dB-Hz', 'GPS satellite 01: heard, strong signal'),
                ('New Galileo E1 I/NAV message received in channel 10: ephemeris from satellite Galileo PRN E19 (Block IOV-FM3) with CN0=40 dB-Hz', 'Galileo satellite E19: heard, good signal'),
                ('New Galileo E1 I/NAV reduced CED message received in channel 9 from satellite Galileo PRN E12 (Block IOV-FM2) with CN0=31 dB-Hz', 'Galileo satellite E12: heard, weak signal'),
                ('\x1b[31mSatellite Galileo PRN E19 (Block IOV-FM3) reports an unhealthy status, not used for navigation\x1b[0m', 'Galileo satellite E19: says that it is out of use, so it does not count'),
                ('Wrong rtlsdr device index given.', 'No dongle found.'),
                ('Tracking of GPS L1 C/A signal started on channel 4 for satellite GPS PRN 30 (Block IIF)', ''), ('Loss of lock in channel 4!', ''), ('Current receiver time: 1 h 3 min 0 s', ''),
                ('Velocity: East: 0.05 [m/s], North: -0.02 [m/s], Up = 0.11 [m/s]', '')):
            self.assertEqual(tools.read_gnss(line), text)
        place = 'Position at 2027-Jan-01 12:00:04.000000 UTC using 5 observations is Lat = 10.123456 [deg], Long = -30.123456 [deg], Height = 73.52 [m]'
        self.assertEqual(tools.read_gnss('OO' + place), 'Position: 10.123456, -30.123456, height 74 m, with 5 satellites')
        self.assertEqual(tools.read_gnss_discreet('O' + place), 'Position known, with 5 satellites')
        self.assertEqual(tools.read_gnss_discreet(place + 'rtlsdr_read_async error'), '')
        self.assertIn('too slow', tools.read_gnss('OOOCurrent receiver time: 12 s'))
        self.assertEqual(tools.read_gnss('OsmoSdr arguments: rtl=0,bias=0'), '')
        self.assertIn('no power', tools.read_gnss('Current receiver time: 3 min 0 s'))

    def test_lora(self):
        def packet(b):
            return tools.read_lora(json.dumps({'packet': base64.b64encode(b).decode(), 'len': len(b), 'snr_db': -3.0}))
        self.assertEqual(packet(b'<\xff\x01N0CALL-7>APLT00:!1000.00N'), 'Text, -3.0 dB: N0CALL-7>APLT00:!1000.00N')
        self.assertEqual(packet(b'\xff\xff\xff\xff\x01\x02'), 'Packet of 6 bytes, -3.0 dB: ff ff ff ff 01 02')
        self.assertEqual(tools.read_lora('{"packet":"%%%","len":1,"snr_db":1}'), '')

    def test_beacons(self):
        self.assertEqual(tools.read_beacon('{"event":"status"}'), '')
        for x in ('<7>[fgb_iq] burst=3 FSYNC FAIL best=9', 'sh: 1: lsusb: not found'):
            self.assertEqual(tools.read_beacon(x), '')
        self.assertEqual(tools.read_beacon('ERROR: failed to open RTL-SDR'), 'ERROR: failed to open RTL-SDR')
        self.assertEqual(tools.read_beacon('{"event":"rejected"}'), 'A signal that could not be read')
        self.assertEqual(tools.read_beacon('{"event":"frame","country_name":"France","position":null}'), 'Beacon: France')

    def test_navigation(self):
        def said(**d):     # the numbers of the program itself, on simulated signals
            return tools.read_navigation(json.dumps({'radial_deg': 250.08, 'ident': None, **d, 'signal_quality': {'lock_quality': d.pop('lock', '9.63e-1')}}))
        self.assertEqual(said(ident='KLO'), 'Beacon KLO: direction 250° from the beacon, good signal')
        self.assertEqual(said(radial_deg=359.7), 'Beacon: direction 0° from the beacon, good signal')
        self.assertEqual(said(lock='5.01e-1'), 'Beacon: direction 250° from the beacon, weak signal')
        for lock in ('4.37e-3', '1.51e-1', 'NaN'):     # noise, or a beacon that drowns in it: the direction and the name mean nothing
            self.assertEqual(said(lock=lock, ident='XYZ'), 'No clear beacon')
        for x in ({'radial_deg': None}, {'radial_deg': 1e999}, {'lock': 'x'}):
            self.assertEqual(said(**x), '', x)
        error = 'Error: Custom { kind: Other, error: "RTL-SDR error: failed to open USB device" }'
        self.assertEqual(tools.read_navigation(error), error)

    def test_navigation_shows_at_once_that_a_beacon_goes_and_comes_back(self):
        # a line that repeats must not be left out here: the last line is the state now
        said: list[str] = []
        out = [json.dumps({'radial_deg': 115.1, 'ident': 'ARL', 'signal_quality': {'lock_quality': x}}) for x in ('9.9e-1', '4.3e-3', '9.9e-1')]
        tools.Tools.relay(SimpleNamespace(say=lambda text, found: said.append(text)), tools.TOOLS['navigation'], out, '')
        good = 'Beacon ARL: direction 115° from the beacon, good signal'
        self.assertEqual(said, [good, 'No clear beacon', good])

    def test_navigation_has_the_channels_of_beacons_and_not_those_of_landing_beams(self):
        have = [x[0] for x in tools.TOOLS['navigation'].freqs]
        self.assertEqual((len(have), have[0], have[-1]), (160, '108.00 MHz', '117.95 MHz'))
        self.assertTrue({'108.05 MHz', '108.20 MHz', '111.85 MHz', '112.10 MHz'} <= set(have))
        self.assertFalse({'108.10 MHz', '108.15 MHz', '111.95 MHz'} & set(have))

    def test_voice(self):
        self.assertEqual(tools.read_voice('\x1b[33m SLOT 1 TGT=99 SRC=1234 \x1b[0m'), 'SLOT 1 TGT=99 SRC=1234')
        for x in ('20:00:00 Sync: no sync', '', 'Digital Speech Decoder'):
            self.assertEqual(tools.read_voice(x), '')

    def test_broken_text_is_never_an_error(self):
        for t in tools.TOOLS.values():
            for x in ('', 'x', '{', '[]', '1', 'null', '{}', '\x00\xff', '{"vdl2":1}', '{"event":"frame","position":1}', '{"packet":1}'):
                self.assertIsInstance(t.read(x), str, (t.id, x))


class Page(unittest.TestCase):
    def test_the_page_and_the_installer_give_no_legal_advice(self):
        # people use it all over the world. Only the installation guide says that this is up to them
        import re
        for f in ('sdr-scan/tools.py', 'sdr-scan/index.html', 'install.sh', 'README.md', 'docs/using.md'):
            self.assertIsNone(re.search(r'your country|private details|other people|can be private', (ROOT / f).read_text()), f)
        self.assertIn('Your responsibility', (ROOT / 'docs/install.md').read_text())

    def test_every_tool_has_a_group_and_says_where_it_listens(self):
        for t in tools.TOOLS.values():
            self.assertIn(t.group, tools.GROUPS, t.id)
            self.assertEqual(not t.spots, t.id == 'webrx', t.id)
            for lo, hi in t.spots:
                self.assertTrue(.5 <= lo < hi <= 1766, t.id)        # below 24: with direct sampling

    def test_the_page_gets_the_spots_the_group_and_the_port_for_sdrpp(self):
        with App() as a:
            r = {t['id']: t for t in a.ask('tool')[1]['tools']}
        self.assertEqual(r['voice']['group'], 'Pagers, voice and amateur radio')
        self.assertEqual(r['aircraft']['spots'], [[1088, 1092]])
        self.assertEqual({k for k, t in r.items() if t['sdrpp']}, {'voice', 'aprs'})
        self.assertIn('7355', r['voice']['sdrpp'])

    def test_each_choice_of_frequency_lies_in_a_spot(self):
        import re
        for t in tools.TOOLS.values():
            for text, _ in t.freqs:
                for x in re.findall(r'\d+\.\d+(?![\d°])|\b1090\b', text):
                    self.assertTrue(any(lo <= float(x) <= hi for lo, hi in t.spots), (t.id, text))

    def test_the_installer_knows_every_tool(self):
        text = (ROOT / 'install.sh').read_text()
        self.assertEqual([t.id for t in tools.TOOLS.values() if not t.flag], ['sigfox', 'scanner'], 'these come with the app')
        for t in [t for t in tools.TOOLS.values() if t.flag]:
            self.assertTrue('--with-%s ' % t.flag in text, t.flag)
            for p in t.needs if t.id in NEW else ():
                self.assertTrue(p in ('rtl_fm', 'rtl_sdr') or '=%s' % p in text, p)


if __name__ == '__main__':
    unittest.main()
