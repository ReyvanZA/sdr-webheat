"""Looks once a month whether the tools that were built on this computer have a newer version. Off until someone turns it on.

It only tells. Nothing here downloads a program or installs one: that is for install.sh. It asks GitHub two things:
which versions the newest install.sh uses, and whether the makers have something newer than what is here.
"""
import http.client
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

VERSIONS = Path(os.environ.get('SDR_VERSIONS', '/var/lib/sdr-webheat-versions'))   # install.sh writes it: what each tool was built from
GITHUB = os.environ.get('SDR_GITHUB', 'https://api.github.com')
SELF = 'ReyvanZA/sdr-webheat'
DAY = 86400
MONTH, AGAIN = 30 * DAY, DAY           # AGAIN: when something could not be checked
SOURCE = r'([\w.-]+/[\w.-]+)/archive/([0-9a-f]{40})'
WRONG = (OSError, http.client.HTTPException, ValueError, KeyError, TypeError)   # no connection, or an answer that makes no sense
NOTHING: dict[str, Any] = {'time': 0, 'next': 0, 'ready': [], 'makers': [], 'missed': []}


def here() -> dict[str, str]:
    """What the tools on this computer were built from: {owner/name: commit}."""
    try:
        return dict(re.findall(SOURCE, VERSIONS.read_text()))
    except OSError:                     # nothing was built
        return {}


def opener() -> urllib.request.OpenerDirector:
    """For web addresses only. The usual one opens files on this computer too."""
    o = urllib.request.OpenerDirector()
    for h in (urllib.request.ProxyHandler, urllib.request.HTTPHandler, urllib.request.HTTPSHandler, urllib.request.HTTPDefaultErrorHandler,
              urllib.request.HTTPRedirectHandler, urllib.request.HTTPErrorProcessor):
        o.add_handler(h())
    return o


def ask(path: str, kind: str = 'application/vnd.github+json') -> bytes:
    r = urllib.request.Request('%s/repos/%s' % (GITHUB, path), headers={'Accept': kind, 'User-Agent': 'sdr-webheat'})
    with opener().open(r, timeout=20) as a:
        return bytes(a.read(5_000_000))


def compare(repo: str, old: str, new: str) -> tuple[str, int]:
    """What new is, seen from old (ahead, behind, identical or diverged), and how many changes it has on top."""
    # the second page, because the first one also has the text of every change
    d = json.loads(ask('%s/compare/%s...%s?per_page=1&page=2' % (repo, old, quote(new, safe=''))))
    return str(d['status']), int(d['ahead_by'])


def release(repo: str) -> str:
    """The name of the newest release, '' when the makers have none."""
    try:
        return str(json.loads(ask(repo + '/releases/latest'))['tag_name'])
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return ''
        raise


def from_makers(repo: str, old: str) -> dict[str, Any] | None:
    """What the makers have that is newer: a release, or else single changes."""
    name = release(repo)
    status, count = compare(repo, old, name or 'HEAD')
    page = 'releases/tag/' + quote(name, safe='') if name else 'compare/%s...HEAD' % old
    return {'repo': repo, 'have': old, 'version': name, 'count': count, 'link': 'https://github.com/%s/%s' % (repo, page)} if status == 'ahead' else None


def look(have: dict[str, str], wanted: Callable[[], bool]) -> dict[str, Any]:
    """ready: the newest install.sh has a newer version. makers: only the makers have one. missed: could not be checked.
    wanted: false when someone turned it off in the meantime."""
    out: dict[str, Any] = {'ready': [], 'makers': [], 'missed': []}
    if not have:
        return out
    try:
        script = ask(SELF + '/contents/install.sh', 'application/vnd.github.raw+json').decode()
        ours = dict(re.findall(r'^[A-Z0-9_]+=' + SOURCE, script, re.M))
        if not ours:
            raise ValueError('no versions in install.sh')
    except WRONG as e:
        print('updates: install.sh:', repr(e), file=sys.stderr, flush=True)
        return {**out, 'missed': sorted(have)}
    for repo, old in have.items():
        if not wanted():
            break
        try:
            # on another branch counts too, because install.sh replaces it. Only a computer that is newer is left alone
            if ours.get(repo, old) != old and compare(repo, old, ours[repo])[0] in ('ahead', 'diverged'):
                out['ready'].append({'repo': repo, 'have': old})
                continue
            found = from_makers(repo, old)
            if found:
                out['makers'].append(found)
        except WRONG as e:
            print('updates: %s:' % repo, repr(e), file=sys.stderr, flush=True)
            out['missed'].append(repo)
    return out


class Updates(threading.Thread):
    """conf is the app's settings dict; write saves it."""

    def __init__(self, conf: dict[str, Any], write: Callable[[], None]):
        super().__init__(daemon=True)
        self.conf, self.write = conf, write
        conf['updates'] = {'on': False, **NOTHING, **conf.get('updates', {})}
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.busy = False

    def turn(self, on: object) -> None:
        if not isinstance(on, bool):
            raise ValueError('Choose on or off.')
        with self.lock:
            if on != self.conf['updates']['on']:
                self.conf['updates'] = {'on': on, **NOTHING}
                self.write()
        self.wake.set()

    def due(self) -> bool:
        mine = self.conf['updates']
        return bool(mine['on'] and time.time() >= mine['next'])

    def run(self) -> None:
        while True:
            self.wake.clear()
            try:
                if self.due():
                    self.check()
            except Exception as e:      # for example a full disk. The next hour may be better
                print('updates:', repr(e), file=sys.stderr, flush=True)
            self.wake.wait(3600)

    def check(self) -> None:
        self.busy = True
        try:
            found, now = look(here(), lambda: bool(self.conf['updates']['on'])), int(time.time())
            with self.lock:
                for k in ('ready', 'makers'):        # what could not be checked now keeps its earlier news
                    found[k] += [x for x in self.conf['updates'][k] if x['repo'] in found['missed']]
                if self.conf['updates']['on']:       # else someone turned it off in the meantime
                    self.conf['updates'] = {'on': True, 'time': now, 'next': now + (AGAIN if found['missed'] else MONTH), **found}
                    self.write()
        finally:
            self.busy = False

    def describe(self) -> dict[str, Any]:
        """For the page. What was replaced since the last look is no news any more."""
        mine, have = self.conf['updates'], here()
        new = {k: [x for x in mine[k] if have.get(x['repo']) == x['have']] for k in ('ready', 'makers')}
        return {'on': mine['on'], 'busy': self.busy, 'time': mine['time'], 'covers': [name(r) for r in have], 'missed': [name(r) for r in mine['missed']],
                'ready': [name(x['repo']) for x in new['ready']],
                'makers': [{'name': name(x['repo']), **{k: x[k] for k in ('version', 'count', 'link')}} for x in new['makers']]}


def name(repo: str) -> str:
    return repo.split('/')[1]
