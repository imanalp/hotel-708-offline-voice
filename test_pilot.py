import unittest, tempfile,threading, re, html
from pathlib import Path
from unittest.mock import patch
from datetime import datetime
import urllib.request as web
from urllib.parse import urlencode
import orders, prompts
class Pilot(unittest.TestCase):
 def setUp(self):
    tmp=tempfile.TemporaryDirectory()
    self.addCleanup(tmp.cleanup)
    self.d=orders.Desk(Path(tmp.name)/'synthetic.db')
    self.d.execute("INSERT INTO orders VALUES('abc','2026-12-13T01:34:00+03:30','101','demo-101','2026-12-15T18:00:00+03:30','new',1)")
    http=orders.panel(self.d,0)
    threading.Thread(target=http.serve_forever,args=(.01,),daemon=True).start()
    self.addCleanup(http.server_close)
    self.addCleanup(http.shutdown)
    self.url='http://127.0.0.1:%s/'%http.server_port
    self.op=web.build_opener(web.ProxyHandler({}))
 def page(self,action=None):
    data=None
    if action:
        token=re.search('name="token" value="([^"]+)"',self.page())[1]
        data=urlencode(dict(key='abc',token=token,action=action)).encode()
    with self.op.open(self.url,data,timeout=4) as f:return f.read().decode()
 def test_day(self):
    for t,val in [('13T20:29:59','پس‌فردا'),('13T20:30:00','فردا'),('14T20:30:00','امروز'),('15T20:30:00','دیروز')]:
        with patch.object(orders,'now',lambda:datetime.fromisoformat('2026-12-'+t+'+00:00')):
            raw=self.page()
            self.assertIn('http-equiv="refresh"',raw)
            visible=re.sub('<[^>]+>','',raw)
            self.assertTrue(val+'، ساعت ۱۸:۰۰' in visible,val)
            self.assertIn('2026-12-15 18:00',visible)
    self.assertEqual(self.d.execute('select pickup from orders'),[('2026-12-15T18:00:00+03:30',)])
 def test_done(self):
    self.assertIn('شروع پیگیری',self.page())
    self.assertIn('در حال پیگیری',self.page('begin'))
    self.assertIn('انجام شد',self.page('done'))
    self.assertEqual(self.d.execute('select status from orders'),[('done',)])
 def test_cancel(self):
    self.assertIn('لغو شد',self.page('cancel'))
    self.assertNotIn('شروع پیگیری',self.page())
    self.d.act('abc','begin')
    self.assertEqual(self.d.execute('select status from orders'),[('cancelled',)])
 def test_cancel_working(self):
    self.page('begin')
    self.assertIn('لغو شد',self.page('stop'))
    self.assertEqual(self.d.execute('select status from orders'),[('cancelled',)])
 def test_readback(self):
    self.assertIn('فردا، ساعت شش عصر. درسته؟',prompts.readback(2,18,0)[0])
    self.assertIn('پذیرش',prompts.CLOSED)
