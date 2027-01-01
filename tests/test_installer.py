"""The part of install.sh that replaces a built tool when its version changed. Nothing is really built here: GitHub does that."""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from helper import ROOT

SCRIPT = (ROOT / 'install.sh').read_text()
DEC406 = re.search(r'^DEC406=(\S+)', SCRIPT, re.M)[1]
OLD = 'moricef/dec406/archive/' + '0' * 40


class Installer(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / 'bin').mkdir()
        self.versions = self.dir / 'versions'

    def tool(self, name='dec406_scan'):
        p = self.dir / 'bin' / name
        p.write_text('#!/bin/sh\necho old\n')
        p.chmod(0o755)
        return p

    def run_main(self, *args, build='echo "BUILT dec406"', more='', end='==> Installing SDR WebHeat'):
        """Runs the real main() up to the app itself, with a folder of its own and without root."""
        body = SCRIPT.replace('/usr/local/bin', str(self.dir / 'bin')).replace('(( EUID == 0 )) ||', 'true ||').removesuffix('main "$@"\n')
        self.assertNotEqual(body, SCRIPT)
        for name, value in {'VERSIONS': self.versions, 'LOG': self.dir / 'log', 'CONF': self.dir / 'conf', 'APP': self.dir / 'app',
                            'SONDE_DIR': self.dir / 'sonde', 'EXTRA': self.dir / 'extra', 'SELF': ROOT / 'install.sh'}.items():
            body, n = re.subn('(?m)^%s=.*' % name, '%s=%s' % (name, value), body)
            self.assertEqual(n, 1, name)
        stubs = '''
            check_system() { :; }; apt() { :; }; port_taken() { return 1; }; compiler_on() { :; }; compiler_off() { :; }; fetch() { :; }
            build_dec406() { %s; }
            id() { exit 0; }                # the first thing after the tools
            %s
            main "$@"
        ''' % (build, more)
        r = subprocess.run(['bash', '-c', body + stubs, 'install.sh', '--yes', *args], capture_output=True, text=True, timeout=60, cwd=ROOT,
                           env={'PATH': '/usr/bin:/bin'})       # not the tools of this computer
        self.assertIn(end, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def test_a_tool_from_an_older_version_is_built_again_by_a_plain_update(self):
        self.tool()
        self.versions.write_text('other=x\ndec406=%s\n' % OLD)
        out = self.run_main()
        self.assertIn('Updating dec406_scan', out)
        self.assertIn('BUILT', out)
        self.assertEqual(sorted(self.versions.read_text().split()), ['dec406=' + DEC406, 'other=x'])
        self.assertNotIn('BUILT', self.run_main())

    def test_a_failed_update_keeps_the_old_tool_and_is_tried_again(self):
        p = self.tool()
        self.versions.write_text('dec406=%s\n' % OLD)
        out = self.run_main(build='return 1')
        self.assertIn('could not be updated. The one that you have stays', out)
        self.assertEqual(subprocess.run([p], capture_output=True, text=True).stdout, 'old\n')
        self.assertIn('BUILT', self.run_main())

    def test_a_full_disk_never_costs_the_old_tool(self):
        files = [self.tool(x) for x in ('wmbusmeters', 'rtl_wmbus')]
        self.versions.write_text('wmbusmeters=older\n')
        # the disk is full at the second of the two programs
        full = """quiet() { :; }; cd() { :; }
            install() { local to=${!#}; if [[ $to == */wmbusmeters.new ]]; then echo half > "$to"; return 1; fi
                if [[ $to == *.new && $to == */bin/* ]]; then echo new > "$to"; else command install "$@"; fi; }"""
        self.assertIn('The one that you have stays', self.run_main(more=full))
        self.assertEqual({p.read_text() for p in files}, {'#!/bin/sh\necho old\n'})
        self.assertEqual(self.versions.read_text(), 'wmbusmeters=older\n')
        self.assertNotIn('wmbusmeters.new', [p.name for p in (self.dir / 'bin').iterdir()])

    def test_a_tool_from_before_the_versions_were_written_down(self):
        self.tool()
        self.assertNotIn('BUILT', self.run_main())      # the version is still the same
        self.assertEqual(self.versions.read_text(), 'dec406=%s\n' % DEC406)
        self.versions.unlink()                          # the same, but the script uses a newer version by now
        self.assertIn('BUILT', self.run_main(more='BUILT_FROM[dec406]=newer'))
        self.assertEqual(self.versions.read_text(), 'dec406=newer\n')

    def test_what_is_not_there_or_not_ours_is_left_alone(self):
        self.versions.write_text('dec406=%s\n' % OLD)   # removed by hand
        self.assertNotIn('BUILT', self.run_main())
        self.assertEqual(self.versions.read_text(), '')  # so the page does not go on about it
        own = self.dir / 'own'
        own.mkdir()
        self.tool().rename(own / 'dec406_scan')         # from somewhere else
        out = self.run_main('--with-dec406', more='PATH=%s:$PATH' % own)
        self.assertNotIn('BUILT', out)
        self.assertIn('already installed', out)

    def test_a_new_tool_is_written_down_only_when_it_was_built(self):
        self.assertIn('could not be built', self.run_main('--with-dec406', build='return 1'))
        self.assertFalse(self.versions.exists())
        self.run_main('--with-dec406')
        self.assertEqual(self.versions.read_text(), 'dec406=%s\n' % DEC406)

    def test_a_balloon_tracker_that_cannot_be_updated_comes_back(self):
        self.tool('radiosonde-auto-rx')
        (self.dir / 'sonde').mkdir()
        (self.dir / 'sonde' / 'mine').write_text('old')
        self.versions.write_text('radiosonde=older\n')
        fake = 'quiet() { :; }; cd() { :; }; cp() { return 1; }'
        self.assertIn('The one that you have stays', self.run_main(more=fake))
        self.assertEqual([x.name for x in (self.dir / 'sonde').iterdir()], ['mine'])
        self.assertEqual([x.name for x in self.dir.glob('sonde*')], ['sonde'])
        self.assertEqual(self.versions.read_text(), 'radiosonde=older\n')
        # stopped halfway: the same
        self.run_main(more=fake.replace('cp() { return 1; }', 'cp() { exit 130; }'), end='Stopped. Your maps')
        self.assertEqual([x.name for x in (self.dir / 'sonde').iterdir()], ['mine'])

    def test_every_fixed_version_is_written_down(self):
        """Each tool that is built has an entry, and the lists agree with the versions at the top."""
        names = re.findall(r'^([A-Z0-9_]+)=\S+/archive/[0-9a-f]{40}', SCRIPT, re.M)
        made = re.search(r'^declare -A BUILT_FROM=\((.*)\)$', SCRIPT, re.M)[1]
        self.assertEqual(sorted(re.findall(r'\$(\w+)', made)), sorted([*names, 'VORACIOUS']))      # that one comes from crates.io
        self.assertEqual(set(re.findall(r'\[([\w-]+)\]=', made)), set(re.findall(r'^build_([\w-]+)\(\)', SCRIPT, re.M)))


if __name__ == '__main__':
    unittest.main()
