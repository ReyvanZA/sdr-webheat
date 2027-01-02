"""Weather satellites: the pictures of SatDump, and the scan that waits for them."""
import io
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path

from helper import ROOT, App

sys.path.insert(0, str(ROOT / 'sdr-scan'))
import tools  # noqa: E402


def tool(a):
    return next(t for t in a.ask('tool')[1]['tools'] if t['id'] == 'satellites')


def log(a):
    return [x[2] for x in a.ask('tool?after=0&of=satellites')[1]['log']]


def receive(a, **more):
    assert a.ask('tool/start', {'id': 'satellites', **more})[0] == 200
    a.until(lambda: 'Receiving picture data' in log(a), 'the signal')


def done(a):
    a.until(lambda: not a.ask('tool')[1]['running'], 'the pictures')


ORBIT = ('TEST\n1 25544U 98067A   08264.51782528 -.00002182  00000-0 -11606-4 0  2927\n'
         '2 25544  51.6416 247.4627 0006703 130.5360 325.0288 15.72125391563537\n')


class Orbits(unittest.TestCase):
    def site(self, answer):
        """Stands in for the site with the orbits. None: it takes the question and never answers."""
        s = socket.create_server(('127.0.0.1', 0))
        self.addCleanup(s.close)
        self.asked = []

        def serve():
            while True:
                try:
                    c, _ = s.accept()
                except OSError:
                    return
                self.asked.append(c)
                if answer is not None:
                    c.recv(4096)
                    c.sendall(b'HTTP/1.0 200 OK\r\n\r\n' + answer.encode())
                    c.close()
        threading.Thread(target=serve, daemon=True).start()
        return 'http://127.0.0.1:%d' % s.getsockname()[1]

    def test_satdump_gets_the_orbits_and_asks_the_site_once_a_day(self):
        with App(SDR_ORBITS=self.site(ORBIT)) as a:
            for _ in range(2):
                receive(a)
                a.ask('tool/stop', {})
                done(a)
            file = a.data / 'orbits.txt'
            self.assertEqual((file.read_text(), len(self.asked)), (ORBIT, 1))
            self.assertIn('--tle_override %s' % file, [c for c in a.commands() if c.startswith('satdump')][-1])
            self.assertFalse([x for x in log(a) if 'orbits' in x])

    def test_a_site_that_never_answers_does_not_hold_up_the_tool(self):
        with App(SDR_ORBITS=self.site(None), SDR_PATIENCE='1') as a:
            receive(a)
            self.assertEqual(len([x for x in log(a) if 'orbits' in x]), 1)

    def test_stop_while_it_waits_for_the_site(self):
        with App(SDR_ORBITS=self.site(None)) as a:
            self.assertEqual(a.ask('tool/start', {'id': 'satellites'})[0], 200)
            a.until(lambda: self.asked, 'the question to the site')
            begin = time.time()
            a.ask('tool/stop', {})
            done(a)
            self.assertLess(time.time() - begin, 5)
            self.assertFalse([c for c in a.commands() if c.startswith('satdump')])

    def test_a_wrong_answer_leaves_the_old_orbits(self):
        for answer in ('<html>Too many questions</html>', ORBIT + ORBIT[:-30]):
            with self.subTest(answer), App(SDR_ORBITS=self.site(answer)) as a:
                file = a.data / 'orbits.txt'
                file.write_text(ORBIT)
                os.utime(file, (1, 1))
                receive(a)
                self.assertEqual((file.read_text(), len(self.asked)), (ORBIT, 1))
                self.assertTrue([x for x in log(a) if 'orbits' in x])


class Pictures(unittest.TestCase):
    def test_a_user_without_a_home_folder(self):
        with App(HOME='/proc/no-home') as a:       # as on a server where the user of the app is older than the app
            receive(a)
            self.assertFalse([x for x in log(a) if 'Error' in x])
            self.assertTrue((a.data / '.config' / 'satdump').is_dir())
            a.ask('tool/stop', {})
            done(a)

    def test_stop_makes_the_pictures_and_the_page_gives_them(self):
        with App(FAKE_PICTURES='3') as a:
            self.assertEqual(tool(a)['pictures'], [])
            receive(a)
            begin = time.time()
            a.ask('tool/stop', {})
            self.assertLess(time.time() - begin, 2, 'the page does not wait for the pictures')
            s = a.ask('tool')[1]
            self.assertEqual((s['running'], s['finishing'], tool(a)['pictures']), ('satellites', True, []), 'not ready yet')
            self.assertIn('still making its pictures', a.ask('tool/start', {'id': 'rtl433'})[1]['error'])
            a.ask('tool/stop', {})                                     # twice changes nothing
            done(a)
            self.assertIn('2 pictures ready', log(a))
            run, = tool(a)['pictures']
            self.assertEqual(run['files'], ['MSU-MR/MSU-MR-1.png', 'MSU-MR/MSU-MR_(1)_Test_picture.png'])
            code, png = a.ask('pictures/%s/MSU-MR/MSU-MR_%%281%%29_Test_picture.png' % run['name'])
            self.assertEqual((code, png[:4]), (200, b'\x89PNG'))
            code, pack = a.ask('pictures/%s.zip' % run['name'])
            with zipfile.ZipFile(io.BytesIO(pack)) as z:
                self.assertIsNone(z.testzip())
                self.assertIn(run['name'] + '/meteor.cadu', z.namelist())
                self.assertEqual(len(z.namelist()), 3)
            a.stop()
            a.start()
            self.assertEqual(tool(a)['pictures'], [run], 'they survive a restart')

    def test_only_pictures_of_a_run_can_be_opened(self):
        with App() as a:
            receive(a)
            a.ask('tool/stop', {})
            done(a)
            run = tool(a)['pictures'][0]['name']
            (a.data / 'secret.png').write_text('secret')
            for path in (run + '/../../secret.png', run + '/..%2f..%2fsecret.png', run + '/%2e%2e/%2e%2e/secret.png', run + '/meteor.cadu', '../secret.png', run + '/',
                         '2000-01-01_000000.zip', '2000-01-01_000000/a.png', '-----------------.zip', run + '/%00.png'):
                self.assertEqual(a.ask('pictures/' + path)[0], 404, path)

    def test_a_run_without_a_satellite_says_so_and_leaves_nothing(self):
        with App(FAKE_NO_PASS='1') as a:
            receive(a)
            a.ask('tool/stop', {})
            done(a)
            self.assertTrue(any('No pictures this time' in x for x in log(a)))
            self.assertEqual((tool(a)['pictures'], list((a.data / 'pictures').iterdir())), ([], []))

    def test_the_dongle_is_gone(self):
        with App(FAKE_CRASH='1') as a:
            a.ask('tool/start', {'id': 'satellites'})
            a.until(lambda: 'Stopped' in log(a), 'the end')
            self.assertTrue(any('stopped by itself' in x for x in log(a)))
            self.assertFalse(any('satellite' in x for x in log(a)), 'the satellite is not to blame')

    def test_every_pass_stays_until_it_is_too_old(self):
        with App() as a:
            for i in range(42):
                d = a.data / 'pictures' / ('2026-12-01_12%02d00' % i)
                d.mkdir(parents=True)
                if i != 41:                                            # the last one is from a computer that stopped halfway
                    (d / 'x.png').write_text('x')
            receive(a)
            a.ask('tool/stop', {})
            done(a)
            names = [x['name'] for x in tool(a)['pictures']]
            self.assertEqual(names[1:], ['2026-12-01_12%02d00' % i for i in range(40, -1, -1)])

    def test_with_a_full_disk_old_pictures_go_first(self):
        with tempfile.TemporaryDirectory() as t:
            p = tools.Pictures(Path(t))
            for n in ('2026-12-01_120000', '2026-12-02_120000'):
                (p.new(n) / 'x.png').write_text('x')
            p.FREE = 1e20
            (p.new('2026-12-03_120000') / 'x.cadu').write_text('x')
            self.assertEqual((p.done('2026-12-03_120000'), len(p.names())), (0, 3), 'data alone pushes nothing out')
            self.assertEqual((p.done('2026-12-02_120000'), p.names()), (1, ['2026-12-02_120000']), 'the new one stays')


class Passes(unittest.TestCase):
    def test_left_on_it_makes_the_pictures_of_each_pass(self):
        with App(FAKE_PASS='1', SDR_PASS_GAP='1') as a:
            a.ask('daily', {'on': True})
            a.scanning()
            receive(a, stop_scan=True)
            n = len(a.commands())
            a.until(lambda: len(tool(a)['pictures']) >= 2, 'two passes')
            s = a.ask('tool')[1]
            self.assertEqual((s['running'], s['finishing']), ('satellites', False), 'and it goes on')
            self.assertFalse(any('by itself' in x or x == 'Stopped' for x in log(a)))
            self.assertEqual([c for c in a.commands()[n:] if c.startswith('rtl_power')], [], 'no scan in between')
            a.ask('tool/stop', {'resume': True})
            done(a)
            a.until(lambda: any(c.startswith('rtl_power') for c in a.commands()[n:]), 'the scan')
            self.assertNotIn('CLASH', ' '.join(a.commands()))

    def test_stop_while_it_makes_the_pictures_of_a_pass(self):
        with App(FAKE_PASS='1', SDR_PASS_GAP='1', FAKE_PICTURES='3') as a:
            receive(a)
            a.until(lambda: 'Making the pictures' in log(a), 'the end of the pass')
            a.ask('tool/stop', {})
            done(a)
            self.assertEqual((len(tool(a)['pictures']), sum(c.startswith('satdump') for c in a.commands())), (1, 1))

    def test_it_waits_for_stop_when_you_choose_that(self):
        with App(FAKE_PASS='1', SDR_PASS_GAP='1') as a:
            a.ask('tool/config', {'id': 'satellites', 'options': {'passes': 'stop'}})
            receive(a)
            time.sleep(4)
            self.assertEqual(tool(a)['pictures'], [])
            a.ask('tool/stop', {})
            done(a)
            self.assertEqual(len(tool(a)['pictures']), 1)

    def test_what_is_news(self):
        r, D, N, S = tools.Reception(), tools.DATA, tools.NO_DATA, 'Signal to noise: 7 dB'
        self.assertEqual([r.worth(x, 1000 + t) for x, t in ((N, 0), (S, 1), (N, 10), (S, 11), (D, 20), (S, 21), (D, 30), (S, 31), (S, 90), (N, 100), (S, 200))],
                         [True, False, False, False, True, True, False, False, True, True, False])
        self.assertFalse(r.gone(1209), 'a satellite can fade for minutes')
        self.assertTrue(r.gone(1211))
        self.assertFalse(tools.Reception().gone(1e9), 'nothing was heard yet')

    def test_a_satellite_that_stays_gives_pictures_every_hour(self):
        r = tools.Reception()
        for now in range(1000, 4700, 10):
            r.worth(tools.NO_DATA if now < 1100 else tools.DATA, now)
            self.assertEqual(r.gone(now), now > 1100 + 3600, now)


class AfterReview(unittest.TestCase):
    def test_a_daily_scan_turned_on_during_the_pictures_stays_on(self):
        with App(FAKE_PICTURES='3') as a:
            receive(a)
            a.ask('tool/stop', {'resume': False})
            a.ask('daily', {'on': True})
            done(a)
            self.assertFalse(a.state()['paused'])
            a.scanning()

    def test_the_same_after_a_stop_during_apply(self):
        with App(FAKE_PICTURES='4') as a:
            a.ask('daily', {'on': True})
            a.scanning()
            receive(a, stop_scan=True)
            t = threading.Thread(target=a.ask, args=('tool/restart', {'id': 'satellites'}))
            t.start()
            a.until(lambda: a.ask('tool')[1]['finishing'], 'the pictures')
            a.ask('stop', {})
            self.assertTrue(a.state()['paused'])
            a.ask('daily', {'on': True})
            t.join()
            done(a)
            self.assertFalse(a.state()['paused'])
            a.scanning()

    def test_without_resume_the_daily_scan_stays_paused(self):
        with App(FAKE_PICTURES='2') as a:
            a.ask('daily', {'on': True})
            a.scanning()
            receive(a, stop_scan=True)
            a.ask('stop', {})
            self.assertTrue(a.state()['paused'])
            done(a)
            self.assertTrue(a.state()['paused'])

    def test_power_that_was_turned_off_stays_off_at_the_next_pass(self):
        with App(FAKE_PASS='1', SDR_PASS_GAP='1') as a:
            a.ask('settings')
            a.ask('settings', {'serial': '00000001', 'use': 'both', 'values': {'bias': 'on'}, 'sure': ['bias']})
            receive(a)
            a.ask('settings', {'serial': '00000001', 'use': 'both', 'values': {'bias': 'off'}})
            runs = a.until(lambda: [x for x in [[c for c in a.commands() if c.startswith('satdump')]] if len(x) > 1], 'the next pass')[0]
            self.assertIn('--bias true', runs[0])
            self.assertIn('--bias false', runs[1])
            a.ask('tool/stop', {})
            done(a)

    def test_a_dongle_that_goes_silent_ends_the_tool_and_keeps_the_pictures(self):
        with App(FAKE_SILENT='1', SDR_SILENT='2') as a:
            receive(a)
            done(a)
            self.assertTrue(any('nothing from the dongle' in x for x in log(a)))
            self.assertEqual(len(tool(a)['pictures']), 1)

    def test_data_without_pictures_is_kept(self):
        with App(FAKE_NO_PICTURES='1') as a:
            receive(a)
            a.ask('tool/stop', {})
            done(a)
            run, = tool(a)['pictures']
            self.assertEqual(run['files'], [])
            self.assertEqual(a.ask('pictures/%s.zip' % run['name'])[0], 200)
            self.assertTrue(any('You can download the data' in x for x in log(a)))

    def test_pictures_that_take_too_long_are_ended(self):
        t = tools.Tools({}, lambda: None, None, None, '', Path('/nowhere'))
        t.last, t.logs[''] = '', tools.deque()
        p = subprocess.Popen(['sleep', '60'], env={'SDR_TOOL': 'slow-test'}, text=True)
        t.wait_for(p, .3, 'slow-test')
        self.assertEqual(p.wait(5), -9)
        self.assertIn('too long', t.logs[''][0][2])


class WithScans(unittest.TestCase):
    def test_the_daily_scan_resumes_after_the_pictures(self):
        with App(FAKE_PICTURES='3') as a:
            a.ask('daily', {'on': True})
            a.scanning()
            self.assertEqual(a.ask('tool/start', {'id': 'satellites'})[0], 409, 'it asks first')
            receive(a, stop_scan=True)
            n = len(a.commands())
            a.ask('tool/stop', {'resume': True})
            time.sleep(1)
            self.assertEqual([c for c in a.commands()[n:] if c.startswith('rtl_power')], [])
            done(a)
            a.until(lambda: any(c.startswith('rtl_power') for c in a.commands()[n:]), 'the scan')
            self.assertNotIn('CLASH', ' '.join(a.commands()))

    def test_apply_keeps_the_pictures_and_goes_on(self):
        with App() as a:
            receive(a)
            a.ask('tool/config', {'id': 'satellites', 'freq': 1, 'options': {'signal': '80k', 'gaps': 'fill'}})
            self.assertEqual(a.ask('tool/restart', {'id': 'satellites'})[0], 200)
            a.until(lambda: 'Receiving picture data' in log(a), 'the new start')
            self.assertEqual(len(tool(a)['pictures']), 1)
            c = [c for c in a.commands() if c.startswith('satdump')][-1]
            for part in ('live meteor_m2-x_lrpt_80k ', '--frequency 137100000', '--fill_missing true'):
                self.assertIn(part, c)
            a.ask('tool/stop', {})
            done(a)


class Command(unittest.TestCase):
    def test_the_settings_reach_the_program(self):
        with App(FAKE_DONGLES='00000001,00000002') as a:
            a.ask('settings')
            a.ask('settings', {'serial': '00000002', 'use': 'both', 'values': {'ppm': '-7', 'gain': 'auto'}})
            a.ask('tool/config', {'id': 'satellites', 'dongle': '00000002'})
            receive(a)
            c = [c for c in a.commands() if c.startswith('satdump')][-1]
            for part in ('live meteor_m2-x_lrpt ', '--source rtlsdr --source_id 00000002', '--frequency 137900000', '--agc true', '--ppm_correction -7', '--bias false', '--finish_processing true'):
                self.assertIn(part, c)
            self.assertNotIn('--fill_missing', c)
            a.ask('tool/stop', {})
            done(a)

    def test_dongles_with_one_number_are_refused(self):
        with self.assertRaises(ValueError):
            tools.check_satellites(tools.Dongle(0, '00000001', twin=True), [])
        with self.assertRaises(ValueError):
            tools.check_satellites(tools.Dongle(0, ''), [tools.Dongle(0, ''), tools.Dongle(1, 'SDR1')])
        tools.check_satellites(tools.Dongle(0, ''), [tools.Dongle(0, '')])


class Output(unittest.TestCase):
    def test_lines_in_plain_words(self):
        def line(kind, text):
            return '[00:03:20 - 01/01/2027] \x1b[32m\x1b[1m(%s) %s\x1b[m\n' % (kind, text)
        for kind, text, want in (
                ('I', 'Progress inf%, SNR : 7.623456dB, Peak SNR: 9.1dB', 'Signal to noise: 8 dB'),
                ('I', 'Progress inf%, Viterbi : SYNCED BER : 0.012, Deframer : SYNCED', 'Receiving picture data'),
                ('I', 'Progress inf%, Viterbi : SYNCED BER : 0.212, Deframer : NOSYNC', 'No picture data now'),
                ('I', 'Name  : METEOR-M2-4', 'Satellite: METEOR-M2-4'),
                ('I', 'Writing images.... (Can take a while)', 'Making the pictures'),
                ('E', 'Could not find a handler for source type : rtlsdr!', 'No dongle found.'),
                ('E', 'Could not open RTL-SDR device!', 'Could not open RTL-SDR device!'),
                ('E', 'Error making composite! No Ephemeris or TLE! => j.h:40', ''), ('W', 'Signal Received. Stopping.', ''), ('E', 'CPU Does not support AVX2. Extension plugin NOT loading!', ''), ('E', 'Error loading /opt/x.so! Error : no such file', ''),
                ('I', 'Loading pipelines from file x', ''), ('D', 'anything', ''), ('C', 'cadu', ''), ('W', 'Failed to get TLE for x', '')):
            self.assertEqual(tools.read_satellite(line(kind, text)), want, text)
        self.assertEqual(tools.read_satellite('ERROR: Unable to create Avahi DNS-SD client :Daemon not running\n'), '')
        self.assertIn('orbits', tools.read_satellite(line('E', 'Error updating TLEs. Not updated.')))


if __name__ == '__main__':
    unittest.main()
