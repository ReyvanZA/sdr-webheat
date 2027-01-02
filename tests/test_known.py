"""The signal index: every frequency has an answer, and the tools in it can really listen there."""
import sys
import unittest

from helper import ROOT, App

sys.path.insert(0, str(ROOT / 'sdr-scan'))
import guide  # noqa: E402
import known  # noqa: E402
import regions  # noqa: E402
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
                spots = tools.TOOLS[t].spots + tools.TOOLS[t].ranges() + ((tools.TUNER,) if t == 'channels' else ()) if t in tools.TOOLS else ()   # also where you can choose a frequency of your own
                self.assertTrue(not spots or any(a <= hi and lo <= b for lo, hi in k.at for a, b in spots), (k.name, t))

    def test_the_voice_scanner_is_only_at_signals_that_can_be_a_voice(self):
        for k in known.INDEX:       # it takes nearly every frequency, so its range alone says little
            if 'scanner' in k.tools:
                self.assertNotRegex(guide.GUIDE[k.name].mode, 'Data|LoRa|Noise|DAB', k.name)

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

    def test_every_signal_says_where_in_the_world_it_is_used(self):
        self.assertEqual({k.name for k in known.INDEX}, set(regions.REGIONS))
        for name, (where, note) in regions.REGIONS.items():
            self.assertTrue(where, name)
            self.assertEqual(list(where), [r for r in regions.WORLD if r in where], name)       # each one once, in the same order
            self.assertFalse(note.endswith('.'), name)
            if 'North America' in name:
                self.assertIn(regions.AMERICAS, where, name)
            if 'China' in name or 'Japan' in name:
                self.assertIn(regions.ASIA, where, name)
            self.assertNotIn('outside', name, 'no region is the normal one')

    def test_the_regions_of_signals_that_we_know_for_sure(self):
        world, where = regions.WORLD, lambda name: regions.where(name)['regions']
        for name in ('Aircraft positions (ADS-B)', 'Ship positions (AIS)', 'FM radio', 'GPS, Galileo, GLONASS and BeiDou'):
            self.assertEqual(where(name), world, name)
        self.assertEqual(regions.where('Small aircraft, North America (UAT)'), {'regions': (regions.AMERICAS,), 'note': 'United States'})
        self.assertEqual(where('Sensors, 868 MHz'), (regions.EUROPE,))
        self.assertEqual(where('CB radio on UHF'), (regions.ASIA,))
        self.assertIn(regions.AMERICAS, where('Digital TV (DVB-T)'))        # a region counts when one of its countries uses it

    def test_a_voice_that_the_scanner_can_play_names_the_scanner(self):
        for name in ('Amateur 4 m', 'Land mobile, 4 m band', 'Weather radio, North America', 'Military satellites', 'CB radio on UHF', 'Air traffic control, voice'):
            self.assertIn('scanner', next(k.tools for k in known.INDEX if k.name == name), name)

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
        self.assertEqual(pager['where']['regions'], [regions.EUROPE])
        iridium = next(k for k in r if k['name'] == 'Iridium satellites')
        self.assertEqual(iridium['links'][0], ['gr-iridium', 'console', 'https://github.com/muccc/gr-iridium'])


if __name__ == '__main__':
    unittest.main()
