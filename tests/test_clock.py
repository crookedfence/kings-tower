import datetime as dt
import unittest

from kings_tower import clock

NY = clock.NY


class CalendarTests(unittest.TestCase):
    def test_easter(self):
        self.assertEqual(clock.easter(2026), dt.date(2026, 4, 5))
        self.assertEqual(clock.easter(2025), dt.date(2025, 4, 20))

    def test_holidays(self):
        table = clock.holidays(2026)
        self.assertEqual(table[dt.date(2026, 4, 3)], "Good Friday")
        self.assertEqual(table[dt.date(2026, 11, 26)], "Thanksgiving")
        self.assertEqual(table[dt.date(2026, 1, 1)], "New Year's Day")

    def test_weekend_and_holiday_sessions(self):
        self.assertFalse(clock.session("2026-12-12").trade)
        self.assertEqual(clock.session("2026-12-12").reason, "weekend")
        closed = clock.session("2026-12-25")
        self.assertFalse(closed.trade)
        self.assertEqual(closed.reason, "Christmas Day")

    def test_early_close(self):
        early = clock.session("2026-11-27")
        self.assertTrue(early.trade)
        self.assertEqual(early.close_min, clock.EARLY_CLOSE)

    def test_early_close_moves_off_a_weekend(self):
        # 2027-07-04 is a Sunday, so the half day is Friday 2027-07-02.
        early = clock.session("2027-07-02")
        self.assertTrue(early.trade)
        self.assertEqual(early.close_min, clock.EARLY_CLOSE)
        # 2026-07-04 is a Saturday, so Friday 2026-07-03 is a full close.
        self.assertFalse(clock.session("2026-07-03").trade)
        full = clock.session("2026-07-02")
        self.assertTrue(full.trade)
        self.assertEqual(full.close_min, clock.RTH_CLOSE)

    def test_holiday_moved_off_a_weekend(self):
        # 2027-07-04 is a Sunday, so the market closes on Monday the 5th.
        self.assertFalse(clock.session("2027-07-05").trade)


class ContractTests(unittest.TestCase):
    def test_front_quarter(self):
        self.assertEqual(clock.contract_for("2026-12-01").code, "NQZ6")
        self.assertEqual(clock.contract_for("2026-12-19").code, "NQH7")
        self.assertEqual(clock.contract_for("2027-03-01").code, "NQH7")

    def test_override(self):
        spec = clock.contract_for("2026-12-01", "NQH7")
        self.assertEqual((spec.year, spec.month), (2027, 3))
        self.assertEqual(spec.code, "NQH7")
        with self.assertRaises(ValueError):
            clock.contract_for("2026-12-01", "banana")

    def test_third_friday(self):
        self.assertEqual(clock.third_friday(2026, 12), dt.date(2026, 12, 18))


class PhaseTests(unittest.TestCase):
    def at(self, day, hour, minute):
        return dt.datetime(2026, 12, day, hour, minute, tzinfo=NY)

    def test_regular_hours(self):
        phase = clock.phase(self.at(9, 9, 40))
        self.assertEqual(phase.phase, "rth")
        self.assertEqual(phase.trade_day, dt.date(2026, 12, 9))
        self.assertTrue(phase.banner)
        self.assertFalse(clock.phase(self.at(9, 11, 0)).banner)

    def test_evening_halt(self):
        self.assertEqual(clock.phase(self.at(9, 17, 30)).phase, "halt")
        self.assertEqual(clock.phase(self.at(9, 19, 0)).phase, "globex")
        self.assertEqual(clock.trade_day(self.at(9, 19, 0)), dt.date(2026, 12, 10))

    def test_saturday(self):
        self.assertEqual(clock.phase(self.at(12, 11, 0)).phase, "weekend")


class SlotTests(unittest.TestCase):
    def test_due_slots(self):
        now = dt.datetime(2026, 12, 9, 9, 26, tzinfo=NY)
        self.assertEqual(clock.due_slots(now), ["plan"])
        self.assertEqual(clock.due_slots(dt.datetime(2026, 12, 9, 10, 5, tzinfo=NY)), ["update"])
        self.assertEqual(clock.due_slots(dt.datetime(2026, 12, 9, 13, 0, tzinfo=NY)), [])
        self.assertEqual(clock.due_slots(dt.datetime(2026, 12, 12, 9, 26, tzinfo=NY)), [])

    def test_next_slot_skips_the_weekend(self):
        friday_evening = dt.datetime(2026, 12, 11, 18, 30, tzinfo=NY)
        upcoming = clock.next_slot(friday_evening)
        self.assertIsNotNone(upcoming)
        self.assertEqual(upcoming["slot"], "plan")
        self.assertTrue(upcoming["at"].startswith("2026-12-14T09:25"))

    def test_slots_are_the_three_jobs(self):
        self.assertEqual([slot for slot, _hm, _label in clock.SLOTS], ["plan", "update", "grade"])
        self.assertEqual(clock.SLOT_CLOCK["plan"], "09:25")
        self.assertEqual(clock.SLOT_CLOCK["grade"], "16:30")


if __name__ == "__main__":
    unittest.main()
