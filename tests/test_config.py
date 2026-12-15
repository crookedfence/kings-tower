import json
import os
import tempfile
import unittest
from pathlib import Path

from kings_tower import cli, config, record


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.old = {key: os.environ.get(key) for key in ("XDG_CONFIG_HOME", "XDG_STATE_HOME")}
        os.environ["XDG_CONFIG_HOME"] = self.temp.name
        os.environ["XDG_STATE_HOME"] = self.temp.name
        for key in ("KINGS_TOWER_CONFIG", "KINGS_TOWER_DEMO", "KINGS_CALL_HOME"):
            os.environ.pop(key, None)

    def tearDown(self):
        for key, value in self.old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_first_run_creates_a_private_config_with_a_pin(self):
        path = config.config_path()
        self.assertFalse(path.exists())
        settings = config.load()
        self.assertTrue(path.is_file())
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertFalse(settings.share.enabled)
        self.assertTrue(settings.share.pin.isdigit())
        self.assertEqual(len(settings.share.pin), 6)
        self.assertEqual(settings.share.port, config.DEFAULT_PORT)
        self.assertIn("kings-tower", str(path))

    def test_config_is_not_recreated_or_changed_on_second_load(self):
        first = config.load()
        path = config.config_path()
        stamp = path.stat().st_mtime_ns
        second = config.load()
        self.assertEqual(first.share.pin, second.share.pin)
        self.assertEqual(path.stat().st_mtime_ns, stamp)

    def test_broken_file_falls_back_to_defaults(self):
        path = config.config_path()
        path.parent.mkdir(parents=True)
        path.write_text("{not json", encoding="utf-8")
        settings = config.load()
        self.assertEqual(settings.share.port, config.DEFAULT_PORT)
        self.assertTrue(settings.share.pin.isdigit())
        again = config.load()
        self.assertEqual(again.share.pin, settings.share.pin)
        saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(saved["share"]["pin"], settings.share.pin)

    def test_a_placeholder_pin_is_replaced_once(self):
        path = config.config_path()
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"share": {"pin": "CHANGE-ME", "port": 9000}}), encoding="utf-8")
        first = config.load()
        self.assertEqual(first.share.port, 9000)
        self.assertTrue(first.share.pin.isdigit())
        self.assertNotEqual(first.share.pin, "CHANGE-ME")
        second = config.load()
        self.assertEqual(second.share.pin, first.share.pin)

    def test_the_example_file_has_no_usable_pin(self):
        example = Path(__file__).resolve().parent.parent / "config.example.json"
        raw = json.loads(example.read_text(encoding="utf-8"))
        with self.assertRaises(config.ConfigError):
            config.clean_pin(raw["share"]["pin"])
        self.assertNotIn("482913", example.read_text(encoding="utf-8"))

    def test_round_trip(self):
        settings = config.load()
        settings = config.set_share(settings, enabled=True, bind="127.0.0.1", port=9000)
        again = config.load()
        self.assertTrue(again.share.enabled)
        self.assertEqual(again.share.bind, "127.0.0.1")
        self.assertEqual(again.share.port, 9000)
        self.assertEqual(again.share.pin, settings.share.pin)

    def test_address_and_port_validation(self):
        self.assertEqual(config.clean_bind("0.0.0.0"), "0.0.0.0")
        self.assertEqual(config.clean_bind("192.168.1.20"), "192.168.1.20")
        with self.assertRaises(config.ConfigError):
            config.clean_bind("8.8.8.8")
        with self.assertRaises(config.ConfigError):
            config.clean_bind("not an address")
        self.assertEqual(config.clean_port(8765), 8765)
        for bad in (80, 0, 70000, "x"):
            with self.assertRaises(config.ConfigError):
                config.clean_port(bad)

    def test_demo_environment_sets_demo(self):
        os.environ["KINGS_TOWER_DEMO"] = "1"
        self.assertTrue(config.load().demo)

    def test_no_user_name_in_default_paths(self):
        text = Path(config.__file__).read_text(encoding="utf-8")
        self.assertNotIn("/home/", text)
        self.assertNotIn("daddy", text)


class HomeTests(unittest.TestCase):
    """The folder command checks the folder before it saves anything."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.old = {key: os.environ.get(key) for key in ("XDG_CONFIG_HOME", "XDG_STATE_HOME")}
        os.environ["XDG_CONFIG_HOME"] = self.temp.name
        os.environ["XDG_STATE_HOME"] = self.temp.name
        for key in ("KINGS_TOWER_CONFIG", "KINGS_TOWER_DEMO", "KINGS_CALL_HOME"):
            os.environ.pop(key, None)

    def tearDown(self):
        for key, value in self.old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def make_folder(self, name="kings-call-python"):
        folder = Path(self.temp.name) / name
        (folder / "kings_call").mkdir(parents=True)
        (folder / "kings_call" / "engine.py").write_text("", encoding="utf-8")
        return folder

    def test_a_real_folder_is_saved_and_used(self):
        folder = self.make_folder()
        settings = config.set_home(config.load(), str(folder))
        self.assertEqual(settings.kings_call_home, str(folder))
        again = config.load()
        self.assertEqual(again.kings_call_home, str(folder))
        self.assertEqual(record.find_home(again), folder)

    def test_a_wrong_folder_is_refused_and_nothing_is_saved(self):
        config.load()
        before = config.config_path().read_text(encoding="utf-8")
        empty = Path(self.temp.name) / "empty"
        empty.mkdir()
        with self.assertRaises(config.ConfigError):
            config.set_home(config.load(), str(empty))
        with self.assertRaises(config.ConfigError):
            config.set_home(config.load(), str(Path(self.temp.name) / "missing"))
        self.assertEqual(config.config_path().read_text(encoding="utf-8"), before)

    def test_clear_removes_the_saved_folder(self):
        folder = self.make_folder()
        self.assertEqual(cli.main(["folder", str(folder)]), 0)
        self.assertEqual(config.load().kings_call_home, str(folder))
        self.assertEqual(cli.main(["folder", "--clear"]), 0)
        self.assertEqual(config.load().kings_call_home, "")
        self.assertNotEqual(record.find_home(config.load()), folder)

    def test_clear_with_a_path_is_refused(self):
        folder = self.make_folder()
        self.assertEqual(cli.main(["folder", str(folder)]), 0)
        self.assertEqual(cli.main(["folder", "--clear", str(folder)]), 2)
        self.assertEqual(config.load().kings_call_home, str(folder))

    def test_the_command_sets_the_folder_and_reports_it(self):
        folder = self.make_folder()
        self.assertEqual(cli.main(["folder", str(folder)]), 0)
        self.assertEqual(config.load().kings_call_home, str(folder))
        self.assertEqual(cli.main(["folder"]), 0)
        self.assertEqual(cli.main(["folder", str(Path(self.temp.name) / "nope")]), 2)
        self.assertEqual(config.load().kings_call_home, str(folder))


if __name__ == "__main__":
    unittest.main()
