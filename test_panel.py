import os
import re
import tempfile
import threading
import unittest
from pathlib import Path
from urllib import request,error,parse

from orders import Desk,panel,now
from dialog import Dialog

class PanelTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d=Desk(Path(tmp.name)/'temp.db')
        http=panel(self.d,0)
        threading.Thread(target=http.serve_forever,kwargs={'poll_interval':.02},daemon=True).start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        self.url=f'http://127.0.0.1:{http.server_port}/'
        self.agent=request.build_opener(request.ProxyHandler({}))
    def html(self):
        with self.agent.open(self.url,timeout=2) as res:
            self.assertEqual(res.headers["Cache-Control"],"no-store")
            return res.read().decode()
    def test_wait_cut_and_private_text(self):
        self.assertIn('۷۰۸', self.html())
        self.d.metric('abc',2,'readback',8,280,930,81)
        text=self.html()
        self.assertIn('930',text)
        self.assertIn('81',text)
        self.assertNotIn('abc',text)
        self.assertNotIn('data-order=',text)
        self.assertIn("اتاق",text)
    def test_confirmation_only_and_duplicate(self):
        d=Dialog(now())
        r=d.hear("فردا ساعت پنج عصر تاکسی",now())
        d.played(r)
        self.assertNotIn("data-order=",self.html())
        d.hear("آره",now())
        posted=self.d.commit("aaaa",d,lambda:True)
        self.assertEqual(posted,"aaaa")
        self.assertEqual(self.d.commit("bbbb",d,lambda:True),posted)
        self.assertEqual(self.html().count('data-order='),1)
        self.assertEqual(Desk(self.d.path).execute("select endpoint from orders"),[('101',)])
    def test_no_remote_or_forged_action(self):
        bad=request.Request(self.url,headers={'Host':'evil.example'})
        with self.assertRaises(error.HTTPError) as failed:self.agent.open(bad)
        self.assertEqual(failed.exception.code,404)
        with self.assertRaises(error.HTTPError) as failed:self.agent.open(self.url,b'token=wrong&key=x&action=cancel')
        self.assertEqual(failed.exception.code,400)
