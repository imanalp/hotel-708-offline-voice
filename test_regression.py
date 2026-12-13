import unittest
from datetime import datetime

from dialog import DAYS, TEHRAN, Dialog

now = datetime(2026, 1, 1, 1, tzinfo=TEHRAN)


def step(prev, s):
    d = Dialog(now)
    for utterance in prev.get("history", []) + [s]:
        r = d.hear(utterance, now)
        d.played(r)
    return (
        dict(
            history=prev.get("history", []) + [s],
            day=DAYS[d.day].replace(" ", "‌") if d.day is not None else None,
            clock=("%02d:%02d" % d.hm) if d.hm else None,
            offered=d.ready,
        ),
        {"save": "done", "cancel": "other"}.get(r.kind, "ask"),
        r.text,
    )


class TestLegacy(unittest.TestCase):
    def test_existing_scenarios(self):
        initial = step({}, "برای فردا یه تاکسی می‌خوام")[0]
        assert initial["day"] == "فردا"
        offered_old, outcome, reply = step(initial, "ساعت شش عصر")
        assert outcome == "ask" and offered_old["offered"]
        checks = 0

        def check(previous, utterance, expected_day, expected_time=None, offered=False):
            nonlocal checks
            state, outcome, reply = step(previous, utterance)
            assert outcome == "ask", (utterance, outcome)
            assert state.get("day") == expected_day, (utterance, state, reply)
            assert state.get("clock") == expected_time, (utterance, state, reply)
            assert state["offered"] is offered, (utterance, state, reply)
            checks += 1
            return state

        for variant in [
            "فردا نه پس‌فردا ساعت شش عصر",
            "فردا نه، پس فردا ساعت شش عصر",
            "فردا، نه، پس فردا ساعت ۶ عصر",
            "نه فردا، پسفردا ساعت شیش عصر",
            "پس فردا، نه فردا، ساعت شش عصر",
            "پس-فردا ساعت شش عصر",
            "به جای فردا، پس فردا، ساعت شش عصر",
            "پس فردا به جای فردا ساعت شش عصر",
            "روز بعد از فردا ساعت شش عصر",
            "دو روز دیگه ساعت شش عصر",
            "دو روز بعد ساعت ۱۸:۰۰",
            "منظورم فردای فردا ساعت شش عصر",
        ]:
            correct = check(initial, variant, "پس‌فردا", "18:00", True)

        for variant in [
            "نه، فردا ساعت شش عصر",
            "نه گفتم فردا ساعت شش عصر",
            "فردا نه ساعت شش عصر",
            "فردا یا پس فردا ساعت شش عصر",
            "فردا پس فردا ساعت شش عصر",
            "فردا نق پس سردا ساعت شش عصر",
            "نگفتم پس فردا ساعت شش عصر",
            "فردا، نه پس فردا ساعت شش عصر",
        ]:
            expected_clock = None if " یا " in variant else "18:00"
            check(initial, variant, None, expected_clock)
            check(offered_old, variant, None, expected_clock)

        earlier = check(offered_old, "نه", "فردا", "18:00")
        check(earlier, "ساعت رو", "فردا")
        check(earlier, "روز رو", None, "18:00")
        check(offered_old, "نه، ساعت هفت عصر", "فردا", "19:00", True)
        check(offered_old, "ساعت نه صبح", "فردا", "09:00", True)
        check(initial, "فردا نه", None)
        check(initial, "فردا نقل پس سردا ساعت شش است", None)
        check(initial, "نه، برای ساعت شش عصر", None, "18:00")
        state = check(offered_old, "نه گفتم فردا ساعت شش عصر", None, "18:00")
        check(state, "دو روز دیگر", "پس‌فردا", "18:00", True)
        assert step(correct, "بله، درسته")[1] == "done"
        assert step(state, "بله، درسته")[1] == "ask"
        assert step(correct, "نه، کنسل")[1] == "other"
        self.assertEqual(checks, 38)
