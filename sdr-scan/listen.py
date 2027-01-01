"""The voice scanner: goes across a range, stops where someone talks, and goes on when they are done.

A dongle hears about 2 MHz at once, so each step checks all channels in it together. That is why this does not use rtl_fm, which
listens to one channel at a time. It prints one line of JSON for everything that happens, and for each piece of sound:
16-bit samples, 16,000 in a second. On its input it takes lines with a word and a number:
hold, next, skip and back with a frequency in MHz, squelch with a number of dB, clean with 0 to 2, and go without a number.
"""
import base64
import ctypes
import json
import math
import os
import queue
import signal
import sys
import threading
import time
from collections import deque
from typing import Any, Iterable, NamedTuple, Protocol

os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')      # for numpy. More would only keep the computer busy

import numpy as np  # noqa: E402

from shortwave import Stick  # noqa: E402

RATE, SOUND = 2_048_000, 16_000     # samples in a second, of the dongle and of the sound
BINS = 2048                         # parts of a spectrum: 1 kHz each
USED = 1_600_000                    # Hz. At the edges of what it hears at once, the dongle is deaf
CHUNK = 16384                       # bytes in one delivery: 4 ms
STALE, LOOK, BLOCK = 2, 4, 8       # deliveries: still from the previous frequency, for one look at the channels, and for one piece of sound
PIECE = BLOCK * CHUNK / 2 / RATE    # seconds of one piece: 32 ms
NARROW = 64                         # the first filter keeps one in so many samples
WIDE = 100                          # kHz on each side. A signal that fills most of this is no voice channel, but something such as digital radio
BESIDE = 10 ** 1.8                  # 18 dB. So much stronger, a signal reaches into the channels next to it: what is heard there is its edge
FADE = 10 ** -.4                    # a voice that is there may get so much weaker before it counts as gone
SOON, LATER = 2., 4.                # seconds of signal without a voice after which it goes on: when nobody has talked yet, and later
FORGET, AGAIN = 10, 300.            # a channel without a voice is left alone until it was silent in so many looks, or for so many seconds
# speech is loud and soft in turns, in each of these parts of the sound (Hz). Measured in simulated radio, as the mean of MEAN pieces: people
# who talk give 4 to 35 dB between loud and soft when the signal is 14 dB or more above the noise. Steady signals and data: 1.5 to 3.3
TONES, MEAN, LIVELY = (300, 800, 1400, 2200, 3400), 4, 3.5
SHORT, SURE = .4, 1.2               # seconds. A call between these, such as "Roger", is too short to tell if it is speech, so it counts as one


# a voice also has a tone. This is how much the sound repeats itself between 70 and 400 times a second, from 0 to 1. In simulated radio, noise
# stays below .5, also when its strength wanders or it crackles. Of people who talk, 3 in 100 pieces or more are above it. A hum always is
PITCH, TWICE, HUM = .5, 2, .9
REST = 60.                          # seconds that a channel is left alone after Next, when it does not go silent before that


class Mode(NamedTuple):
    am: bool
    half: float                     # Hz on each side of the middle that belong to the channel
    swing: float                    # Hz. How far an FM signal goes at its loudest


MODES = {'am': Mode(True, 4200, 1), 'fm': Mode(False, 6250, 2500), 'wfm': Mode(False, 8500, 5000)}


class Radio(Protocol):
    def tune(self, hz: int) -> None: ...
    def fresh(self) -> None: ...
    def read(self, chunks: int) -> bytes: ...


class Live(Stick):
    """The real dongle. It never stops delivering, so that the sound has no gaps."""

    def __init__(self, index: int, gain: str, ppm: int, bias: bool):
        super().__init__(index, ppm, bias, direct=0, rate=RATE)
        self.chunks: queue.Queue[bytes] = queue.Queue(256)        # about a second
        try:
            self.set_gain(gain)
        except OSError:
            self.close()
            raise
        self.take = ctypes.CFUNCTYPE(None, ctypes.POINTER(ctypes.c_ubyte), ctypes.c_uint32, ctypes.c_void_p)(self.got)
        self.worker = threading.Thread(target=lambda: self.lib.rtlsdr_read_async(self.dev, self.take, None, 32, CHUNK), daemon=True)
        self.worker.start()

    def set_gain(self, gain: str) -> None:
        self.ask('set_tuner_gain_mode', self.dev, int(gain != 'auto'))
        if gain == 'auto':
            return
        count = max(0, self.lib.rtlsdr_get_tuner_gains(self.dev, None))
        known = (ctypes.c_int * count)()
        self.lib.rtlsdr_get_tuner_gains(self.dev, known)
        want = round(float(gain) * 10)
        self.ask('set_tuner_gain', self.dev, min(known, key=lambda g: abs(g - want), default=want))

    def got(self, data: Any, size: int, _: Any) -> None:
        try:
            self.chunks.put_nowait(ctypes.string_at(data, size))
        except queue.Full:                       # the computer cannot keep up: better a gap than a delay that grows
            pass

    def fresh(self) -> None:
        """Forgets what was heard before now."""
        while not self.chunks.empty():
            self.chunks.get_nowait()
        self.read(STALE)

    def read(self, chunks: int) -> bytes:
        try:
            return b''.join(self.chunks.get(timeout=3) for _ in range(chunks))
        except queue.Empty:
            raise OSError('The dongle sends nothing any more. Is it still plugged in?') from None

    def close(self) -> None:
        if hasattr(self, 'worker'):
            self.lib.rtlsdr_cancel_async(self.dev)
            self.worker.join(3)
        super().close()


def samples(raw: bytes) -> Any:
    return (np.frombuffer(raw, np.uint8).astype(np.float32) - 127.5).view(np.complex64)


def spectrum(x: Any) -> Any:
    """The strength of each kHz, from low to high."""
    window = np.hanning(BINS + 1)[:-1].astype(np.float32)
    p = (np.abs(np.fft.fft((x - x.mean()).reshape(-1, BINS) * window, axis=1)) ** 2).mean(0)
    p = np.fft.fftshift(p)
    p[BINS // 2 - 1:BINS // 2 + 2] = np.median(p)         # the dongle hears itself in the middle
    return p


def hill(width: int) -> Any:
    k = np.hanning(width + 2)[1:-1]
    return k / k.sum()


class Plan:
    """The channels of a range, and where to tune to hear them all."""

    def __init__(self, lo: float, hi: float, step: float, mode: Mode):
        self.lo, self.hi, self.step, self.mode = lo, hi, step, mode
        n = max(1, math.ceil((hi - lo) / USED))
        # between two channels, because the dongle hears itself in the middle
        self.middles = [round(lo + (round((i + .5) * (hi - lo) / n / step - .5) + .5) * step) for i in range(n)]
        self.kernel = hill(round(mode.half / 1000) * 2 + 1)
        self.near = max(4, round(mode.half * 1.5 / 1000))

    def channel(self, hz: float) -> float:
        return self.lo + round((hz - self.lo) / self.step) * self.step

    def busy(self, middle: int, p: Any, least: float) -> dict[float, tuple[float, float]]:
        """The channels with a signal: how much it is above the noise, and the exact place. least: how much it must be."""
        level = np.convolve(p, self.kernel, 'same') / np.median(p)
        out: dict[float, tuple[float, float]] = {}
        at: list[int] = []
        for i in sorted(np.flatnonzero(level > least), key=lambda i: -level[i]):
            hz = middle + (int(i) - BINS // 2) * RATE / BINS
            if all(abs(i - j) > self.near for j in at) and self.lo - self.step / 2 <= hz <= self.hi + self.step / 2 and abs(hz - middle) <= USED / 2 + self.step:
                at.append(int(i))
                edge = any(abs(i - j) <= 2 * self.near and level[j] > BESIDE * level[i] for j in at)
                if edge or level[i] < 4 * np.median(level[max(0, i - WIDE):i + WIDE + 1]):
                    continue
                name = self.channel(hz)
                out.setdefault(name, (float(level[i]), hz if self.mode.am else name))
        return out

    def level(self, middle: int, hz: float, p: Any) -> float:
        """How much one channel is above the noise now."""
        i, n = round((hz - middle) * BINS / RATE) + BINS // 2, len(self.kernel) // 2
        # an FM voice moves around in its channel, and a dongle can be off by a bit
        return max(float(np.dot(p[j - n:j + n + 1], self.kernel)) for j in (i - 1, i, i + 1)) / float(np.median(p))


class Filter:
    """Keeps the end of a piece for the next one, so that the sound has no seams."""

    def __init__(self, taps: Any):
        self.taps, self.rest = taps, np.zeros(len(taps) - 1, np.complex64)

    def __call__(self, x: Any) -> Any:
        x = np.concatenate([self.rest, x])
        self.rest = x[len(x) - len(self.taps) + 1:]
        return np.convolve(x, self.taps, 'valid')


def low(cut: float, rate: float, size: int) -> Any:
    n = np.arange(size) - (size - 1) / 2
    h = np.sinc(2 * cut / rate * n) * np.hamming(size)
    return h / h.sum()


class Voice:
    """Makes sound of one channel."""

    def __init__(self, offset: float, mode: Mode):
        self.mode, rate = mode, RATE / NARROW
        taps = low(12000, RATE, 6 * NARROW) * np.exp(-2j * np.pi * offset / RATE * np.arange(6 * NARROW))
        self.first = taps.reshape(6, NARROW).T.astype(np.complex64)       # one column for each row of samples
        self.rest = np.zeros((5, NARROW), np.complex64)
        self.turn, self.at = -2 * math.pi * offset * NARROW / RATE, 0
        self.channel = Filter(low(mode.half, rate, 129).astype(np.complex64))
        self.speech = Filter((low(3400, rate, 257) - low(300, rate, 257)).astype(np.float32))
        self.last, self.carrier = np.complex64(1), 0.

    def __call__(self, x: Any) -> Any:
        """-1 to 1."""
        rows = np.concatenate([self.rest, x.reshape(-1, NARROW)])
        self.rest = rows[-5:]
        parts = rows @ self.first
        n = len(rows) - 5
        z = sum(parts[k:k + n, k] for k in range(6))
        z = self.channel(z * np.exp(1j * ((self.turn * (self.at + np.arange(n))) % (2 * math.pi))).astype(np.complex64))
        self.at += n
        if self.mode.am:
            a = np.abs(z)
            level, was = float(a.mean()), self.carrier
            begins = 0 < 2 * was < level                       # a call after silence. Against the old level, it would be a loud bang
            self.carrier = .8 * was + .2 * level if was and not begins else level
            wave = np.zeros(n) if begins else a / (self.carrier + 1e-9) - 1
        else:
            before = np.concatenate([[self.last], z[:-1]])
            self.last = z[-1]
            wave = np.angle(z * before.conj()) / (2 * math.pi) * RATE / NARROW / self.mode.swing
        return self.speech(wave).real[::2]


LONG = 2 * BLOCK * CHUNK // 2 // NARROW // 2        # samples of sound in two pieces
HANN = np.hanning(LONG)
HANN_ECHO = np.fft.irfft(np.abs(np.fft.rfft(HANN, 2 * LONG)) ** 2)


def pitch(sound: Any) -> float:
    """How much two pieces of sound have a tone, as a voice has."""
    power = np.abs(np.fft.rfft(sound * HANN, 2 * LONG)) ** 2
    hz = np.arange(len(power)) * SOUND / 2 / LONG
    echo = np.fft.irfft(np.where((hz > 250) & (hz < 1500), power, 0))
    at = slice(SOUND // 400, SOUND // 70)
    return float((echo[at] / HANN_ECHO[at]).max() * HANN_ECHO[0] / (echo[0] + 1e-9))


class Ear:
    """Tells speech from noise and data. Speech is loud and soft in turns, and has a tone in between."""

    def __init__(self) -> None:
        self.levels: deque[Any] = deque(maxlen=round(2 / PIECE))
        self.tones: deque[bool] = deque(maxlen=round(2 / PIECE))
        self.before = np.zeros(LONG // 2)

    def __call__(self, sound: Any) -> bool:
        power = np.abs(np.fft.rfft(sound * np.hanning(len(sound)))) ** 2
        at = [round(hz * len(sound) / SOUND) for hz in TONES]
        self.levels.append([float(power[a:b].mean()) for a, b in zip(at, at[1:])])
        self.tones.append(pitch(np.concatenate([self.before, sound])) > PITCH)
        self.before = sound
        if len(self.levels) < SURE / PIECE or not TWICE <= sum(self.tones) <= HUM * len(self.tones):
            return False
        rows = np.array(self.levels)
        level = 10 * np.log10(sum(rows[i:len(rows) - MEAN + 1 + i] for i in range(MEAN)) + 1e-9)
        soft, loud = np.percentile(level, (10, 90), axis=0)
        return bool((loud - soft).max() > LIVELY)


def mhz(hz: float) -> float:
    """The name of a channel on the page."""
    return round(hz / 1e6, 5)


class Clean:
    """Makes the hiss behind a voice softer. What is left in the softest moments of the last second and a half is the hiss."""
    HOP = BLOCK * CHUNK // 2 // NARROW // 4                    # half of a piece. The sound comes out this much later
    KEEP = (1., .35, .1)                                       # how much of the hiss stays: off, light and strong
    WINDOW = np.sin(np.pi * (np.arange(2 * HOP) + .5) / 2 / HOP)

    def __init__(self) -> None:
        self.rest, self.tail = np.zeros(self.HOP), np.zeros(self.HOP)
        self.smooth: Any = None
        self.softest: deque[Any] = deque(maxlen=round(1.5 / PIECE * 2))
        self.voice = np.zeros(self.HOP + 1)                    # how strong the voice was in the part before, against the hiss

    def __call__(self, sound: Any, much: int) -> Any:
        out = []
        for part in sound.reshape(-1, self.HOP):
            spec = np.fft.rfft(np.concatenate([self.rest, part]) * self.WINDOW)
            self.rest = part
            whole = np.fft.irfft(spec * self.gain(np.abs(spec) ** 2, self.KEEP[much])) * self.WINDOW
            out.append(self.tail + whole[:self.HOP])
            self.tail = whole[self.HOP:]
        return np.concatenate(out)

    def gain(self, power: Any, keep: float) -> Any:
        self.smooth = power if self.smooth is None else .8 * self.smooth + .2 * power
        self.softest.append(self.smooth)
        ratio = power / (2 * np.min(self.softest, axis=0) + 1e-9)            # 2: the softest moment of a hiss is about half of its mean
        likely = .96 * self.voice + .04 * np.maximum(ratio - 1, 0)           # slowly, or the hiss would sound like bells
        gain = np.maximum(likely / (1 + likely), keep)
        self.voice = (likely / (1 + likely)) ** 2 * ratio
        return gain


def tell(**what: object) -> None:
    print(json.dumps(what), flush=True)


class Stay:
    """One stop on a channel."""

    def __init__(self, name: float, hz: float, middle: int, mode: Mode):
        self.name, self.hz, self.middle = name, hz, middle
        self.voice, self.ear = Voice(hz - middle, mode), Ear()
        self.met = False                                       # was there a signal at all
        self.talked = self.quiet = self.without = 0.          # seconds: with a signal, without one, and with one that is no voice
        self.heard = self.on = self.open = False              # open: you hear it
        self.pause = 0.                                        # seconds of silence, also when a new call counts from the start
        self.clean = Clean()
        self.kept: list[Any] = []                              # the sound of before that

    def hear(self, on: bool, x: Any) -> Any:
        """The sound of a piece, or None when nobody sends."""
        self.on, sound = on, self.voice(x)                     # also in silence, so that the filters go on
        if not on:
            self.quiet, self.pause = self.quiet + PIECE, self.pause + PIECE
            return None
        if self.met and self.pause > .25:                      # the first moment of a call has a click, or noise from before it
            sound = np.zeros(len(sound))
            self.clean.rest, self.clean.tail = np.zeros(Clean.HOP), np.zeros(Clean.HOP)     # the end of the call before it
        self.pause = 0.
        self.met, self.quiet, self.talked = True, 0., self.talked + PIECE
        if self.ear(sound):
            self.heard, self.without = True, 0.
        else:
            self.without += PIECE
        return sound

    def state(self) -> str:
        return 'check' if not self.open else 'on' if self.on else 'quiet'

    def again(self) -> None:
        """On a locked frequency: one call ended, and the next one counts from the start."""
        self.ear, self.heard = Ear(), False
        self.talked = self.quiet = self.without = 0.

    def short(self) -> bool:
        return not self.heard and SHORT <= self.talked < SURE

    def over(self, wait: float) -> str:
        """Why it can go on, or nothing."""
        if self.quiet >= (wait if self.heard or self.short() else min(wait, .25)):
            return 'end'
        return 'no voice' if self.without >= (LATER if self.heard else SOON) else ''


class Scan:
    def __init__(self, radio: Radio, plan: Plan, least: float, wait: float, words: 'queue.Queue[str]', every: bool = False, left: Iterable[float] = (), clean: int = 0):
        self.radio, self.plan, self.least, self.wait, self.words = radio, plan, 10 ** (least / 10), wait, words
        self.clean = clean                                     # noise reduction: a place in Clean.KEEP
        self.every = every                                     # play each signal, also before there is a voice
        self.voices: set[float] = set()                        # channels where someone talked: you hear the next call from the start
        self.hold = False
        self.last: Stay | None = None
        self.left = set(left)                                  # the MHz of channels that someone skipped
        self.dull: dict[float, tuple[float, int]] = {}         # channels without a voice: since when, and in how many looks it was silent since
        self.visits: dict[float, float] = {}
        self.stops: dict[float, Stay] = {}                     # the last stop on each channel
        self.told = 0.

    def status(self, now: float, **what: object) -> None:
        self.told = now
        tell(hold=self.hold, last=self.last and mhz(self.last.name), **what)

    def obey(self, here: Stay | None) -> bool:
        """What someone pressed. True: leave this channel."""
        leave = False
        while not self.words.empty():
            word, _, number = self.words.get_nowait().partition(' ')
            self.told = 0.
            if word == 'squelch':
                self.least = 10 ** (float(number) / 10)
            elif word == 'clean':
                self.clean = int(number)
            elif word == 'back':
                self.left.discard(float(number))
                self.dull = {k: v for k, v in self.dull.items() if mhz(k) != float(number)}
            elif word == 'go':
                if self.hold and self.last:
                    tell(free=mhz(self.last.name))
                self.hold = False
            else:
                leave = self.press(word, float(number), here) or leave
        return leave

    def press(self, word: str, number: float, here: Stay | None) -> bool:
        """Hold, next or skip, for the channel that the page showed. By now, the scanner can be on another one. True: leave this channel."""
        stop = next((s for s in self.stops.values() if mhz(s.name) == number), None)
        if word == 'skip':
            self.left.add(number)
        if not stop:
            return False
        if word == 'hold':
            self.last, self.hold = stop, True
            tell(lock=number)
            return here is not None and here is not stop
        self.hold = self.hold and self.last is not stop
        if word == 'next':
            self.dull[stop.name] = time.monotonic() - AGAIN + REST, 0
            self.voices.discard(stop.name)
        tell(**{word: number})
        return here is stop

    def worth(self, name: float, now: float) -> bool:
        if name in self.dull and now - self.dull[name][0] > AGAIN:
            del self.dull[name]
        return mhz(name) not in self.left and name not in self.dull

    def forget(self, middle: int, found: dict[float, tuple[float, float]]) -> None:
        """A channel without a voice that went silent can get one the next time."""
        for name, (since, silent) in list(self.dull.items()):
            if name in found:
                self.dull[name] = since, 0
            elif abs(name - middle) < USED / 2:
                self.dull[name] = since, silent + 1
                if silent + 1 >= FORGET:
                    del self.dull[name]

    def look(self, middle: int) -> Stay | None:
        """Is there a signal in this part? The one that it heard longest ago goes first."""
        self.radio.tune(middle)
        self.radio.fresh()
        found = self.plan.busy(middle, spectrum(samples(self.radio.read(LOOK))), self.least)
        now = time.monotonic()
        self.forget(middle, found)
        good = [x for x in found if self.worth(x, now)]
        if not good:
            return None
        name = min(good, key=lambda x: (self.visits.get(x, 0.), -found[x][0]))
        self.visits[name] = now
        return Stay(name, found[name][1], middle, self.plan.mode)

    def play(self, here: Stay, sound: Any) -> None:
        """Keeps the sound until there is a voice. Most signals are none, and would only be noise."""
        here.kept.append(here.clean(sound, self.clean))
        if here.open:
            tell(sound=base64.b64encode((np.clip(np.concatenate(here.kept) * .7, -1, 1) * 32767).astype('<i2').tobytes()).decode())
            here.kept.clear()

    def note(self, here: Stay, why: str) -> None:
        """What the log says about a stop."""
        if why == 'no voice':
            self.dull[here.name] = time.monotonic(), 0
            self.voices.discard(here.name)
            tell(dull=mhz(here.name), had=here.heard)
        if here.short():
            tell(short=mhz(here.name))
        if here.heard:
            tell(heard=mhz(here.name), seconds=round(here.talked, 1))

    def listen(self, here: Stay) -> None:
        """Until the voice is gone, or until someone says go."""
        self.told, was, why = 0., '', ''
        self.stops[here.name] = here
        while not self.obey(here):
            x = samples(self.radio.read(BLOCK))
            level = self.plan.level(here.middle, here.hz, spectrum(x))
            db, had = round(10 * math.log10(level + 1e-9)), here.heard
            sound = here.hear(level > self.least * (FADE if here.on or not here.met else 1), x)
            if here.heard and not had:
                self.voices.add(here.name)
                tell(voice=mhz(here.name), db=db)
            if self.every or self.hold or here.name in self.voices:
                here.open, self.last = True, here
            now = time.monotonic()
            if was != here.state() or now - self.told > .5:
                was = here.state()
                self.status(now, state=was, mhz=mhz(here.name), db=db)
            if sound is not None:
                self.play(here, sound)
            why = here.over(self.wait)
            if why and not self.hold:
                break
            if why == 'end':
                self.note(here, why)
                here.again()
            why = ''                                           # what ends it now is a button
        self.note(here, why)

    def round(self) -> None:
        """Once across the range."""
        for middle in self.plan.middles:
            self.obey(None)
            now = time.monotonic()
            if now - self.told > .5:
                self.status(now, state='scan')
            here = None
            if self.hold and self.last:                        # someone pressed Hold just after it ended
                last = self.last
                here = Stay(last.name, last.hz, last.middle, self.plan.mode)
                self.radio.tune(here.middle)
                self.radio.fresh()
            here = here or self.look(middle)
            if here:
                self.listen(here)
                self.told = 0.


def take_words(words: 'queue.Queue[str]') -> None:
    for line in sys.stdin:
        words.put(line.strip())


def main(args: list[str], open_radio: Any = Live) -> None:
    def value(flag: str, other: str) -> str:
        return args[args.index(flag) + 1] if flag in args else other
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))       # so that the dongle is closed
    lo, hi, step = (float(x) for x in value('-f', '').split(':'))
    words: queue.Queue[str] = queue.Queue()
    threading.Thread(target=take_words, args=(words,), daemon=True).start()
    radio = open_radio(int(value('-d', '0')), value('-g', 'auto'), int(value('-p', '0')), '-T' in args)
    try:
        scan = Scan(radio, Plan(lo, hi, step, MODES[value('-m', 'am')]), float(value('-l', '12')), float(value('-w', '1')), words, '-a' in args,
                    [float(x) for x in value('-x', '').split(',') if x], int(value('-n', '0')))
        while True:
            scan.round()
    finally:
        radio.close()


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except (OSError, ValueError) as e:
        sys.exit('Error: %s' % e)
