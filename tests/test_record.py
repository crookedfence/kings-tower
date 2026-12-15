import hashlib
import json
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from kings_tower import config, record

PLAN = {"date": "2026-12-09", "version": "premarket", "side": "long", "target_level": "ONH",
        "entry": 26_400.0, "stop": 26_300.0, "tp1": 26_500.75, "stop_pts": 100.0, "size_mnq": 2}
OPEN_PLAN = {**PLAN, "version": "open", "entry": 26_420.0}
LEVELS = {"date": "2026-12-09", "onh": 26_501.0, "onl": 26_210.0}
JOURNAL = {"date": "2026-12-09", "call": "ONH", "first_touch": "ONH", "first_touch_time": "10:12",
           "call_correct": 1, "sim_e1b_result": "TP1 10:12", "sim_e1b_usd": 198.0}


def make_notebook(home: Path, plans=(PLAN,), journal=(JOURNAL,), levels=(LEVELS,)) -> Path:
    (home / "kings_call").mkdir(parents=True, exist_ok=True)
    (home / "kings_call" / "engine.py").write_text("# strategy\n", encoding="utf-8")
    (home / "data").mkdir(parents=True, exist_ok=True)
    db = home / "data" / "kings_call.db"
    connection = sqlite3.connect(db)
    for table in ("levels", "calls", "plans"):
        connection.execute(
            f"CREATE TABLE IF NOT EXISTS {table} (date TEXT, version TEXT, data TEXT, "
            "PRIMARY KEY (date, version))")
    connection.execute("CREATE TABLE IF NOT EXISTS journal (date TEXT PRIMARY KEY, data TEXT)")
    for row in levels:
        connection.execute("INSERT INTO levels VALUES (?,?,?)",
                           (row["date"], "premarket", json.dumps(row)))
    for row in plans:
        connection.execute("INSERT INTO plans VALUES (?,?,?)",
                           (row["date"], row["version"], json.dumps(row)))
    for row in journal:
        connection.execute("INSERT INTO journal VALUES (?,?)", (row["date"], json.dumps(row)))
    connection.commit()
    connection.close()
    return db


class NotebookTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / "kings-call-python"

    def test_reads_rows_and_marks_the_source(self):
        make_notebook(self.home)
        found = record.read_notebook(self.home)
        self.assertEqual(found.source, "notebook")
        self.assertTrue(found.available)
        self.assertEqual(record.plan_for(found, "2026-12-09")["entry"], 26_400.0)
        self.assertEqual(record.levels_for(found, "2026-12-09")["onh"], 26_501.0)
        self.assertEqual(record.journal_for(found, "2026-12-09")["first_touch"], "ONH")

    def test_open_preferred_over_premarket(self):
        make_notebook(self.home, plans=(PLAN, OPEN_PLAN))
        found = record.read_notebook(self.home)
        self.assertEqual(record.plan_for(found, "2026-12-09")["entry"], 26_420.0)

    def test_read_cannot_change_the_database(self):
        db = make_notebook(self.home)
        before = hashlib.sha256(db.read_bytes()).hexdigest()
        record.read_notebook(self.home)
        after = hashlib.sha256(db.read_bytes()).hexdigest()
        self.assertEqual(before, after)
        reader = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        self.addCleanup(reader.close)
        with self.assertRaises(sqlite3.OperationalError):
            reader.execute("INSERT INTO journal VALUES ('2026-12-10', '{}')")

    def test_empty_notebook_says_why(self):
        make_notebook(self.home, plans=(), journal=(), levels=())
        found = record.read_notebook(self.home)
        self.assertFalse(found.available)
        self.assertIn("no rows", found.reason)

    def test_a_folder_with_a_space_still_opens_read_only(self):
        home = Path(self.temp.name) / "kings call folder"
        db = make_notebook(home)
        before = hashlib.sha256(db.read_bytes()).hexdigest()
        found = record.read_notebook(home)
        self.assertTrue(found.available)
        self.assertEqual(record.plan_for(found, "2026-12-09")["entry"], 26_400.0)
        self.assertEqual(hashlib.sha256(db.read_bytes()).hexdigest(), before)

    def test_missing_database_does_not_create_it(self):
        (self.home / "kings_call").mkdir(parents=True)
        found = record.read_notebook(self.home)
        self.assertFalse(found.available)
        self.assertFalse((self.home / "data" / "kings_call.db").exists())

    def test_seed_file_is_used_when_the_database_is_empty(self):
        make_notebook(self.home, plans=(), journal=(), levels=())
        (self.home / "seed").mkdir(parents=True, exist_ok=True)
        (self.home / "seed" / "kings_call_record.json").write_text(json.dumps({
            "daily_levels": [LEVELS], "onl_calls": [], "trade_plans": [PLAN], "journal": [JOURNAL],
        }), encoding="utf-8")
        settings = config.Settings(kings_call_home=str(self.home))
        found = record.load(settings)
        self.assertEqual(found.source, "record-file")
        self.assertTrue(found.available)


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_find_home(self):
        folder = self.root / "kc"
        (folder / "kings_call").mkdir(parents=True)
        (folder / "kings_call" / "engine.py").write_text("", encoding="utf-8")
        self.assertEqual(record.find_home(config.Settings(kings_call_home=str(folder))), folder)

    def test_a_wrong_explicit_path_is_reported_not_replaced(self):
        empty = self.root / "nothing"
        empty.mkdir()
        self.assertIsNone(record.find_home(config.Settings(kings_call_home=str(empty))))

    def test_load_falls_back_to_the_sample(self):
        settings = config.Settings(kings_call_home=str(self.root / "nothing"))
        found = record.load(settings)
        self.assertEqual(found.source, "sample")
        self.assertTrue(found.available)
        self.assertIn("No King's Call folder", found.reason)

    def test_demo_never_reads_a_notebook(self):
        folder = self.root / "kc"
        make_notebook(folder)
        found = record.load(config.Settings(kings_call_home=str(folder), demo=True))
        self.assertEqual(found.source, "sample")


class SummaryTests(unittest.TestCase):
    def test_summary_counts(self):
        journal = [
            {"date": "2026-12-01", "call_correct": 1, "sim_usd": 100.0},
            {"date": "2026-12-02", "call_correct": 0, "sim_e1b_usd": -50.0},
            {"date": "2026-12-03", "sim_usd": 25.0},
            {"date": "2026-12-04", "call_correct": True, "sim_usd": 10.0},
        ]
        summary = record.summary(journal)
        self.assertEqual(summary["wins"], 2)
        self.assertEqual(summary["losses"], 1)
        self.assertEqual(summary["label"], "2-1")
        self.assertEqual(summary["sim_pnl"], 60.0)
        self.assertEqual(summary["graded_days"], 3)
        self.assertEqual(summary["best"], 100.0)
        self.assertEqual(summary["worst"], -50.0)

    def test_empty_summary(self):
        summary = record.summary([])
        self.assertEqual(summary["label"], "—")
        self.assertIsNone(summary["win_rate"])
        self.assertIsNone(summary["sim_pnl"])

    def test_sample_record_is_dated_today(self):
        import datetime as dt

        today = dt.date(2026, 12, 9)
        found = record.sample_record(today)
        self.assertTrue(found.plans)
        self.assertEqual(record.plan_for(found, today.isoformat())["target_level"], "ONH")


if __name__ == "__main__":
    unittest.main()
