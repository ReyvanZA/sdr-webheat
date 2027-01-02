"""Amateur satellites: the choice of a satellite, what gr_satellites gets, and what it prints."""
import sys
import tempfile
import unittest
from pathlib import Path

from helper import ROOT, App

sys.path.insert(0, str(ROOT / 'sdr-scan'))
import tools  # noqa: E402

NAMES = [name for name, _ in tools.CUBESATS]


def lines(a):
    return [x[2] for x in a.ask('tool')[1]['log']]


def choice(name):
    return next(i for i, x in enumerate(NAMES) if x.startswith(name))


def started(a, name, **more):
    """Chooses a satellite and starts the tool: the command of rtl_fm, and what gr_satellites got."""
    n = len(a.commands())
    assert a.ask('tool/config', {'id': 'cubesats', 'freq': choice(name), **more})[0] == 200
    assert a.ask('tool/start', {'id': 'cubesats'})[0] == 200
    a.until(lambda: 'Packet received: 9k6 FSK downlink' in lines(a), 'a packet')
    a.ask('tool/stop', {})
    new = a.commands()[n:]
    return [next(c for c in new if c.startswith(x + ' ')) for x in ('rtl_fm', 'gr_satellites', 'CUBESAT')]


class Choice(unittest.TestCase):
    def test_the_program_does_not_look_for_a_way_to_keep_memory_that_can_clash(self):
        with tempfile.TemporaryDirectory() as home:          # the first way that GNU Radio tries gives an address back and takes it again
            tools.TOOLS['cubesats'].command(tools.Dongle(0, '1'), {'gain': 'auto', 'ppm': '0', 'bias': 'off', 'room': 'wide'}, tools.CUBESATS[0][1], Path(home))
            self.assertEqual((Path(home) / '.gnuradio' / 'prefs' / 'vmcircbuf_default_factory').read_text(), 'gr::vmcircbuf_mmap_shm_open_factory')

    def test_every_satellite_is_in_the_bands_that_the_owner_asked_for_and_listed_once(self):
        self.assertEqual(len(NAMES), len(set(NAMES)))
        self.assertGreater(len(NAMES), 70)
        for name, (_, hz, rate, _, _) in tools.CUBESATS:
            self.assertTrue(145.8e6 <= int(hz) <= 146e6 or 435e6 <= int(hz) <= 438e6, name)
            self.assertIn(rate, ('48000', '96000', '192000'), name)
            self.assertIn('%g MHz' % (int(hz) / 1e6), name)

    def test_the_tool_tunes_to_the_satellite_that_you_choose(self):
        with App() as a:
            a.ask('settings', {'serial': '00000001', 'values': {'gain': '19.7', 'ppm': '5', 'bias': 'on'}, 'sure': ['bias']})
            radio, program, _ = started(a, 'AO-73')
            for x in ('-f 145935000', '-M raw', '-s 48000', '-g 19.7', '-p 5', '-T'):
                self.assertIn(x, radio)
            self.assertTrue(program.startswith('gr_satellites 39444 --rawint16 /dev/stdin --iq --samp_rate 48000'), program)
            radio, program, _ = started(a, 'MinXSS 2')           # a faster signal needs more room
            self.assertIn('-s 96000', radio)
            self.assertIn('--samp_rate 96000', program)

    def test_the_shift_of_the_frequency_gets_room_unless_you_choose_otherwise(self):
        with App() as a:
            self.assertIn('--deviation 10000 --fm-deviation 10000', started(a, 'XW-3')[1])
            self.assertNotIn('deviation', started(a, 'XW-3', options={'room': 'narrow'})[1])

    def test_a_newer_satellite_is_described_to_the_program(self):
        with App() as a:
            radio, _, about = started(a, 'SONATE-2')
            self.assertIn('-f 437025000', radio)
            for x in ('norad: 59112', 'telemetry: ax25', 'frequency: 437025000', 'modulation: FSK', 'baudrate: 9600', 'framing: AX.25 G3RUH'):
                self.assertIn(x, about)
            self.assertEqual(started(a, 'HYPERVIEW')[2].count('framing: USP'), 3)

    def test_a_choice_that_is_not_in_the_list_is_refused(self):
        with App() as a:
            for bad in (len(NAMES), -1, 'x'):
                self.assertEqual(a.ask('tool/config', {'id': 'cubesats', 'freq': bad})[0], 400, bad)


class Log(unittest.TestCase):
    def test_a_whole_pass_and_a_long_packet_fit_in_it(self):
        t = tools.Tools({}, lambda: None, None, None, '', ROOT)
        t.last = 'cubesats'
        t.logs['cubesats'] = tools.deque(maxlen=tools.TOOLS['cubesats'].keep)
        for n in range(15000):
            t.say('line %d' % n)
        self.assertEqual(len(t.logs['cubesats']), 15000)
        t.say(tools.read_cubesat("    info = b'%s'" % ('\\xff' * 1500)))
        self.assertEqual(t.logs['cubesats'][-1][2].count('ff'), 1500)
        t.say('x' * 9000)
        self.assertTrue(t.logs['cubesats'][-1][2].endswith('(cut off)'))         # never without a word


class Safe(unittest.TestCase):
    def test_nothing_is_sent_to_others(self):
        # the program itself sends packets to databases, unless its settings say no
        with App() as a:
            for name in ('AO-73', 'GRBBeta'):
                _, submit, config = started(a, name)[2].split(' ## ')
                self.assertEqual(submit, '0')
                self.assertIn('submit_tlm = no', config)
                self.assertIn('callsign = latitude = 0 longitude = 0 ', config)

    def test_it_makes_room_for_a_scan_and_gives_the_dongle_back(self):
        with App() as a:
            a.ask('daily', {'on': True})
            a.scanning()
            self.assertEqual(a.ask('tool/start', {'id': 'cubesats'})[0], 409)          # it asks first
            self.assertEqual(a.ask('tool/start', {'id': 'cubesats', 'stop_scan': True})[0], 200)
            a.until(lambda: any(x.startswith('Packet') for x in lines(a)), 'a packet')
            a.ask('tool/stop', {'resume': True})
            a.until(lambda: (a.state()['job'] or {}).get('phase') == 'scanning', 'the scan to resume')
            self.assertFalse([c for c in a.commands() if 'CLASH' in c])


class Output(unittest.TestCase):
    def test_what_the_program_prints_becomes_short_lines(self):
        # lines of the real program, with recordings of its maker. The name of the sender is made up
        for line, want in (('-> Packet from 9k6 FSK downlink', 'Packet received: 9k6 FSK downlink'), ('Container: ', ''), ('    eps = Container: ', '    eps:'),
                           ('        batteryvoltage = 8140', '        batteryvoltage = 8140'), ("                callsign = u'N0CALL' (total 6)", '                callsign = N0CALL'),
                           ('                    extension = False', ''), ("    info = b'Hello' (total 5)", '    info = Hello'), ("    payload = b'\\x00\\x03\\xbc'", '    payload = 00 03 bc'),
                           ("    payload = b'\\x00\\x03...", "    payload = b'\\x00\\x03..."), ("    info = b''", '    info = '),
                           ("    info = b'Battery 7.9 V\\r\\n'", '    info = Battery 7.9 V'), ("    info = b'\\x01Battery'", '    info = 01 42 61 74 74 65 72 79   as text: .Battery'),
                           ('***** VERBOSE PDU DEBUG PRINT ******', ''), ('((transmitter . 9k6 FSK downlink))', 'Packet received: 9k6 FSK downlink'),
                           ('pdu length =        186 bytes', '186 bytes, as numbers and as text:'), ('pdu vector contents = ', ''), ('************************************', ''),
                           ('0000: 54 45 53 54 00 ff ', '0000  54 45 53 54 00 ff' + ' ' * 32 + 'TEST..'), ("Warning: unknown arguments passed ['--deviation', '10000']", ''),
                           ('log :warning: `pdu_to_tagged_stream` has moved', ''), ('Satellite 1 not found', 'Satellite 1 not found')):
            self.assertEqual(tools.read_cubesat(line + '\n'), want, line)


if __name__ == '__main__':
    unittest.main()
