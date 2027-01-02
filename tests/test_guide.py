"""How to listen: every signal of the index has its mode, bandwidth and settings."""
import re
import sys
import unittest

from helper import ROOT, App

sys.path.insert(0, str(ROOT / 'sdr-scan'))
import guide  # noqa: E402
import known  # noqa: E402
import tools  # noqa: E402

SIGNALS = {k.name: k for k in known.INDEX}


class Guide(unittest.TestCase):
    def test_every_signal_has_guidance_and_no_other_name_is_in_it(self):
        self.assertEqual({k.name for k in known.INDEX}, set(guide.GUIDE))

    def test_a_signal_without_a_tool_says_how_to_receive_it_elsewhere(self):
        for name, h in guide.GUIDE.items():
            self.assertEqual(bool(h.other), not SIGNALS[name].tools, name)

    def test_every_tool_has_guidance_for_its_page(self):
        for t in tools.TOOLS:
            self.assertTrue([k for k in known.INDEX if t in k.tools and k.name in guide.GUIDE], t)

    def test_it_says_the_mode_the_bandwidth_and_what_to_set_in_the_decoder(self):
        for name, h in guide.GUIDE.items():
            self.assertRegex(h.mode, r'^(AM|USB|LSB|CW|NFM|WFM|DAB|LoRa|Noise|Data \()', name)
            self.assertRegex(h.width, r'\d ?[kM]Hz', name)
            decoder = set(SIGNALS[name].tools) - {'webrx', 'scanner'}
            self.assertEqual(bool(h.tool), bool(decoder), name)
            self.assertEqual(bool(h.scan), 'scanner' in SIGNALS[name].tools, name)
            self.assertFalse(h.live and 'webrx' not in SIGNALS[name].tools, name)
            self.assertTrue(all(x.endswith('.') for x in (h.live, h.tool, h.scan, h.other) if x), name)

    def test_amateurs_use_lsb_below_10_mhz_and_usb_above_it(self):
        for name, mode in (('160 m', 'LSB'), ('80 m', 'LSB'), ('60 m', 'USB'), ('40 m', 'LSB'), ('20 m', 'USB'), ('15 m', 'USB'), ('10 m', 'USB')):
            self.assertEqual(guide.GUIDE['Amateur ' + name].mode, mode)

    def test_what_it_says_to_choose_can_be_chosen(self):
        for name, h in guide.GUIDE.items():
            for t in (tools.TOOLS[x] for x in SIGNALS[name].tools if x not in ('webrx', 'scanner')):
                labels = ' '.join(label for label, _ in t.freqs)
                for mhz in re.findall(r'Choose (?:[A-Z]\w+ [a-z]+, )?(\d+(?:\.\d+)?)(?: or (\d+\.\d+))?(?: MHz)', h.tool):
                    for x in filter(None, mhz):
                        self.assertIn(x, labels, (name, t.id))
                own = re.search(r'Own frequency and fill in (\d+(?:\.\d+)?)', h.tool)
                if 'Own frequency' in h.tool:
                    self.assertIsNotNone(t.own, (name, t.id))
                if own:
                    self.assertTrue(t.hears(float(own[1])), (name, t.id))

    def test_a_button_of_the_index_chooses_the_frequency_of_that_signal(self):
        for name, h in guide.GUIDE.items():
            many = {x for x in SIGNALS[name].tools if len(tools.TOOLS[x].freqs) > 1 or tools.TOOLS[x].own or tools.TOOLS[x].advice and x != 'webrx'}
            self.assertEqual(set(h.pick), many, name)
            for x, text in h.pick.items():
                t = tools.TOOLS[x]
                want, *more = text.split('; ')
                for key, value in (m.split('=') for m in more):
                    self.assertIn(value, [v for o in t.options if o.key == key for v, _, _ in o.choices], (name, x))
                label = want if want.startswith(guide.OWN_MHZ) else next((label for label, _ in t.freqs if label.startswith(want)), '')
                mhz = [float(n) for n in re.findall(r'\d+(?:\.\d+)?', label) if float(n) > 24]      # the rest is SF7 and 4G
                if want.startswith(guide.OWN_MHZ):
                    self.assertTrue(t.own if not mhz else tools.checked_mhz(t, mhz), (name, x))
                if want not in (guide.OWN_MHZ, guide.KEEP):
                    near = 1 if x == 'masts' else .05
                    hit = any(lo - near <= n <= hi + near for n in mhz for lo, hi in SIGNALS[name].at) or len(mhz) == 2 and any(mhz[0] <= lo <= mhz[1] for lo, _ in SIGNALS[name].at)
                    self.assertTrue(hit, (name, x, label))

    def test_the_voice_scanner_has_the_ranges_that_it_names(self):
        labels = ' '.join(label for label, _ in tools.TOOLS['scanner'].freqs)
        for name, h in guide.GUIDE.items():
            for where in re.findall(r'hoose (\d+(?:\.\d+)? to \d+(?:\.\d+)? MHz)', h.scan):
                self.assertIn(where, labels, name)

    def test_the_names_of_choices_are_those_on_the_page(self):
        for word, t in (('LongFast', 'lora'), ('MediumFast', 'lora'), ('APRS positions', 'lora'), ('Finding signals', 'rtl433'), ('Adapts, and other detector for 868 MHz sensors', 'rtl433'), ('Gain that adapts', 'aircraft'),
                        ('Kind of messages', 'pagers'), ('FLEX and POCSAG', 'pagers'), ('Kind of signal', 'voice'), ('DMR without a base station', 'voice'), ('Railway (GSM-R)', 'masts'), ('RTL AGC', 'ships')):
            tool = tools.TOOLS[t]
            shown = ' '.join([*(f for f, _ in tool.freqs), *(x for o in tool.options for x in (o.label, *(c[1] for c in o.choices)))])
            self.assertIn(word, shown, t)
            self.assertTrue(any(word in h.tool + h.mode for n, h in guide.GUIDE.items() if t in SIGNALS[n].tools), word)

    def test_the_page_gets_it_with_the_index(self):
        with App() as a:
            _, r = a.ask('index')
        how = {k['name']: k['how'] for k in r}
        self.assertEqual((how['Amateur 40 m']['mode'], how['Amateur 40 m']['width']), ('LSB', '2.7 kHz'))
        self.assertEqual(how['Digital TV (DVB-T)']['width'], '8 MHz, or 7 MHz')
        self.assertEqual(how['Safety messages for ships (Inmarsat-C)']['width'], '4 kHz')   # the tone is at 2.5 kHz and 2.5 kHz wide
        self.assertEqual(how['Labels in shops and warehouses (RFID)']['width'], '1 MHz or more')   # labels answer beside the reader


if __name__ == '__main__':
    unittest.main()
