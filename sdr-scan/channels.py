"""Listens to a few fixed channels at the same time with RTLSDR-Airband, and passes its sound on to the app.

Usage: channels.py -d <number of the dongle> -g <gain> [-p <correction>] <list of channels, JSON> <folder for recordings>

Airband sends the sound of each channel to a port on this computer, and only while there is a signal. That is how this knows who talks.
It prints one line of JSON for everything that happens, and one for the sound of each moment: 16-bit samples, 16,000 in a second,
by the frequency of the channel in Hz. Airband itself writes the recordings.
"""
import base64
import json
import re
import selectors
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import IO, Any

import numpy as np

from recordings import start_of_name

RATE, SOUND = 2_560_000, 16_000     # samples in a second, of the dongle and of the sound
REACH = 1_200_000                   # Hz on each side of the middle where the dongle hears well enough
ASIDE = 50_000                      # Hz. Every dongle hears a false signal in the middle, so no channel should be there
GAP = .5                            # seconds of silence that end a call, and a recording
SHORT = .4                          # seconds. A shorter signal is a click, and not a call
PIECE = .12                         # seconds of sound in one line
LONGEST = 3600                      # seconds of one recording. A channel that never stops gets a file each hour
GAIN = '29.7'                       # dB. Airband has no automatic gain
TROUBLE = re.compile(r'error|fail|cannot|could not|problem', re.I)


def tell(**what: object) -> None:
    print(json.dumps(what), flush=True)


def tuned(hz: int, mode: str) -> int:
    """Aircraft channels 8.33 kHz apart have a name that looks like a frequency, such as 118.005. This is what to tune to."""
    part = hz % 25_000 / 5_000
    return hz - hz % 25_000 + round((part - 1) * 25_000 / 3) if mode == 'am' and 118e6 <= hz < 137e6 and part in (1, 2, 3) else hz


def middle(hz: list[int]) -> int:
    """Where to tune the dongle: near the middle of the channels, but not on one of them."""
    half = (min(hz) + max(hz)) // 2
    room = max(0, REACH - (max(hz) - min(hz) + 1) // 2)
    tries = range(half - room, half + room + 1, 5_000)
    best: int = max((*tries, half), key=lambda x: (min(ASIDE, *(abs(x - h) for h in hz)), -abs(x - half)))
    return best


def device(args: list[str]) -> str:
    def value(flag: str, other: str) -> str:
        return args[args.index(flag) + 1] if flag in args else other
    gain = value('-g', GAIN)
    return 'type = "rtlsdr"; index = %d; gain = %.1f; correction = %d;' % (int(value('-d', '0')), float(GAIN if gain == 'auto' else gain), int(value('-p', '0')))


def text(path: object) -> str:
    return '"%s"' % str(path).replace('\\', '\\\\').replace('"', '\\"')


class Channel:
    def __init__(self, c: dict[str, Any]):
        self.hz, self.name, self.mode, self.squelch, self.record = int(c['hz']), str(c['name']), str(c['mode']), int(c['squelch']), bool(c['record'])
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(('127.0.0.1', 0))
        self.began = self.heard = 0.    # of the call that goes on now: when it began, and when there was sound last
        self.told = False               # it is in the log
        self.last = ''                  # the time of the last call
        self.sound: list[bytes] = []    # not sent yet

    def kept(self, folder: Path, seconds: float) -> bool:
        """Did Airband write this call, in the last seconds?"""
        if not self.record:
            return False
        for f in folder.glob(start_of_name(self.hz, self.name) + '_*'):
            try:
                if time.time() - f.stat().st_mtime < seconds:
                    return True
            except OSError:         # it gets its last name just now
                return True
        return False

    def setting(self, folder: Path) -> str:
        """For Airband. Only numbers and words of our own get in: the name that someone typed is only in the name of the file, in safe letters."""
        file = 'type = "file"; directory = %s; filename_template = "%s"; split_on_transmission = true; split_min_file_time = 1.0; split_max_file_time = %d.0; split_max_idle_time = %.1f; split_tx_drop_shorter_than = %.1f;' % (
            text(folder), start_of_name(self.hz, self.name), LONGEST, GAP, SHORT)
        outs = ['type = "udp_stream"; dest_address = "127.0.0.1"; dest_port = %d;' % self.sock.getsockname()[1], *([file] if self.record else [])]
        return '{ freq = %d; modulation = "%s"; squelch_snr_threshold = %d.0; outputs: ( %s ); }' % (
            tuned(self.hz, self.mode), 'am' if self.mode == 'am' else 'nfm', self.squelch, ', '.join('{ %s }' % o for o in outs))

    def hear(self, now: float) -> None:
        raw = self.sock.recv(65536)
        x = np.nan_to_num(np.frombuffer(raw[:len(raw) // 4 * 4], '<f4'))
        self.sound.append((np.clip(x, -1, 1) * 32767).astype('<i2').tobytes())
        if not self.began:
            self.began = now - len(x) / SOUND
        self.heard = now
        if not self.told and self.squelch and now - self.began >= SHORT:
            self.told = True
            self.last = time.strftime('%H:%M:%S')
            tell(call=self.name)

    def quiet(self, now: float, folder: Path) -> None:
        """Is the call over?"""
        if self.began and now - self.heard > GAP + .25:     # .25: the sound comes in parts of an eighth of a second
            if self.told:
                tell(ended=self.name, seconds=round(self.heard - self.began, 1), saved=self.kept(folder, 3), record=self.record)
            self.began, self.told = 0., False


class Channels:
    def __init__(self, channels: list[Channel], folder: Path):
        self.folder = folder
        self.channels, self.state, self.sent = channels, '', 0.

    def tell_state(self, now: float) -> None:
        """Who talks and for how long, and when the last call was. Only when it changed."""
        state = json.dumps({'state': 'channels', 'talks': {c.hz: int(now - c.began) for c in self.channels if c.began}, 'last': {c.hz: c.last for c in self.channels if c.last}})
        if state != self.state:
            self.state = state
            print(state, flush=True)

    def send(self, now: float) -> None:
        """The sound of all channels of the same moment in one line."""
        if now - self.sent >= PIECE:
            sound = {c.hz: base64.b64encode(b''.join(c.sound)).decode() for c in self.channels if c.sound}
            if sound:
                self.sent = now
                tell(sound=sound)
                for c in self.channels:
                    c.sound = []

    def listen(self, p: subprocess.Popen[str]) -> None:
        with selectors.DefaultSelector() as ready:
            for c in self.channels:
                ready.register(c.sock, selectors.EVENT_READ, c)
            self.tell_state(time.monotonic())
            while p.poll() is None:
                for key, _ in ready.select(.05):
                    key.data.hear(time.monotonic())
                now = time.monotonic()
                for c in self.channels:
                    c.quiet(now, self.folder)
                self.tell_state(now)
                self.send(now)


def pass_on(out: IO[str]) -> None:
    """Airband says a lot when it starts. Only trouble matters."""
    for line in out:
        if TROUBLE.search(line):
            print(line.strip(), flush=True)


def main(args: list[str]) -> int:
    listed, folder = Path(args[-2]), Path(args[-1])
    channels = [Channel(c) for c in json.loads(listed.read_text())]
    folder.mkdir(exist_ok=True)
    conf = listed.with_name('airband.conf')
    conf.write_text('fft_size = 512;\ndevices: ({ %s sample_rate = %d; centerfreq = %d; mode = "multichannel"; channels: (\n%s\n); });\n' % (
        device(args), RATE, middle([tuned(c.hz, c.mode) for c in channels]), ',\n'.join(c.setting(folder) for c in channels)))
    if 'auto' in args:
        print('This tool has no automatic gain. It uses %s dB.' % GAIN, flush=True)
    p = subprocess.Popen(['rtl_airband', '-F', '-e', '-c', str(conf)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
    signal.signal(signal.SIGTERM, lambda *_: p.terminate())     # it closes the dongle and the recordings, and then this ends too
    assert p.stdout
    reader = threading.Thread(target=pass_on, args=(p.stdout,), daemon=True)
    reader.start()
    Channels(channels, folder).listen(p)
    reader.join(2)
    return p.returncode


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
