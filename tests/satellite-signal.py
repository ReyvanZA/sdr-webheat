"""For GitHub: does the real gr_satellites start with every choice of the page, and read a made-up packet? Without a dongle."""
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'sdr-scan'))
import tools  # noqa: E402

TEXT = b'Made-up packet for a test'


def packet():
    """An AX.25 packet as the satellites send it: bits with the scrambler of G3RUH."""
    def name(call, last):
        return bytes(ord(c) << 1 for c in call.ljust(6)) + bytes([0x60 | last])
    data = name('CQ', 0) + name('N0CALL', 1) + b'\x03\xf0' + TEXT
    check = 0xffff
    for byte in data:
        check ^= byte
        for _ in range(8):
            check = check >> 1 ^ (0x8408 if check & 1 else 0)
    data += (check ^ 0xffff).to_bytes(2, 'little')
    bits, ones = [], 0
    for bit in (byte >> i & 1 for byte in data for i in range(8)):
        bits.append(bit)
        ones = ones + 1 if bit else 0
        if ones == 5:
            bits.append(0)
            ones = 0
    flag = [0, 1, 1, 1, 1, 1, 1, 0]
    level, past, out = 0, 0, []
    for bit in flag * 60 + bits + flag * 6:
        level ^= 1 - bit
        sent = level ^ past >> 11 & 1 ^ past >> 16 & 1
        past = (past << 1 | sent) & 0x1ffff
        out.append(sent)
    return np.array(out)


def signal(rate, shift, speed=9600, swing=3000):
    """Three packets with noise, as rtl_fm gives them, and with the shift of a satellite that comes closer."""
    bits = packet()
    tone = bits[np.arange(int(len(bits) * rate / speed)) * speed // rate] * 2. - 1
    one = np.exp(2j * np.pi * np.cumsum(np.convolve(tone, np.ones(3) / 3, 'same') * swing) / rate)
    wave = np.concatenate([np.zeros(rate // 2), *[one, np.zeros(rate // 2)] * 3])
    wave = wave * np.exp(2j * np.pi * shift * np.arange(len(wave)) / rate)
    noise = np.random.default_rng(1).normal(size=(2, len(wave))) * .13
    wave = (wave + noise[0] + 1j * noise[1]) * 6000
    return np.stack([wave.real, wave.imag], 1).astype('<i2').tobytes()


def run(where, sound):
    tmp = Path(tempfile.mkdtemp())
    settings = {'gain': 'auto', 'ppm': '0', 'bias': 'off', 'room': 'wide'}
    c = tools.TOOLS['cubesats'].command(tools.Dongle(0, '1'), settings, where, tmp)[1]
    r = subprocess.run(c, input=sound, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
    return r.returncode, r.stdout.decode(errors='replace')


choices = dict(tools.CUBESATS)
for chosen in ('XW-3, 435.725 MHz', 'SONATE-2, 437.025 MHz', 'FRONTIERSAT, 436.15 MHz', 'GRBBeta, 436.785 MHz'):
    fits = 'AX.25 G3RUH' in choices[chosen][3]              # the others send in another way, and must stay silent
    for moved in (0, 7000):
        code, text = run(choices[chosen], signal(int(choices[chosen][2]), moved))
        seen = [tools.read_cubesat(x) for x in text.splitlines()].count('    info = ' + TEXT.decode())
        assert code == 0 and (seen == 3) == fits, (chosen, moved, code, seen, text[-2000:])
print('ok: gr_satellites reads a made-up packet, also when it is 7 kHz away')
for chosen, details in tools.CUBESATS:
    code, text = run(details, bytes(40000))
    assert code == 0 and 'rror' not in text and 'insufficient' not in text, (chosen, code, text[-2000:])
print('ok: gr_satellites starts with each of the %d choices' % len(tools.CUBESATS))
