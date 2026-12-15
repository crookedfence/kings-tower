import datetime as dt
import unittest

from kings_tower import clock, trade
from kings_tower import prices
from kings_tower.prices import Bar, chart_url

NY = clock.NY
DAY = dt.date(2026, 12, 9)


def bar(hour, minute, high, low, close=None, open_=None):
    moment = dt.datetime(DAY.year, DAY.month, DAY.day, hour, minute, tzinfo=NY)
    close = close if close is not None else (high + low) / 2
    open_ = open_ if open_ is not None else close
    return Bar(moment, open_, high, low, close)


def overnight_bars():
    rows = []
    night = dt.datetime(2026, 12, 8, 18, 0, tzinfo=NY)
    for index in range(200):
        moment = night + dt.timedelta(minutes=index)
        centre = 26_300 + (index % 40) * 2
        rows.append(Bar(moment, centre, centre + 6, centre - 6, centre))
    rows.append(Bar(dt.datetime(2026, 12, 9, 8, 0, tzinfo=NY), 26_400, 26_500, 26_395, 26_480))
    rows.append(Bar(dt.datetime(2026, 12, 9, 9, 0, tzinfo=NY), 26_480, 26_490, 26_200, 26_220))
    return rows


class LevelTests(unittest.TestCase):
    def test_overnight_range(self):
        levels = trade.overnight(overnight_bars(), DAY, "09:25")
        self.assertIsNotNone(levels)
        self.assertEqual(levels.onh, 26_500)
        self.assertEqual(levels.onl, 26_200)
        self.assertGreater(levels.bars, 100)
        self.assertEqual(levels.range, 300)

    def test_not_enough_bars_is_honest(self):
        self.assertIsNone(trade.overnight([], DAY, "09:25"))

    def test_a_tape_that_starts_at_midnight_is_not_a_full_overnight(self):
        rows = []
        midnight = dt.datetime(2026, 12, 9, 0, 9, tzinfo=NY)
        for index in range(9 * 60):
            moment = midnight + dt.timedelta(minutes=index)
            rows.append(Bar(moment, 26_400, 26_900, 26_100, 26_400))
        self.assertGreater(len(rows), 30)
        self.assertIsNone(trade.overnight(rows, DAY, "09:25"))

    def test_bars_before_the_evening_open_are_ignored(self):
        # A longer price download must not move the overnight high or low.
        rows = overnight_bars()
        rows.append(Bar(dt.datetime(2026, 12, 8, 12, 0, tzinfo=NY), 26_000, 27_000, 25_000, 26_000))
        levels = trade.overnight(rows, DAY, "09:25")
        self.assertEqual(levels.onh, 26_500)
        self.assertEqual(levels.onl, 26_200)

    def test_tick_round(self):
        self.assertEqual(trade.tick_round(26_300.13), 26_300.25)
        self.assertEqual(trade.tick_round(26_300.11), 26_300.0)


class CallTests(unittest.TestCase):
    def setUp(self):
        self.levels = trade.Levels(onh=26_500, onl=26_200, onh_time="08:00", onl_time="09:00",
                                   bars=120, window="18:00-09:25 ET")

    def test_nearer_level_is_the_call(self):
        call = trade.call_for(self.levels, 26_450)
        self.assertEqual(call.target, "ONH")
        self.assertEqual(call.side, "long")
        self.assertEqual(call.dist_target, 50)
        self.assertGreater(call.confidence, 0.5)

    def test_other_side(self):
        call = trade.call_for(self.levels, 26_240)
        self.assertEqual(call.target, "ONL")
        self.assertEqual(call.side, "short")

    def test_middle_is_a_coin_flip(self):
        call = trade.call_for(self.levels, 26_350)
        self.assertAlmostEqual(call.confidence, 0.5, places=2)


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.levels = trade.Levels(onh=26_500, onl=26_200, onh_time="08:00", onl_time="09:00",
                                   bars=120, window="18:00-09:25 ET")
        self.call = trade.call_for(self.levels, 26_450)

    def test_long_plan_points(self):
        plan = trade.make_plan(self.levels, self.call, 26_450)
        self.assertEqual(plan.version, "premarket")
        self.assertEqual(plan.entry, 26_450)
        self.assertEqual(plan.tp1, 26_499.75)
        self.assertEqual(plan.stop_pts, 90.0)
        self.assertEqual(plan.stop, 26_360)
        self.assertFalse(plan.skipped)
        self.assertIn(plan.size, (1, 2, 3))
        self.assertAlmostEqual(plan.risk_usd, plan.size * (90 * 2 + 2 * 0.25 * 2 + 1.5), places=2)

    def test_short_plan_points(self):
        call = trade.call_for(self.levels, 26_240)
        plan = trade.make_plan(self.levels, call, 26_240)
        self.assertEqual(plan.side, "short")
        self.assertEqual(plan.tp1, 26_200.25)
        self.assertEqual(plan.stop, 26_330)

    def test_level_too_close_is_skipped(self):
        plan = trade.make_plan(self.levels, self.call, 26_495)
        self.assertTrue(plan.skipped)
        self.assertIn("10 points", plan.skip)

    def test_plan_round_trip(self):
        plan = trade.make_plan(self.levels, self.call, 26_450)
        again = trade.plan_from_dict(plan.to_dict())
        self.assertEqual(again.entry, plan.entry)
        self.assertEqual(again.stop_pts, plan.stop_pts)
        self.assertEqual(again.size, plan.size)
        self.assertIsNone(trade.plan_from_dict({"entry": 1}))

    def test_levels_round_trip(self):
        again = trade.levels_from_dict(self.levels.to_dict())
        self.assertEqual(again.onh, self.levels.onh)
        self.assertIsNone(trade.levels_from_dict({"onh": 10}))


class GradeTests(unittest.TestCase):
    def setUp(self):
        self.levels = trade.Levels(onh=26_500, onl=26_200, onh_time="08:00", onl_time="09:00",
                                   bars=120, window="18:00-09:25 ET")
        self.call = trade.call_for(self.levels, 26_450)
        self.plan = trade.make_plan(self.levels, self.call, 26_450)

    def session(self, rows):
        start = dt.datetime(DAY.year, DAY.month, DAY.day, 9, 31, tzinfo=NY)
        return [Bar(start + dt.timedelta(minutes=index), close, high, low, close)
                for index, (high, low, close) in enumerate(rows)]

    def test_target_hit(self):
        rows = self.session([(26_470, 26_430, 26_450)] * 20 + [(26_520, 26_460, 26_510)] * 20)
        result = trade.grade(self.levels, self.call, self.plan, rows, DAY)
        self.assertEqual(result.first_touch, "ONH")
        self.assertTrue(result.correct)
        self.assertEqual(result.result.split()[0], "target")
        self.assertGreater(result.sim_usd, 0)
        self.assertEqual(result.size, self.plan.size)

    def test_stop_hit_first(self):
        rows = self.session([(26_470, 26_430, 26_450)] * 20 + [(26_440, 26_330, 26_340)] * 20)
        result = trade.grade(self.levels, self.call, self.plan, rows, DAY)
        self.assertEqual(result.result.split()[0], "stop")
        self.assertLess(result.sim_usd, 0)

    def test_time_exit_when_neither_level_breaks(self):
        rows = self.session([(26_470, 26_420, 26_450)] * 40)
        result = trade.grade(self.levels, self.call, self.plan, rows, DAY)
        self.assertEqual(result.first_touch, "neither")
        self.assertIsNone(result.correct)
        self.assertEqual(result.result.split()[0], "time")

    def test_short_session_is_not_graded(self):
        self.assertIsNone(trade.grade(self.levels, self.call, self.plan, [], DAY))

    def test_first_touch_helper(self):
        rows = self.session([(26_510, 26_450, 26_505)] * 40)
        found = trade.first_touch(rows, self.levels)
        self.assertEqual(found["first"], "ONH")
        self.assertFalse(found["both"])


class ChartWindowTests(unittest.TestCase):
    def test_the_tape_asks_for_two_days(self):
        url = chart_url()
        self.assertIn("range=2d", url)
        self.assertIn("interval=1m", url)
        self.assertIn("NQ%3DF", url)

    def test_a_job_asks_for_five_days(self):
        self.assertEqual(prices.JOB_RANGE, "5d")
        self.assertIn("range=5d", chart_url(span=prices.JOB_RANGE))


if __name__ == "__main__":
    unittest.main()
