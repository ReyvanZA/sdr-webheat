"""The page of each tool: its own frequency, gain and settings, and its own log."""
import json
import sys
import threading
import time
import unittest

from helper import ROOT, App

sys.path.insert(0, str(ROOT / 'sdr-scan'))
import guide  # noqa: E402
import known  # noqa: E402
import tools  # noqa: E402

SONDES = {'id': 'sondes', 'mhz': [402.5, 404.1]}


def tool(a, name):
    return next(t for t in a.ask('tool')[1]['tools'] if t['id'] == name)


def started(a, name, program):
    """The command that the tool was started with."""
    n = len(a.commands())
    assert a.ask('tool/start', {'id': name})[0] == 200, name
    c = a.until(lambda: [c for c in a.commands()[n:] if c.startswith(program + ' ')], program)[0]
    a.ask('tool/stop', {})
    return c


class Apply(unittest.TestCase):
    def running(self, a):
        return a.until(lambda: a.ask('tool')[1]['running'] and any('FLEX' in x[2] for x in a.ask('tool')[1]['log']), 'the tool')

    def test_a_tool_that_runs_starts_again_with_the_new_settings(self):
        with App() as a:
            a.ask('tool/start', {'id': 'pagers'})
            a.until(lambda: any(c.startswith('rtl_fm ') for c in a.commands()), 'the first start')
            n = len(a.commands())
            a.ask('tool/config', {'id': 'pagers', 'mhz': [466.075]})
            self.assertEqual(a.ask('tool/restart', {'id': 'pagers'})[0], 200)
            c = a.until(lambda: [c for c in a.commands()[n:] if c.startswith('rtl_fm ')], 'the new start')
            self.assertIn('-f 466075000', c[0])
            self.running(a)
            self.assertNotIn('CLASH', ' '.join(a.commands()))

    def test_the_scan_keeps_waiting_and_resumes_when_the_tool_stops(self):
        with App() as a:
            a.ask('daily', {'on': True})
            a.scanning()
            self.assertEqual(a.ask('tool/start', {'id': 'pagers', 'stop_scan': True})[0], 200)
            self.running(a)
            n = len(a.commands())
            for _ in range(3):
                self.assertEqual(a.ask('tool/restart', {'id': 'pagers'})[0], 200)
                self.running(a)
            self.assertEqual([c for c in a.commands()[n:] if c.startswith('rtl_power')], [], 'no scan in between')
            self.assertFalse(a.state()['paused'])
            n = len(a.commands())
            a.ask('tool/stop', {'resume': True})
            a.until(lambda: any(c.startswith('rtl_power') for c in a.commands()[n:]), 'the scan')

    def test_the_other_dongle_is_not_taken_from_a_scan_without_asking(self):
        with App(FAKE_DONGLES='00000001,00000002') as a:
            a.ask('settings')
            a.ask('tool/config', {'id': 'pagers', 'dongle': '00000002'})
            a.ask('daily', {'on': True})
            a.scanning()
            self.assertEqual(a.ask('tool/start', {'id': 'pagers'})[0], 200, 'its own dongle')
            self.running(a)
            a.ask('tool/config', {'id': 'pagers', 'dongle': '00000001'})
            code, r = a.ask('tool/restart', {'id': 'pagers'})
            self.assertEqual((code, bool(r['busy'])), (409, True))
            self.assertEqual((a.ask('tool')[1]['running'], a.state()['job']['phase']), ('pagers', 'scanning'), 'both go on')
            self.assertEqual(a.ask('tool/restart', {'id': 'pagers', 'stop_scan': True})[0], 200)
            self.running(a)
            a.ask('tool/config', {'id': 'pagers', 'dongle': '00000002'})
            n = len(a.commands())
            self.assertEqual(a.ask('tool/restart', {'id': 'pagers'})[0], 200)
            a.until(lambda: any(c.startswith('rtl_power') for c in a.commands()[n:]), 'the scan gets its dongle back')
            self.assertNotIn('CLASH', ' '.join(a.commands()))

    def test_stop_during_apply_wins(self):
        with App(FAKE_SLOW='2') as a:
            a.ask('daily', {'on': True})
            a.scanning()
            for stop, resume in (('tool/stop', True), ('stop', False)):
                a.ask('tool/start', {'id': 'rtl433', 'stop_scan': True})
                a.until(lambda: any('Test-Sensor' in x[2] for x in a.ask('tool')[1]['log']), 'the tool')
                n = len(a.commands())
                t = threading.Thread(target=a.ask, args=('tool/restart', {'id': 'rtl433'}))
                t.start()
                time.sleep(.7)
                self.assertEqual(a.ask(stop, {'resume': True} if resume else {})[0], 200)
                t.join()
                self.assertEqual(a.ask('tool')[1]['running'], '')
                self.assertFalse([c for c in a.commands()[n:] if c.startswith('rtl_433')], 'it did not start again')
                self.assertEqual(bool(a.state()['paused']), not resume)
                if resume:
                    a.until(lambda: any(c.startswith('rtl_power') for c in a.commands()[n:]), 'the scan')

    def test_a_scan_that_you_keep_is_not_stopped_by_apply_in_another_window(self):
        with App() as a:
            a.ask('daily', {'on': True})
            a.scanning()
            for path in ('tool/start', 'tool/restart', 'tool/restart'):
                self.assertEqual(a.ask(path, {'id': 'pagers'})[0], 409, path)
            self.assertEqual((a.state()['job']['phase'], a.ask('tool')[1]['running']), ('scanning', ''))

    def test_stop_also_wins_from_an_apply_that_waits_for_its_turn(self):
        with App(FAKE_SLOW='2') as a:
            a.ask('tool/start', {'id': 'rtl433'})
            a.until(lambda: any('Test-Sensor' in x[2] for x in a.ask('tool')[1]['log']), 'the tool')
            ts = [threading.Thread(target=a.ask, args=('tool/restart', {'id': 'rtl433'})) for _ in range(2)]
            for t in ts:
                t.start()
            time.sleep(.7)
            a.ask('tool/stop', {})
            for t in ts:
                t.join()
            self.assertEqual(a.ask('tool')[1]['running'], '')

    def test_two_windows_that_apply_at_once_both_get_their_way(self):
        with App(FAKE_SLOW='1') as a:
            a.ask('tool/start', {'id': 'rtl433'})
            a.until(lambda: any('Test-Sensor' in x[2] for x in a.ask('tool')[1]['log']), 'the tool')
            codes = []
            ts = [threading.Thread(target=lambda: codes.append(a.ask('tool/restart', {'id': 'rtl433'})[0])) for _ in range(2)]
            for t in ts:
                t.start()
            for t in ts:
                t.join()
            self.assertEqual((codes, a.ask('tool')[1]['running']), ([200, 200], 'rtl433'))
            self.assertNotIn('CLASH', ' '.join(a.commands()))

    def test_the_page_learns_that_a_saved_change_is_not_in_use(self):
        with App() as a:
            a.ask('tool/start', {'id': 'pagers'})
            self.assertFalse(tool(a, 'pagers')['waits'])
            a.ask('tool/config', {'id': 'pagers', 'mhz': [466.075]})
            self.assertTrue(tool(a, 'pagers')['waits'])
            a.ask('tool/restart', {'id': 'pagers'})
            self.assertFalse(tool(a, 'pagers')['waits'])
            s = a.ask('settings')[1]['dongles'][0]
            a.ask('settings', {'serial': s['serial'], 'values': {**{k: v['value'] if isinstance(v, dict) else v for k, v in s.get('settings', {}).items()}, 'gain': '19.7'}})
            self.assertEqual(tool(a, 'pagers')['waits'], True, 'the gain in Settings is its gain too')
            a.ask('tool/stop', {})
            self.assertFalse(tool(a, 'pagers')['waits'])

    def test_a_restart_that_cannot_work_leaves_the_other_tool_alone(self):
        with App() as a:
            a.ask('tool/start', {'id': 'rds'})
            for body in ({'id': 'pagers'}, {'id': 'x; reboot'}, {'id': 'webrx'}):
                self.assertEqual(a.ask('tool/restart', body)[0], 400, body)
            self.assertEqual(a.ask('tool')[1]['running'], 'rds')


class Settings(unittest.TestCase):
    def test_a_frequency_of_your_own_reaches_the_tool(self):
        want = {'pagers': ([466.075], 'rtl_fm', '-f 466075000'), 'voice': ([433.475], 'dsd-fme', 'rtl:0:433475000:'),
                'acars': ([131.725, 131.125], 'acarsdec', '131.125 131.725'), 'vdl2': ([136.65, 136.975], 'dumpvdl2', '136650000 136975000'),
                'rtl433': ([915], 'rtl_433', '-f 915000000 -s 1024k')}
        with App() as a:
            for name, (mhz, program, part) in want.items():
                self.assertEqual(a.ask('tool/config', {'id': name, 'mhz': mhz})[0], 200, name)
                self.assertIn(part, started(a, name, program))
                self.assertIn('Listening on %s MHz' % ', '.join('%.10g' % x for x in sorted(mhz)), [x[2] for x in a.ask('tool')[1]['log']])
            a.ask('tool/config', SONDES)
            a.ask('tool/start', {'id': 'sondes'})
            c = json.loads(a.until(lambda: [c for c in a.commands() if c.startswith('SONDE')], 'the settings')[0][6:])
            self.assertEqual(json.loads(c['search_params']['only_scan']), [402.5, 404.1])
            a.ask('tool/stop', {})
            a.ask('tool/config', {'id': 'pagers', 'freq': 0})          # back to the list
            self.assertIn('-f 169.65M', started(a, 'pagers', 'rtl_fm'))
            self.assertEqual(a.ask('tool/config', {'id': 'pagers', 'freq': 1})[0], 200)
            self.assertIn('-f 439.9875M', started(a, 'pagers', 'rtl_fm'), 'the pagers of radio amateurs')

    def test_a_frequency_that_cannot_work_is_refused_and_changes_nothing(self):
        with App() as a:
            a.ask('tool/config', {'id': 'pagers', 'mhz': [466.075]})
            for name, mhz in (('pagers', [100]), ('pagers', ['466.075']), ('pagers', '466.075; reboot'), ('pagers', [True]), ('pagers', [466.075, 169.65]),
                              ('pagers', [float('nan')]), ('pagers', [float('inf')]), ('pagers', {'a': 1}), ('acars', [129.5, 131.725]), ('aircraft', [1090]), ('rds', [100.1])):
                self.assertEqual(a.ask('tool/config', {'id': name, 'mhz': mhz})[0], 400, (name, mhz))
            self.assertEqual(tool(a, 'pagers')['mhz'], [466.075])

    def test_the_gain_of_a_tool_is_its_own_and_a_risky_one_needs_a_yes(self):
        with App() as a:
            self.assertIn('-g 29.7', started(a, 'pagers', 'rtl_fm'))
            self.assertEqual(a.ask('tool/config', {'id': 'pagers', 'gain': '19.7'})[0], 200)
            self.assertIn('-g 19.7', started(a, 'pagers', 'rtl_fm'))
            self.assertIn('-g 29.7', started(a, 'rds', 'rtl_fm'))
            code, r = a.ask('tool/config', {'id': 'pagers', 'gain': '49.6'})
            self.assertEqual((code, r['risks']['gain']['best']), (409, '29.7'))
            self.assertEqual(tool(a, 'pagers')['gain'], '19.7')
            self.assertEqual(a.ask('tool/config', {'id': 'pagers', 'gain': '99', 'sure': ['gain']})[0], 400)
            self.assertEqual(a.ask('tool/config', {'id': 'pagers', 'gain': '49.6', 'sure': ['gain']})[0], 200)
            self.assertEqual(a.ask('tool/config', {'id': 'pagers', 'gain': '49.6'})[0], 200, 'it had its yes')
            self.assertEqual(a.ask('tool/config', {'id': 'pagers'})[0], 200)
            self.assertEqual(tool(a, 'pagers')['gain'], '49.6', 'without a gain, the old one stays')
            a.ask('tool/config', {'id': 'pagers', 'gain': ''})
            self.assertIn('-g 29.7', started(a, 'pagers', 'rtl_fm'))

    def test_the_settings_of_one_tool_reach_it(self):
        want = (('rtl433', 'detect', 'adapt', 'rtl_433', '-Y autolevel'), ('aircraft', 'adapt', 'on', 'dump1090-fa', '--adaptive-range'), ('ships', 'agc', 'on', 'AIS-catcher', 'RTLAGC on'),
                ('ships', 'width', '192', 'AIS-catcher', '-a 192K'), ('pagers', 'kind', 'flex', 'multimon-ng', '-a FLEX - END'), ('voice', 'kind', 'dmr', 'dsd-fme', '-fs'), ('rds', 'names', 'america', 'redsea', '-u'))
        with App() as a:
            for name, key, value, program, part in want:
                first = next(o.choices[0][0] for o in tools.TOOLS[name].options if o.key == key)
                self.assertEqual(a.ask('tool/config', {'id': name, 'options': {key: first}})[0], 200)
                self.assertNotIn(part, started(a, name, program) + ' END', 'not unless you choose it')
                self.assertEqual(a.ask('tool/config', {'id': name, 'options': {key: value}})[0], 200)
                self.assertIn(part, started(a, name, program) + ' END')
            self.assertEqual(tool(a, 'ships')['chosen'], {'agc': 'on', 'width': '192'})
            for bad in ({'kind': 'x'}, {'agc': 'on'}, {'kind': ['flex']}, 'flex'):
                self.assertEqual(a.ask('tool/config', {'id': 'pagers', 'options': bad})[0], 400, bad)

    def test_settings_of_an_older_version_still_work(self):
        with App() as a:
            a.stop()
            f = a.data / 'settings.json'
            conf = json.loads(f.read_text())
            conf['tools'] = {'rtl433': {'dongle': '', 'freq': 1}}
            f.write_text(json.dumps(conf))
            a.start()
            t = tool(a, 'rtl433')
            self.assertEqual((t['freq'], t['mhz'], t['gain'], t['listens']), (1, [], '', '868.3 MHz'))
            self.assertIn('-f 868.3M -s 1024k -g 29.7', started(a, 'rtl433', 'rtl_433'))

    def test_settings_of_a_band_are_choices_of_that_tool(self):
        for t in tools.TOOLS.values():
            for low, high, key, value in t.bands:
                self.assertLess(low, high)
                self.assertIn(value, [v for o in t.options if o.key == key for v, _, _ in o.choices], t.id)

    def test_a_tool_that_was_never_set_up_starts_with_what_its_makers_advise(self):
        with App() as a:
            def ships():
                t = next(t for t in a.ask('tool')[1]['tools'] if t['id'] == 'ships')
                return t['gain'], t['chosen']
            self.assertEqual(ships(), ('', {'agc': 'on', 'width': '192'}))
            a.ask('tool/config', {'id': 'ships', 'freq': 0, 'gain': '', 'options': {'agc': 'off', 'width': 'auto'}})
            self.assertEqual(ships(), ('', {'agc': 'off', 'width': 'auto'}), 'what someone chose stays')

    def test_every_advice_is_a_choice_of_that_tool_and_never_a_risk(self):
        for t in tools.TOOLS.values():
            for key, value, why in t.advice:
                self.assertTrue(why)
                if key == 'gain':
                    self.assertEqual(tools.judge('gain', value)['why'], '', t.id)
                else:
                    self.assertIn(value, [v for o in t.options if o.key == key for v, _, _ in o.choices], t.id)


class SignalTypes(unittest.TestCase):
    """DSD-FME: first the signal type, then its channels or a range."""
    VOICE = tools.TOOLS['voice']

    def place(self, start):
        return next(i for i, (label, _) in enumerate(self.VOICE.freqs) if label.startswith(start))

    def test_every_signal_with_digital_voice_is_a_type_under_the_same_name(self):
        want = {k.name for k in known.INDEX if 'voice' in k.tools}
        self.assertEqual({o.label for o in self.VOICE.outputs} - {'Another frequency'}, want)

    def test_each_choice_lies_in_the_band_of_its_type_and_fits_in_one_search(self):
        at = {k.name: k.at for k in known.INDEX}
        for o in self.VOICE.outputs:
            self.assertTrue(o.freqs)
            for label, f in o.freqs:
                self.assertLessEqual(len(f), 200, 'DSD-FME leaves out the rest')
                for hz in map(int, f):
                    self.assertTrue(any(lo <= hz / 1e6 <= hi for lo, hi in o.own.ranges), (o.label, label))
                    if label.startswith('All') or 'calling' in label:
                        self.assertTrue(any(lo <= hz / 1e6 <= hi for lo, hi in at[o.label]), (o.label, label))
            self.assertEqual(len(dict(o.freqs)), len(o.freqs), 'no name is there twice')

    def test_a_button_of_the_index_chooses_the_type_of_that_signal(self):
        for k in known.INDEX:
            if 'voice' in k.tools:       # the page takes the first choice that starts with these words
                n = self.place(guide.GUIDE[k.name].pick['voice'])
                self.assertEqual(self.VOICE.outputs[self.VOICE.output(n)].label, k.name)

    def test_a_signal_on_a_scan_belongs_to_one_type(self):
        spots = sorted(x for o in self.VOICE.outputs for x in o.spots)
        self.assertTrue(all(a[1] <= b[0] for a, b in zip(spots, spots[1:])))

    def test_all_channels_of_a_type_are_tried_in_turn(self):
        with App() as a:
            a.ask('tool/config', {'id': 'voice', 'freq': self.place('All 16'), 'options': {'kind': 'dmr'}})
            c = started(a, 'voice', 'dsd-fme')
            self.assertIn('rtl:0:446006250:', c)
            self.assertIn(' -Y ', c)
            rows = next(x for x in a.commands() if x.startswith('CHANNELS ')).split()[2:]
            self.assertEqual((len(rows), rows[0], rows[-1]), (16, '1,446006250', '16,446193750'))
            log = [x[2] for x in a.ask('tool')[1]['log']]
            self.assertIn('446.18125 MHz: DMR [SLOT1] slot2 | Color Code=01', log, 'it says on which channel')
            self.assertFalse([x for x in log if 'Tuning' in x])

    def test_a_range_of_your_own_and_a_single_frequency(self):
        land = self.place('150 to 151')
        self.assertEqual(tools._sweep([430000000, 430010000]), ('430000000', '430006250', '430010000'), 'also the end')
        with App() as a:
            self.assertEqual(a.ask('tool/config', {'id': 'voice', 'freq': land, 'mhz': [172.475, 172.575]})[0], 200)
            self.assertEqual(tool(a, 'voice')['listens'], '172.475 to 172.575 MHz')
            started(a, 'voice', 'dsd-fme')
            rows = next(x for x in a.commands() if x.startswith('CHANNELS ')).split()[2:]
            self.assertEqual((len(rows), rows[12]), (17, '13,172550000'))
            for bad in ([172, 174], [145, 146.1], [433.45], [172.1, 172.2, 172.3], [172, 440]):
                self.assertEqual(a.ask('tool/config', {'id': 'voice', 'freq': land, 'mhz': bad})[0], 400, bad)
            a.ask('tool/config', {'id': 'voice', 'freq': land, 'mhz': [172.55]})
            self.assertNotIn(' -Y', started(a, 'voice', 'dsd-fme'), 'nothing to go through')

    def test_what_was_chosen_before_there_were_types_stays(self):
        for old, listens, kind in (({'freq': 0}, '433.45 MHz, calling', 'Amateur 70 cm'), ({'freq': 9}, '446.10625 MHz', 'Walkie-talkies (PMR446)'), ({'freq': 0, 'mhz': [172.55]}, '172.55 MHz', 'Land mobile, 2 m band'),
                                   ({'freq': 0, 'mhz': [136.5]}, '136.5 MHz', 'Another frequency'), ({'freq': 0, 'mhz': [380]}, '380 MHz', 'Another frequency')):
            with App() as a:
                a.stop()
                f = a.data / 'settings.json'
                conf = json.loads(f.read_text())
                conf['tools'] = {'voice': {'dongle': '', **old}}
                f.write_text(json.dumps(conf))
                for again in range(2):       # a second start moves nothing
                    a.start()
                    t = tool(a, 'voice')
                    self.assertTrue(t['listens'].startswith(listens), (old, t['listens']))
                    self.assertEqual(next(o['label'] for o in t['outputs'] if t['freq'] in o['freqs']), kind)
                    a.ask('tool/config', {'id': 'voice', 'freq': t['freq'], 'mhz': t['mhz']})
                    if not again:
                        a.stop()


class Logs(unittest.TestCase):
    def test_each_tool_keeps_the_log_of_its_last_run(self):
        with App() as a:
            for name, text in (('pagers', 'FLEX: test message'), ('rds', 'Station: TEST FM, Pop music')):
                a.ask('tool/start', {'id': name})
                a.until(lambda t=text: t in [x[2] for x in a.ask('tool')[1]['log']], text)
                a.ask('tool/stop', {})
            r = a.ask('tool?after=0&of=pagers')[1]
            self.assertIn('FLEX: test message', [x[2] for x in r['log']])
            self.assertFalse([x for x in r['log'] if 'TEST FM' in x[2]])
            self.assertEqual((r['running'], r['last']), ('', 'rds'))
            self.assertEqual(a.ask('tool?after=%d&of=pagers' % r['log'][-1][0])[1]['log'], [])
            self.assertEqual(a.ask('tool?after=0&of=ships')[1]['log'], [])


if __name__ == '__main__':
    unittest.main()
