"""One-room lab only. No raw speech or transcript in the panel database."""

import contextlib
import html
import secrets
import sqlite3
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from dialog import TEHRAN


def now():
    return datetime.now(TEHRAN)


class Desk:
    def __init__(self, path, stay="demo-101"):
        self.path = path
        self.stay = stay
        self.storage_warning = False
        self.status = "در حال راه‌اندازی"
        with self.db() as db:
            db.executescript("""
            PRAGMA secure_delete=ON;
            CREATE TABLE IF NOT EXISTS orders (
              id TEXT PRIMARY KEY, created TEXT NOT NULL, endpoint TEXT NOT NULL, stay TEXT NOT NULL,
              pickup TEXT NOT NULL, status TEXT NOT NULL, audio INTEGER NOT NULL DEFAULT 0);
            CREATE UNIQUE INDEX IF NOT EXISTS once_active ON orders(endpoint,stay,pickup)
              WHERE status IN ('new','working');
            CREATE TABLE IF NOT EXISTS notices (
              id TEXT PRIMARY KEY, occurred TEXT NOT NULL, urgent INTEGER NOT NULL, handled INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS timings (
              id TEXT, turn INTEGER, occurred TEXT, kind TEXT, partials INTEGER, asr_ms INTEGER, wait_ms INTEGER, cut_ms INTEGER,
              PRIMARY KEY(id,turn));
            """)
        self.clean()

    @contextlib.contextmanager
    def db(self):
        with contextlib.closing(sqlite3.connect(self.path, timeout=5)) as db:
            db.execute("PRAGMA secure_delete=ON")
            with db:
                yield db

    def clean(self):
        limit = (now() - timedelta(days=7)).isoformat()
        with self.db() as db:
            db.execute("DELETE FROM timings WHERE occurred<?", (limit,))
            db.execute("DELETE FROM notices WHERE occurred<? AND handled=1", (limit,))
            db.execute(
                "DELETE FROM orders WHERE created<? AND status IN ('done','cancelled')",
                (limit,),
            )

    def execute(self, sql, params=()):
        with self.db() as db:
            return db.execute(sql, params).fetchall()

    def commit(self, cid, dialog, live):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if (
                not live()
                or not dialog.terminal
                or dialog.terminal.kind != "save"
                or not dialog.offer
                or dialog.offer <= now()
            ):
                return None
            moment = dialog.offer.isoformat()
            existing=db.execute("SELECT stay,pickup,status FROM orders WHERE id=?", (cid,)).fetchone()
            if existing and (existing[:2]!=(self.stay,moment) or existing[2] not in ("new","working")):
                raise sqlite3.IntegrityError("Conflicting or closed order")
            result = db.execute(
                """INSERT OR IGNORE INTO orders(id,created,endpoint,stay,pickup,status)
              VALUES(?,?,?,?,?,'new')""",
                (cid, now().isoformat(), "101", self.stay, moment),
            )
            if result.rowcount == 1:
                if not live():
                    db.rollback()
                    return None
                return cid
            row = db.execute(
                """SELECT id FROM orders WHERE endpoint='101' AND stay=? AND pickup=?
              AND status IN ('new','working')""",
                (self.stay, moment),
            ).fetchone()
            if not row:
                raise sqlite3.IntegrityError("Order was not persisted")
            return row[0]

    def notify(self, cid, urgent, sound=True):
        self.execute(
            "INSERT OR IGNORE INTO notices(id,occurred,urgent) VALUES(?,?,?)",
            (cid, now().isoformat(), int(urgent)),
        )
        if urgent and sound:
            try:
                import winsound

                winsound.PlaySound(
                    "SystemHand", winsound.SND_ALIAS | winsound.SND_ASYNC
                )
            except (ImportError, RuntimeError):
                pass

    def sent(self, cid):
        self.execute("UPDATE orders SET audio=1 WHERE id=?", (cid,))

    def metric(self, cid, turn, kind, partials, asr, wait, cut):
        self.execute(
            "INSERT OR REPLACE INTO timings VALUES (?,?,?,?,?,?,?,?)",
            (cid, turn, now().isoformat(),kind,partials, asr, wait, cut),
        )

    def act(self, cid, action):
        table = {
            "begin": ("new", "working"),
            "done": ("working", "done"),
            "cancel": ("new", "cancelled"),
            "stop": ("working", "cancelled"),
        }
        if action == "ack":
            self.execute("UPDATE notices SET handled=1 WHERE id=?", (cid,))
        elif action in table:
            src, dest = table[action]
            self.execute(
                "UPDATE orders SET status=? WHERE id=? AND status=?", (dest, cid, src)
            )


def pickup_label(value, viewed):
    exact = datetime.fromisoformat(value)
    if exact.tzinfo is None:
        exact = exact.replace(tzinfo=TEHRAN)
    local = exact.astimezone(TEHRAN)
    delta = (local.date() - viewed.astimezone(TEHRAN).date()).days
    day = {-1:"دیروز",0:"امروز",1:"فردا",2:"پس‌فردا"}.get(delta)
    stamp = local.strftime("%Y-%m-%d %H:%M")
    clock = stamp[-5:].translate(str.maketrans("0123456789","۰۱۲۳۴۵۶۷۸۹"))
    title = f"{day}، ساعت {clock}" if day else "زمان حرکت"
    return f'<b>{title}</b><small><bdi dir="ltr">{stamp}</bdi></small>'


def panel(desk, port):
    csrf = secrets.token_urlsafe(28)

    def button(i, action, label):
        return f'<form method="post"><input type="hidden" name="token" value="{csrf}"><input type="hidden" name="key" value="{html.escape(i)}"><button name="action" value="{action}">{label}</button></form>'

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def same(self):
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

        def do_GET(self):
            if not self.same() or self.path != "/":
                return self.send_error(404)
            try:
                rows = desk.execute("""SELECT id,created,pickup,status,audio FROM orders
                 ORDER BY status IN ('new','working') DESC, pickup, created DESC""")
                alerts = desk.execute(
                    "SELECT id,occurred,urgent FROM notices WHERE handled=0 ORDER BY urgent DESC,occurred DESC"
                )
                stats = desk.execute(
                    "SELECT turn,kind,partials,asr_ms,wait_ms,cut_ms FROM timings ORDER BY occurred DESC LIMIT 8"
                )
    
            except (sqlite3.Error,OSError):
                data='<meta charset="utf-8"><meta http-equiv="refresh" content="3"><p dir="rtl">وضعیت درخواست‌ها در دسترس نیست. پیش از اقدام با پذیرش بررسی کنید.</p>'.encode()
                self.send_response(503)
                self.send_header("Content-Type","text/html; charset=utf-8")
                self.send_header("Cache-Control","no-store")
                self.send_header("Content-Length",str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            def stamp(t):
                return "<bdi>" + html.escape(t[:16].replace("T", " ")) + "</bdi>"

            notices = "".join(
                f'<aside class="u{urgent}"><b>{"فوری • " if urgent else ""}نیاز به تماس پذیرش با داخلی ۱۰۱</b> {stamp(t)} {button(i, "ack", "پیگیری شد")}</aside>'
                for i, t, urgent in alerts
            )
            if desk.storage_warning:
                notices='<aside class="u1">خطای ذخیره در این اجرا رخ داده است. وضعیت درخواست اتاق ۱۰۱ را پیش از اقدام با مهمان بررسی کنید.</aside>'+notices
            body = ""
            label = {
                "new": "جدید",
                "working": "در حال پیگیری",
                "cancelled": "لغو شد",
                "done": "انجام شد",
            }
            viewed = now()
            for i, created, pickup, status, audio in rows:
                actions = ""
                if status == "new":
                    actions = button(i, "begin", "شروع پیگیری") + button(
                        i, "cancel", "لغو"
                    )
                if status == "working":
                    actions = button(i, "done", "انجام شد") + button(i, "stop", "لغو")
                body += f'<tr data-order="confirmed"><td>۱۰۱</td><td>{pickup_label(pickup,viewed)}</td><td>{stamp(created)}</td><td>{label[status]}<small>{"پاسخ صوتی ارسال شد" if audio else "ارسال پاسخ نهایی تأیید نشده"}</small></td><td>{actions}</td></tr>'
            body = (
                body or '<tr><td colspan="5">هنوز درخواست تأییدشده‌ای نداریم.</td></tr>'
            )
            kinds={"intro":"خوشامد","readback":"بازگویی","save":"رسیدن به پذیرش","cancel":"انصراف","handoff":"راهنمای پذیرش","urgent":"راهنمای پذیرش","ask":"پرسش","continued":"ادامهٔ صحبت","idle":"سکوت","duplicate":"یادآوری درخواست قبلی"}
            def duration(v):
                return "—" if v is None else f"<bdi>{int(v)} ms</bdi>"
            meta="".join(
                f"<tr><td>{turn} · {kinds.get(kind,'پاسخ')}</td><td>{duration(wait)}</td><td>{duration(cut)}</td><td>{int(partials)}</td><td>{duration(asr) if asr is not None else '—'}</td></tr>"
                for turn,kind,partials,asr,wait,cut in stats
            ) or '<tr><td colspan="5">پس از اولین پاسخ، زمان‌ها اینجا نمایش داده می‌شوند.</td></tr>'
            page = (
                PAGE.replace("[[status]]", html.escape(desk.status))
                .replace("[[alerts]]", notices)
                .replace("[[orders]]", body)
                .replace("[[stats]]", meta)
            )
            data = page.encode()
            self.send_response(200)
            for k, v in [
                ("Content-Type", "text/html; charset=utf-8"),
                ("Cache-Control", "no-store"),
                ("Content-Length", str(len(data))),
                (
                    "Content-Security-Policy",
                    "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'",
                ),
            ]:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            if not self.same() or self.path != "/":
                return self.send_error(404)
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if not 0 < n < 1024:
                    raise ValueError()
                form = parse_qs(
                    self.rfile.read(n).decode(), strict_parsing=True, max_num_fields=3
                )
                if not secrets.compare_digest(form["token"][0], csrf):
                    raise ValueError()
                desk.act(form["key"][0], form["action"][0])
            except (ValueError, TypeError, KeyError):
                return self.send_error(400)
            self.send_response(303)
            self.send_header("Location", "/")
            self.end_headers()

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


PAGE = """<!doctype html><html lang="fa" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="3"><title>پذیرش | آزمون پایداری ۷۰۸</title>
<style>
*{box-sizing:border-box}body{background:#f3f6f7;color:#152f38;font:16px/1.9 Tahoma,sans-serif;margin:3vw auto;max-width:1120px;padding:1rem}
header,section,aside{background:white;border:1px solid #dfe5e7;padding:1.2rem 1.4rem;border-radius:14px;margin-bottom:1rem}
header{display:flex;align-items:center;justify-content:space-between;gap:1rem;flex-wrap:wrap;border-top:4px solid #116858}
h1,h2{font-size:1.55rem;margin:0}h2{font-size:1.12rem}section{overflow:auto}table{width:100%;text-align:right;border-collapse:collapse;white-space:nowrap;margin-top:.7rem}td,th{padding:.75rem;border-bottom:1px solid #e7edef}th{font-size:.92em;color:#3c5a60;background:#f3f7f8}
tr:last-child td{border-bottom:0}button{font:inherit;background:#126659;color:white;cursor:pointer;padding:.2rem .8rem;border:0;border-radius:7px}form{display:inline;margin-left:.4rem}form+form button{background:#f5eeee;color:#983b33}.u1{border:3px solid #ac3434;background:#fde4df}small{display:block;color:#546873}bdi{font-variant-numeric:tabular-nums}strong{background:#e2f5ee;color:#11635a;border-radius:99px;padding:.3rem .9rem}.stats table{font-size:.92rem}footer{color:#516674;font-size:.88rem}@media(max-width:600px){body{padding:.55rem}section,header,aside{padding:.8rem}h1{font-size:1.22rem}}
</style>
<header><div><h1>پذیرش • تاکسی</h1><small>آزمون پایداری ۷۰۸ · اتاق آزمایشی ۱۰۱ · تاریخ میلادی و ساعت تهران</small></div><strong>[[status]]</strong></header>[[alerts]]
<section><h2>درخواست‌های تأییدشده</h2><table><thead><tr><th>اتاق</th><th>زمان حرکت</th><th>زمان ثبت</th><th>وضعیت</th><th>اقدام</th></tr></thead><tbody>[[orders]]</tbody></table></section>
<section class="stats"><h2>زمان‌بندی مکالمه</h2>
<small>پاسخ از پایان گفتار تا اولین صدای ارسالی اندازه‌گیری می‌شود. توقف از شروع حرف مهمان تا قطع پخش است. این اعداد در سرور ثبت می‌شوند و تأخیر بلندگو را شامل نمی‌شوند.</small>
<table><thead><tr><th>نوبت</th><th>زمان پاسخ</th><th>زمان توقف</th><th>تشخیص‌های موقت</th><th>پردازش گفتار</th></tr></thead><tbody>[[stats]]</tbody></table>
<small>بخشی از پردازش هنگام حرف زدن انجام می‌شود. خط تیره یعنی اندازه‌گیری مربوط به این نوبت وجود ندارد.</small></section>
<footer>آزمایش محلی • هر ۳ ثانیه به‌روز می‌شود. درخواست‌ها برای پیگیری پذیرش‌اند. این سامانه تاکسی رزرو نمی‌کند.</footer></html>"""
