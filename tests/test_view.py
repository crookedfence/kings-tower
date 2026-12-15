import datetime as dt
import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from kings_tower import clock, config, prices, view


class ViewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.old = {key: os.environ.get(key) for key in ("XDG_CONFIG_HOME", "XDG_STATE_HOME")}
        os.environ["XDG_CONFIG_HOME"] = self.temp.name
        os.environ["XDG_STATE_HOME"] = self.temp.name
        prices.reset_cache()
        self.settings = replace(config.load(), demo=True)
        self.now = dt.datetime(2026, 12, 9, 9, 30, tzinfo=clock.NY)

    def tearDown(self):
        for key, value in self.old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        prices.reset_cache()

    def test_demo_view_shape(self):
        report = view.build(self.settings, now=self.now)
        self.assertTrue(report["ok"])
        self.assertTrue(report["demo"])
        self.assertEqual(report["tape"]["symbol"], "SAMPLE")
        self.assertEqual(len(report["pads"]), 4)
        self.assertEqual(report["pads"][0]["id"], "the_call")
        self.assertEqual(report["focus_day"], "2026-12-09")
        self.assertEqual(report["contract"]["code"], "NQZ6")
        self.assertEqual(report["record_source"]["kind"], "sample")
        self.assertIn("safety", report)
        self.assertEqual(report["hq"]["bots_live"], 1)
        self.assertEqual(report["hq"]["pads_open"], 3)
        for pad in report["pads"][1:]:
            self.assertEqual(pad["status"], "Coming soon")

    def test_public_view_has_no_pin_and_no_paths(self):
        report = view.build(self.settings, now=self.now)
        self.assertIn("share", report)
        clean = view.public(report)
        self.assertNotIn("share", clean)
        text = json.dumps(clean)
        self.assertNotIn("pin", text.lower())
        self.assertNotIn("/home/", text)
        self.assertNotIn(self.temp.name, text)

    def test_offline_tape_is_reported(self):
        offline = prices.Tape(False, [], "offline", "No price tape (URLError).", "now")
        settings = replace(self.settings, demo=False)
        report = view.build(settings, now=self.now, fetcher=lambda: offline)
        self.assertFalse(report["tape"]["ok"])
        self.assertFalse(report["ok"])
        self.assertEqual(report["tape"]["symbol"], "NQ=F")
        self.assertTrue(any("No price tape" in warning for warning in report["warnings"]))
        self.assertIsNotNone(report["pads"][0]["plan"])

    def test_focus_day_moves_to_the_newest_plan(self):
        settings = replace(self.settings, demo=True)
        saturday = dt.datetime(2026, 12, 12, 11, 0, tzinfo=clock.NY)
        report = view.build(settings, now=saturday)
        self.assertEqual(report["focus_day"], "2026-12-11")
        self.assertEqual(report["session"]["phase"], "weekend")
        self.assertTrue(report["session"]["day_trade"])

    def test_status_text_is_short_and_honest(self):
        text = view.status_text(view.build(self.settings, now=self.now))
        self.assertIn("Kings Tower", text)
        self.assertIn("Sample record", text)
        self.assertIn("never places", text)

    def test_performance_and_journal_come_from_the_record(self):
        report = view.build(self.settings, now=self.now)
        self.assertTrue(report["performance"]["journal"])
        self.assertTrue(report["performance"]["cells"])
        self.assertGreater(report["performance"]["summary"]["days"], 0)

    def test_a_wrong_notebook_folder_is_not_a_crash(self):
        settings = replace(self.settings, demo=False, kings_call_home=str(Path(self.temp.name) / "nope"))
        report = view.build(settings, now=self.now,
                            fetcher=lambda: prices.Tape(False, [], "offline", "offline", "now"))
        self.assertFalse(report["ok"])
        self.assertEqual(report["record_source"]["kind"], "sample")


if __name__ == "__main__":
    unittest.main()
