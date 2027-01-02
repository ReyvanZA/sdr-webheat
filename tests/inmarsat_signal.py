"""Makes the signal of an Inmarsat-C satellite, with messages in it. Run it for the real programs: python3 tests/inmarsat_signal.py

The steps are those of stdc_decoder, the other way round. So this shows that the chain works, and not that a real satellite sends like this.
"""
import json
import os
import subprocess
import sys
import time

import numpy as np

ROWS = '0000011111101010110011011101101001001110001011110010100011000010'     # the sign at the start of each row


def checked(b):
    c0 = c1 = 0
    for x in [*b, 0, 0]:
        c0 += x
        c1 += c0
    return bytes([*b, (c0 - c1) & 255, (c1 - 2 * c0) & 255])


def part(half, kind, number, n, text, more=0, urgent=1, address=4):
    """One of the two halves of a part of a message to many ships. The top bit of each letter is a check bit."""
    letters = bytes(c | 0x80 * (c.bit_count() % 2 == 0) for c in text.encode())
    b = bytes([kind, more << 7 | urgent << 5 | 1, number >> 8, number & 255, n, 0]) + bytes(address) + letters
    return checked(bytes([half, len(b) + 2]) + b)


def mail(text):
    """A message to a single ship."""
    return checked(bytes([0xAA, len(text) + 5, 0x44, 1, 1]) + text.encode())


def frame(packets, n, satellite=1, channel=1):
    """The bits of 8.64 seconds."""
    board = checked(bytes([0x7D, 1, n >> 8, n & 255, 0, 0, channel << 5, satellite << 6 | 44, 0x60, 0, 0, 0]))
    d = np.frombuffer((board + b''.join(packets)).ljust(640, b'\0'), np.uint8)
    mixed, r = [], 0x80
    for _ in range(160):
        mixed += [255 * (r & 1)] * 4
        r = r >> 1 | ((r ^ r >> 2 ^ r >> 3 ^ r >> 4) & 1) << 7
    bits = np.unpackbits(d ^ np.array(mixed, np.uint8), bitorder='little')
    bits[-8:] = 0
    state, twice = 0, []
    for b in bits:
        state = (state << 1 | int(b)) & 127
        twice += [(state & 0x6d).bit_count() & 1, (state & 0x4f).bit_count() & 1]
    table, out = np.array(twice).reshape(160, 64).T, np.zeros((64, 162), int)
    for i in range(64):
        t = i * 23 % 64
        out[t, :2], out[t, 2:] = int(ROWS[t]), table[i]
    return out.ravel()


def noise(seconds, strength=55., seed=1):
    r, n = np.random.default_rng(seed), round(seconds * 48000)
    return strength * (r.normal(size=n) + 1j * r.normal(size=n))


def wave(bits, hz, db, drift=.3, clock=20e-6):
    """Samples with noise, as rtl_fm gives them. db: how strong one bit is. drift: Hz in a second. clock: how far the clock is off."""
    t = np.arange(-160, 161) / 40
    t[abs(abs(t) - .25) < 1e-9] += 1e-6
    x = np.zeros(len(bits) * 40)
    x[::40] = 2 * np.asarray(bits) - 1
    x = np.convolve(x, np.cos(2 * np.pi * t) / (1 - (4 * t) ** 2), 'same')
    x = np.interp(np.arange(0, len(x) - 1, 1 + clock), np.arange(len(x)), x)
    s = np.arange(len(x)) / 48000
    loud = np.sqrt(2 * 55 ** 2 * 10 ** (db / 10) / 40 / np.mean(x ** 2))
    return loud * x * np.exp(2j * np.pi * (hz * s + drift * s * s / 2) + 1j) + noise(len(x) / 48000)[:len(x)]


def raw(x):
    return np.stack([x.real, x.imag], 1).round().clip(-32768, 32767).astype('<i2').tobytes()


def check_ports():
    """Other computers must not be able to send anything to stdcdec."""
    sys.path.insert(0, 'sdr-scan')
    import inmarsat
    d = inmarsat.Decoder()
    d.start()
    time.sleep(.5)
    there = {x.split()[1] for x in open('/proc/net/udp')}
    d.end()
    for p in d.ports:
        assert '0100007F:%04X' % p in there and '00000000:%04X' % p not in there, 'only this computer may reach stdcdec'


def main():
    """With the real stdc_decoder and stdc_parser."""
    first, second = 0xB1, 0xB2
    fill = np.random.default_rng(5).integers(0, 2, 8000)
    frames = [[part(first, 0x31, 7, 1, 'SECURITE\r\nTEST REGION\r\n', 1), part(second, 0x31, 7, 1, 'GALE WARNING ' * 9, 1)], [mail('PRIVATE MAIL')],
              [part(first, 2, 8, 1, 'FLEETNET ', address=5), part(second, 2, 8, 1, 'PAID NEWS', address=5)], [part(first, 0x31, 7, 2, 'WIND 8 '), part(second, 0x31, 7, 2, 'OR 9. END')]]
    x = wave(np.concatenate([fill[:2400], *(frame(f, 2000 + i) for i, f in enumerate(frames)), fill]), -6100, 8)
    p = subprocess.Popen([sys.executable, 'sdr-scan/inmarsat.py'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env={**os.environ, 'PYTHONUNBUFFERED': '1'})
    data = raw(x)
    for i in range(0, len(data), 96000):          # ten times as fast as on the air
        p.stdin.write(data[i:i + 96000])
        p.stdin.flush()
        time.sleep(.05)
    out = [json.loads(x) for x in p.communicate(timeout=30)[0].decode().splitlines()]
    print(*out, sep='\n')
    assert {'state': 'reading', 'satellite': 1, 'channel': 1} in out
    assert [(m['number'], m['whole'], m['text']) for m in out if 'text' in m] == [(7, True, 'SECURITE\nTEST REGION\n' + 'GALE WARNING ' * 9 + 'WIND 8 OR 9. END')]


if __name__ == '__main__':
    check_ports()
    main()
