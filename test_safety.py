"""A spoken proposal is a draft. Only the next clear, complete approval can post it."""
from datetime import datetime
import unittest
from dialog import Dialog, TEHRAN

BASE=datetime(2026,12,12,11,42,tzinfo=TEHRAN)
OFFER="برای فردا ساعت هشت صبح یه تاکسی می‌خوام"
FIX="فردا نه، پس‌فردا ساعت شش عصر"

class Safety(unittest.TestCase):
    def test_uncertain_vote_repeats_current_day_and_time_before_retry(self):
        d=self.draft()
        r=d.hear("",BASE)
        self.assertEqual(r.kind,"readback")
        self.assertIn("فردا",r.text)
        self.assertIn("هشت صبح",r.text)
        self.assertFalse(d.ready)
        d.played(r)
        self.assertEqual(d.hear("بله همین درسته",BASE).kind,"save")
    def test_missing_period_stays_a_question_after_unintelligible_audio(self):
        d=self.draft()
        r=d.hear("فردا نه پس‌فردا ساعت شش",BASE)
        self.assertIn("صبح یا عصر",r.text)
        unclear=d.hear("",BASE)
        self.assertIn("صبح یا عصر",unclear.text)
        self.assertIsNone(d.offer)
        self.assertEqual(d.hear("شش عصر",BASE).kind,"readback")
        self.assertEqual((d.day,d.hm),(2,(18,0)))
    def test_blank_or_fragment_does_not_save_repeatedly(self):
        d=self.draft()
        for t in ("","", "آره"):
            r=d.hear(t,BASE)
            d.played(r)
            self.assertNotEqual(r.kind,"save")
        self.assertEqual(r.kind,"handoff")
    def test_negated_morning_readback_cannot_reuse_old_time(self):
        d=self.draft()
        r=d.hear("هشت صبح نه، ساعت شش عصر",BASE)
        self.assertNotEqual(r.kind,"save")
        self.assertNotEqual(d.offer and d.offer.hour,8)
    def draft(self,played=True):
        d=Dialog(BASE)
        r=d.hear(OFFER,BASE)
        self.assertEqual(r.kind,"readback")
        if played:d.played(r)
        return d
    def test_interrupted_correction_then_short_yes(self):
        d=self.draft(False)
        reply=d.hear(FIX,BASE)
        self.assertEqual(reply.kind,"readback")
        self.assertIn("پس فردا",reply.text)
        self.assertIn("شش عصر",reply.text)
        self.assertFalse(d.ready)
        d.played(reply)
        sent=d.hear("آره",BASE)
        self.assertEqual(sent.kind,"save")
        self.assertEqual(d.offer.isoformat(),"2026-12-14T18:00:00+03:30")
        self.assertIn("پذیرش",sent.text)
        self.assertIn("رسید",sent.text)
        self.assertNotRegex(sent.text,r"رزرو|گرفت|سفارش داد")
    def test_short_yes_during_readback_forces_fresh_readback(self):
        d=self.draft(False)
        r=d.hear("آره",BASE)
        self.assertEqual(r.kind,"readback")
        self.assertFalse(d.ready)
    def test_bare_hour_invalidates_old_time(self):
        for phrase in ["شش","شیش","۶","ساعت شش","فردا نه پس‌فردا ساعت شش"]:
            with self.subTest(phrase=phrase):
                d=self.draft()
                r=d.hear(phrase,BASE)
                self.assertEqual(r.kind,"ask")
                self.assertIn("صبح یا عصر",r.text)
                self.assertIsNone(d.offer)
                self.assertNotEqual(d.hear("آره",BASE).kind,"save")
    def test_time_can_follow_short_day_correction(self):
        for text in ["شش بعد ظهر","ساعت شش بعد از ظهر","ساعت هجده","ساعت شش عصر"]:
            d=self.draft(False)
            d.hear("نه، پس فردا ساعت شش",BASE)
            r=d.hear(text,BASE)
            self.assertEqual(r.kind,"readback",text)
            self.assertEqual(d.offer.hour,18)
            self.assertEqual(d.offer.day,14)
    def test_hedged_or_rejected_time_not_an_offer(self):
        for phrase in ("شاید ساعت شش عصر","فعلا صبر کنید","هنوز قطعی نیست","آره ولی مطمئن نیستم","فکر کنم ساعت هشت صبح","دست نگه دار","برام ثبت نکنید","هنوز نمی‌دونم"):
            with self.subTest(phrase=phrase):
                d=self.draft()
                r=d.hear(phrase,BASE)
                self.assertNotIn(r.kind,("save","readback"))
                d.played(r)
                self.assertNotEqual(d.hear("آره",BASE).kind,"save")
    def test_confirmation_with_unknown_or_question_does_not_save(self):
        for phrase in ["[unk] آره","بله؟","خب شاید","آره نه","آره اما فردا نه","آره صبر کن ثبت نکن","آره ببخشید","آره ولی ساعت ۷ شب"]:
            d=self.draft()
            self.assertNotEqual(d.hear(phrase,BASE).kind,"save")
    def test_old_approval_not_reused_for_an_amendment(self):
        d=self.draft()
        r=d.hear("بله ولی ساعت هفت شب",BASE)
        self.assertEqual(r.kind,"readback")
        self.assertEqual(d.hm,(19,0))
        self.assertNotEqual(d.hear("آره",BASE).kind,"save")
    def test_two_days_never_guessed(self):
        d=self.draft()
        r=d.hear("فردا یا پس فردا ساعت شش عصر",BASE)
        self.assertNotEqual(r.kind,"save")
        self.assertIsNone(d.offer)
    def test_two_step_time(self):
        d=Dialog(BASE)
        d.hear("واسه فردا یه تاکسی می‌خواستم",BASE)
        r=d.hear("شش",BASE)
        self.assertIn("صبح یا عصر",r.text)
        r=d.hear("عصر",BASE)
        self.assertEqual(d.offer.isoformat(),"2026-12-13T18:00:00+03:30")
        self.assertEqual(r.kind,"readback")
    def test_no_assumption_on_phone_number_or_relative_time(self):
        for w in ["شش ساعت دیگه","یک ساعت دیگه","تا دو ساعت بعد","شماره‌م ۶","تاکسی برای دو نفر","حدودا ساعت ۶ صبح"]:
            d=Dialog(BASE)
            d.hear("برای فردا یک تاکسی می‌خوام",BASE)
            self.assertNotIn(d.hear(w,BASE).kind,("readback","save"))
