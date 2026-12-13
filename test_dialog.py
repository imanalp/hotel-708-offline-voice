import unittest
from datetime import datetime

from dialog import TEHRAN, Dialog, spoken

START = datetime(2026, 12, 31, 16, 30, tzinfo=TEHRAN)


def run(*words):
    d = Dialog(START)
    for i, w in enumerate(words):
        r = d.hear(w, START)
        if i < len(words) - 1:
            d.played(r)
    return d, r


FIRST = "برای فردا یه تاکسی می‌خوام"
OFFER = "فردا ساعت شش عصر تاکسی لازم دارم"


class TestDialogue(unittest.TestCase):
    def test_change(self):
        for phrase in (
            "فردا نه، پس فردا ساعت شش عصر",
            "نه، گفتم پسفردا ساعت شیش عصر",
            "دو روز بعد ساعت ۱۸:۰۰",
            "پس فردا به جای فردا ساعت شش عصر",
            "پس‌فردا، نه فردا، ساعت شش عصر",
            "به جای فردا پس فردا ساعت ۶ عصر",
            "روز بعد از فردا ساعت شش عصر",
            "نه، منظورم دو روز دیگه‌ست، ساعت شیش عصر",
            "فردا، نه، پس فردا ساعت ۶ عصر",
            "منظورم فردای فردا ساعت شش عصر",
        ):
            with self.subTest(phrase=phrase):
                d, r = run(FIRST, phrase)
                self.assertEqual(d.offer.isoformat(), "2027-01-02T18:00:00+03:30")
                self.assertEqual(r.kind, "readback")
                self.assertIn("پس فردا", r.text)
                self.assertIn("شش عصر", r.text)
                self.assertNotEqual(d.hear("بله", START).kind, "save")  # unplayed
                d, r = run(FIRST, phrase)
                d.played(r)
                self.assertEqual(d.hear("بله، همین درسته", START).kind, "save")

    def test_lost_context(self):
        d, r = run("برای فردا یه ماشین می‌خوام", "بله", "شش", "عصر")
        self.assertEqual(d.offer.isoformat(), "2027-01-01T18:00:00+03:30")
        self.assertEqual(r.kind, "readback")

    def test_negative(self):
        for text in (
            "ثبت نکن",
            "نه، ثبتش نکن",
            "بی‌خیال",
            "نه، منصرف شدم",
            "کنسلش کن",
            "تاکسی نمیخوام",
        ):
            d, r = run(OFFER)
            d.played(r)
            self.assertEqual(d.hear(text, START).kind, "cancel", text)
        for text in (
            "لغوش نکن",
            "نه",
            "نمی‌دونم",
            "هنوز مطمئن نیستم",
            "فردا یا پس فردا؟",
            "آره ولی ساعت هفت صبح",
            "گفتم نه",
            "ثبت بکنم؟",
            "",
            "بله؟",
            "درست نیست",
            "بله نه",
        ):
            d, r = run(OFFER)
            d.played(r)
            self.assertNotIn(d.hear(text, START).kind, ["save", "cancel"], text)

    def test_clock(self):
        for words, hm in (
            ("ساعت بیست و یک", "21:00"),
            ("ساعت ۲۱ و ۳۰ دقیقه", "21:30"),
            ("ساعت بیست و یک و نیم", "21:30"),
            ("ساعت ۱۰:۱۵ صبح", "10:15"),
            ("ساعت نه صبح", "09:00"),
            ("ساعت شیش و نیم عصر", "18:30"),
            ("ساعت ۱۸:۴۵", "18:45"),
            ("هفت شب", "19:00"),
            ("ساعت دوازده ظهر", "12:00"),
            ("ساعت دوازده شب", "00:00"),
            ("بیست و سه و چهل و پنج دقیقه", "23:45"),
            ("ساعت 9 و ربع صبح", "09:15"),
            ("شش عصر", "18:00"),
            ("ساعت صفر", "00:00"),
            ("ساعت هشت صبح، لطفاً.", "08:00"),
        ):
            d, r = run(FIRST, words)
            self.assertEqual(d.offer and d.offer.strftime("%H:%M"), hm, words)
        for x in (
            "6",
            "ساعت شش",
            "ساعت 25",
            "ساعت ۱۸:۷۰",
            "ساعت شش یا هفت عصر",
            "ساعت ۱۹ صبح",
            "ساعت ۱۸ و شصت دقیقه",
            "یک ربع به شش عصر",
            "ساعت هفت و ده شب یا هشت شب",
            "ساعت شش عصر نه",
            "ساعت شش و خورده ای عصر",
            "ساعت سه نفر هستیم",
            "ساعت هفت عصر حدوداً",
            "از ساعت ۸ تا ۹ صبح",
        ):
            d, r = run(FIRST, x)
            self.assertIsNone(d.offer, x)

    def test_no_guess(self):
        for s in (
            "فردا نه پس اردو ساعت شیشه",
            "فردا نه ساعت شش عصر",
            "فردا یا پس فردا ساعت ۱۸",
            "امروز نه",
            "فردا نقل پس سردا ساعت شش است",
            "نگفتم پس فردا ساعت شش عصر",
            "پنجشنبه ساعت هفت عصر",
            "فردا نه پس هر دو ساعت شش است",
        ):
            self.assertIsNone(run(FIRST, s)[0].offer, s)
        self.assertIsNone(run("تاکسی امروز ساعت ۸ صبح")[0].offer)
        self.assertIsNone(run(FIRST, "بله")[0].offer)

    def test_repair(self):
        d, r = run(OFFER)
        d.played(r)
        self.assertEqual(d.hear("نه", START).kind, "ask")
        self.assertNotEqual(d.hear("بله", START).kind, "save")
        d, r = run(OFFER, "نه ساعت هفت عصر")
        self.assertEqual(d.offer.hour, 19)
        self.assertEqual(d.offer.day, 1)
        self.assertEqual(run(OFFER, "نه، پس فردا")[0].offer.day, 2)
        d, r = run(OFFER, "نه", "روز رو", "پس فردا")
        self.assertEqual(d.offer.day, 2)
        self.assertEqual(d.offer.hour, 18)

    def test_route(self):
        for w in (
            "وصل کن به پذیرش",
            "با اپراتور کار دارم",
            "آتش گرفته",
            "کمک، حالش بده",
            "اورژانس",
            "پذیرش رو میخوام",
        ):
            self.assertIn(run(OFFER, w)[1].kind, ("handoff", "urgent"), w)
        self.assertEqual(run("", "")[1].kind, "handoff")
        self.assertEqual(run("کرایه تاکسی چقدره؟")[1].kind, "handoff")

    def test_expiry(self):
        d, r = run(OFFER)
        d.played(r)
        self.assertNotEqual(
            d.hear("بله", START.replace(year=2027, month=1, day=1)).kind, "save"
        )

    def test_spoken(self):
        for h in range(24):
            for m in range(60):
                self.assertTrue(spoken(h, m))


if __name__ == "__main__":
    unittest.main()
