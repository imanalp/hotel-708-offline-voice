"""One Persian taxi request. No I/O. Only a played, unchanged offer can be accepted."""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

TEHRAN = timezone(timedelta(hours=3, minutes=30))
DAYS = ("امروز", "فردا", "پس فردا")
NUM = "صفر یک دو سه چهار پنج شش هفت هشت نه ده یازده دوازده سیزده چهارده پانزده شانزده هفده هجده نوزده".split()
TENS = {20: "بیست", 30: "سی", 40: "چهل", 50: "پنجاه"}


def name(n):
    if n < 20:
        return NUM[n]
    return TENS[n // 10 * 10] + (" و " + NUM[n % 10] if n % 10 else "")


def clarify_hour(h):
    return "دوازده ظهر یا شب؟" if h == 12 else f"ساعت {name(h)}، صبح یا عصر؟"


def spoken(h, m):
    unit = (
        "نیمه شب"
        if h == 0
        else "صبح"
        if h < 12
        else "ظهر"
        if h == 12
        else "بعد از ظهر"
        if h < 17
        else "عصر"
        if h < 19
        else "شب"
    )
    add = " و نیم" if m == 30 else (" و " + name(m) + " دقیقه" if m else "")
    return name(h % 12 or 12) + add + " " + unit


def norm(s):
    s = s.translate(
        str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩يىك‌", "01234567890123456789ییک ")
    )
    s = re.sub(r"[\u064B-\u065Fـ]", "", s)
    s = re.sub(
        r"\bپس[\s-]*فردا\b|\bدو\s*روز\s+(?:دیگه|دیگر|بعد)(?:\s*ست)?\b|\bروز بعد از فردا(?:ست)?\b|\bفردای فردا\b",
        "پسفردا",
        s,
    )
    s = re.sub(r"\bفردای(?:ه)?(?=\s+(?:تاکسی|ماشین))", "فردا", s)
    s = re.sub(r"\bتا\s+کسی\b", "تاکسی", s)
    s = re.sub(r"بعد\s*(?:از\s*)?ظهر", "بعدازظهر", s)
    s = re.sub(r"\bساعات\b", "ساعت", s)
    s = re.sub(r"\bشیش\b", "شش", s)
    return re.sub(r"\s+", " ", s).strip()


def day_value(s, reference):
    hits = list(re.finditer(r"\b(فردا|پسفردا|امروز|امشب)\b", s))
    if re.search(
        r"شنبه|جمعه|دیروز|هفته|پس\s+(?:هر|سرد|ارد|فر)|نگفتم|روز دیگ(?!ر)|\bیا\b", s
    ):
        return True, None
    if not hits:
        return False, None
    vals = [{"امروز": 0, "امشب": 0, "فردا": 1, "پسفردا": 2}[h[0]] for h in hits]
    if len(hits) == 1:
        tail = s[hits[0].end() :]
        if re.match(r"[\s،,]*(?:نه|نخیر)\b(?!\s*(?:صبح|عصر|شب|و\s+(?:نیم|ربع)))", tail):
            return True, None
        if re.match(r"(نه|نخیر)\b", s) and vals[0] == reference:
            return True, None
        return True, vals[0]
    if len(hits) != 2 or vals[0] == vals[1]:
        return True, None
    before = s[: hits[0].start()]
    between = s[hits[0].end() : hits[1].start()]
    if re.search(r"به\s*جای\s*$", between):
        return True, vals[0]
    if re.search(r"به\s*جای\s*$", before):
        return True, vals[1]
    if re.search(r"[,،]\s*نه\s*$", between):
        return True, vals[0] if vals[0] != reference else None
    if re.search(r"\bنه\b", between) or re.match(r"نه\b", before):
        return True, vals[1]
    return True, None


numbers = {name(n): n for n in range(60)}
numbers["یک ربع"] = 15
numbers["ربع"] = 15
numbers["نیم"] = 30
num_rx = "(?:" + "|".join(sorted(numbers, key=len, reverse=True)) + r"|\d{1,2})"
hour_rx = "(?:" + "|".join(name(n) for n in reversed(range(24))) + r"|\d{1,2})"
time_rx = re.compile(
    r"\b(" + hour_rx + r")(?:\s*:\s*(\d{2})|\s+و\s+(" + num_rx + r")(?:\s+دقیقه)?)?\b"
)


def value(word):
    return int(word) if word.isdigit() else numbers[word]


def clock_value(s, partial, has_taxi):
    # Returns (mentioned, time, incomplete pair). Unknown values never inherit an old time.
    s = s.replace("پسفردا", " ").replace("امشب", " شب ")
    s = re.sub(r"\b(?:فردا|امروز)\b", " ", s)
    s = re.sub(r"\b(?:یه|یک)\s+(?:تاکسی|ماشین)\b", "تاکسی", s)
    s = re.sub(r"\b(?:تاکسی|ماشین)\s+(?:یه|یک)\s+عدد\b", "تاکسی", s)
    s = re.sub(r"^(?:نه|نخیر)\b(?!\s*(?:صبح|عصر|شب|و|ظهر))", "", s.strip())
    s = re.sub(r"\s+", " ", s).strip()
    parts = re.findall(r"\b(صبح|عصر|شب|ظهر|بعدازظهر|بامداد)\b", s)
    clean = re.sub(r"\b(?:صبح|عصر|شب|ظهر|بعدازظهر|بامداد)\b", "", s)
    clean = re.sub(r"\s+", " ", clean).strip()
    hints = "ساعت" in clean or bool(parts) or bool(re.search(r"\d", clean))
    if re.search(
        r"حدود|تقریبا|ربع به|یه ربع|کمتر|خورده|نفر|\bیا\b|\bتا\b|ساعت.*ساعت|نه\s*$",
        clean,
    ) and not re.fullmatch(r"(?:ساعت )?نه", clean):
        return hints, None, None
    matches = list(time_rx.finditer(clean))
    if "ساعت" in clean:
        matches = [m for m in matches if m.start() >= clean.index("ساعت") + 4]
    if len(parts) > 1 or len(matches) > 1:
        return True, None, None
    if not matches:
        if parts and partial and "ساعت" not in clean:
            h, minute = partial
        else:
            return hints, None, None
    else:
        hit = matches[0]
        if not hints and not has_taxi:
            return False, None, None
        if re.match(r"\s*(?:و\b|:|دقیقه|نیم|ربع|نه\b|نیست)", clean[hit.end() :]):
            return True, None, None
        if re.search(r"ساعت\s*[^ ،,]+\s*$", clean[: hit.start()]):
            return True, None, None
        h = value(hit[1])
        minute = value(hit[2] or hit[3] or "0")
        if h > 23 or minute > 59:
            return True, None, None
    part = parts[0] if parts else ""
    if not part and 1 <= h <= 12:
        return True, None, (h, minute)
    if part == "عصر" and (h in (0, 1, 2, 3, 9, 10, 11, 12) or h >= 21):
        return True, None, None
    if part in ("صبح", "بامداد"):
        if h >= 12:
            return True, None, None
    if part == "ظهر" and h != 12:
        return True, None, None
    if part in ("شب", "عصر", "بعدازظهر"):
        if h == 12 and part == "شب":
            h = 0
        elif 1 <= h < 12:
            h += 12
        elif h <= 12:
            return True, None, None
    return True, (h, minute), None


YES = re.compile(
    r"(?:(?:خب|آره|اره|بله|اوکی)\s+)?(?:بله|آره|اره|آری|درسته|درست است|درست گفتید|همین(?:ه|و)?(?: درسته| باشه| ثبت(?:ش)? کن(?:ید)?)?|باشه|ت[اآأ][یئ]ید می\s*کنم|ثبت(?:ش)? کن(?:ید)?)(?: (?:ممنون|مرسی|لطفا|دیگه))*"
)
CANCEL = r"\b(?:لغو(?:ش)?|کنسل(?:ش)?|بی\s*خیال|منصرف|نمی\s*خوام|نمی\s*خواهم|نمی\s*خواد|ثبت(?:ش)? نکن(?:ید)?|نگیر(?:ید)?)\b"
HUMAN = "پذیرش|مسئول|اپراتور|انسان|وصل کن|کارمند"
URGENT = "اورژانس|آتش|آتیش|فوری|اضطراری|کمک|آمبولانس|حال(?:م|ش) بده|خونریزی|دود"
HESITATION = r"شاید|هنوز|صبر|دست نگه|دست نگاه|مطمئن نیست|قطعی نیست|فکر (?:کنم|می کنم)|نمی دونم|نمیدونم|نمی دانم|فعلا|یه لحظه"
SAVED = "درخواستتون به پذیرش رسید."
CANCELLED = "باشه، درخواست جدیدی ثبت نکردم."


def approval(text):
    s = norm(text)
    vote = " ".join(re.sub(r"[^\w\s]", " ", s).split())
    return bool(YES.fullmatch(vote)) and not re.search("[؟?]", s)


@dataclass(frozen=True)
class Reply:
    kind: str
    text: str
    token: int = 0


class Dialog:
    def __init__(self, now):
        self.base = now.date()
        self.day = self.hm = self.partial = self.offer = None
        self.taxi = self.ready = self.revising = self.ask_intent = False
        self.retries = self.turn = 0
        self.terminal = None

    def played(self, r):
        if r.kind == "readback" and r.token == self.turn and self.offer:
            self.ready = True

    def finish(self, kind, text):
        self.terminal = Reply(kind, text)
        return self.terminal

    def route(self, urgent=False):
        return self.finish(
            "urgent" if urgent else "handoff", "لطفاً مستقیم با پذیرش تماس بگیرید."
        )

    def ask(self, text, unclear=False):
        self.retries = self.retries + 1 if unclear else 0
        if self.retries >= 2 or self.turn >= 9:
            return self.route()
        return Reply("ask", text)

    def hear(self, text, now):
        if self.terminal:
            return self.terminal
        self.turn += 1
        s = norm(text)
        vote = " ".join(re.sub(r"[^\w\s]", " ", s).split())
        yes = approval(s)
        incomplete = self.offer if not self.ready else None
        previous = self.offer if self.ready else None
        self.ready = False
        self.offer = None
        if re.search(URGENT, vote):
            return self.route(True)
        if re.search(HUMAN, vote):
            return self.route()
        if now.date() != self.base:
            return self.route()
        if re.search(r"(?:لغو|کنسل)(?:ش)? نکن|نمی\s*خوام (?:لغو|کنسل)", vote):
            return self.ask("هنوز ثبت نکردم. روز و ساعت رو دوباره می‌گید؟", True)
        if re.search(CANCEL, vote):
            return self.finish("cancel", CANCELLED)
        if re.search(HESITATION, vote):
            return self.ask("هنوز ثبت نکردم. چه زمانی براتون مناسبه؟", True)
        if re.search(r"هزینه|قیمت|کرایه|چقدر|چنده|شماره|رزرو قبلی|تاکسی قبلی", vote):
            return self.route()
        if previous and yes:
            if previous <= now:
                return self.route()
            self.offer = previous
            return self.finish("save", SAVED)
        if incomplete and yes:
            if incomplete <= now:
                return self.route()
            self.offer = incomplete
            return Reply("readback",f"تاکسی برای {DAYS[self.day]}، ساعت {spoken(*self.hm)}. درسته؟",self.turn)
        if (
            previous
            and not yes
            and not time_rx.search(s)
            and not re.search(
                r"نه|غلط|اشتباه|نمی|نیست|ساعت|امروز|فردا|روز|صبح|شب|عصر|ظهر|بامداد|\d",
                vote,
            )
        ):
            if previous <= now:
                return self.route()
            self.retries += 1
            if self.retries >= 2 or self.turn >= 9:
                return self.route()
            self.offer = previous
            return Reply(
                "readback",
                f"برای {DAYS[self.day]}، ساعت {spoken(*self.hm)}. تأیید می‌کنید؟",
                self.turn,
            )
        if self.turn >= 10:
            return self.route()
        if not vote:
            if self.partial:
                return self.ask(clarify_hour(self.partial[0]), True)
            return self.ask("صداتون رو نشنیدم. دوباره می‌گید؟", True)
        asked = self.ask_intent
        self.ask_intent = False
        taxi = bool(re.search(r"\bتاکسی\b", vote))
        if taxi or (asked and yes):
            self.taxi = True
        if asked and vote in ("نه", "خیر", "نخیر"):
            return self.route()
        if self.revising and vote in ("روز", "روز رو", "تاریخ", "تاریخ رو"):
            self.day = None
            self.revising = False
            return self.ask("چه روزی؟")
        if self.revising and vote in ("ساعت", "ساعت رو", "زمان"):
            self.hm = self.partial = None
            self.revising = False
            return self.ask("چه ساعتی؟")
        mentioned, day = day_value(s, self.day)
        timed, hm, part = clock_value(s, self.partial, self.taxi)
        if mentioned:
            self.day = day
        elif (
            timed
            and not previous
            and re.match(r"^(?:نه|نخیر)\b(?!\s*(?:صبح|شب|عصر|و))", vote)
            and not self.revising
        ):
            self.day = None
        if timed:
            self.hm, self.partial = hm, part
        if not self.taxi:
            self.ask_intent = True
            return self.ask("منظورتون تاکسیه؟", True)
        if re.search(r"\bیا\b", vote):
            self.hm = self.partial = None
            return self.ask("کدوم روز و ساعت رو ترجیح می‌دید؟", True)
        if (
            not mentioned
            and not timed
            and re.match(r"(نه|خیر|نخیر|درست نیست|اشتباه|مطمئن نیستم)\b", vote)
        ):
            self.revising = True
            return self.ask("روز رو عوض کنم یا ساعت رو؟", True)
        if not (timed or mentioned or taxi or (yes and asked)):
            if self.partial:
                return self.ask(clarify_hour(self.partial[0]), True)
            return self.ask("روز و ساعت رو دوباره می‌گید؟", True)
        self.revising = False
        if self.day is None:
            return self.ask("چه روزی براتون تاکسی بگیرن؟", mentioned)
        if self.partial:
            return self.ask(clarify_hour(self.partial[0]))
        if not self.hm:
            return self.ask("برای چه ساعتی؟", timed)
        when = datetime.combine(
            self.base + timedelta(days=self.day), datetime.min.time(), TEHRAN
        ).replace(hour=self.hm[0], minute=self.hm[1])
        if when <= now:
            self.hm = None
            return self.ask("این ساعت گذشته. چه ساعتی مد نظرتونه؟", True)
        self.retries = 0
        self.offer = when
        return Reply(
            "readback",
            f"تاکسی برای {DAYS[self.day]}، ساعت {spoken(*self.hm)}. درسته؟",
            self.turn,
        )
