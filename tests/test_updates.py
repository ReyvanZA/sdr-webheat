"""Looking for newer versions of the tools. With a stand-in for GitHub."""
import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

from helper import ROOT, App

A, B, C = 'a' * 40, 'b' * 40, 'c' * 40
SCRIPT = 'ONE=x/one/archive/%s   # 2.0\nTWO=x/two/archive/%s\nFOUR=x/four/archive/%s\ndeclare -A FIRST=(\n    [one]=x/one/archive/%s\n)\n' % (B, A, A, A)
HAVE = 'one=x/one/archive/%s\ntwo=x/two/archive/%s x/three/archive/%s\nfour=x/four/archive/%s\n' % (A, A, A, A)


class GitHub:
    """Knows three commits in one line: a, b, c. The newest release is v3/b of two, and nobody else has a release."""
    def __init__(self, script=SCRIPT):
        self.script, self.asked, self.agents, self.broken = script, [], set(), set()
        me = self

        class Answer(BaseHTTPRequestHandler):
            def do_GET(self):
                me.asked.append(self.path)
                me.agents.add(self.headers['User-Agent'])
                code, body = me.answer(self.path)
                self.send_response(code)
                self.end_headers()
                self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode())

            def log_message(self, *a):
                pass
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Answer)
        self.url = 'http://127.0.0.1:%d' % self.server.server_port

    def answer(self, path):
        repo, rest = '/'.join(path.split('/')[2:4]), '/'.join(path.split('/')[4:]).partition('?')[0]
        if repo in self.broken:
            return 500, b'<html>'
        if rest == 'contents/install.sh':
            return 200, self.script.encode()
        if rest == 'releases/latest':
            return (200, {'tag_name': 'v3/b'}) if repo == 'x/two' else (404, {'message': 'Not Found'})
        old, new = rest.removeprefix('compare/').split('...')
        place = {A: 0, B: 1, C: 2, 'v3%2Fb': 2, 'HEAD': 0 if repo == 'x/four' else 1}
        n = place[new] - place[old]
        return 200, {'status': 'ahead' if n > 0 else 'behind' if n else 'identical', 'ahead_by': max(n, 0)}

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()


class Updates(unittest.TestCase):
    def app(self, g, have=HAVE):
        a = App(SDR_GITHUB=g.url)
        (a.data / 'versions').write_text(have)
        return a

    def looked(self, a):
        return a.until(lambda: (lambda u: u['time'] and not u['busy'] and u)(a.ask('tool')[1]['updates']), 'the look')

    def test_off_until_someone_turns_it_on(self):
        with GitHub() as g, self.app(g) as a:
            time.sleep(1)
            u = a.ask('settings')[1]['updates']
            self.assertEqual((u['on'], u['covers'], u['ready'], u['makers']), (False, ['one', 'two', 'three', 'four'], [], []))
            a.stop()
            a.start()
            time.sleep(1)
            self.assertEqual(g.asked, [])
            for wrong in ({'on': 'yes'}, {}, {'on': 1}):
                self.assertEqual(a.ask('updates', wrong)[0], 400)
            self.assertFalse(a.ask('settings')[1]['updates']['on'])

    def test_it_tells_what_is_ready_and_what_only_the_makers_have(self):
        with GitHub() as g, self.app(g) as a:
            self.assertTrue(a.ask('updates', {'on': True})[1]['updates']['on'])
            u = self.looked(a)
            self.assertEqual(u['ready'], ['one'])
            self.assertEqual(u['makers'], [
                {'name': 'two', 'version': 'v3/b', 'count': 2, 'link': 'https://github.com/x/two/releases/tag/v3%2Fb'},
                {'name': 'three', 'version': '', 'count': 1, 'link': 'https://github.com/x/three/compare/%s...HEAD' % A}])
            self.assertEqual(u['missed'], [])
            self.assertEqual(g.agents, {'sdr-webheat'})
            self.assertTrue(all(unquote(x).startswith('/repos/') for x in g.asked))
            n = len(g.asked)                         # once a month, also after a restart
            a.stop()
            a.start()
            time.sleep(1)
            self.assertEqual(len(g.asked), n)
            self.assertEqual(a.ask('tool')[1]['updates']['ready'], ['one'])
            # the update was done: it is no news any more
            (a.data / 'versions').write_text(HAVE.replace('one/archive/' + A, 'one/archive/' + B))
            self.assertEqual(a.ask('tool')[1]['updates']['ready'], [])
            a.ask('updates', {'on': False})
            self.assertEqual(a.ask('tool')[1]['updates']['makers'], [])

    def test_a_computer_that_is_newer_than_the_public_version_is_not_told_to_go_back(self):
        with GitHub() as g, self.app(g, 'one=x/one/archive/%s\n' % C) as a:
            a.ask('updates', {'on': True})
            u = self.looked(a)
            self.assertEqual((u['ready'], u['makers'], u['missed']), ([], [], []))

    def test_what_cannot_be_checked_is_said_and_tried_again_the_next_day(self):
        with GitHub() as g, self.app(g) as a:
            a.ask('updates', {'on': True})
            self.looked(a)
            a.stop()
            conf = json.loads((a.data / 'settings.json').read_text())
            conf['updates'].update(next=1, time=0)   # a month later
            (a.data / 'settings.json').write_text(json.dumps(conf))
            g.broken = {'x/two'}
            a.start()
            u = self.looked(a)
            self.assertEqual((u['ready'], u['missed'], [m['name'] for m in u['makers']]), (['one'], ['two'], ['three', 'two']))     # two: what it said before
            a.stop()
            conf = json.loads((a.data / 'settings.json').read_text())
            self.assertLessEqual(conf['updates']['next'], time.time() + 86400)
            conf['updates']['next'] = 1              # a day later
            (a.data / 'settings.json').write_text(json.dumps(conf))
            g.broken = set()
            a.start()
            a.until(lambda: not a.ask('tool')[1]['updates']['missed'], 'the second look')

    def test_without_internet_the_app_works_and_says_what_it_missed(self):
        with App() as a:                             # an address where nothing answers
            (a.data / 'versions').write_text(HAVE)
            a.ask('updates', {'on': True})
            self.assertEqual(self.looked(a)['missed'], ['four', 'one', 'three', 'two'])
            self.assertEqual(a.ask('start', {'band': '9', 'minutes': 2})[0], 200)
            a.scanning()

    def test_turned_off_halfway_it_asks_no_more(self):
        with GitHub() as g, self.app(g) as a:
            g.answer = lambda path, old=g.answer: time.sleep(.6) or old(path)
            a.ask('updates', {'on': True})
            a.until(lambda: len(g.asked) >= 2, 'the first tool')
            a.ask('updates', {'on': False})
            time.sleep(3)
            self.assertLessEqual(len({x.split('/')[3] for x in g.asked}), 2, g.asked)    # install.sh and the tool it was busy with

    def test_an_update_from_another_branch_is_ready_too(self):
        with GitHub() as g, self.app(g) as a:
            g.answer = lambda path, old=g.answer: (200, {'status': 'diverged', 'ahead_by': 3}) if 'compare' in path else old(path)
            a.ask('updates', {'on': True})
            u = self.looked(a)
            self.assertEqual((u['ready'], u['makers']), (['one'], []))

    def test_saving_the_dongle_settings_keeps_the_choice(self):
        with GitHub() as g, self.app(g) as a:
            a.ask('updates', {'on': True})
            self.looked(a)
            serial = a.ask('settings')[1]['dongles'][0]['serial']
            r = a.ask('settings', {'serial': serial, 'values': {'gain': '20.7'}})
            self.assertEqual((r[0], r[1]['updates']['on']), (200, True))

    def test_the_real_install_script_can_be_read(self):
        """The page finds the versions in install.sh by their form. This fails when that form changes."""
        with GitHub((ROOT / 'install.sh').read_text()) as g, self.app(g, 'd=moricef/dec406/archive/%s\n' % A) as a:
            g.answer = lambda path, old=g.answer: (200, {'status': 'ahead', 'ahead_by': 1}) if 'compare' in path else old(path)
            a.ask('updates', {'on': True})
            self.assertEqual(self.looked(a)['ready'], ['dec406'])


if __name__ == '__main__':
    unittest.main()
