import datetime as dt
import unittest

from kings_tower import clock, prices, record
from kings_tower.bots import Bot, Context, Pad, pads, register, registry, unregister


def context(day=dt.date(2026, 12, 9)):
    moment = dt.datetime(day.year, day.month, day.day, 9, 30, tzinfo=clock.NY)
    return Context(day=day, now=moment, phase=clock.phase(moment), session=clock.session(day),
                   record=record.sample_record(day), tape=prices.demoTape(moment), day_run={})


class RegistryTests(unittest.TestCase):
    def test_the_call_is_registered(self):
        ids = [bot.id for bot in registry()]
        self.assertIn("the_call", ids)

    def test_pads_fill_to_four_and_empty_ones_read_coming_soon(self):
        views = pads(context())
        self.assertEqual(len(views), 4)
        self.assertEqual(views[0].id, "the_call")
        self.assertFalse(views[0].coming_soon)
        for pad in views[1:]:
            self.assertTrue(pad.coming_soon)
            self.assertEqual(pad.status, "Coming soon")

    def test_a_new_bot_shows_up_with_one_registration(self):
        class Demo(Bot):
            id = "demo_bot"
            name = "Demo Bot"
            strategy = "Proves the registry"
            priority = 50

            def snapshot(self, ctx):
                return Pad(id=self.id, name=self.name, strategy=self.strategy, status="Idle")

        register(Demo)
        self.addCleanup(unregister, "demo_bot")
        views = pads(context())
        self.assertEqual([pad.id for pad in views][:2], ["the_call", "demo_bot"])
        self.assertTrue(views[1].live)

    def test_duplicate_ids_are_refused(self):
        from kings_tower.bots.the_call import TheCall

        with self.assertRaises(ValueError):
            register(TheCall)

    def test_a_bot_needs_a_name(self):
        class Nameless(Bot):
            id = "nameless"

            def snapshot(self, ctx):
                return Pad(id=self.id, name="")

        with self.assertRaises(ValueError):
            register(Nameless)


class TheCallTests(unittest.TestCase):
    def test_snapshot_has_a_plan_and_a_timeline(self):
        ctx = context()
        view = pads(ctx)[0]
        self.assertEqual(view.name, "The Call")
        self.assertIsInstance(view.plan, dict)
        self.assertIsInstance(view.levels, dict)
        self.assertIsNotNone(view.plan.get("entry"))
        self.assertIn(view.plan.get("target"), ("ONH", "ONL"))
        self.assertIsNotNone(view.levels.get("onh"))
        self.assertIn("MNQ", view.signal)
        self.assertEqual(len(view.timeline), 3)
        self.assertEqual([step["key"] for step in view.timeline], ["plan", "update", "grade"])
        self.assertTrue(view.signal.startswith("Long") or view.signal.startswith("Short"))
        self.assertIn("MNQ", view.signal)

    def test_no_plan_is_reported_not_invented(self):
        ctx = context()
        ctx.record.plans = []
        ctx.day_run = {}
        view = pads(ctx)[0]
        self.assertIsNone(view.plan)
        self.assertEqual(view.status, "No plan stored")

    def test_json_ready(self):
        import json

        payload = pads(context())[0].to_dict()
        text = json.dumps(payload)
        self.assertIn("the_call", text)


if __name__ == "__main__":
    unittest.main()
