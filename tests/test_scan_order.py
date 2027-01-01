"""The scan order of an aerial plan: sequential, randomize, or rotate."""
import json
import time
import unittest
from datetime import date, timedelta

from helper import App

RANGES = [[670, 830], [970, 1130], [370, 530], [70, 230]]
PLAN = {'mode': 'aerial', 'ranges': RANGES, 'scans': 4, 'length': 500, 'now': True}
TODAY = date.fromisoformat(time.strftime('%Y-%m-%d'))   # in the time zone of the tests
ONE = timedelta(days=1)


def order(s):
    return [[x['lo'], x['hi']] for x in s['slots']]


def turns(s):
    return [(x['day'], [x['lo'], x['hi']]) for x in s['turns']]


def days_later(a, n):
    """What the app finds when it runs again n days later: its plan is n days older."""
    a.stop()
    for p in a.data.rglob('daily-*%s*' % TODAY):
        p.rename(p.with_name(p.name.replace(str(TODAY), str(TODAY - n * ONE))))
    f = a.data / 'settings.json'
    c = json.loads(f.read_text())
    c.update(date=str(TODAY - ONE), paused='')
    for plan in (c['today'], c['next']):
        if 'first' in plan:
            plan['first'] = str(date.fromisoformat(plan['first']) - n * ONE)
    f.write_text(json.dumps(c))
    a.start()
    a.until(lambda: json.loads(f.read_text())['date'] == str(TODAY), 'the new day')


def picture(a, name):
    """Stop after a few lines: then the picture comes at once, and not after 10 minutes."""
    a.scanning()
    time.sleep(1.5)
    a.ask('stop', {})
    a.until(lambda: not a.state()['job'] and [m for m in a.state()['maps'] if m['name'].startswith(name) and m['levels']], 'the map ' + name)


class ScanOrder(unittest.TestCase):
    def test_sequential_is_the_same_every_day_and_what_older_plans_do(self):
        with App() as a:
            for plan in (PLAN, {**PLAN, 'run': 'sequential'}):
                self.assertEqual(a.ask('plan', plan)[0], 200)
                self.assertEqual(order(a.state()), RANGES)
                days_later(a, 1)
                self.assertEqual(order(a.state()), RANGES)

    def test_random_has_every_scan_in_another_order_than_the_day_before(self):
        two = [[88, 108], [430, 440]]
        with App() as a:
            self.assertEqual(a.ask('plan', {**PLAN, 'ranges': two, 'scans': 2, 'run': 'random'})[0], 200)
            last = order(a.state())
            for _ in range(5):   # with two ranges, chance alone would repeat one of these
                days_later(a, 1)
                self.assertEqual(order(a.state()), last[::-1])
                last = last[::-1]
            self.assertEqual(a.state()['form']['order'], two, 'the planner keeps the list')
            a.ask('plan', {**PLAN, 'ranges': [[88, 108]], 'scans': 3, 'run': 'random'})   # no other order is possible
            self.assertEqual(order(a.state()), [[88, 108]] * 3)

    def test_random_keeps_its_order_when_the_app_starts_again(self):
        with App() as a:
            a.ask('plan', {**PLAN, 'run': 'random'})
            was = order(a.state())
            self.assertEqual(sorted(was), sorted(RANGES))
            a.stop()
            a.start()
            self.assertEqual(order(a.state()), was)

    def test_start_today_again_keeps_the_random_order_of_today(self):
        with App() as a:
            a.ask('plan', {**PLAN, 'run': 'random'})
            was = order(a.state())
            for _ in range(4):
                a.ask('plan', {**PLAN, 'run': 'random', 'comment': 'Attic', 'step': 50})
                self.assertEqual(order(a.state()), was)
                self.assertEqual({x['step'] for x in a.state()['slots']}, {50})

    def test_rotate_that_starts_a_day_early_begins_with_the_first_range(self):
        with App() as a:
            a.ask('plan', {**PLAN, 'run': 'rotate', 'now': False})
            days_later(a, 0)   # a long scan that passed midnight: tomorrow's plan is taken today
            self.assertEqual(turns(a.state())[0], (str(TODAY), RANGES[0]))

    def test_rotate_runs_one_range_per_day_and_begins_again(self):
        with App() as a:
            self.assertEqual(a.ask('plan', {**PLAN, 'run': 'rotate'})[0], 200)
            for n in range(5):
                a.scanning()
                s = a.state()
                self.assertEqual(turns(s), [(str(TODAY + i * ONE), RANGES[(n + i) % 4]) for i in range(4)])
                self.assertEqual((s['job']['label'], s['job']['end']), ('%d to %d MHz' % tuple(RANGES[n % 4]), '00:00'))
                days_later(a, 1)

    def test_rotate_from_tomorrow_leaves_today_alone(self):
        with App() as a:
            a.ask('plan', PLAN)
            a.ask('plan', {**PLAN, 'run': 'rotate', 'now': False})
            self.assertEqual((order(a.state()), turns(a.state())), (RANGES, []))
            days_later(a, 1)
            self.assertEqual(turns(a.state())[0], (str(TODAY), RANGES[0]))
            a.ask('plan', {**PLAN, 'ranges': RANGES[2:], 'run': 'rotate', 'now': False})
            self.assertEqual(turns(a.state()), [(str(TODAY), RANGES[0]), (str(TODAY + ONE), RANGES[2]), (str(TODAY + 2 * ONE), RANGES[3])])

    def test_each_day_of_rotate_is_a_scan_of_its_own_in_past_maps(self):
        with App() as a:
            a.ask('plan', {**PLAN, 'run': 'rotate'})
            picture(a, 'daily-670')
            days_later(a, 1)
            picture(a, 'daily-970')
            maps = a.state()['maps']
            self.assertEqual(sorted((m['day'], m['ranges'], m['title'].startswith('Daily: ')) for m in maps),
                             [(str(TODAY - ONE), RANGES[:1], True), (str(TODAY), RANGES[1:2], True)])

    def test_rotate_shows_its_own_map_on_a_day_that_began_with_a_day_plan(self):
        with App() as a:
            (a.data / 'maps' / ('daily-Plan_%s.png' % TODAY)).write_bytes(b'x')
            a.ask('plan', {**PLAN, 'run': 'rotate'})
            picture(a, 'daily-670')
            self.assertTrue(a.state()['current'].startswith('daily-670'))

    def test_an_unknown_order_is_refused(self):
        with App() as a:
            for run in ('backwards', None, ['rotate'], 1):
                self.assertEqual(a.ask('plan', {**PLAN, 'run': run})[0], 400, run)
            self.assertNotIn('plan', a.state()['next'])


if __name__ == '__main__':
    unittest.main()
