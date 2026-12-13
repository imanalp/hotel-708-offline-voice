"""One fixed utterance or an ordered day/hour then minute/period for every valid time."""
import unittest
from dialog import Dialog,TEHRAN
from datetime import datetime
import importlib.util
class Prompts(unittest.TestCase):
    def test_clarify_six_has_a_clear_lead_in(self):
        from prompts import lines
        now=datetime(2026,1,1,10,tzinfo=TEHRAN)
        d=Dialog(now)
        d.hear("فردا یه تاکسی می‌خوام",now)
        for answer in ("شش",""):
            r=d.hear(answer,now)
            self.assertEqual(r.text,"ساعت شش، صبح یا عصر؟")
            self.assertIn(r.text,lines())
            self.assertIsNone(d.offer)
    def test_complete_domain(self):
        self.assertIsNotNone(importlib.util.find_spec("prompts"), "Voice map missing")
        from prompts import lines, readback
        phone=set(lines())
        seen=set()
        for d in range(3):
            for h in range(24):
                for m in range(60):
                    pieces=readback(d,h,m)
                    self.assertTrue(all(x in phone for x in pieces))
                    self.assertNotIn(pieces,seen)
                    seen.add(pieces)
                    if m%15==0:self.assertEqual(len(pieces),1)
        self.assertEqual(len(seen),4320)
    def test_day_and_18_not_confused(self):
        self.assertIsNotNone(importlib.util.find_spec("prompts"), "Missing prompts")
        from prompts import for_reply
        now=datetime(2026,1,1,10,tzinfo=TEHRAN)
        d=Dialog(now)
        d.hear("فردا تاکسی می‌خوام",now)
        r=d.hear("فردا نه پس‌فردا ساعت شش عصر",now)
        self.assertEqual(r.kind,"readback")
        keys=for_reply(d,r)
        self.assertEqual(len(keys),1)
        self.assertIn("پس فردا",keys[0])
        self.assertIn("شش عصر",keys[0])
        self.assertIn("درسته",keys[0])
        d.played(r)
        self.assertIn("به پذیرش رسید", for_reply(d,d.hear("آره",now))[0])
    def test_stale_offer_refused(self):
        self.assertIsNotNone(importlib.util.find_spec("prompts"),"Missing prompts")
        from prompts import for_reply
        now=datetime(2026,1,1,10,tzinfo=TEHRAN)
        d=Dialog(now)
        old=d.hear("فردا تاکسی برای ساعت هشت صبح میخوام",now)
        d.hear("نه پس فردا ساعت شش عصر",now)
        with self.assertRaises(ValueError):
            for_reply(d,old)
