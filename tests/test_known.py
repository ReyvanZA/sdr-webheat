"""The signal index: every frequency has an answer, and the tools in it can really listen there."""
import sys
import unittest

from helper import ROOT, App

sys.path.insert(0, str(ROOT / 'sdr-scan'))
import known  # noqa: E402
import tools  # noqa: E402

COMING: set[str] = set()      # being built next to this. Until then the page leaves them out. Take one out when it is in tools.py


class Index(unittest.TestCase):
    def test_every_frequency_from_500_khz_to_1800_mhz_has_an_entry(self):
        end = 500                                           # kHz
        for lo, hi in sorted((lo * 1000, hi * 1000) for k in known.INDEX for lo, hi in k.at):
            self.assertLessEqual(lo, end + .001, 'nothing from %.1f kHz' % end)
            end = max(end, hi)
        self.assertEqual(end, 1800000)

    def test_the_entries_are_complete(self):
        names = [k.name for k in known.INDEX]
        self.assertEqual(len(names), len(set(names)))
        for k in known.INDEX:
            self.assertTrue(k.what.endswith('.') and k.group, k.name)
            for lo, hi in k.at:
                self.assertTrue(.5 <= lo <= hi <= 1800, k.name)

    def test_a_signal_and_its_tool_share_frequencies(self):
        for k in known.INDEX:
            for t in k.tools:
                self.assertIn(t, tools.TOOLS.keys() | COMING, k.name)
                spots = tools.TOOLS[t].spots if t in tools.TOOLS else ()
                self.assertTrue(not spots or any(a <= hi and lo <= b for lo, hi in k.at for a, b in spots), (k.name, t))

    def test_tools_outside_the_app_have_an_official_page(self):
        for name, (kind, url) in known.SITES.items():
            self.assertIn(kind, (known.CONSOLE, known.WEB, known.DESKTOP), name)
            self.assertRegex(url, r'^https://[\w.-]+(/[\w./?=:-]*)?$', name)
        linked = [name for k in known.INDEX for name in k.links]
        self.assertEqual(set(linked), known.SITES.keys())
        for k in known.INDEX:
            self.assertEqual(len(k.links), len(set(k.links)), k.name)

    def test_every_tool_is_in_the_index(self):
        self.assertEqual(tools.TOOLS.keys() - {t for k in known.INDEX for t in k.tools}, set())

    def test_the_page_gets_it_from_low_to_high(self):
        with App() as a:
            code, r = a.ask('index')
        self.assertEqual(code, 200)
        self.assertEqual(len(r), len(known.INDEX))
        self.assertEqual([k['at'][0][0] for k in r], sorted(k['at'][0][0] for k in r))
        pager = next(k for k in r if k['name'] == 'Emergency service pagers')
        self.assertEqual((pager['at'], pager['tools'][0]), ([[169.65, 169.65]], 'pagers'))
        amateurs = next(k for k in r if k['name'] == 'Amateur pagers (DAPNET)')
        self.assertEqual((amateurs['at'], amateurs['tools'], amateurs['links']), ([[439.9875, 439.9875]], ['pagers', 'webrx'], []))
        uat = next(k for k in r if '(UAT)' in k['name'])
        self.assertEqual(uat['links'][0], ['dump978', 'console', 'https://github.com/flightaware/dump978'])


if __name__ == '__main__':
    unittest.main()
