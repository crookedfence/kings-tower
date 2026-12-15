import datetime as dt
import os
import tempfile
import unittest
from pathlib import Path

from kings_tower import clock, prices, scheduler, state
from kings_tower.config import Settings
from kings_tower.prices import Bar, Tape

NY = clock.NY
DAY = dt.date(2026, 12, 9)


def make_tape(day: dt.date = DAY, high: float = 26_500.0, low: float = 26_200.0,
              reach: float | None = None) -> Tape:
    rows = []
    start = dt.datetime(day.year, day.month, day.day, 18, 0, tzinfo=NY) - dt.timedelta(days=1)
    for index in range(16 * 60):
        moment = start + dt.timedelta(minutes=index)
        centre = (high + low) / 2
        rows.append(Bar(moment, centre, centre + 4, centre - 4, centre))
    rows.append(Bar(dt.datetime(day.year, day.month, day.day, 8, 0, tzinfo=NY),
                    low + 10, high, low, high - 5))
    rows.append(Bar(dt.datetime(day.year, day.month, day.day, 9, 10, tzinfo=NY),
                    high - 40, high - 30, high - 60, high - 30))
    session_start = dt.datetime(day.year, day.month, day.day, 9, 30, tzinfo=NY)
    for index in range(60):
        moment = session_start + dt.timedelta(minutes=index)
        top = reach if reach is not None and index > 5 else high - 20
        rows.append(Bar(moment, high - 25, top, low + 40, high - 30))
    return Tape(True, rows, "test", "", "now")


class SlotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name) / "runs"
        self.home = Path(self.temp.name) / "kings-call-python"
        self.home.mkdir()
        self.settings = Settings(demo=False, kings_call_home=str(self.home))
        prices.reset_cache()
        self.addCleanup(prices.reset_cache)

    def run_at(self, slot, hour, minute, tape=None):
        moment = dt.datetime(DAY.year, DAY.month, DAY.day, hour, minute, tzinfo=NY)
        tape = tape or make_tape()
        return scheduler.run_slot(slot, self.settings, now=moment,
                                  fetcher=lambda: tape, base=self.base)

    def test_plan_is_written_to_the_tower_state_only(self):
        result = self.run_at("plan", 9, 26)
        self.assertTrue(result["ok"], result)
        day = state.read_day(DAY, self.base)
        self.assertIn("plan", day)
        self.assertEqual(day["plan"]["levels"]["onh"], 26_500.0)
        self.assertGreater(day["plan"]["plan"]["size"], 0)
        self.assertEqual(list(self.home.rglob("*")), [])

    def test_update_follows_plan(self):
        self.run_at("plan", 9, 26)
        result = self.run_at("update", 10, 1, tape=make_tape(reach=26_400))
        self.assertTrue(result["ok"], result)
        day = state.read_day(DAY, self.base)
        self.assertEqual(day["update"]["plan"]["version"], "open")
        self.assertIn("plan", day)

    def test_grade_records_the_first_touch(self):
        self.run_at("plan", 9, 26)
        result = self.run_at("grade", 16, 31, tape=make_tape(reach=26_520))
        self.assertTrue(result["ok"], result)
        day = state.read_day(DAY, self.base)
        self.assertEqual(day["grade"]["grade"]["first_touch"], "ONH")
        self.assertTrue(day["grade"]["grade"]["correct"])

    def test_a_midnight_tape_is_not_saved(self):
        rows = []
        midnight = dt.datetime(DAY.year, DAY.month, DAY.day, 0, 9, tzinfo=NY)
        for index in range(10 * 60):
            moment = midnight + dt.timedelta(minutes=index)
            rows.append(Bar(moment, 26_400, 26_900, 26_100, 26_400))
        truncated = Tape(True, rows, "test", "", "now")
        result = self.run_at("plan", 9, 26, tape=truncated)
        self.assertFalse(result["ok"], result)
        self.assertIn("Nothing written", result["note"])
        self.assertFalse(state.day_path(DAY, self.base).exists())

    def test_offline_tape_writes_nothing(self):
        offline = prices.Tape(False, [], "offline", "No price tape (URLError).", "now")
        result = self.run_at("plan", 9, 26, tape=offline)
        self.assertFalse(result["ok"])
        self.assertIn("No price tape", result["note"])
        self.assertFalse(state.day_path(DAY, self.base).exists())

    def test_weekend_is_not_a_trading_day(self):
        saturday = dt.datetime(2026, 12, 12, 9, 26, tzinfo=NY)
        result = scheduler.run_slot("plan", self.settings, now=saturday,
                                    fetcher=make_tape, base=self.base)
        self.assertFalse(result["ok"])
        self.assertIn("not a trading day", result["note"])

    def test_a_late_wake_runs_missed_jobs_and_not_the_future_one(self):
        moment = dt.datetime(DAY.year, DAY.month, DAY.day, 13, 0, tzinfo=NY)
        scheduler.serve(self.settings, poll=0.01, now_fn=lambda: moment, max_loops=1,
                        fetcher=make_tape, base=self.base)
        day = state.read_day(DAY, self.base)
        self.assertIsNotNone(day.get("plan"))
        self.assertIsNotNone(day.get("update"))
        self.assertIsNone(day.get("grade"))

    def test_saturday_finishes_friday(self):
        friday = dt.date(2026, 12, 11)
        saturday = dt.datetime(2026, 12, 12, 11, 0, tzinfo=NY)
        scheduler.serve(self.settings, poll=0.01, now_fn=lambda: saturday, max_loops=1,
                        fetcher=lambda: make_tape(friday), base=self.base)
        day = state.read_day(friday, self.base)
        self.assertIn("plan", day)
        self.assertIn("update", day)
        self.assertIn("grade", day)
        self.assertFalse(state.day_path(dt.date(2026, 12, 12), self.base).exists())

    def test_sunday_does_not_retry_friday(self):
        sunday = dt.datetime(2026, 12, 13, 11, 0, tzinfo=NY)
        calls = []

        def fetcher():
            calls.append(1)
            return make_tape()

        scheduler.serve(self.settings, poll=0.01, now_fn=lambda: sunday, max_loops=1,
                        fetcher=fetcher, base=self.base)
        self.assertEqual(calls, [])

    def test_a_failed_job_is_not_retried_immediately(self):
        moment = dt.datetime(DAY.year, DAY.month, DAY.day, 9, 26, tzinfo=NY)
        calls = []
        offline = prices.Tape(False, [], "offline", "No price tape (URLError).", "now")

        def fetcher():
            calls.append(1)
            return offline

        scheduler.serve(self.settings, poll=0.01, now_fn=lambda: moment, max_loops=2,
                        fetcher=fetcher, base=self.base)
        # Yesterday's three jobs plus today's plan, once each. The second pass waits.
        self.assertEqual(len(calls), 4)

    def test_grade_keeps_the_stored_call(self):
        levels = {"onh": 26500.0, "onl": 26200.0, "onh_time": "08:00", "onl_time": "21:00",
                  "bars": 100, "window": "18:00 to 09:25 ET"}
        plan = {"version": "premarket", "side": "short", "target": "ONL", "entry": 26350.0,
                "stop": 26440.0, "tp1": 26200.25, "stop_pts": 90.0, "size": 1, "skip": ""}
        call = {"side": "short", "target": "ONL", "anchor": 26349.9, "confidence": 0.5,
                "dist_target": 149.9, "dist_other": 150.1, "position": 0.5}
        state.write_slot(DAY.isoformat(), "plan",
                         {"levels": levels, "plan": plan, "call": call, "note": "stored"},
                         base=self.base)
        result = self.run_at("grade", 16, 31, tape=make_tape(reach=26520.0))
        self.assertTrue(result["ok"], result)
        grade = state.read_day(DAY, self.base)["grade"]["grade"]
        self.assertEqual(grade["first_touch"], "ONH")
        self.assertIs(grade["correct"], False)

    def test_clock_runs_each_slot_once(self):
        moment = dt.datetime(DAY.year, DAY.month, DAY.day, 9, 26, tzinfo=NY)
        scheduler.serve(self.settings, poll=1, now_fn=lambda: moment, max_loops=1,
                        fetcher=make_tape, base=self.base)
        self.assertIn("plan", state.read_day(DAY, self.base))
        before = state.day_path(DAY, self.base).stat().st_mtime_ns
        scheduler.serve(self.settings, poll=1, now_fn=lambda: moment, max_loops=1,
                        fetcher=make_tape, base=self.base)
        self.assertEqual(state.day_path(DAY, self.base).stat().st_mtime_ns, before)


class StateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)

    def test_write_read_and_merge(self):
        state.write_slot("2026-12-09", "plan", {"note": "one"}, base=self.base)
        state.write_slot("2026-12-09", "grade", {"note": "two"}, base=self.base)
        day = state.read_day("2026-12-09", self.base)
        self.assertIsNotNone(day["plan"])
        self.assertIsNotNone(day["grade"])
        self.assertEqual(day["notes"], ["one", "two"])

    def test_bad_slot_is_refused(self):
        with self.assertRaises(ValueError):
            state.write_slot("2026-12-09", "lunch", {}, base=self.base)

    def test_missing_day_is_empty(self):
        self.assertEqual(state.read_day("2026-01-01", self.base), {})


if __name__ == "__main__":
    unittest.main()
