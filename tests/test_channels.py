"""Fixed channels: several at once, the sound and the calls, and recordings that go away by themselves."""
import base64
import json
import os
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

import numpy as np

from helper import FAKES, ROOT, App

sys.path.insert(0, str(ROOT / 'sdr-scan'))
import channels  # noqa: E402
import recordings  # noqa: E402
import tools  # noqa: E402


def channel(name='Tower', mhz=118.3, **more):
    return {'name': name, 'mhz': mhz, 'mode': 'am', 'squelch': 10, 'record': True, **more}


THREE = [channel(), channel('Approach', 119.4, record=False), channel('Weather', 120.125, squelch=0)]


def save(a, rows, seen=(), **more):
    return a.ask('tool/config', {'id': 'channels', 'dongle': '', 'channels': rows, 'seen': list(seen), **more})


def mine(a):
    return next(t for t in a.ask('tool')[1]['tools'] if t['id'] == 'channels')


def log(a):
    return [x[2] for x in a.ask('tool?after=0&of=channels')[1]['log']]


def listing(a, query=''):
    return a.ask('recordings' + query)[1]


def put(folder, hz, name, age=0., body=b'x' * 300):
    """A recording that ended so many seconds ago."""
    folder.mkdir(exist_ok=True)
    f = folder / ('%s_%s.mp3' % (recordings.start_of_name(hz, name), time.strftime('%Y%m%d_%H%M%S', time.gmtime(time.time() - age))))
    f.write_bytes(body)
    os.utime(f, (time.time() - age,) * 2)
    return f


class Settings(unittest.TestCase):
    def test_what_cannot_work_is_refused_and_changes_nothing(self):
        with App() as a:
            self.assertEqual(save(a, THREE)[0], 200)
            seen = [c['mhz'] for c in THREE]
            for rows, why in (([], 'at least one'), ([channel('Far', 121.5), *THREE], 'at most 2.3 MHz apart'), ([channel(), channel('Other')], 'same frequency'), ([channel(), channel('tower', 118.4)], 'same name'),
                              ([channel(name=' ')], 'name'), ([channel(name='x' * 31)], 'name'), ([channel(name='a\u0007b')], 'name'), ([channel(mhz=23.9)], '24 to 1766'), ([channel(mhz=1767)], '24 to 1766'),
                              ([channel(mhz='118.3')], '24 to 1766'), ([channel(mhz=None)], '24 to 1766'), ([channel(mhz=True)], '24 to 1766'), ([channel(mode='lsb')], 'list'), ([channel(squelch=7)], 'list'), ([channel(squelch=True)], 'list'),
                              ([channel(record='yes')], 'list'), (['Tower'], 'at most 16'), ('Tower', 'at most 16'), ([channel('C%d' % i, 118 + i / 10) for i in range(17)], 'at most 16')):
                code, r = save(a, rows, seen)
                self.assertEqual(code, 400, rows)
                self.assertIn(why, r['error'])
            self.assertEqual(save(a, [channel(mhz=float('nan'))], seen)[0], 400)
            self.assertEqual(save(a, [{'name': 'Tower'}], seen)[0], 400)
            self.assertEqual(mine(a)['channels'], THREE)
            self.assertEqual(mine(a)['listens'], '3 channels, 118.3 to 120.125 MHz')

    def test_a_window_that_shows_older_channels_cannot_delete_new_ones(self):
        with App() as a:
            self.assertEqual(save(a, THREE)[0], 200)
            code, r = save(a, [channel()])
            self.assertEqual((code, 'another window' in r['error']), (400, True))

    def test_exactly_as_wide_as_possible_fits(self):
        rows = [channel(mhz=118.1), channel('Other', 120.4)]
        self.assertEqual(len(tools.checked_channels(rows, [], [])), 2)

    def test_the_largest_list_fits_in_one_request(self):
        with App() as a:
            rows = [channel('%02d' % i + 'é' * 28, 118.00833 + i * .1) for i in range(16)]
            body = json.dumps({'id': 'channels', 'dongle': '00000001', 'freq': 0, 'mhz': [], 'gain': '29.7', 'options': {'keep': '720'}, 'channels': rows, 'seen': [c['mhz'] for c in rows]}, ensure_ascii=False).encode()
            self.assertLess(len(body), 4000)
            self.assertEqual(save(a, rows[:8])[0], 200)
            self.assertEqual(a.ask('tool/config', body.replace(json.dumps([c['mhz'] for c in rows]).encode(), json.dumps([c['mhz'] for c in rows[:8]]).encode()).replace(b'00000001', b''))[0], 200)

    def test_without_channels_it_does_not_start_and_no_scan_stops_for_it(self):
        with App() as a:
            a.ask('start', {'band': '9', 'minutes': 2})
            a.scanning()
            code, r = a.ask('tool/start', {'id': 'channels', 'stop_scan': True})
            self.assertEqual((code, r['error']), (400, 'Add a channel under Configuration first.'))
            self.assertTrue(a.state()['job'])


class Radio(unittest.TestCase):
    def test_the_dongle_is_tuned_beside_every_channel_and_still_hears_all(self):
        for at in ([118.3], [118.3, 119.4, 120.125], [118, 119, 120], [446.00625], [118, 120.3], [118, 119.15, 120.3], [118, 119.15, 120.25]):
            hz = [round(x * 1e6) for x in at]
            m = channels.middle(hz)
            self.assertLessEqual(max(abs(m - h) for h in hz), 1_200_000, at)
            self.assertGreaterEqual(min(abs(m - h) for h in hz), 45_000, at)

    def test_names_of_aircraft_channels_give_the_real_frequency(self):
        for name, real in ((118.000, 118.000), (118.005, 118.000), (118.010, 118.00833), (118.015, 118.01667), (118.025, 118.025), (118.030, 118.025), (118.085, 118.08333), (121.5, 121.5), (118.00833, 118.00833)):
            self.assertAlmostEqual(channels.tuned(round(name * 1e6), 'am') / 1e6, real, 5)
        self.assertEqual(channels.tuned(145_005_000, 'am'), 145_005_000)
        self.assertEqual(channels.tuned(118_005_000, 'fm'), 118_005_000)

    def test_a_name_never_gets_into_the_settings_of_the_program(self):
        with App() as a:
            bad = '"; }; x = "$(id)`../'
            save(a, [channel(bad)])
            a.ask('tool/start', {'id': 'channels'})
            a.until(lambda: listing(a)['total'], 'a recording')
            c, = [c for c in a.commands() if c.startswith('rtl_airband')]
            self.assertNotIn('$(id)', c)
            r, = listing(a)['calls'][:1]
            self.assertEqual(r['name'], bad)
            self.assertRegex(r['download'], r'^[\d_-]+x-id-_118\.3MHz\.mp3$|^[\w.-]+$')
            self.assertEqual([f.parent for f in a.data.rglob('*.mp3')][0], a.data / 'recordings')

    def test_the_settings_of_the_dongle_reach_the_program(self):
        with App(FAKE_DONGLES='00000001,00000002') as a:
            a.ask('settings', {'serial': '00000002', 'values': {'gain': '19.7', 'ppm': '5', 'bias': 'on'}, 'sure': ['bias']})
            save(a, [channel(), channel('Ships', 119.1, mode='fm', squelch=20)], dongle='00000002')
            a.ask('tool/start', {'id': 'channels'})
            c = a.until(lambda: [c for c in a.commands() if c.startswith('rtl_airband')], 'the start')[0]
            self.assertIn('index = 1; gain = 19.7; correction = 5;', c)
            self.assertIn('freq = 119100000; modulation = "nfm"; squelch_snr_threshold = 20.0;', c)
            self.assertIn('This tool cannot put power on the aerial cable. It listens without.', log(a))

    def test_automatic_gain_becomes_a_fixed_one_and_it_says_so(self):
        with App() as a:
            save(a, [channel()], gain='auto')
            a.ask('tool/start', {'id': 'channels'})
            a.until(lambda: any('no automatic gain. It uses 29.7 dB' in x for x in log(a)), 'the message')
            self.assertIn('gain = 29.7;', a.commands()[-1])


class InTheApp(unittest.TestCase):
    def test_each_channel_has_its_sound_and_its_calls(self):
        with App() as a:
            save(a, THREE)
            self.assertEqual(a.ask('tool/sound')[0], 409)
            a.ask('tool/start', {'id': 'channels'})
            a.until(lambda: {'Listening on 3 channels, 118.3 to 120.125 MHz', 'Tower: call started', 'Tower: call of 1 second, saved', 'Approach: call of 1 second'} <= set(log(a)), 'two calls')
            self.assertFalse([x for x in log(a) if x.startswith('Weather')], 'what is always there is no call')
            heard, states = {}, []
            with urllib.request.urlopen('http://127.0.0.1:%d/tool/sound' % a.port, timeout=20) as r:
                end = time.time() + 4
                while time.time() < end:
                    d = json.loads(r.readline())
                    if 'sound' in d:
                        for k, v in d['sound'].items():
                            heard[k] = heard.get(k, b'') + base64.b64decode(v)
                    elif 'state' in d:
                        states.append(d)
            self.assertEqual(heard.keys(), {'118300000', '119400000', '120125000'})
            for i, k in enumerate(sorted(heard)):        # each its own tone
                x = np.frombuffer(heard[k], '<i2')[:16000]
                self.assertAlmostEqual(abs(np.fft.rfft(x)).argmax() * 16000 / len(x), 400 * (i + 1), delta=20)
            self.assertTrue(any('118300000' in s['talks'] for s in states) and any('118300000' not in s['talks'] for s in states))
            self.assertTrue(all('120125000' in s['talks'] for s in states))
            self.assertRegex(states[-1]['last']['118300000'], r'^\d\d:\d\d:\d\d$')
            names = {c['name'] for c in listing(a)['calls']}
            self.assertEqual(names, {'Tower'}, 'only where Record is on, and when the call is over')
            a.ask('tool/stop', {})
            self.assertEqual({c['name'] for c in listing(a)['calls']}, {'Tower', 'Weather'})
            self.assertFalse(list(a.data.glob('commands.log.dongle*')), 'the dongle is free')

    def test_the_buttons_of_the_voice_scanner_do_nothing_here(self):
        with App() as a:
            save(a, THREE)
            a.ask('tool/start', {'id': 'channels'})
            a.until(lambda: 'Tower: call started' in log(a), 'a call')
            self.assertEqual(a.ask('tool/tell', {'word': 'hold', 'mhz': 118.3})[0], 400)
            self.assertEqual(a.ask('tool/live', {'what': 'squelch', 'value': 20})[0], 200)
            self.assertEqual(a.ask('tool/back', {'mhz': 'all'})[0], 200)
            self.assertEqual(a.ask('tool')[1]['running'], 'channels')

    def test_it_runs_beside_a_scan_on_another_dongle(self):
        with App(FAKE_DONGLES='00000001,00000002') as a:
            a.ask('settings', {'serial': '00000001', 'use': 'scans'})
            a.ask('settings', {'serial': '00000002', 'use': 'tools'})
            save(a, THREE)
            a.ask('start', {'band': '9', 'minutes': 2})
            a.scanning()
            self.assertEqual(a.ask('tool/start', {'id': 'channels'})[0], 200)
            a.until(lambda: 'Tower: call started' in log(a), 'a call')
            self.assertTrue(a.state()['job'])
            self.assertFalse([c for c in a.commands() if 'CLASH' in c])

    def test_a_scan_waits_for_it_only_after_a_yes(self):
        with App() as a:
            save(a, THREE)
            a.ask('start', {'band': '9', 'minutes': 2})
            a.scanning()
            code, r = a.ask('tool/start', {'id': 'channels'})
            self.assertEqual((code, r['busy']), (409, True))
            self.assertEqual(a.ask('tool/start', {'id': 'channels', 'stop_scan': True})[0], 200)
            a.until(lambda: 'Tower: call started' in log(a), 'a call')
            self.assertFalse([c for c in a.commands() if 'CLASH' in c])

    def test_it_says_when_a_recording_was_not_written(self):
        with App() as a:
            (a.data / 'recordings').mkdir()
            save(a, [channel()])
            a.ask('tool/start', {'id': 'channels'})
            a.until(lambda: 'Tower: call started' in log(a), 'a call')
            shown = tools.read_channels('{"ended": "Tower", "seconds": 3.2, "saved": false, "record": true}')
            self.assertEqual(shown, 'Tower: call of 3 seconds, not saved')
        c = channels.Channel({**channel(), 'hz': 118300000})
        folder = Path(tempfile.mkdtemp())
        self.assertFalse(c.kept(folder, 3))
        put(folder, 118300000, 'Tower', 60)
        self.assertFalse(c.kept(folder, 3))
        put(folder, 118300000, 'Tower')
        self.assertTrue(c.kept(folder, 3))
        c.sock.close()

    def test_without_a_dongle_it_says_so(self):
        with App(FAKE_CRASH='1') as a:
            save(a, THREE)
            a.ask('tool/start', {'id': 'channels'})
            a.until(lambda: any('stopped by itself' in x for x in log(a)), 'the message')
            self.assertIn('Failed to open rtlsdr device #0.', log(a))

    def test_how_long_recordings_stay_works_without_a_restart(self):
        with App() as a:
            self.assertEqual(mine(a)['chosen'], {'keep': '24'}, '24 hours, unless you choose something else')
            save(a, THREE)
            a.ask('tool/start', {'id': 'channels'})
            self.assertEqual(a.ask('tool/config', {'id': 'channels', 'options': {'keep': '72'}})[0], 200)
            self.assertEqual((mine(a)['waits'], listing(a)['hours'], mine(a)['channels']), (False, 72, THREE))
            self.assertEqual(a.ask('tool/config', {'id': 'channels', 'options': {'keep': '0'}})[0], 400)
            save(a, THREE[:2], [c['mhz'] for c in THREE])
            self.assertTrue(mine(a)['waits'], 'other channels need one')


class Kept(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp()) / 'recordings'
        self.hours = 24
        self.r = recordings.Recordings(self.folder, lambda: self.hours)

    def names(self):
        return [c['name'] for c in self.r.describe(99)['calls']]

    def test_only_what_is_older_than_you_chose_goes(self):
        for name, age in (('New', 60), ('Almost', 23.9 * 3600), ('Old', 24.1 * 3600)):
            put(self.folder, 118300000, name, age)
        (self.folder / 'my own notes.txt').write_text('x')
        os.utime(self.folder / 'my own notes.txt', (0, 0))
        self.hours = 72
        self.r.tidy()
        self.assertEqual(self.names(), ['New', 'Almost', 'Old'])
        self.hours = 24
        self.r.tidy()
        self.assertEqual(self.names(), ['New', 'Almost'])
        self.assertTrue((self.folder / 'my own notes.txt').exists())

    def test_what_was_cut_off_halfway_can_still_be_played(self):
        for name, age in (('Cut', 3600), ('Writing', 5)):
            f = put(self.folder, 118300000, name, age)
            f.rename(f.with_name(f.name + '.tmp'))
        cut = next(self.folder.glob(recordings.start_of_name(118300000, 'Cut') + '*'))
        os.utime(cut, (time.time() - 3500,) * 2)
        self.r.tidy()
        self.assertEqual(self.names(), ['Cut'])
        self.assertAlmostEqual(self.r.describe(9)['calls'][0]['seconds'], 100, delta=2)

    def test_when_the_disk_is_almost_full_the_oldest_go_first(self):
        for name, age in (('A', 300), ('B', 200), ('C', 100)):
            put(self.folder, 118300000, name, age)
        free = iter([1e9, 1.4e9, 5e9, 5e9, 5e9])
        with mock.patch.object(recordings.shutil, 'disk_usage', lambda _: mock.Mock(free=next(free))):
            self.r.tidy()
        self.assertEqual(self.names(), ['C'])

    def test_a_disk_that_the_logs_keep_at_2_gb_still_has_room_for_recordings(self):
        for i, name in enumerate('ABC'):
            put(self.folder, 118300000, name, 300 - i * 100)
        with mock.patch.object(recordings.shutil, 'disk_usage', lambda _: mock.Mock(free=2.2e9)):
            self.r.tidy()
            self.assertEqual((len(self.names()), self.r.describe(9)['crowded']), (3, False))
            self.r.ROOM = 700                       # each has 300 bytes
            self.assertTrue(self.r.describe(9)['crowded'])
            self.r.tidy()
        self.assertEqual(self.names(), ['C', 'B'])

    def test_nothing_is_there_at_first(self):
        self.r.tidy()
        self.assertEqual(self.r.describe(9), {'total': 0, 'names': [], 'hours': 24, 'crowded': False, 'calls': []})

    def test_the_length_comes_from_the_file(self):
        text = (FAKES / 'rtl_airband').read_text()
        space = {}
        exec(text[text.index('def mp3'):text.index("print('RTLSDR")], space)       # the stand-in writes the same start as the real program
        self.assertAlmostEqual(recordings.length(put(self.folder, 1, 'x', body=space['mp3'](7.2))), 7.2, 3)
        for body in (b'', b'x', b'\xff\xfb' + b'\0' * 90, b'x' * 200 + b'Xing'):
            self.assertEqual(recordings.length(put(self.folder, 2, 'y', body=body)), 0)


class OnThePage(unittest.TestCase):
    def raw(self, a, path, **headers):
        r = urllib.request.Request('http://127.0.0.1:%d/%s' % (a.port, path), headers=headers)
        with urllib.request.urlopen(r, timeout=20) as x:
            return x.status, x.headers, x.read()

    def test_the_list_plays_downloads_and_deletes(self):
        with App() as a:
            f = put(a.data / 'recordings', 118300000, 'Tower', 50, bytes(range(200)))
            put(a.data / 'recordings', 119400000, 'Approach', 20)
            r = listing(a)
            self.assertEqual(([c['name'] for c in r['calls']], r['names'], r['total']), (['Approach', 'Tower'], ['Approach', 'Tower'], 2))
            self.assertEqual([c['mhz'] for c in listing(a, '?name=Tower')['calls']], [118.3])
            self.assertEqual((len(listing(a, '?most=1')['calls']), listing(a, '?most=1')['total']), (1, 2))
            self.assertEqual(a.ask('recordings?most=x')[0], 400)
            code, head, body = self.raw(a, 'recordings/' + f.name)
            self.assertEqual((code, head['Content-Type'], body), (200, 'audio/mpeg', bytes(range(200))))
            self.assertRegex(head['Content-Disposition'], r"UTF-8''[\d_-]+_Tower_118\.3MHz\.mp3$")
            for ask, want, where in (('bytes=0-1', bytes([0, 1]), '0-1/200'), ('bytes=198-', bytes([198, 199]), '198-199/200'), ('bytes=190-900', bytes(range(190, 200)), '190-199/200')):
                code, head, body = self.raw(a, 'recordings/' + f.name, Range=ask)
                self.assertEqual((code, body, head['Content-Range']), (206, want, 'bytes ' + where))
            self.assertEqual(self.raw(a, 'recordings/' + f.name, Range='bytes=900-')[0], 200)
            self.assertEqual(a.ask('recordings/delete', {'file': f.name})[0], 200)
            self.assertEqual(a.ask('recordings/delete', {'file': f.name})[0], 400)
            self.assertEqual([c['name'] for c in listing(a)['calls']], ['Approach'])

    def test_no_other_file_can_be_read_or_deleted(self):
        with App() as a:
            put(a.data / 'recordings', 1, 'x')
            secret = a.data / 'settings.json'
            secret.write_text(secret.read_text() if secret.exists() else '{}')
            for name in ('../settings.json', '..%2fsettings.json', '/etc/passwd', '', '.', '1_eA_20270101_000000.mp3/../../settings.json', '1_eA_20279901_000000.mp3'):
                self.assertEqual(a.ask('recordings/' + name)[0], 404, name)
                self.assertEqual(a.ask('recordings/delete', {'file': name})[0], 400, name)
            self.assertEqual(a.ask('recordings/delete', {})[0], 400)
            self.assertTrue(secret.exists())

    def test_old_ones_go_while_the_tool_is_off_and_a_new_start_keeps_the_rest(self):
        data = Path(tempfile.mkdtemp())
        put(data / 'recordings', 118300000, 'Old', 25 * 3600)
        put(data / 'recordings', 118300000, 'New', 3600)
        with App(data) as a:
            a.until(lambda: [c['name'] for c in listing(a)['calls']] == ['New'], 'the cleaning')
            save(a, THREE)
            a.ask('tool/start', {'id': 'channels'})
            a.until(lambda: 'Tower: call started' in log(a), 'a call')
            self.assertIn('New', [c['name'] for c in listing(a)['calls']])


if __name__ == '__main__':
    unittest.main()
