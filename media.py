"""One private telephone conversation. AudioSocket PCM is 8 kHz mono in 20 ms frames."""
from __future__ import annotations
import hashlib
import sqlite3
import math
import queue
import struct
import threading
import time
import zipfile
from collections import deque
from copy import copy
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from dialog import Dialog,Reply
from orders import now
from prompts import INTRO,DUPLICATE,CLOSED,HANDOFF,for_reply,lines

HERE=Path(__file__).resolve().parent
FRAME=320
ZERO=bytes(FRAME)
END_GAP=.74
APPROVAL_GAP=1.10
LIMIT=18
IDLE=8
def ulaw_byte(b):
    value=(~b)&255
    magnitude=(((value&15)<<3)+132)<<((value>>4)&7)
    return 132-magnitude if value&128 else magnitude-132
ULAW=[struct.pack('<h',ulaw_byte(v)) for v in range(256)]
def decode_ulaw(data):
    return b"".join(map(ULAW.__getitem__,data))
def rms(pcm):
    x=memoryview(pcm).cast('h')
    return math.sqrt(sum(v*v for v in x)/len(x))
def key(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()[:32]+'.ulaw'
class Bank:
    def __init__(self,path=HERE/'voice.pack'):
        self.path=path
    def verify(self):
        with zipfile.ZipFile(self.path) as z:
            info=z.infolist()
            if len(info)!=len(lines()) or set(z.namelist())!={key(t) for t in lines()}:
                raise RuntimeError("The voice pack is incomplete")
            if any(not (800<=it.file_size<=80000) or it.file_size%160 for it in info) or z.testzip():
                raise RuntimeError("The voice pack is damaged")
    @lru_cache(maxsize=64)
    def frames(self,text):
        with zipfile.ZipFile(self.path) as z:
            pcm=decode_ulaw(z.read(key(text)))
        return tuple(pcm[j:j+FRAME] for j in range(0,len(pcm),FRAME))
    def audio(self,parts):
        return tuple(p for text in parts for p in self.frames(text))

@dataclass(frozen=True)
class Packet:
    stamp:float
    pcm:bytes
    active:bool
@dataclass(frozen=True)
class Output:
    ended:bool
    first:float|None
    cut:int|None
@dataclass(frozen=True)
class Captured:
    heard:str
    end:float|None
    asr:int
    partials:int

class Gate:
    """Track ambient RMS. A single loud packet doesn't count as an interruption."""
    def __init__(self):
        self.noise=55.
    def classify(self,pcm):
        x=memoryview(pcm).cast("h")
        level=rms(pcm)
        if level>120 and level<1600:
            corr=sum(x[j]*x[j-1] for j in range(1,len(x)))/(len(x)*level*level)
        else:corr=1.
        noise_like=abs(corr)<.30 and level<1200
        if noise_like or level<max(145,self.noise*1.65):
            self.noise=max(30,min(1200,self.noise*.87+level*.13))
        return not noise_like and level>=max(180,self.noise*2.35)

class Echo:
    """Veto near-identical delayed playback at any sample offset.

    This conservative safeguard for direct sound leakage does not replace
    microphone echo cancellation. Distinct near-end speech must pass through.
    """
    def __init__(self):
        self.out=deque(maxlen=27)
        self.lock=threading.Lock()
    def remember(self,pcm,stamp):
        ref=memoryview(pcm).cast("h")
        # Four landmarks per frame bound the work even for loud open speakers.
        marks=tuple(max(range(n,n+40),key=lambda j:abs(ref[j])) for n in range(0,160,40))
        with self.lock:
            if self.out and stamp-self.out[-1][0]>.06:
                self.out.clear()
            self.out.append((stamp,pcm,marks))
    def reflected(self,pcm,stamp):
        with self.lock:
            if not self.out or stamp-self.out[-1][0]>.55:return False
            recent=tuple(self.out)
        x=memoryview(pcm).cast('h')
        # Look near the center so each candidate peak has its whole 40-sample
        # neighborhood inside the same analysis window.
        peak=max(range(40,120),key=lambda j:abs(x[j]))
        power=sum(k*k for k in x)
        if not power:return False
        y=memoryview(b''.join(q[1] for q in recent)).cast('h')
        for i in reversed(range(len(recent))):
            for idx in recent[i][2]:
                pos=160*i+idx-peak
                if pos<0 or pos+160>len(y):continue
                if abs(y[pos+peak])*1.15<abs(x[peak]):continue
                sample2=dot=0
                for j in range(0,160,13):
                    v=y[pos+j]
                    sample2+=v*v
                    dot+=x[j]*v
                if not sample2 or dot*dot<.72*sample2*sum(x[j]*x[j] for j in range(0,160,13)):
                    continue
                clip=y[pos:pos+160]
                pair=sum(a*b for a,b in zip(x,clip))
                if pair*pair>.85*power*sum(k*k for k in clip):
                    return True
        return False

def onset(batch,number=3):
    window=deque(maxlen=5)
    for packet in batch:
        window.append(packet)
        live=[p for p in window if p.active]
        if len(live)>=number:return live[0].stamp
    return None

class Closed(Exception):pass

class Call:
    def __init__(self,sid,cid,relay,desk,bank,engine):
        self.sid,self.id,self.relay,self.desk,self.bank,self.engine=sid,cid,relay,desk,bank,engine
        self.q=queue.Queue(1350)
        self.closed=threading.Event()
        self.carry=deque()
        self.buf=b""
        self.gate=Gate()
        self.echo=Echo()
        self.last_active=None
        self.dialog=Dialog(now())
    def disconnect(self):
        self.closed.set()
    def feed(self,data,stamp=None):
        self.buf+=data
        while len(self.buf)>=FRAME:
            packet,self.buf=self.buf[:FRAME],self.buf[FRAME:]
            t=time.monotonic() if stamp is None else stamp
            if stamp is not None:stamp+=.02
            significant=self.gate.classify(packet)
            if significant and self.echo.reflected(packet,t):
                significant=False
                packet=ZERO
            if significant:self.last_active=t
            try:self.q.put_nowait(Packet(t,packet,significant))
            except queue.Full:
                self.disconnect()
                return
    def check(self):
        if self.closed.is_set():raise Closed
    def pending(self):
        batch=list(self.carry)
        self.carry.clear()
        while True:
            try:batch.append(self.q.get_nowait())
            except queue.Empty:return batch
    def capture(self):
        start=time.monotonic()
        last=None
        threshold=APPROVAL_GAP if self.dialog.ready else END_GAP
        before=deque(maxlen=18)
        with self.engine.stream() as stream:
            while True:
                self.check()
                if time.monotonic()-start>LIMIT+3:raise TimeoutError("long utterance")
                if self.carry:
                    p=self.carry.popleft()
                else:
                    try:p=self.q.get(timeout=.045)
                    except queue.Empty:
                        elapsed=time.monotonic()
                        if last is not None and elapsed-last>threshold:
                            # No RTP can also indicate a broken link. Never accept a vote without tail packets.
                            if self.dialog.ready:
                                return Captured("",last,round(1000*stream.busy),stream.nonempty)
                            break
                        if last is None and elapsed-start>=IDLE:
                            return Captured("",None,0,0)
                        continue
                if last is None:
                    before.append(p)
                    first=onset(list(before)[-5:])
                    if first is None:
                        if p.stamp-start>=IDLE:return Captured("",None,0,0)
                        continue
                    idx=next(j for j,z in enumerate(before) if z.stamp==first)
                    items=list(before)
                    pre=items[max(0,idx-12):idx]
                    stream.feed(ZERO*(12-len(pre))+b"".join(z.pcm for z in pre))
                    stream.feed(b"".join(z.pcm for z in items[idx:]))
                    last=p.stamp
                    continue
                if p.stamp-first>LIMIT:raise TimeoutError("long utterance")
                stream.feed(p.pcm)
                if p.active:last=p.stamp
                if p.stamp-last >= threshold:break
            heard=stream.finish()
            return Captured(heard,last,round(1000*stream.busy),stream.nonempty)
    def play(self,packets,interruptible=True):
        first=None
        tail=deque(maxlen=18)
        due=time.monotonic()
        for pcm in packets:
            if (wait:=due-time.monotonic())>0:time.sleep(wait)
            self.check()
            batch=self.pending()
            for j,item in enumerate(batch):
                tail.append(item)
                if interruptible and item.active and (began:=onset(list(tail)[-5:])) is not None:
                    self.carry.extend(tail)
                    self.carry.extend(batch[j+1:])
                    cut=max(0,round(1000*(time.monotonic()-began))) if first else None
                    return Output(False,first,cut)
            self.echo.remember(pcm,time.monotonic())
            self.relay.send(self.sid,b"\x10\x01\x40"+pcm)
            if first is None and rms(pcm)>=110:first=time.monotonic()
            due=max(due+.020,time.monotonic())
        self.check()
        if interruptible:
            # Don't arm an offer if a person had already begun speaking during its final packet.
            tailpart=list(tail)[-4:]
            if any(p.active for p in tailpart):
                self.carry.extend(tail)
                return Output(False,first,None)
        return Output(True,first,None)
    def metric(self,turn,kind,cap,out):
        wait=round(1000*(out.first-cap.end)) if out.first and cap.end and out.first>=cap.end else None
        print(f"708 turn={turn} {kind} end_to_audio_ms={wait} barge_stop_ms={out.cut} partials={cap.partials} asr_busy_ms={cap.asr}",flush=True)
        try:
            self.desk.metric(self.id,turn,kind,cap.partials,cap.asr,wait,out.cut)
        except (sqlite3.Error,OSError):
            print("708 timing unavailable",flush=True)
    def run(self):
        try:
            self.check()
            intro=self.play(self.bank.audio((INTRO,)))
            if not intro.ended:self.metric(0,"intro",Captured("",None,0,0),intro)
            idle=0
            for turn in range(1,13):
                cap=self.capture()
                self.check()
                pending=self.pending()
                idle=idle+1 if cap.end is None else 0
                draft=copy(self.dialog)
                r=draft.hear(cap.heard,now())
                if idle>=2:
                    r=Reply("idle",CLOSED)
                if r.kind not in ("urgent","handoff","cancel","idle") and onset(pending,2) is not None:
                    # Preserve slots, never an old yes, if speech resumed during final decoding.
                    if r.kind!="save":
                        self.dialog=draft
                        self.dialog.retries=0
                    self.dialog.ready=self.dialog.ask_intent=False
                    self.carry.extend(pending)
                    self.metric(turn,"continued",cap,Output(False,None,None))
                    continue
                if pending:self.carry.extend(pending[-16:])
                key=None
                kind=r.kind
                parts=for_reply(draft,r)
                if kind=="save":
                    def still_valid():
                        return not self.closed.is_set() and cap.end is not None and self.last_active==cap.end
                    try:
                        key=self.desk.commit(self.id,draft,still_valid)
                    except (sqlite3.Error,OSError):
                        # No successful receipt until the transaction has returned.
                        print("708 storage error. Verify at reception.",flush=True)
                        self.desk.storage_warning=True
                        if not self.closed.is_set():
                            self.play(self.bank.audio((HANDOFF,)),False)
                        try:
                            self.desk.notify(self.id,False)
                        except (sqlite3.Error,OSError):
                            pass
                        return
                    if key is None:
                        self.check()
                        self.dialog.ready=False
                        self.metric(turn,"continued",cap,Output(False,None,None))
                        continue
                    if key!=self.id:
                        parts=(DUPLICATE,)
                        kind="duplicate"
                elif kind=="urgent":
                    self.desk.notify(self.id,True)
                self.dialog=draft
                out=self.play(self.bank.audio(parts),kind in ("ask","readback"))
                if out.ended:
                    self.dialog.played(r)
                    if key==self.id:self.desk.sent(key)
                else:
                    self.dialog.ready=self.dialog.ask_intent=False
                self.metric(turn,kind,cap,out)
                if kind in ("save","duplicate","cancel","urgent","handoff","idle"):
                    time.sleep(.20)
                    return
            self.play(self.bank.audio((CLOSED,)),False)
        except Closed:pass
        except Exception as exc:
            print("708 call stopped safely:",type(exc).__name__,flush=True)
        finally:
            if not self.closed.is_set():
                try:self.relay.send(self.sid,b"")
                except (OSError,EOFError,ValueError):pass
