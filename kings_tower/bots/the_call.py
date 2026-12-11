"""The Call: NQ overnight high / overnight low, first touch.

One rule keeps the pad honest: a plan and its grade always come from the same
source. The tower's own run wins when it exists, because the tower graded that
plan. Otherwise the King's Call record is shown as it was stored. The bot never
invents a plan for a day that has none.
"""

from __future__ import annotations

from kings_tower import record as records
from kings_tower import trade
from kings_tower.bots import register
from kings_tower.bots.base import Bot, Context, Pad
from kings_tower.clock import SLOT_CLOCK, SLOT_LABEL

TIMELINE = (("plan", "9:25 plan", SLOT_CLOCK["plan"]),
            ("update", "10:00 update", SLOT_CLOCK["update"]),
            ("grade", "4:30 grade", SLOT_CLOCK["grade"]))


def _num(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) else None


@register
class TheCall(Bot):
    id = "the_call"
    name = "The Call"
    strategy = "NQ overnight high / low first touch"
    priority = 10

    def snapshot(self, ctx: Context) -> Pad:
        day = ctx.day_key
        run = ctx.day_run or {}
        tower_levels = self._tower_levels(run)
        tower_plan = self._tower_plan(run)
        stored_levels = records.levels_for(ctx.record, day)
        stored_plan = records.plan_for(ctx.record, day)
        stored_journal = records.journal_for(ctx.record, day)

        levels = self._levels(ctx, tower_levels, stored_levels)
        plan, source = self._plan(tower_plan, stored_plan)
        grade = self._grade(run, stored_journal)
        timeline = self._timeline(run, plan, grade)
        summary = records.summary(ctx.record.journal)
        status, tone = self._status(ctx, plan, grade)

        notes = []
        if ctx.record.reason and ctx.record.source == "sample":
            notes.append(ctx.record.reason)
        if plan and plan.get("skip"):
            notes.append(f"Plan skipped: {plan['skip']}")
        if grade and grade.get("result"):
            notes.append(str(grade["result"]))

        return Pad(
            id=self.id,
            name=self.name,
            strategy=self.strategy,
            live=True,
            coming_soon=False,
            status=status,
            signal=self._signal(plan),
            source=source,
            plan=plan,
            levels=levels,
            grade=grade,
            record=summary,
            timeline=timeline,
            notes=notes,
            tone=tone,
        )

    # ----------------------------------------------------------------- sources
    @staticmethod
    def _tower_levels(run: dict) -> dict | None:
        for slot in ("grade", "update", "plan"):
            block = run.get(slot) or {}
            if block.get("levels"):
                return block["levels"]
        return None

    @staticmethod
    def _tower_plan(run: dict) -> dict | None:
        for slot in ("grade", "update", "plan"):
            block = run.get(slot) or {}
            if block.get("plan"):
                return block["plan"]
        return None

    def _levels(self, ctx: Context, tower: dict | None, stored: dict | None):
        candidates = (
            (tower, "Tower run"),
            (stored, ctx.record.label()),
        )
        for raw, label in candidates:
            if not isinstance(raw, dict):
                continue
            onh, onl = _num(raw.get("onh")), _num(raw.get("onl"))
            if onh is None or onl is None:
                continue
            return self._levels_view(raw, label, ctx)
        if ctx.tape.ok and ctx.is_today:
            computed = trade.overnight(ctx.tape.rows, ctx.day, "09:25")
            if computed is not None:
                return self._levels_view(computed.to_dict(), "Live tape", ctx)
        return None

    def _levels_view(self, raw: dict, label: str, ctx: Context) -> dict:
        view = {
            "onh": _num(raw.get("onh")),
            "onl": _num(raw.get("onl")),
            "onh_time": raw.get("onh_time") or "",
            "onl_time": raw.get("onl_time") or "",
            "window": raw.get("window") or raw.get("on_window") or "18:00-09:25 ET",
            "source": label,
        }
        last = ctx.tape.rows[-1].c if ctx.tape.ok and ctx.tape.rows else None
        view["last"] = None if last is None else round(last, 2)
        if last is not None and view["onh"] is not None and view["onl"] is not None:
            span = max(view["onh"] - view["onl"], trade.TICK)
            view["to_onh"] = round(view["onh"] - last, 2)
            view["to_onl"] = round(last - view["onl"], 2)
            view["position"] = round(min(1.0, max(0.0, (last - view["onl"]) / span)), 3)
        return view

    def _plan(self, tower: dict | None, stored: dict | None):
        if tower:
            return dict(tower), "tower"
        if stored:
            return self._record_plan(stored), "record"
        return None, "none"

    @staticmethod
    def _record_plan(stored: dict) -> dict:
        return {
            "version": stored.get("version") or "premarket",
            "side": stored.get("side") or ("long" if stored.get("target_level") == "ONH" else "short"),
            "target": stored.get("target_level") or "",
            "entry": _num(stored.get("entry")),
            "stop": _num(stored.get("stop")),
            "tp1": _num(stored.get("tp1")),
            "tp2": _num(stored.get("tp2")),
            "stop_pts": _num(stored.get("stop_pts")),
            "risk_usd": _num(stored.get("risk_usd")),
            "size": stored.get("size_mnq") if stored.get("size_mnq") is not None else stored.get("size"),
            "skip": "",
            "trigger": stored.get("trigger") or "",
            "note": stored.get("management") or "",
        }

    def _grade(self, run: dict, stored: dict | None) -> dict | None:
        tower = (run.get("grade") or {}).get("grade")
        if tower:
            return dict(tower, source="tower")
        if stored:
            correct = stored.get("call_correct")
            return {
                "first_touch": stored.get("first_touch") or "",
                "first_touch_time": stored.get("first_touch_time") or "",
                "correct": None if correct is None else bool(correct),
                "result": stored.get("sim_e1b_result") or stored.get("result") or "",
                "sim_usd": records.pnl_of(stored),
                "source": "record",
            }
        return None

    def _timeline(self, run: dict, plan: dict | None, grade: dict | None) -> list[dict]:
        done = {"plan": bool(plan), "update": bool(run.get("update")), "grade": bool(grade)}
        return [{"key": key, "label": SLOT_LABEL.get(key, label), "at": at,
                 "state": "done" if done.get(key) else "pending"}
                for key, label, at in TIMELINE]

    def _status(self, ctx: Context, plan: dict | None, grade: dict | None) -> tuple[str, str]:
        if grade:
            if grade.get("correct") is True:
                return "Call was right", "up"
            if grade.get("correct") is False:
                return "Call was wrong", "down"
            if grade.get("first_touch") == "neither":
                return "Neither level touched", "idle"
            return "Graded", "idle"
        if plan:
            return ("Plan skipped" if plan.get("skip") else "Plan active"), "live"
        if ctx.is_today and ctx.now.hour * 60 + ctx.now.minute < 9 * 60 + 25:
            return "Waiting for the 9:25 plan", "idle"
        return "No plan stored", "idle"

    def _signal(self, plan: dict | None) -> str:
        if not plan:
            return "No signal"
        side = "Long" if plan.get("side") == "long" else "Short"
        target = plan.get("target") or "—"
        size = plan.get("size")
        return f"{side} · {target}" + (f" · {size} MNQ" if size else "")
