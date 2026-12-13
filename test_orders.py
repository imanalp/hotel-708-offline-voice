import concurrent.futures
import re
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

from dialog import Dialog
from orders import Desk, now, panel


class OrderFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Desk(Path(self.tmp.name) / "test.db")
        self.dialog = Dialog(now())

    def count(self):
        return self.d.execute("select count(*) from orders")[0][0]

    def say(self, s):
        r = self.dialog.hear(s, now())
        self.dialog.played(r)
        return r

    def test_exactly_once(self):
        for s in ("فردا تاکسی می‌خوام", "ساعت شش عصر", "نه، پس فردا"):
            self.say(s)
            self.assertIsNone(self.d.commit("call", self.dialog, lambda: True))
            self.assertEqual(self.count(), 0)
        self.say("بله")
        self.assertIsNone(self.d.commit("call", self.dialog, lambda: False))
        self.assertEqual(self.count(), 0)
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            result = list(
                pool.map(
                    lambda i: self.d.commit(str(i), self.dialog, lambda: True),
                    range(12),
                )
            )
        self.assertEqual(len(set(result)), 1)
        self.assertEqual(self.count(), 1)
        pick = self.d.execute("select pickup from orders")[0][0]
        self.assertEqual(
            datetime.fromisoformat(pick).date(), (now() + timedelta(days=2)).date()
        )
        self.assertTrue(pick.endswith("T18:00:00+03:30"))
        self.d.act(result[0], "begin")
        self.d.act(result[0], "done")
        self.assertEqual(self.d.execute("select status from orders")[0][0], "done")

    def test_cancel(self):
        self.say("فردا تاکسی ساعت ۱۸")
        self.say("نه، ثبتش نکن")
        self.say("بله")
        self.assertIsNone(self.d.commit("c", self.dialog, lambda: True))
        self.assertEqual(self.count(), 0)

    def test_urgent(self):
        self.d.notify("a", True, sound=False)
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.d.execute("SELECT urgent FROM notices"), [(1,)])

    def test_http(self):
        srv = panel(self.d, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        url = f"http://127.0.0.1:{srv.server_port}/"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def read():
            with opener.open(url, timeout=3) as f:
                return f.read().decode()

        self.say("فردا تاکسی ساعت ۱۸")
        self.assertNotIn("<td>۱۰۱", read())
        self.say("بله")
        self.d.commit("abc", self.dialog, lambda: True)
        page = read()
        self.assertEqual(page.count("<td>۱۰۱"), 1)
        token = re.search('name="token" value="([^"]+)"', page)[1]
        data = urllib.parse.urlencode(
            dict(token=token, key="abc", action="begin")
        ).encode()
        with opener.open(url, data) as response:
            self.assertIn("در حال پیگیری", response.read().decode())


if __name__ == "__main__":
    unittest.main()
