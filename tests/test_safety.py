"""The safety promise is a test, not a paragraph."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "kings_tower"

ORDER_WORDS = (
    "place_order", "submit_order", "cancel_order", "replace_order",
    "/orders", "order-entry", "order_entry", "placeOrder", "submitOrder",
)
WRITE_WORDS = ("INSERT INTO", "DELETE FROM", "UPDATE ", "DROP TABLE", "ALTER TABLE")


def sources(*parts):
    for part in parts:
        target = ROOT / part
        if target.is_file():
            yield target
        elif target.is_dir():
            for path in target.rglob("*"):
                if path.suffix in {".py", ".js", ".html", ".css"} and "__pycache__" not in path.parts:
                    yield path


class SafetyTests(unittest.TestCase):
    def test_no_order_route_anywhere(self):
        for path in sources("kings_tower"):
            text = path.read_text(encoding="utf-8")
            for word in ORDER_WORDS:
                self.assertNotIn(word, text, f"{word} in {path}")

    def test_the_notebook_is_opened_read_only(self):
        text = (PACKAGE / "record.py").read_text(encoding="utf-8")
        self.assertIn("mode=ro", text)
        for word in WRITE_WORDS:
            self.assertNotIn(word, text, word)
        for word in ORDER_WORDS:
            self.assertNotIn(word, text, word)

    def test_the_strategy_jobs_are_never_imported(self):
        for path in sources("kings_tower"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("import kings_call", text, path)
            self.assertNotIn("kings_call.jobs", text, path)
            self.assertNotIn("store.put", text, path)

    def test_only_the_window_imports_gtk(self):
        for path in sources("kings_tower"):
            text = path.read_text(encoding="utf-8")
            if path.name == "window.py":
                self.assertIn("require_version", text)
            else:
                self.assertNotIn("import gi", text, path)
                self.assertNotIn("gi.repository", text, path)

    def test_the_http_server_takes_no_writes(self):
        text = (PACKAGE / "server.py").read_text(encoding="utf-8")
        self.assertIn("read only", text)
        self.assertNotIn("do_PUT = do_POST", text)
        self.assertNotIn("do_DELETE = do_POST", text)
        self.assertNotIn("set_share", text)
        self.assertIn("405", text)

    def test_nothing_is_written_into_the_kings_call_folder(self):
        for path in sources("kings_tower"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("kings_call_home', 'w'", text)
            self.assertNotIn('open(home / "data"', text)
        record_text = (PACKAGE / "record.py").read_text(encoding="utf-8")
        self.assertNotIn("write_text", record_text)
        self.assertNotIn("write_bytes", record_text)
        self.assertNotIn("os.chmod", record_text)

    def test_no_hard_coded_user_or_path(self):
        for path in sources("kings_tower"):
            text = path.read_text(encoding="utf-8", errors="replace")
            self.assertNotIn("daddy", text, path)
            self.assertNotIn("/home/", text, path)
            self.assertNotIn("Path.home() / \"kings-tower\"", text, path)

    def test_web_page_has_no_write_calls(self):
        for path in sources("kings_tower/web"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("method=\"post\"", text.lower(), path)
            if path.suffix == ".js":
                self.assertNotIn("fetch(\"/", text.replace('fetch("/api/state"', ""), path)


if __name__ == "__main__":
    unittest.main()
