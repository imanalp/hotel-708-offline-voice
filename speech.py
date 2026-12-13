"""Private, in-memory Farsi speech recognition. Two views of one Vosk model.
The open lexicon checks the domain-adapted pass. Partials have no write path.
"""
from __future__ import annotations
from dataclasses import dataclass
import ctypes as c
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import statistics
import time

from dialog import CANCEL, HESITATION, HUMAN, URGENT, approval, clock_value, day_value,norm

HERE=Path(__file__).resolve().parent
WORDS="""سلام برای فردا یه تاکسی می‌خوام میخوام می خواهم لطفا ماشین خودرو هتل نیاز دارم صبح ساعت یک دو سه چهار پنج شش شیش هفت هشت نه ده یازده دوازده سیزده چهارده پانزده شانزده هفده هجده نوزده بیست سی چهل پنجاه بعد از ظهر ربع و نیم وسط قبل شب امروز پس فردا پسفردا پس‌فردا روز دیگه دیگر است بود باشه آره درسته بله خیر نه ممنون مرسی ثبت نکن نکنید کن کنید همین درست عصر لغو کنسل تأیید تایید نیست نمی‌خواهم نمی نمی‌خوام کمک پذیرش صبر گفتم منظورم پرسیدم می خوام حالا نیاز اول مطمئن نیستم اصلا اما ولی راستی منتظر نگه هنوز عدد راننده عوض تغییر شاید فعلا با هزینه قیمت بردار برو من شما برام بگیر میتونم میشه بفرستید بگیرید ببخشید یعنی بعدا الان اتاق هتل نفهمیدم چرا چی چطور صداتون سر اشتباه اشتباهه باید می‌خواستم کنین می‌خواهم ثبتش صحیح بدم نمیخوام احتیاج بیا کنه نیمه بامداد الان تصحیح آتش اضطراری اورژانس تاکسی می‌رسه لازم دقیقه به جای بجای واسه امکان هست می‌شه بی‌خیال منصرف فقط قطعی نیست یکم لحظه یا رزرو آب حوله رستوران [unk]"""
# Language-model hints bias a flexible vocabulary. No exact script is expected.
PHRASES=[
    "یه تاکسی","تاکسی برای فردا","سلام برای فردا","پس فردا ساعت","بعد از ظهر",
    "فردا نه پس فردا","تاکسی می خوام","هنوز مطمئن نیستم","بله همین درسته","ثبتش نکن",
    "نه ثبت نکن","برای فردا ساعت","ماشین لازم دارم","امروز ساعت","نه نمی خوام",
    "دو روز دیگه","برای پس فردا","به جای","نه ثبتش نکن","ساعت و دقیقه"
]
for n in "یک دو سه چهار پنج شش شیش هفت هشت نه ده یازده دوازده".split():
    PHRASES.extend([f"ساعت {n}",f"ساعت {n} صبح",f"ساعت {n} شب"])
    if n in ("چهار","پنج","شش","شیش","هفت","هشت"):
        PHRASES.append(f"ساعت {n} عصر")
    PHRASES.append(f"ساعت {n} بعد از ظهر")

@dataclass(frozen=True)
class Words:
    text:str
    confidence:float
    @classmethod
    def parse(cls,b):
        x=json.loads(b)
        words=x.get("result") or []
        return cls(x.get("text","").strip(),min((w.get("conf",0.) for w in words),default=0.))

def select(focus:Words,free:Words,rising=False):
    """Only concordant unqualified approvals. Disagreements are never a 'yes'."""
    f,b=norm(focus.text),norm(free.text)
    for reason in [URGENT,HUMAN,CANCEL,HESITATION]:
        for t in (b,f):
            if re.search(reason,t):
                return t
    yes_f,yes_b=approval(f),approval(b)
    if yes_f or yes_b:
        if yes_f and yes_b:
            short=min(len(f.split()),len(b.split()))==1
            if rising or min(free.confidence,focus.confidence)<(.90 if short else .72):
                return ""
            return f
        other=b if yes_f else f
        if re.search(r"\b(?:نه|اشتباه|پسفردا|امروز|فردا|ساعت|صبح|شب|عصر)\b",other):
            return other
        return ""
    if not f or f=="[unk]":
        return b if free.confidence>=.65 else ""
    if not b:
        return f if "[unk]" not in f else ""
    outside=r"آب|حوله|غذا|شامپو|کولر|تلویزیون|رستوران|هزینه|قیمت|کرایه|اورژانس|پول|نفر"
    if re.search(r"\b(?:"+outside+r")\b",b):
        return b if "تاکسی" not in b else ""
    fm,fd=day_value(f,None)
    bm,bd=day_value(b,None)
    if fm and bm and fd!=bd:
        return ""
    _,fc,fp=clock_value(f,None,True)
    _,bc,bp=clock_value(b,None,True)
    if fc and bc and fc!=bc:
        return ""
    if fp and bp and fp!=bp:
        return ""
    for whole,part in ((fc,bp),(bc,fp)):
        if whole and part and (whole[0]%12,whole[1])!=(part[0]%12,part[1]):
            return ""
    if re.search(r"\bیا\b",b):
        return b
    if "[unk]" in f or (bc and not fc and not fp and (not fm or bd==fd) and "تاکسی" not in f):
        return b
    if "تاکسی" in b and "تاکسی" not in f and (not fm or bd==fd):
        return b
    return f

def pitch_track(pcm):
    """Local normalized periodicity in 40 ms windows, every 10 ms at 8 kHz."""
    signal=memoryview(pcm).cast("h")
    for begin in range(0,len(signal)-319,80):
        x=signal[begin:begin+320]
        mean=sum(x)//320
        x=[v-mean for v in x]
        energy=[0]
        for sample in x:energy.append(energy[-1]+sample*sample)
        if energy[-1]<330**2*320:continue
        scores=[]
        for lag in range(21,112):
            power=energy[-1]-energy[lag]+energy[320-lag]
            dot=sum(a*b for a,b in zip(x,x[lag:]))
            scores.append(2*dot/max(1,power))
        floor=max(.57,.88*max(scores))
        for i in range(1,len(scores)-1):
            if scores[i]>=floor and scores[i]>scores[i-1] and scores[i]>=scores[i+1]:
                yield 8000./(21+i)
                break

def unclear_single_word(pcm,track=None):
    """Reject weak, rising or interrupted short votes. Never infer a yes from pitch."""
    if len(pcm)>16000*4:return True
    if track is None:track=list(pitch_track(pcm))
    if len(track)<10:return True
    mid=statistics.median
    k=max(3,len(track)//4)
    if mid(track[-k:])>1.15*mid(track[:k]):return True
    # A pitch restart after the first syllable can be a question despite
    # falling endpoints. Require fresh confirmation in that case.
    for j in range(max(3,len(track)//3),len(track)-2):
        if mid(track[j:j+3])>1.11*mid(track[j-3:j]):
            return True
    return False

def clear_vote(pcm,word):
    # A standalone question can have a falling contour. Require an explicit
    # affirmation, quiet tail, and clear terminal fall or a settled late peak.
    if word not in ("آره","اره","بله","آری") or len(pcm)<6400:return False
    tail=memoryview(pcm)[-4800:].cast("h")
    if sum(v*v for v in tail)>150**2*len(tail):return False
    if len(pcm)>16000*4:return False
    f=list(pitch_track(pcm))
    if unclear_single_word(pcm,f):return False
    m=statistics.median
    n=len(f)
    start=m(f[:n//4])
    end=m(f[-n//4:])
    falling=end<.85*start
    peak=max(m(f[i:i+3]) for i in range(n//2,n-3))
    return falling or (word in ("آره","اره") and peak>1.05*start and peak>end and end<1.12*start)

class Engine:
    """Small ctypes binding. No pip, network connection or arbitrary model download."""
    def __init__(self,assets=HERE/"engine"):
        assets=Path(assets).resolve()
        name="libvosk.dll" if os.name=="nt" else "libvosk.so"
        self.lib=c.CDLL(str(assets/name))
        def api(name,rest,*args):
            fn=getattr(self.lib,"vosk_"+name)
            fn.argtypes=args
            fn.restype=rest
            return fn
        p,s,i,f=c.c_void_p,c.c_char_p,c.c_int,c.c_float
        api("set_log_level",None,i)(-1)
        self.release=api("model_free",None,p)
        self.has=api("model_find_word",i,p,s)
        self.new=api("recognizer_new",p,p,f)
        self.grammar=api("recognizer_new_grm",p,p,f,s)
        self.setwords=api("recognizer_set_words",None,p,i)
        self.final=api("recognizer_final_result",s,p)
        self.part=api("recognizer_partial_result",s,p)
        self.accept=api("recognizer_accept_waveform",i,p,s,i)
        self.free=api("recognizer_free",None,p)
        # Keep the model path ASCII on Windows even inside a Persian user profile.
        model=assets/"model"
        if os.name=="nt":
            model=Path(os.path.relpath(model,Path.cwd()))
        self.model=api("model_new",p,s)(str(model).encode('utf-8'))
        if not self.model:raise RuntimeError("Persian model could not start")
        words=[w for w in dict.fromkeys(WORDS.split()+PHRASES) if all(self.has(self.model,x.encode())>=0 for x in w.split())]
        self.hints=json.dumps(words,ensure_ascii=False).encode('utf-8')
    def stream(self):
        return Stream(self)
    def close(self):
        model,self.model=self.model,None
        if model:self.release(model)

class Stream:
    """Submit frames continuously, but never turn an interim hypothesis into an order."""
    def __init__(self,engine):
        self.engine=engine
        self.a=self.b=None
        self.worker=ThreadPoolExecutor(max_workers=1)
        self.audio=bytearray()
        self.processed=0
        self.partial_count=self.nonempty=0
        self.busy=0.0
        self.focus=self.open=None
        self.finished=False
    def __enter__(self):
        e=self.engine
        self.a=e.grammar(e.model,8000.,e.hints)
        self.b=e.new(e.model,8000.)
        if not (self.a and self.b):
            self.close()
            raise RuntimeError("Recognizer could not start")
        for r in (self.a,self.b):e.setwords(r,1)
        return self
    def _submit(self):
        if self.processed==len(self.audio):return
        t=time.monotonic()
        buf=bytes(self.audio[self.processed:])
        # Two independent native recognizers. Wait for both before
        # reading a hypothesis or advancing to the next packet.
        open_pass=self.worker.submit(self.engine.accept,self.b,buf,len(buf))
        try:
            focus_result=self.engine.accept(self.a,buf,len(buf))
        finally:
            open_result=open_pass.result()
        if min(focus_result,open_result)<0:
            raise RuntimeError("Recognition failed")
        self.processed=len(self.audio)
        if self.processed>=(self.partial_count+1)*4800:
            self.partial_count+=1
            if json.loads(self.engine.part(self.a)).get("partial"):
                self.nonempty+=1
        self.busy+=time.monotonic()-t
    def feed(self,pcm):
        if self.finished or not self.a:raise RuntimeError("Closed stream")
        if len(pcm)%2 or len(self.audio)+len(pcm)>16000*26: raise ValueError("Invalid voice frame")
        self.audio.extend(pcm)
        if len(self.audio)-self.processed>=1280:self._submit()
    def finish(self):
        if self.finished or not self.a:raise RuntimeError("Closed stream")
        self.finished=True
        self._submit()
        before=time.monotonic()
        self.focus,self.open=[Words.parse(self.engine.final(r)) for r in (self.a,self.b)]
        rising=approval(self.focus.text) and approval(self.open.text) and min(
            len(self.focus.text.split()),len(self.open.text.split()))==1 and not (norm(self.focus.text)==norm(self.open.text) and clear_vote(self.audio,norm(self.focus.text)))
        result=select(self.focus,self.open,rising)
        self.busy+=time.monotonic()-before
        return result
    def close(self):
        self.worker.shutdown(wait=True)
        for r in (self.a,self.b):
            if r:self.engine.free(r)
        self.a=self.b=None
        self.audio.clear()
    def __exit__(self,*exc):
        self.close()
