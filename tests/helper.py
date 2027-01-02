"""Starts the real app with a simulated dongle, in a folder of its own."""
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FAKES = ROOT / 'tests' / 'fakes'

# It is always around noon in the tests. The app starts no daily scan in the last two minutes of a day, and a date could change halfway
_hours = 12 - datetime.now(timezone.utc).hour
os.environ['TZ'] = 'NOON%+d' % -_hours
time.tzset()


class App:
    def __init__(self, data=None, **env):
        self.data = Path(data or tempfile.mkdtemp())
        self.log = self.data / 'commands.log'
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0))
            self.port = s.getsockname()[1]
        self.env = {**os.environ, 'PATH': '%s:/usr/bin:/bin' % FAKES, 'SDR_DATA': str(self.data), 'SDR_PORT': str(self.port),
                    'SDR_RELEASE': '', 'SDR_VERSIONS': str(self.data / 'versions'), 'SDR_GITHUB': 'http://127.0.0.1:9', 'SDR_LIVE': '', 'SDR_ORBITS': 'http://127.0.0.1:9', 'FAKE_LOG': str(self.log), 'PYTHONPATH': '',
                    'SDR_SONDE': str(FAKES / 'sonde'), 'SDR_SHORTWAVE': str(FAKES / 'shortwave'), 'SDR_LISTEN': str(FAKES / 'radio'), **env}
        self.start()

    def start(self):
        self.out = open(self.data / 'app.log', 'a')
        self.p = subprocess.Popen([sys.executable, str(ROOT / 'sdr-scan' / 'app.py')], env=self.env, stdout=self.out, stderr=self.out,
                                  start_new_session=True)
        self.until(lambda: self.get('state')[0] == 200, 'the app to start')

    def stop(self):
        os.killpg(self.p.pid, signal.SIGTERM)   # systemd stops the scan with the app too
        self.p.wait(10)
        self.out.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.stop()

    def ask(self, path, body=None, kind='application/json'):
        data = None if body is None else body if isinstance(body, bytes) else json.dumps(body).encode()
        r = urllib.request.Request('http://127.0.0.1:%d/%s' % (self.port, path), data, {'Content-Type': kind} if data is not None else {})
        try:
            with urllib.request.urlopen(r, timeout=30) as a:
                code, raw = a.status, a.read()
        except urllib.error.HTTPError as e:
            code, raw = e.code, e.read()
        except OSError:
            return 0, None
        try:
            return code, json.loads(raw)
        except ValueError:
            return code, raw

    get = ask

    def state(self):
        return self.ask('state')[1]

    def commands(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def until(self, test, what, seconds=25):
        end = time.time() + seconds
        while time.time() < end:
            v = test()
            if v:
                return v
            time.sleep(.1)
        raise AssertionError('Waited too long for ' + what)

    def scanning(self):
        return self.until(lambda: (self.state()['job'] or {}).get('phase') == 'scanning' and any(c.startswith('rtl_power') for c in self.commands()), 'a scan to run')
