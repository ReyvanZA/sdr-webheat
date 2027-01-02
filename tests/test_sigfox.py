"""Sigfox devices: from the radio signal to the row on the page."""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

from helper import ROOT, App

sys.path.insert(0, str(ROOT / 'sdr-scan'))
import sigfox  # noqa: E402
import tools  # noqa: E402

# made with the program renard: the same message three times, as a device sends it. And a message of one bit that asks for an answer
THREE = ('35f01a0db334d00abad1deadc32758a', '5980118806638c0d490d4650527d22d', '5a301c8edff9e4081465a906b3ee8e8')
BIT = '06be1a1db334d0000b0c090'
WHAT = {'device': '004D33DB', 'number': 0x1a0, 'data': 'abad1dea', 'asks': False}


def read(frame: str):
    bits = [int(b) for c in frame for b in format(int(c, 16), '04b')]
    return sigfox.read(int(frame[:3], 16), bits[12:])


def signal(frame: str, hz: float, baud: int, strength: float, drift: float = 0):
    """The radio signal of a message. Each 0 turns the wave around. strength: dB above the noise, in the width of the signal. drift: Hz in each second"""
    wave = [1]
    for b in ''.join(format(int(c, 16), '04b') for c in 'aaaaa' + frame):
        wave.append(wave[-1] * (1 if b == '1' else -1))
    n = int(len(wave) * sigfox.RATE / baud)
    at = np.arange(n)
    return 10 ** (strength / 20) * (baud / sigfox.RATE) ** .5 * np.array(wave)[(at * baud / sigfox.RATE).astype(int)] * np.exp(2j * np.pi * (hz + drift * at / sigfox.RATE / 2) / sigfox.RATE * at)


def recording(seconds: float, *sent) -> bytes:
    """What rtl_sdr writes: noise, and each of sent at its second."""
    rng, n = np.random.default_rng(1), int(seconds * sigfox.RATE)
    x = (rng.normal(size=n) + 1j * rng.normal(size=n)) / 2 ** .5
    for second, s in sent:
        at = int(second * sigfox.RATE)
        x[at:at + len(s)] += s
    return (np.stack([x.real, x.imag], 1) * 12 + 127.5).clip(0, 255).round().astype(np.uint8).tobytes()


def heard(raw: bytes, *bauds: int):
    return list(sigfox.listen(io.BytesIO(raw), 868.13, list(bauds)))


class Contents(unittest.TestCase):
    def test_every_copy_has_the_same_contents(self):
        for frame in THREE:
            self.assertEqual(read(frame), WHAT)

    def test_a_message_of_one_bit(self):
        got = read(BIT)
        self.assertEqual((got['device'], got['number'], got['asks']), ('004D33DB', 0x1a1, True))
        self.assertEqual(got['bit'], 1)

    def test_an_empty_message_is_not_a_bit(self):
        data = bytes([0x00, 1, 2, 3, 4, 5, 6, 7])
        bits = [int(b) for x in data + sigfox.crc(data).to_bytes(2, 'big') for b in format(x, '08b')]
        self.assertEqual(sigfox.read(0x06b, bits), {'device': '05040302', 'number': 1, 'data': '', 'asks': False})

    def test_one_wrong_bit_and_it_says_nothing(self):
        for frame in THREE:
            bits = [int(b) for c in frame for b in format(int(c, 16), '04b')][12:]
            for n in range(len(bits)):
                bits[n] ^= 1
                self.assertIsNone(sigfox.read(int(frame[:3], 16), bits), n)
                bits[n] ^= 1

    def test_a_length_that_cannot_be_right_is_refused(self):
        # renard reads outside its memory with this one
        data = bytes([0xc0, 1, 2, 3, 4, 5, 6, 7, 8])
        bits = [int(b) for x in data + sigfox.crc(data).to_bytes(2, 'big') for b in format(x, '08b')]
        self.assertIsNone(sigfox.read(0x08d, bits))


class Radio(unittest.TestCase):
    def test_devices_that_send_together_are_all_read_and_copies_show_once(self):
        raw = recording(12, (1, signal(THREE[0], -61234, 100, 20)), (3.2, signal(THREE[1], 20111, 100, 20)), (5.5, signal(THREE[2], 70007, 100, 20)),
                        (1.3, signal(BIT, 33333, 100, 14)))
        got = heard(raw, 100)
        self.assertEqual(sorted((m['number'], m['mhz']) for m in got if m['number'] == 0x1a1), [(0x1a1, 868.1633)])
        self.assertEqual(len(got), 2)
        m = next(m for m in got if m['number'] == 0x1a0)
        self.assertEqual({k: m[k] for k in WHAT}, WHAT)

    def test_the_faster_kind(self):
        m, = heard(recording(7, (2, signal(THREE[0], -40000, 600, 16))), 600)
        self.assertEqual((m['data'], m['mhz']), ('abad1dea', 868.09))

    def test_a_message_on_the_edge_of_two_parts_is_not_lost(self):
        m, = heard(recording(11.1, (6.2, signal(THREE[0], 5000, 100, 20))), 100)
        self.assertEqual(m['data'], 'abad1dea')

    def test_six_devices_at_the_same_time(self):
        places = [-90000, -54000, -18000, 17000, 53000, 90000]
        got = heard(recording(7, *[(1 + n / 5, signal(THREE[n % 3], hz, 100, 30 - 3 * n)) for n, hz in enumerate(places)]), 100)
        self.assertEqual(len(got), 1)                   # the same message of the same device, so one row. Now each one alone in the noise of the others
        x = np.frombuffer(recording(7, *[(1 + n / 5, signal(THREE[n % 3], hz, 100, 30 - 3 * n)) for n, hz in enumerate(places)]), np.uint8)
        x = x.astype(np.float32).view(np.complex64) - (127.5 + 127.5j)
        read = [sigfox.message(x, at, hz, 100) for at, hz, _ in sigfox.candidates(x, 100)]
        self.assertEqual(sorted(round(m[1], -3) for m in read if m), places)

    def test_a_device_whose_frequency_moves(self):
        for drift in (-30, 30):
            self.assertEqual(len(heard(recording(7, (2, signal(THREE[0], 9000, 100, 20, drift))), 100)), 1, drift)

    def test_another_message_with_the_same_number_shows(self):
        # as after a new battery. The data is another, and the signature does not matter here
        data = bytes([0, 1, 0xdb, 0x33, 0x4d, 0, 9, 1, 2])
        frame = '08d' + (data + sigfox.crc(data).to_bytes(2, 'big')).hex()
        data = bytes([0, 1, 0xdb, 0x33, 0x4d, 0, 8, 1, 2])
        other = '08d' + (data + sigfox.crc(data).to_bytes(2, 'big')).hex()
        got = heard(recording(7, (.5, signal(frame, 9000, 100, 20)), (2.5, signal(other, 9700, 100, 20))), 100)
        self.assertEqual(sorted(m['data'] for m in got), ['08', '09'])

    def test_noise_and_a_steady_tone_give_nothing(self):
        tone = .2 * np.exp(2j * np.pi * .1 * np.arange(7 * sigfox.RATE))
        self.assertEqual(heard(recording(7, (0, tone)), 100, 600), [])

    def test_without_a_dongle_it_ends(self):
        self.assertEqual(heard(b'', 100), [])
        self.assertEqual(heard(b'x' * 1001, 100), [])


class Page(unittest.TestCase):
    def test_a_message_becomes_a_row_and_the_dongle_comes_back(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'radio'
            f.write_bytes(recording(7.1, (2, signal(THREE[0], -18000, 100, 20))))
            with App(FAKE_RADIO=str(f)) as a:
                a.ask('settings', {'serial': '00000001', 'values': {'gain': '19.7', 'ppm': '5', 'bias': 'on'}, 'sure': ['bias']})
                self.assertEqual(a.ask('tool/start', {'id': 'sigfox'})[0], 200)
                row, = a.until(lambda: a.ask('tool?after=0&of=sigfox')[1]['results'], 'the message')
                self.assertEqual([c[:3] for c in row[2][0]], [['Device', '004D33DB', ''], ['Message', 'abad1dea', 'Number 416'], ['Frequency', '868.112 MHz', '']])
                log = [x[2] for x in a.ask('tool')[1]['log']]
                self.assertTrue([x for x in log if x.startswith('Device 004D33DB, number 416: abad1dea, on 868.112 MHz, ')], log)
                self.assertTrue([x for x in log if 'cannot put power' in x], log)
                self.assertIn('rtl_sdr -d 0 -f 868130000 -s 250000 -g 19.7 -p 5 -', a.commands())
                a.ask('tool/stop', {})
                self.assertEqual(a.ask('start', {'band': '9', 'minutes': 2})[0], 200)
                a.scanning()
                self.assertFalse([c for c in a.commands() if 'CLASH' in c])

    def test_every_region_fits_in_what_the_dongle_hears(self):
        t = tools.TOOLS['sigfox']
        for label, (mhz, *bauds) in t.freqs:
            self.assertTrue(label.startswith(mhz + ' MHz'), label)
            self.assertTrue(any(lo <= float(mhz) <= hi for lo, hi in t.spots), label)
            self.assertTrue(set(bauds) <= {'100', '600'}, label)

    def test_what_it_shows(self):
        line = {'device': '0000ABCD', 'number': 7, 'mhz': 868.1, 'strength': 12, 'asks': True}
        self.assertEqual(tools.read_sigfox(json.dumps({**line, 'bit': 1})), 'Device 0000ABCD, number 7: One bit: 1, on 868.100 MHz, 12 dB')
        r = tools.sigfox_result(json.dumps({**line, 'data': ''}), '')
        self.assertEqual((r.cells[1].text, dict(r.details)['Asks for an answer']), ('Empty', 'Yes'))
        self.assertIsNone(tools.sigfox_result('Error: no dongle', ''))


if __name__ == '__main__':
    unittest.main()
