"""The sliders above the map: hide weak signals, and contrast."""
import io
import pathlib
import sys
import unittest

from helper import App
from PIL import Image

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'sdr-scan'))
import colours  # noqa: E402


def pixels(png):
    im = Image.open(io.BytesIO(png))
    im.load()                     # also checks the checksum of the colour table
    return im.size, im.convert('RGB').tobytes()


class Colours(unittest.TestCase):
    def picture(self):
        """One pixel for each strength, in grey, so that the colour is the strength."""
        im = Image.new('P', (256, 1))
        im.putpalette(bytes(v for i in range(256) for v in (i, i, i)))
        im.putdata(range(256))
        out = io.BytesIO()
        im.save(out, format='PNG')
        return out.getvalue()

    def test_weak_turns_dark_and_the_rest_gets_brighter(self):
        def grey(*how):
            return list(pixels(colours.stand_out(self.picture(), *how))[1][::3])
        self.assertEqual(grey(0, 1), list(range(256)))
        hidden = grey(40, 1)
        self.assertEqual(set(hidden[:103]), {0})
        self.assertEqual((hidden[255], hidden), (255, sorted(hidden)))
        self.assertGreater(hidden[110], 0)
        bright = grey(40, 4)
        self.assertEqual(set(bright[:103]), {0})
        self.assertEqual(set(bright[145:]), {255})
        self.assertGreater(bright[120], hidden[120])

    def test_choices_are_checked(self):
        self.assertEqual(colours.wanted('v=change&t=1'), (0, 1))
        self.assertEqual(colours.wanted('v=change&hide=80&contrast=10'), (80, 10))
        for q in ('hide=81', 'hide=-1', 'hide=x', 'contrast=0', 'contrast=11', 'contrast=1.5', 'hide=%D9%A3'):
            with self.assertRaises(ValueError, msg=q):
                colours.wanted(q)

    def test_all_three_views_and_full_detail_follow_the_sliders_and_the_stored_map_does_not_change(self):
        with App(FAKE_SECONDS='1') as a:
            a.ask('start', {'band': '9', 'minutes': 2})
            name = a.until(lambda: not a.state()['job'] and a.state()['maps'], 'the map')[0]['name']
            for view in ('plain', 'even', 'change'):
                for path in ('maps/', 'full/'):
                    at = path + name + '?v=' + view
                    was = a.ask(at)[1]
                    code, now = a.ask(at + '&hide=30&contrast=3')
                    self.assertEqual(code, 200)
                    self.assertEqual(pixels(now)[0], pixels(was)[0])
                    self.assertNotEqual(pixels(now)[1], pixels(was)[1], at)
                    self.assertEqual(a.ask(at)[1], was)
                    self.assertEqual(a.ask(at + '&hide=99')[0], 400)


if __name__ == '__main__':
    unittest.main()
