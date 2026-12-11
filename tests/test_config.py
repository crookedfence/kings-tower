import os
import tempfile
import unittest
from pathlib import Path

from kings_tower import config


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
        self.assertTrue(settings.share.pin)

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


if __name__ == "__main__":
    unittest.main()
