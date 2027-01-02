"""The readable results above the output: pagers, sensors and remotes, and aircraft. All messages here are made up."""
import binascii
import json
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

from helper import ROOT, App

sys.path.insert(0, str(ROOT / 'sdr-scan'))
import tools  # noqa: E402

CALL_OUTS = '169.65 MHz'
HEAD = 'FLEX|2026-12-31 13:02:11|1600/2/K/A|07.125|'


def pager(line, where=CALL_OUTS):
    r = tools.pager_result(line, where)
    return r and {c.head: c.text for c in r.cells}


def sensor(**d):
    r = tools.sensor_result(json.dumps({'time': '2026-12-31 13:00:00', **d}), '433.92 MHz')
    return r and (r.cells[0].text, r.cells[0].soft, ', '.join(x for x in (r.cells[1].text, r.cells[1].warn) if x))


class Pagers(unittest.TestCase):
    def test_a_call_out_of_the_fire_service(self):
        line = HEAD + '002029583 000100001 000100002|ALN|P 2 BXX-04 Smoke Example Square Testville 139999'
        self.assertEqual(pager(line), {'Service': 'Fire service', 'Urgency': 'Priority 2', 'Message': 'Smoke Example Square Testville', 'Sent to': '2 pagers'})
        self.assertEqual(tools.pager_result(line, CALL_OUTS).details, (('Radio channel', 'BXX-04 (Fire service)'), ('Units', '139999'),
                         ('Pagers', '0100001, 0100002'), ('As received', line)))

    def test_only_the_fire_service_is_known_to_end_with_its_units(self):
        for channel, label in (('BXX-01 ', 'Units'), ('AXX-01 ', 'Number at the end'), ('', 'Number at the end')):
            self.assertIn((label, '139999'), tools.pager_result(HEAD + '000100001|ALN|P 1 ' + channel + 'Example Lane 139999', CALL_OUTS).details)

    def test_call_outs_of_ambulances(self):
        for text, urgency, message in (('A1 13999 Example Lane 1234 Testville 199999', 'A1', 'Example Lane 1234 Testville'), ("A2 St John's Nbr: 199999", 'A2', "St John's"),
                                       ('A1 Museum Example Road TESTVILLE : 19999', 'A1', 'Museum Example Road TESTVILLE'), ('B 199999', 'B', '199999'), ('B2 Example Lane', 'B2', 'Example Lane'), ('A2 Gas Tel: 123456', 'A2', 'Gas Tel:')):
            self.assertEqual(pager(HEAD + '001120001|ALN|' + text), {'Service': 'Ambulance', 'Urgency': urgency, 'Message': message, 'Sent to': '1 pager'}, text)

    def test_what_it_does_not_know_stays_as_it_was_sent(self):
        for text in ('Test for all pagers 5550142', 'Priority later', 'A12 closed', 'Call A1 back'):
            self.assertEqual(pager(HEAD + '001120001|ALN|' + text), {'Service': 'Not known', 'Urgency': 'Not given', 'Message': text, 'Sent to': '1 pager'})
        self.assertEqual(pager(HEAD + '001120001|ALN|P 1 Example Lane')['Service'], 'Not known', 'no channel, so no guess')
        self.assertEqual(pager(HEAD + '001120001|ALN|Prio 1 Police Example Lane')['Urgency'], 'Priority 1')
        self.assertEqual(pager(HEAD + '001120001|ALN|P 1 KXX-01 Example Lane')['Service'], 'Not known')

    def test_other_pagers_have_no_such_meanings(self):
        want = {'Pager': '0100001', 'Message': 'A1 Pump 3 | low 12345', 'Kind': 'Text'}
        self.assertEqual(pager(HEAD + '000100001|ALN|A1 Pump 3 | low 12345', '466.075 MHz'), want)
        for line, pagers, message, kind in (
                ('FLEX: 2026-12-31 13:02:11 1600/2/K/A 07.125 [000100001] ALN Pump 3', '0100001', 'Pump 3', 'Text'),
                ('FLEX: 2026-12-31 13:02:11 1600/2/A 07.125 [000100001] NUM 555 0142', '0100001', '555 0142', 'Number'),
                ('FLEX|1600/2/A|07.125|[000100001]|TON ', '0100001', 'No text, only a beep', 'Beep'),
                ('FLEX|1600/2/A|07.125|[000100001]|TON 123', '0100001', '123', 'Number'),
                ('FLEX|1600/2/A|07.125|[000100001]|UNK', '0100001', 'No text', 'Not known'),
                (HEAD + '000100001|ALN|', '0100001', 'No text', 'Text'),
                ('POCSAG512: Address:   81220  Function: 0  Numeric:   555 0142', '0081220', '555 0142', 'Number'),
                ('POCSAG1200: Address: 1234567  Function: 3  Alpha:   Pump 3<CR><LF>low<NUL>', '1234567', 'Pump 3 low', 'Text'),
                ('POCSAG1200: Address: 1234567  Function: 2 ', '1234567', 'No text, only a beep', 'Beep'),
                ('POCSAG1200: Address:       -  Function: -  Alpha:   rest of it', 'Not known', 'rest of it', 'Text')):
            self.assertEqual(pager(line, '466.075 MHz'), {'Pager': pagers, 'Message': message, 'Kind': kind}, line)
        many = tools.pager_result(HEAD + ' '.join('00010000%d' % i for i in range(5)) + '|ALN|Hello', '466.075 MHz')
        self.assertEqual((many.cells[0].text, many.details[0][0]), ('5 pagers', 'Pagers'))

    def test_pagers_of_radio_amateurs(self):
        where = tools.TOOLS['pagers'].freqs[1][0]
        self.assertEqual(pager('POCSAG1200: Address:  123456  Function: 3  Alpha:   N0CALL: P 1 Hello', where),
                         {'Pager': '0123456', 'Message': 'N0CALL: P 1 Hello', 'Kind': 'Text'}, 'not read as a call-out')
        # the network sends its news with each letter one further in the alphabet, after two characters for the pager itself. Names of groups have three
        for line, number, message, kind in (('Address:    4520  Function: 3  Alpha:   #!Fybnqmf!ofxt;!21;41<NUL>', '0004520', 'Example news: 10:30', 'News'),
                                            ('Address:    4520  Function: 3  Alpha:    !Fybnqmf', '0004520', 'Example', 'News'),
                                            ('Address:    4520  Function: 3  Alpha:   #!Mjof!pof<VT>g~s!Tusb<DEL>f', '0004520', 'Line one für Straße', 'News'),
                                            ('Address:  123456  Function: 3  Alpha:   N0CALL: Gr}~e', '0123456', 'N0CALL: Grüße', 'Text'),
                                            ('Address:    4512  Function: 3  Alpha:   1#*Xfbuifs', '0004512', 'Weather', 'Name of a news group'),
                                            ('Address:    4520  Function: 3  Alpha:   #!', '0004520', 'No text', 'News'),
                                            ('Address:    4520  Function: 3 ', '0004520', 'No text, only a beep', 'Beep')):
            for place in (where, '439.9875 MHz'):
                r = tools.pager_result('POCSAG1200: ' + line, place)
                self.assertEqual({c.head: c.text for c in r.cells}, {'Pager': number, 'Message': message, 'Kind': kind}, line)
        self.assertEqual(r.details, ())
        news = 'POCSAG1200: Address:    4520  Function: 3  Alpha:   #!Fybnqmf'
        self.assertEqual(tools.pager_result(news, where).details, (('As received', news),))
        self.assertEqual(pager(HEAD + '000100001|ALN|[x]', '466.075 MHz')['Message'], '[x]', 'no German letters elsewhere')
        self.assertEqual(pager(news, '466.075 MHz')['Message'], '#!Fybnqmf', 'only in this network')

    def test_a_message_to_very_many_pagers_is_whole(self):
        line = HEAD + ' '.join('%09d' % n for n in range(250)) + '|ALN|P 1 BXX-01 Example Lane'
        self.assertEqual(dict(tools.pager_result(line, CALL_OUTS).details)['As received'], line)

    def test_a_line_that_is_no_message_gives_no_result(self):
        for line in ('', 'FLEX: test message', 'multimon-ng 1.3.0', 'FLEX|', 'POCSAG512: ', 'FLEX|x|y|z|abc|ALN|text'):
            self.assertIsNone(tools.pager_result(line, CALL_OUTS), line)


OWN_LIST = """# made up
flex,0100001,Example crew 1
flex,0100002,"Example crew 2, north"
flex,0100003,Example crew 1
pocsag,0100001,Other crew
place,Testville,Testville
place,TSTVIL,Testville
place,Upper Testville,Upper Testville
place,'s-Sample,'s-Sample
place,Low,Low
kind,Smoke,Something burns
kind,Smoke shop,Shop fire
kind,LEVEL: 1,Large incident level 1
"""


class OwnList(unittest.TestCase):
    """What a list of your own adds to the messages."""
    names = tools.read_names(OWN_LIST)

    def cells(self, text, where=CALL_OUTS, to='000100001'):
        return {c.head: c.text for c in tools.pager_result(HEAD + to + '|ALN|' + text, where, self.names).cells}

    def test_kind_place_and_who(self):
        self.assertEqual(self.cells('P 2 BXX-04 (LEVEL: 1) Smoke shop Example Square Testville 139999'), {
            'Service': 'Fire service', 'Urgency': 'Priority 2', 'Kind': 'Large incident level 1, Shop fire', 'Place': 'Testville',
            'Message': '(LEVEL: 1) Smoke shop Example Square Testville', 'Sent to': 'Example crew 1'})

    def test_the_place(self):
        for text, place in (('A1 Example Lane TSTVIL : 19999', 'Testville'), ('A1 Testville Road Upper Testville', 'Upper Testville'), ("A1 'S-SAMPLE Lane", "'s-Sample"),
                            ('A1 TESTVILLE low wall', 'Testville'), ('A1 Testvilleroad', 'No place found'), ('A1 Example Lane', 'No place found')):
            self.assertEqual(self.cells(text)['Place'], place, text)

    def test_without_a_known_word_nothing_is_guessed(self):
        self.assertEqual(self.cells('Test for all', to='000100009'), {'Service': 'Not known', 'Urgency': 'Not given', 'Kind': 'No kind found', 'Place': 'No place found', 'Message': 'Test for all', 'Sent to': '1 pager'})

    def test_many_pagers(self):
        r = tools.pager_result(HEAD + '000100001 000100002 000100003 000100009|ALN|x', CALL_OUTS, self.names)
        self.assertEqual(r.cells[-1][:3], ('Sent to', 'Example crew 1, Example crew 2, north', '4 pagers'), 'each name once')
        self.assertIn(('Pagers', '0100001 (Example crew 1), 0100002 (Example crew 2, north), 0100003 (Example crew 1), 0100009'), r.details)
        many = tools.read_names(''.join('flex,%d,Crew %d\n' % (i, i) for i in range(1, 9)))
        self.assertEqual(tools.pager_result(HEAD + ' '.join('%09d' % i for i in range(1, 9)) + '|ALN|x', CALL_OUTS, many).cells[-1].text, 'Crew 1, Crew 2, Crew 3 and 5 more')

    def test_other_frequencies_and_pocsag(self):
        r = tools.pager_result('POCSAG1200: Address:  100001  Function: 3  Alpha:   Smoke at Testville', '466.075 MHz', self.names)
        self.assertEqual([c[:3] for c in r.cells], [('Pager', 'Other crew', '0100001'), ('Place', 'Testville', ''), ('Message', 'Smoke at Testville', ''), ('Kind', 'Something burns', '')])
        r = tools.pager_result('POCSAG1200: Address:  100009  Function: 3  Alpha:   Hello', '466.075 MHz', self.names)
        self.assertEqual([c.text for c in r.cells], ['0100009', 'No place found', 'Hello', 'Text'])

    def test_radio_amateurs_are_left_alone(self):
        line = 'POCSAG1200: Address:  100001  Function: 3  Alpha:   Smoke at Testville'
        where = tools.TOOLS['pagers'].freqs[1][0]
        self.assertEqual(tools.pager_result(line, where, self.names), tools.pager_result(line, where))

    def test_a_wrong_line_is_named(self):
        for text, why in (('place,A,B\ntown,C,D', 'Line 2'), ('place,A', 'Line 1'), ('flex,abc,Crew', 'Line 1'), ('pocsag,\u0663,Crew', 'Line 1'), ('place,A,', 'Line 1'), ('place,-,B', 'Line 1'), ('kind,a b c d e f g h i,X', 'Line 1'),
                          ('place,A,' + 'x' * 101, 'Line 1'), ('', 'empty'), ('# only a remark', 'empty'), ('place,\ufffd,B', 'UTF-8'), ('place,A,B\nplace,"A,B\nplace,A,B', 'Line 2'), ('place,A,B\x1b', 'Line 1')):
            with self.assertRaisesRegex(ValueError, why, msg=repr(text[:30])):
                tools.read_names(text)
        self.assertEqual(tools.read_names('\ufeffPlace, A , B \r\n\r\n').places, {('a',): 'B'}, 'as a spreadsheet saves it')


class LoadList(unittest.TestCase):
    def test_a_repeat_shows_once_with_a_list_too(self):
        t, heard = tools.replace(tools.TOOLS['pagers'], result=tools.partial(tools.pager_result, names=tools.read_names(OWN_LIST))), {}
        found = [tools.fresh(t, 'FLEX|2026-12-31 13:02:11|1600/2/K/A|07.%d|000100001|ALN|Smoke' % n, '466.075 MHz', heard, None, n / 100) for n in (125, 126)]
        self.assertEqual([x is None for x in found], [False, True])

    def test_a_disk_that_is_full_gives_a_reason_and_keeps_the_old_list(self):
        with App() as a:
            self.assertEqual(a.ask('tool/list', {'text': OWN_LIST})[0], 200)
            (a.data / 'pager-list.new').mkdir()         # it cannot write its file here
            (a.data / 'pager-list.new' / 'x').touch()
            code, r = a.ask('tool/list', {'text': 'place,A,B'})
            self.assertEqual((code, r.get('error', '')[:27]), (400, 'The list could not be saved'))
            self.assertEqual((a.data / 'pager-list.csv').read_text(), OWN_LIST)

    def test_load_use_replace_and_remove(self):
        with App() as a:
            def pagers():
                return next(t for t in a.ask('tool')[1]['tools'] if t['id'] == 'pagers')

            def heads():
                found = a.until(lambda: a.ask('tool?of=pagers')[1]['results'], 'a message', 60)
                return [c[0] for c in found[-1][2][0]], [c[1] for c in found[-1][2][0]]
            self.assertIsNone(pagers()['list'])
            self.assertEqual(a.ask('tool/start', {'id': 'pagers'})[0], 200)
            self.assertEqual(heads()[0], ['Service', 'Urgency', 'Message', 'Sent to'])
            code, r = a.ask('tool/list', {'text': OWN_LIST})
            self.assertEqual(code, 200, r)
            self.assertEqual({k: pagers()['list'][k] for k in ('pagers', 'places', 'kinds')}, {'pagers': 4, 'places': 5, 'kinds': 3})
            self.assertTrue(pagers()['waits'], 'Apply starts to use it')
            self.assertEqual(a.ask('tool/restart', {'id': 'pagers'})[0], 200)
            self.assertEqual(heads(), (['Service', 'Urgency', 'Kind', 'Place', 'Message', 'Sent to'],
                                       ['Fire service', 'Priority 2', 'Something burns', 'Testville', 'Smoke Example Square Testville', 'Example crew 1, Example crew 2, north']))
            was = pagers()['list']
            for bad in ({'text': 'town,A,B'}, {'text': 5}, {}):
                self.assertEqual(a.ask('tool/list', bad)[0], 400)
            self.assertEqual(pagers()['list'], was, 'a wrong file changes nothing')
            self.assertEqual(a.ask('tool/config', {'id': 'pagers', 'freq': 0, 'options': {'kind': 'flex'}})[0], 200)
            self.assertEqual(pagers()['list'], was, 'other settings leave it alone')
            a.stop()
            a.start()
            self.assertEqual(pagers()['list'], was, 'it stays after a restart of the app')
            self.assertEqual(a.ask('tool/list', {'text': None})[0], 200)
            self.assertIsNone(pagers()['list'])
            self.assertFalse((a.data / 'pager-list.csv').exists())

    def test_a_large_list_fits_and_other_requests_stay_small(self):
        with App() as a:
            big = ''.join('flex,%d,Example crew number %d\n' % (i, i) for i in range(90000))
            self.assertEqual(a.ask('tool/list', {'text': big})[0], 200)
            self.assertEqual(a.ask('tool/config', {'id': 'pagers', 'x': 'x' * 5000})[0], 415)


class Sensors(unittest.TestCase):
    def test_devices_in_plain_words(self):
        for d, want in (
                (dict(model='Nexus-TH', id=23, channel=1, battery_ok=1, temperature_C=7.4, humidity=81), ('Nexus-TH', 'Number 23, channel 1', '7.4 °C, humidity 81%, battery good')),
                (dict(model='Nexus-TH', id=24, channel=3, battery_ok=0, temperature_C=19.8), ('Nexus-TH', 'Number 24, channel 3', '19.8 °C, battery low')),
                (dict(model='inFactory-TH', id=81, channel=2, battery_ok=1, button=0, temperature_F=45.8, humidity=82), ('inFactory-TH', 'Number 81, channel 2', '45.8 °F (7.7 °C), humidity 82%, battery good')),
                (dict(model='EMOS-E6016', id=22, channel=1, battery_ok=0, temperature_C=12.6, humidity=85, wind_avg_m_s=2.065, wind_dir_deg=247.5, radio_clock='2026-12-31T13:38:52'),
                 ('EMOS-E6016', 'Number 22, channel 1', '12.6 °C, humidity 85%, wind 2.065 m/s, wind direction 247.5°, battery low')),
                (dict(model='EMOS-E6016R', id=15, battery_ok=1, rain_mm=862.4), ('EMOS-E6016R', 'Number 15', 'Rain 862.4 mm, battery good')),
                (dict(model='Interlogix-Security', subtype='motion', id='ab0001', battery_ok=1, switch1='CLOSED', switch4='OPEN', raw_message='001000'), ('Interlogix-Security', 'Number ab0001', 'Motion sensor, switch 4 open, battery good')),
                (dict(model='Honeywell-ActivLink', subtype='Doorbell', id=1, battery_ok=1, alert='Normal', secret_knock=0, open=0, tampered=0, relay=0), ('Honeywell-ActivLink', 'Number 1', 'Doorbell, battery good')),
                (dict(model='Kerui-Security', id=8, cmd=14, opened=1, state='open'), ('Kerui-Security', 'Number 8', 'Open')),
                (dict(model='Kerui-Security', id=8, cmd=7, opened=0, state='close'), ('Kerui-Security', 'Number 8', 'Closed')),
                (dict(model='Kerui-Security', id=8, cmd=10, motion=1, state='motion'), ('Kerui-Security', 'Number 8', 'Motion')),
                (dict(model='Generic-Remote', id=1234, cmd=85, tristate='ZZ'), ('Generic-Remote', 'Number 1234', 'Button code 85')),
                (dict(model='Citroen', type='TPMS', id='8add0000', state='d2', flags=0, repeat=1, pressure_kPa=235.0, temperature_C=21.0), ('Citroen', 'Number 8add0000', 'Tyre pressure 235 kPa, 21 °C')),
                (dict(model='Fineoffset-WS90', id=2, battery_ok=0.4, uvi=1), ('Fineoffset-WS90', 'Number 2', 'UV index 1, battery 40%')),
                (dict(model='Fineoffset-WS90', id=2, battery_ok=0.01, uvi=1), ('Fineoffset-WS90', 'Number 2', 'UV index 1, battery 1%')),
                (dict(model='BMW', type='TPMS', id='a1', pressure_kPa=180, alert='Alert Pressure increase/decrease !'), ('BMW', 'Number a1', 'Tyre pressure 180 kPa, alert: pressure increase/decrease')),
                (dict(model='Acurite-Leak', id=3, leak_detected=0), ('Acurite-Leak', 'Number 3', 'Dry')),
                (dict(model='DSC-Security', id=3, closed=0), ('DSC-Security', 'Number 3', 'Open')),
                (dict(model='Honeywell-Security', id=3, contact_open=0, reed_open=1), ('Honeywell-Security', 'Number 3', 'Closed, magnet contact open')),
                (dict(model='Megacode-Remote', id=3, button=0), ('Megacode-Remote', 'Number 3', 'Button 0')),
                (dict(model='Waveman-Switch', id='A', button=1, state='on'), ('Waveman-Switch', 'Number A', 'Button 1, on')),
                (dict(model='inFactory-TH', id=81, button=1, temperature_C=7), ('inFactory-TH', 'Number 81', 'Button pressed, 7 °C')),
                (dict(model='Odd', new_thing=5, other_mm_h=3, state=None, nested={'a': 1}), ('Odd', '', 'New thing 5, other 3 mm/h')),
                (dict(model='Silent', id=0), ('Silent', 'Number 0', 'Heard, no values'))):
            self.assertEqual(sensor(**d), want)
        self.assertEqual([tools.sensor_result(json.dumps(dict(model='A', battery_ok=b)), '').cells[1].warn for b in (1, 0.4, 0.05, 0)], ['', '', 'battery 5%', 'battery low'])

    def test_the_output_and_the_results_agree_about_the_battery(self):
        self.assertEqual([tools.read_sensor(json.dumps(dict(model='A', battery_ok=b))) for b in (1, 0.4, 0.01, 0)], ['A: battery good', 'A: battery 40%', 'A: battery 1%', 'A: battery low'])

    def test_nothing_is_lost_the_details_have_the_whole_line(self):
        d = {'model': 'Interlogix-Security', 'id': 1, 'switch1': 'CLOSED', 'raw_message': '001000'}
        self.assertEqual(tools.sensor_result(json.dumps(d), '').details, (('As received', tools.read_sensor(json.dumps(d))),))

    def test_a_line_that_is_no_message_gives_no_result(self):
        for line in ('', 'Found Rafael Micro R820T tuner', '[1]', '{"a": 1}', '{', '3', '{"model": 5}'):
            self.assertIsNone(tools.sensor_result(line, ''), line)


def air(text, label='', **d):
    r = tools.acars_result(json.dumps({'flight': 'XX1234', 'tail': 'XX-TST', 'label': label, 'text': text, **d}), '131.725 MHz')
    return r and (r.cells[1].text, r.cells[2].text)


def place(lat, lon, height, tag=7, tail='.XX-TST', accuracy=6):
    """A message as an aircraft makes it for air traffic control, with its check number."""
    n = lambda x, bits: round(x) % (1 << bits)  # noqa: E731
    data = bytes([tag]) + ((n(lat / 180 * 2**20, 21) << 59) + (n(lon / 180 * 2**20, 21) << 38) + (n(height / 4, 16) << 22) + (accuracy << 1)).to_bytes(10, 'big')
    check = binascii.crc_hqx(b'ADS' + tail.encode() + data, 0xffff) ^ 0xffff
    return '/ABCDEFG.ADS%s%s%04X' % (tail, data.hex().upper(), check)


def h1(text):
    """With the check number that the computer of an aircraft puts at the end."""
    n = int(''.join('{:08b}'.format(b)[::-1] for b in text.encode()), 2) << 16
    size = len(text) * 8 + 16
    n ^= 0xffff << size - 16
    for i in range(size - 1, 15, -1):
        n ^= (0x11021 << i - 16) if n >> i & 1 else 0
    return text + ('%04X' % int('{:016b}'.format(n ^ 0xffff)[::-1], 2))[::-1]


def atc(text):
    return text + '%04X' % (binascii.crc_hqx(text.partition('.')[2].encode(), 0xffff) ^ 0xffff)


class Aircraft(unittest.TestCase):
    def test_who_sent_it(self):
        for d, want in ((dict(flight='XX1234', tail='XX-TST'), ('XX1234', 'XX-TST')), (dict(tail='XX-TST'), ('XX-TST', '')), ({}, ('Not known', ''))):
            c = tools.acars_result(json.dumps({'text': 'HELLO', **d}), '').cells
            self.assertEqual(([x.head for x in c], (c[0].text, c[0].soft)), (['Aircraft', 'About', 'Message'], want))

    def test_messages_in_plain_words(self):
        for text, want in (
                ('POSN12053E025458,ABCDE,120326,154,FGHIJ,124117,KLMNO,M27,27537,1988/TS120326,010126', ('Position report', 'Passed ABCDE at 12:03, 15,400 ft. Next FGHIJ at 12:41, then KLMNO. -27 °C, wind 275° at 37 knots')),
                ('#M1BPOSS33000W018300,,120326,90,,,,P05,090100', ('Position report', '-33.000, -18.500 at 12:03, 9,000 ft. 5 °C, wind 090° at 100 knots')),
                ('POS UTC 120107,DEP ZZAA,DES ZZBB,N 12281E26110,CAS 232,GS 0459,ALT 37000,FOB 45,TAS ----', ('Position report', 'From ZZAA to ZZBB. 37,000 ft, ground speed 459 knots')),
                ('POS UTC 120107,DEP ZZAA,DES ZZBB,ALT ----', ('Position report', 'From ZZAA to ZZBB')),
                ('PRG/TS120037,010126/DTZZAA,18R,153,124826,/PR4048,272', ('Arrival forecast', 'ZZAA, runway 18R, expected at 12:48')),
                ('PRG/DTZZAA,,,124826', ('Arrival forecast', 'ZZAA, expected at 12:48')),
                ('/ABCD.OC1/RCL 046\r\nXXX12AB-ABCDE/1228 M083F300\r\n-RMK/ABLE FL 320', ('Asks to cross the ocean', 'From ABCDE at 12:28, 30,000 ft, Mach 0.83. Remark: ABLE FL 320')),
                ('/ABCD.OC1/RCL 024\r\nXXX12-ABCDE/1923 M079F380', ('Asks to cross the ocean', 'From ABCDE at 19:23, 38,000 ft, Mach 0.79'))):
            made = atc(text) if text[0] == '/' else '#M1B' + h1(text[4:]) if text[0] == '#' else text if 'UTC' in text else h1(text)
            self.assertEqual(air(made), want, text)

    def test_the_permission_to_cross_the_ocean(self):
        text = '/ABCDEFG.OC1/CLX 1200 260101 ABCD CLRNCE 932\r\nXXX12AB CLRD TO KLMNO VIA ABCDE\r\nRANDOM ROUTE 6130N020W FGHIJ\r\nFM ABCDE/1228 MNTN F300\r\nM083\r\nEND OF MESSAGE'
        said = 'To KLMNO, from ABCDE at 12:28, 30,000 ft, Mach 0.83'
        self.assertEqual(air(atc(text), 'A1'), ('Permission to cross the ocean', said))
        self.assertEqual(air(atc(text).replace('\r', ''), 'A1')[0], 'Permission to cross the ocean', 'other line ends')
        self.assertEqual(air(atc(text.replace('CLX', 'CLA')), 'B2'), ('Confirms the permission to cross the ocean', said))
        self.assertEqual(tools.acars_result(json.dumps({'text': atc(text)}), '').details[0], ('Route', 'ABCDE RANDOM ROUTE 6130N020W FGHIJ'))
        self.assertEqual(air(atc(text.replace('END OF MESSAGE', '')))[0], 'Not known', 'the end is missing')

    def test_a_damaged_report_stays_as_it_was_sent(self):
        for good, wrong in ((h1('POSN12053E025458,ABCDE,120326,154,FGHIJ,124117,KLMNO,M27,27537,1988'), ('N12', 'N13')), (h1('PRG/DTZZAA,18R,153,124826'), ('1248', '1348')),
                            (atc('/ABCD.OC1/RCL 046 XXX12AB-ABCDE/1228 M083F300'), ('F300', 'F310'))):
            self.assertNotEqual(air(good)[0], 'Not known')
            bad = good.replace(*wrong)
            self.assertEqual((air(bad), air(good[:-4])), (('Not known', bad), ('Not known', good[:-4])))

    def test_the_check_numbers_are_those_that_aircraft_use(self):
        # the standard test text of both sums
        self.assertEqual((h1('123456789'), atc('/A.123456789')), ('123456789' + '906E'[::-1], '/A.123456789D64E'))
        self.assertEqual((tools.whole('123456789E609'), tools.whole('/A.123456789D64E')), ('123456789', '/A.123456789'))

    def test_a_position_for_air_traffic_control(self):
        self.assertEqual(air(place(10.5, 20.25, 30000), 'B6'), ('Position for air traffic control', '10.500, 20.250 at 30,000 ft'))
        self.assertEqual(air(place(-33.75, -70.5, 40000), 'H1', block_id='3')[1], '-33.750, -70.500 at 40,000 ft')
        said = tools.acars_result(json.dumps({'text': place(1, 2, 400), 'label': 'B6'}), '')
        self.assertEqual(said.details[0], ('Accuracy', 'within 0.25 nautical miles'))
        self.assertEqual(air(place(1, 2, 400, 9), 'B6')[0], 'Emergency position for air traffic control')

    def test_a_damaged_position_or_a_request_from_the_ground_is_no_position(self):
        good = place(10.5, 20.25, 30000)
        for text, label, block in ((good.replace('.XX-TST07', '.XX-TST07F'), 'B6', '1'), (good[:-6] + ('0' if good[-6] != '0' else '1') + good[-5:], 'B6', '1'), (good, 'A6', 'A'), (good, '', ''), (place(1, 2, 3, 3), 'B6', '1'), (place(1, 2, 3, accuracy=0), 'B6', '1'), (good[:-2], 'B6', '1'), ('/ABCDEFG.ADS.XX-TST07', 'B6', '1')):
            self.assertEqual(air(text, label, block_id=block), ('Not known', text))

    def test_what_it_does_not_know_stays_as_it_was_sent(self):
        for text, label, about in (('120002,,2105, 125,N . MMMM.MMM', '', 'Not known'), ('POSITION UNKNOWN', 'H1', 'Not known'), ('POSN12053E025458,ABCDE', 'H1', 'Not known'), ('PRG/DTZZAA,18R,1,996126', '', 'Not known'),
                                   ('REQ WX ZZAA', '5U', 'Asks for the weather')):
            self.assertEqual(air(text, label), (about, text))
        self.assertEqual(tools.acars_result(json.dumps({'text': 'A\r\n B', 'label': '5U'}), '').details, (('Label', '5U'), ('As received', 'A\r\n B')))

    def test_a_line_that_is_no_message_gives_no_result(self):
        for line in ('', 'Unable to open', '[1]', '3', '{', '{"label": "Q0"}', '{"text": " "}', '{"text": null}'):
            self.assertIsNone(tools.acars_result(line, ''), line)

    def test_odd_values_do_no_harm(self):
        r = tools.acars_result('{"text": 5, "flight": 7, "tail": ["x"], "label": {}, "block_id": 1}', '')
        self.assertEqual([c.text for c in r.cells], ['7', 'Not known', '5'])
        self.assertEqual(tools.read_acars('{"text": 5, "flight": 7}'), 'flight 7: 5')


class Beacons(unittest.TestCase):
    def rows(self, *lines: tuple) -> list:
        """What the panel shows after these lines of voracious: name, direction, how well it follows the beacon."""
        out: list = []
        text = [json.dumps({'ident': n, 'radial_deg': d, 'signal_quality': {'lock_quality': q}}) for n, d, q in lines]
        tools.Tools.relay(SimpleNamespace(say=lambda _, r: r and out.append(tuple(c.text or c.warn for c in r.cells))), tools.TOOLS['navigation'], text, '')
        return out

    def test_the_example_that_the_owner_approved(self):
        self.assertEqual(self.rows((None, 115, '9.9e-1'), ('ARL', 115, '9.9e-1'), ('ARL', 115.4, '9.9e-1'), (None, 300, '4e-3'), (None, 20, '4e-3'), ('ARL', 115, '6e-1')), [
            ('Name not heard yet', '115°', 'Good'), ('ARL', '115°', 'Good'), ('None', '', 'no clear beacon'), ('ARL', '115°', 'Weak')])

    def test_a_row_comes_only_when_something_really_changes(self):
        self.assertEqual(self.rows(('ARL', 358, '9.9e-1'), (None, 359, '9.9e-1'), ('ARL', 2, '9.9e-1')), [('ARL', '358°', 'Good')])
        self.assertEqual(self.rows(('ARL', 358, '9.9e-1'), ('ARL', 5, '9.9e-1')), [('ARL', '358°', 'Good'), ('ARL', '5°', 'Good')])
        self.assertEqual(self.rows(('ARL', 90, '9.9e-1'), ('KLO', 90, '9.9e-1')), [('ARL', '90°', 'Good'), ('KLO', '90°', 'Good')])

    def test_a_known_name_stays_until_the_beacon_is_gone(self):
        self.assertEqual(self.rows(('ARL', 90, '9.9e-1'), (None, 90, '6e-1'), (None, 1, '1e-3'), (None, 90, '9.9e-1')), [
            ('ARL', '90°', 'Good'), ('ARL', '90°', 'Weak'), ('None', '', 'no clear beacon'), ('Name not heard yet', '90°', 'Good')])

    def test_another_direction_can_be_another_beacon_so_it_does_not_get_the_old_name(self):
        self.assertEqual(self.rows(('ARL', 90, '9.9e-1'), (None, 250, '9.9e-1')), [('ARL', '90°', 'Good'), ('Name not heard yet', '250°', 'Good')])

    def test_a_line_that_is_no_direction_gives_no_result(self):
        for x in ('', '{', '[]', '{}', '{"radial_deg":1}', 'Error: RTL-SDR error'):
            self.assertIsNone(tools.navigation_result(x, ''), x)


class Together(unittest.TestCase):
    def relay(self, tool, rows):
        """rows: (second, line). Gives the texts of the results and the number of lines in the output."""
        t = tools.Tools({}, lambda: None, None, None, '', ROOT)
        t.last, t.logs[tool], t.found[tool] = tool, tools.deque(), tools.deque()
        with mock.patch.object(tools.time, 'time', side_effect=[s for s, _ in rows]):
            t.relay(tools.TOOLS[tool], [x for _, x in rows], CALL_OUTS)
        return [r[2].cells for r in t.found[tool]], len(t.logs[tool])

    def test_a_sensor_that_repeats_itself_gives_one_result(self):
        a, b = '{"model":"A","id":1,"temperature_C":9.2}', '{"model":"B","id":2,"temperature_C":9.2}'
        found, lines = self.relay('rtl433', [(0, a), (0.2, b), (0.4, a), (3, a), (5.5, a), (60, a)])
        self.assertEqual([c[0].text for c in found], ['A', 'B', 'A'])
        self.assertEqual(lines, 6, 'the output still has every line')
        self.assertEqual(len(self.relay('rtl433', [(0, a), (0.2, a.replace('9.2', '9.3'))])[0]), 2)

    def test_a_repeat_with_a_counter_is_still_a_repeat(self):
        self.assertEqual(len(self.relay('rtl433', [(n / 5, '{"model":"Citroen","type":"TPMS","id":"a1","repeat":%d,"pressure_kPa":235}' % n) for n in range(4)])[0]), 1)

    def test_another_button_is_another_message(self):
        self.assertEqual(len(self.relay('rtl433', [(n / 5, '{"model":"X","id":1,"data":"%s"}' % d) for n, d in enumerate(('lock', 'unlock'))])[0]), 2)

    def test_the_same_text_to_other_pagers_is_another_message(self):
        a = HEAD + '000100001|ALN|P 1 BXX-01 Test'
        self.assertEqual(len(self.relay('pagers', [(0, a), (0.1, a.replace('0100001', '0100002')), (0.2, a)])[0]), 2)

    def test_the_page_gets_the_results_of_the_tool_that_it_shows(self):
        with App() as a:
            for name, head, rows in (('rtl433', 'Sensor', 1), ('pagers', 'Service', 1), ('acars', 'Aircraft', 2)):
                self.assertEqual(a.ask('tool/start', {'id': name})[0], 200)
                r = a.until(lambda: len(x := a.ask('tool?after=0&of=' + name)[1]['results']) >= rows and x, 'the results')
                self.assertEqual((r[0][2][0][0][0], len(r)), (head, rows))
                self.assertRegex(r[0][1], r'^\d\d:\d\d:\d\d$')
                self.assertEqual(a.ask('tool?after=%d&of=%s' % (r[-1][0], name))[1]['results'], [], 'only what is new')
                a.ask('tool/stop', {})
            self.assertEqual(a.ask('tool?after=0&of=rtl433')[1]['results'][0][2][0][0][1], 'Test-Sensor', 'it stays after another tool ran')
            self.assertEqual({t['id'] for t in a.ask('tool')[1]['tools'] if t['results']}, {'rtl433', 'pagers', 'acars', 'navigation', 'sigfox'})
            a.ask('tool/start', {'id': 'rds'})
            a.until(lambda: len(a.ask('tool')[1]['log']) > 3, 'the log')
            self.assertEqual(a.ask('tool')[1]['results'], [], 'the other tools keep only their output')


if __name__ == '__main__':
    unittest.main()
