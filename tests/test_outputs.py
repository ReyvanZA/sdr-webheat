"""Days to keep output files: one setting for the files that all tools save."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from helper import ROOT, App

sys.path.insert(0, str(ROOT / 'sdr-scan'))
import outputs  # noqa: E402


def saved(data, name, days):
    """A pass of a satellite, that ended so many days ago."""
    d = data / 'pictures' / name
    (d / 'MSU').mkdir(parents=True)
    (d / 'MSU' / 'x.png').write_text('x')
    for f in (d / 'MSU' / 'x.png', d / 'MSU', d):
        os.utime(f, (time.time() - days * 86400,) * 2)
    return d


class Setting(unittest.TestCase):
    def save(self, a, **q):
        return a.ask('settings', {'serial': '00000001', **q})

    def test_it_starts_at_one_day_and_leaves_maps_and_logs_alone(self):
        with App() as a:
            a.stop()
            old, new = saved(a.data, '2026-12-01_120000', 1.1), saved(a.data, '2026-12-02_120000', .9)
            others = [a.data / 'kept' / 'x.csv.gz', a.data / 'maps' / 'x.png']
            for f in others:
                f.write_bytes(b'x')
                os.utime(f, (time.time() - 5 * 86400,) * 2)
            a.start()
            a.until(lambda: not old.exists(), 'the old pictures to go')
            self.assertTrue(new.exists() and all(f.exists() for f in others))
            self.assertEqual(a.ask('settings')[1]['outputs']['value'], '1')
            self.assertEqual(a.ask('tool')[1]['keep'], '1')

    def test_fewer_days_ask_first_when_that_deletes_files(self):
        with App() as a:
            self.assertEqual(self.save(a, outputs='5')[0], 200)
            d = saved(a.data, '2026-12-01_120000', 3)
            self.assertEqual(self.save(a, outputs='4')[0], 200, 'nothing is that old')
            code, body = self.save(a, outputs='2', days='90')
            self.assertEqual((code, list(body['risks']), body['risks']['outputs']['lost']), (409, ['outputs'], 'yes'))
            self.assertEqual(self.save(a, outputs='2', sure=['outputs'])[0], 409, 'a yes to a full disk is not a yes to this')
            self.assertTrue(d.exists())
            now = a.ask('settings')[1]
            self.assertEqual((now['outputs']['value'], now['days']['value']), ('4', '180'), 'all or nothing')
            self.assertEqual(self.save(a, outputs='2', sure=['lost'])[0], 200)
            a.until(lambda: not d.exists(), 'the old pictures to go')

    def test_it_is_checked_and_survives_a_restart(self):
        with App() as a:
            for wrong in ('0', '-1', 'x', '1.5', '3651', ''):
                self.assertEqual(self.save(a, outputs=wrong)[0], 400, wrong)
            self.assertEqual(self.save(a, outputs='31')[1]['risks']['outputs']['best'], '1')
            self.assertEqual(self.save(a, outputs='31', sure=['outputs'])[0], 200)
            self.assertEqual(self.save(a, name='Attic')[0], 200)
            a.stop(); a.start()
            self.assertEqual(a.ask('settings')[1]['outputs']['value'], '31')
            self.assertEqual(json.loads((a.data / 'settings.json').read_text())['outputs'], '31')


class Cleaner(unittest.TestCase):
    def test_what_a_tool_fills_now_stays_and_one_new_file_keeps_a_folder(self):
        with tempfile.TemporaryDirectory() as t:
            data = Path(t)
            busy, mixed, old = (saved(data, n, 3) for n in ('busy', 'mixed', 'old'))
            (mixed / 'new.png').write_text('x')
            single = data / 'pictures' / 'single.mp3'
            single.write_text('x')
            os.utime(single, (time.time() - 3 * 86400,) * 2)
            outputs.Outputs(data, lambda: '1', lambda: 'busy').tidy()
            self.assertTrue(busy.exists() and mixed.exists())
            self.assertFalse(old.exists() or single.exists())

    def test_one_that_cannot_be_deleted_does_not_stop_the_others(self):
        with tempfile.TemporaryDirectory() as t:
            a, b = (saved(Path(t), n, 3) for n in ('a', 'b'))
            real = outputs.shutil.rmtree
            with mock.patch.object(outputs.shutil, 'rmtree', lambda f: real(f) if f != first[0] else (_ for _ in ()).throw(OSError('busy'))):
                first = outputs.Outputs(Path(t), lambda: '1', lambda: '').older(1)
                outputs.Outputs(Path(t), lambda: '1', lambda: '').tidy()
            self.assertEqual([a.exists(), b.exists()].count(True), 1)


if __name__ == '__main__':
    unittest.main()
