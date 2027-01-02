"""Reads the safety messages for ships (Inmarsat-C) and prints a line of JSON for each. tools.py starts it, with the signal from rtl_fm.

This finds the signal and turns it into bits. stdcdec makes messages of those: stdc_decoder and then stdc_parser. Its own stdc_demod is not
used, because that one only finds a signal when you know the frequency to about 50 Hz. At 1.5 GHz, most dongles are off by more than 1000.

Only messages to all ships are shown. The same kind of signal also carries mail for single ships. That is not ours to read, so it is dropped here.
"""
import json
import re
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from typing import IO, Any

import numpy as np

RATE, PER = 48000, 40                   # samples in a second, and in one bit
BLOCK = RATE // 2
SEARCH = RATE * 2                       # samples to look for the signal in
AWAY = 11000                            # Hz. How far off the signal may be. Squared, that is twice as much, and it must fit in RATE
CLEAR = 7.0                             # how far the signal must stand out. Noise alone gives up to 5
PACK = 5000                             # bits at a time, as stdc_decoder wants them
WAIT = 300                              # seconds after the last part, until a message shows without its end
KEEP = 12 * 3600                        # seconds that a message is remembered, to know its repeats and to fill in what was missing
TO_ALL = {0x00, 0x04, 0x11, 0x13, 0x14, 0x24, 0x31, 0x34, 0x44, 0x73}      # the kinds of message that are for every ship. Not FleetNET: that is for who pays for it. Not 0x23 either: it may be for one receiver
FIRST, SECOND, BOARD = 0xB1, 0xB2, 0x7D  # packets: the two halves of a part of a message, and what the satellite tells about itself
ROOM = 400                              # letters in one line for the output of the app, which cuts at 500. The heading goes before it
Part = tuple[int, int]                  # number, and which half


def tell(**what: object) -> None:
    print(json.dumps(what), flush=True)


def shape() -> Any:
    """The form in which a bit is sent (root raised cosine, as wide as it can be), to filter with."""
    t = np.arange(-4 * PER, 4 * PER + 1) / PER
    t[abs(abs(t) - .25) < 1e-9] += 1e-6       # there the formula divides by zero
    h = np.cos(2 * np.pi * t) / (1 - (4 * t) ** 2)
    return h / np.sum(h)


def line(p: Any, k: int) -> bool:
    """Is there a steady tone at k? That comes from a dongle or a computer. This signal has none."""
    return bool(p[k - 2:k + 3].max() > 8 * np.median(p.take(range(k - 300, k + 300), mode='wrap')))


def find(x: Any) -> float | None:
    """Hz from the middle, or None. Squared, this kind of signal becomes a tone at twice its frequency."""
    w = np.hanning(len(x))
    p, plain = abs(np.fft.fft(x * x * w)), np.fft.fftshift(abs(np.fft.fft(x * w)))
    hz = np.fft.fftfreq(len(x), 1 / RATE)
    p[abs(hz) > 2 * AWAY] = 0
    least = CLEAR * float(np.median(p[p > 0])) if p.any() else 0
    for _ in range(5):
        k = int(p.argmax())
        if p[k] <= least:
            return None
        if not line(plain, round(hz[k] / 2 * len(x) / RATE) + len(x) // 2):
            return float(hz[k] / 2)
        p[max(0, k - 20):k + 21] = 0
    return None


class Bits:
    """Follows a signal and gives its bits. They can all be the wrong way round: stdc_decoder sees that."""

    def __init__(self, hz: float):
        self.hz, self.shape = hz, shape()
        self.turn = 0.0                 # of the signal, in radians, at the start of the next block
        self.left = np.zeros(len(self.shape) - 1, complex)
        self.lean = 0.0                 # what the phase was off at the end of the last block
        self.at = 0.0                   # the sample in the next block with the next bit
        self.snr = 0.0                  # dB, for one bit
        self.bad = self.good = 0        # blocks in a row

    def __call__(self, x: Any) -> Any:
        n = np.arange(len(x))
        step = 2 * np.pi * self.hz / RATE
        x = np.concatenate([self.left, x * np.exp(-1j * (self.turn + step * n))])
        self.left, self.turn = x[len(n):], (self.turn + step * len(n)) % (2 * np.pi)
        y = np.convolve(x, self.shape, 'valid')
        y = y * np.exp(-1j * self.phase(y, n))
        # when the signal is strongest: in the middle of a bit
        middle = float(np.angle(np.sum(abs(y) ** 2 * np.exp(-2j * np.pi * n / PER)))) * -PER / (2 * np.pi)
        self.at += (middle - self.at + PER / 2) % PER - PER / 2
        where = np.arange(self.at, len(n), PER)
        self.at = float(where[-1]) + PER - len(n)
        out = y[np.clip(np.round(where).astype(int), 0, len(n) - 1)]
        self.judge(out)
        return (out.real > 0).astype(np.uint8)

    def phase(self, y: Any, n: Any) -> Any:
        """How far the signal is turned at each sample. It also corrects the frequency for the next block."""
        parts = (y * y).reshape(10, -1).sum(axis=1)
        middles = (np.arange(10) + .5) * len(n) / 10
        angles = np.unwrap(np.concatenate([[2 * self.lean], np.angle(parts)]))[1:] / 2
        bend, slope, start = np.polyfit(middles, angles, 2)
        self.lean = float(start + (slope + bend * len(n)) * len(n))
        self.hz += float(slope + 2 * bend * len(n)) * RATE / (2 * np.pi)
        return start + (slope + bend * n) * n

    def judge(self, out: Any) -> None:
        noise = float(np.mean(out.imag ** 2)) + 1e-12
        now = 10 * np.log10(max(float(np.mean(out.real ** 2)) - noise, 1e-12) / (2 * noise))
        self.bad, self.good = (self.bad + 1, 0) if now < 0 else (0, self.good + 1)
        if self.good:
            self.snr += (now - self.snr) * max(.2, 1 / self.good)


def clean(text: str) -> str:
    """stdc_parser writes the end of a line as two."""
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(x.rstrip() for x in text.replace('\n\n', '\n').split('\n'))).strip()


@dataclass
class Message:
    urgent: int
    heard: float = 0                    # when its last part came
    end: int = 0                        # the number of its last part, 0 = not heard yet
    shown: int = 0                      # how many parts it had when it was shown
    parts: dict[Part, str] = field(default_factory=dict)


class Messages:
    """Puts the parts of each message together. They come between those of other messages. Every message comes more than once: a repeat
    fills in what was missing, and shows only when it did."""

    def __init__(self) -> None:
        self.all: dict[tuple[int, int], Message] = {}      # by number and kind

    def add(self, d: dict[str, Any], now: float) -> dict[str, Any] | None:
        """A packet of stdc_parser. Gives the message when this was its end, or the part that was missing."""
        v = d['packetVars']
        kind, half, n = int(v['messageType']), d['packetDescriptor'], int(v['packetNo'])
        if kind not in TO_ALL:
            return None
        who = int(v['messageId']), kind
        text = d['payload']['data'] if d['payload']['presentation'] == 0 else ''
        m = self.all.get(who)
        if not m or m.parts.get((n, half), text) != text:       # the numbers start again after a while
            m = self.all[who] = Message(int(v['priority']))
        m.parts[n, half], m.heard = text, now
        last = half == SECOND and v['continuation'] == '0'
        m.end = n if last else m.end
        return self.news(who, m) if last or m.end and len(m.parts) == 2 * m.end else None

    def news(self, who: tuple[int, int], m: Message) -> dict[str, Any] | None:
        want = [(n, h) for n in range(1, (m.end or max(m.parts)[0]) + 1) for h in (FIRST, SECOND)]
        text, whole = clean(''.join(m.parts.get(p, '\0') for p in want) + '\0' * (not m.end)), bool(m.end) and all(p in m.parts for p in want)
        if len(m.parts) <= m.shown or not text.strip('\0'):
            return None
        m.shown = len(m.parts)
        return {'kind': who[1], 'number': who[0], 'urgent': m.urgent, 'whole': whole, 'text': re.sub('\0+', ' [...] ', text).strip()}

    def late(self, now: float) -> list[dict[str, Any]]:
        """Messages of which the end never came."""
        self.all = {w: m for w, m in self.all.items() if now - m.heard < KEEP}
        return [x for x in [self.news(w, m) for w, m in self.all.items() if not m.end and now - m.heard > WAIT] if x]


def pieces(text: str) -> list[str]:
    """A long message in parts that fit in the output. It breaks between lines if it can, or else between words."""
    out = []
    while len(text) > ROOM:
        cut = max(text.rfind('\n', 1, ROOM), 0) or max(text.rfind(' ', 1, ROOM), 0) or ROOM
        out.append(text[:cut])
        text = text[cut:].lstrip('\n')
    return [*out, text]


def show(m: dict[str, Any]) -> None:
    first, *more = pieces(m['text'])
    tell(**{**m, 'text': first})
    for x in more:
        tell(more=x)


class Decoder:
    """stdc_decoder and stdc_parser. They talk over ports that only this computer can reach."""

    def __init__(self) -> None:
        self.out, self.back = (socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for _ in range(2))
        for s in (self.out, self.back):
            s.bind(('127.0.0.1', 0))
        self.back.setblocking(False)
        self.ports: list[int] = []
        self.programs: list[subprocess.Popen[bytes]] = []
        self.bits = np.zeros(0, np.uint8)

    def start(self) -> None:
        """Also again, when one of them broke on a damaged message."""
        if self.programs and all(p.poll() is None for p in self.programs):
            return
        self.end()
        free = [socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for _ in range(2)]
        for s in free:
            s.bind(('127.0.0.1', 0))
        self.ports = [s.getsockname()[1] for s in free]
        for s in free:
            s.close()
        to = [str(x) for x in (*self.ports, self.back.getsockname()[1])]
        self.programs = [subprocess.Popen(c, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for c in (
            ['stdc_decoder', '--in-udp', to[0], '--out-udp', '127.0.0.1', to[1]],
            ['stdc_parser', '--print-all-packets', '--in-udp', to[1], '--out-udp', '127.0.0.1', to[2]])]

    def end(self) -> None:
        for p in self.programs:
            p.kill()
            p.wait()

    def send(self, bits: Any) -> None:
        self.bits = np.concatenate([self.bits, bits])
        while len(self.bits) >= PACK:
            self.out.sendto(self.bits[:PACK].tobytes(), ('127.0.0.1', self.ports[0]))
            self.bits = self.bits[PACK:]

    def packets(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        while True:
            try:
                d = json.loads(self.back.recv(65536))
            except BlockingIOError:
                return out
            except ValueError:
                continue
            if d.get('packetDescriptor') in (FIRST, SECOND, BOARD):
                out.append(d)


class Receiver:
    def __init__(self, decoder: Decoder) -> None:
        self.decoder, self.messages = decoder, Messages()
        self.signal: Bits | None = None
        self.heard = np.zeros(0, complex)
        self.tries = 0
        self.told = 0.0                 # the strength that was told last
        self.place = ''                 # which satellite, and which kind of channel

    def hear(self, x: Any) -> None:
        if self.signal:
            self.follow(self.signal, x)
            return
        self.heard = np.concatenate([self.heard, x])
        if len(self.heard) < SEARCH:
            return
        hz, self.tries = find(self.heard), self.tries + 1
        if hz is not None:
            self.signal, self.told = Bits(hz), 0.0
            for i in range(0, len(self.heard), BLOCK):
                self.follow(self.signal, self.heard[i:i + BLOCK])
        self.heard = self.heard[:0]
        if self.tries == 10 and not self.signal:
            tell(state='none')

    def follow(self, s: Bits, x: Any) -> None:
        self.decoder.send(s(x))
        if s.bad >= 6 or abs(s.hz) > AWAY + 1000:        # 3 seconds of noise
            if self.told:
                tell(state='lost')
            self.signal, self.place = None, ''
        elif s.good >= 6 and (not self.told or abs(s.snr - self.told) >= 3):
            self.told, self.tries = s.snr, 0
            tell(state='signal', db=round(s.snr))

    def read(self, now: float) -> None:
        for d in self.decoder.packets():
            if d['packetDescriptor'] != BOARD:
                m = self.messages.add(d, now)
                if m:
                    show(m)
            elif self.signal and self.place != (place := d['packetVars']['sat'] + d['packetVars']['channelType']):
                self.place = place
                tell(state='reading', satellite=int(place[0]), channel=int(place[1]))
        for m in self.messages.late(now):
            show(m)


def main(source: IO[bytes]) -> None:
    """source: pairs of whole numbers of 16 bits, RATE a second."""
    decoder = Decoder()
    receiver = Receiver(decoder)
    try:
        while len(raw := source.read(BLOCK * 4)) == BLOCK * 4:
            decoder.start()
            x = np.frombuffer(raw, '<i2').astype(float)
            receiver.hear(x[::2] + 1j * x[1::2])
            receiver.read(time.time())
    finally:
        decoder.end()


if __name__ == '__main__':
    main(sys.stdin.buffer)
