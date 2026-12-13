"""Runtime-only, loopback-only 708 route for the isolated hotel-phone-lab Docker project."""
import contextlib
import json
import os
import re
import secrets
import struct
import subprocess
import threading
import time
from pathlib import Path

HERE=Path(__file__).resolve().parent
LAB="hotel-phone-lab-phone-1"
POLICY="Only the local, loopback-only hotel-phone-lab container is supported."
def docker(*args,timeout=12):
    result=subprocess.run(["docker",*args],capture_output=True,timeout=timeout,check=True)
    return result.stdout.decode("utf8","replace")

def validate_inspect(obj):
    labels=obj["Config"]["Labels"]
    ports=obj["HostConfig"]["PortBindings"]
    if (obj["Name"]!="/"+LAB or labels.get("com.docker.compose.project")!="hotel-phone-lab" or
        labels.get("com.docker.compose.service")!="phone" or ports.get("5060/udp")!=[{"HostIp":"127.0.0.1","HostPort":"5070"}] or
        any(not rows or any(entry["HostIp"]!="127.0.0.1" for entry in rows) for rows in ports.values())):
        raise RuntimeError(POLICY)

def preflight(start=True):
    endpoint=os.environ.get("DOCKER_HOST") or docker("context","inspect","--format","{{.Endpoints.docker.Host}}").strip()
    if not endpoint.startswith(("unix:///","npipe:////./pipe/")):
        raise RuntimeError(POLICY)
    obj=json.loads(docker("inspect","--type","container",LAB))[0]
    validate_inspect(obj)
    if not obj["State"]["Running"]:
        if not start:return False
        docker("start",LAB,timeout=35)
    for _ in range(25):
        try:
            if "Running" in asterisk("module show like chan_audiosocket.so"):
                break
        except subprocess.CalledProcessError:
            pass
        time.sleep(.4)
    else: raise RuntimeError("AudioSocket channel is not available in the lab.")
    if "hotel-lab" not in asterisk("dialplan show hotel-lab"):
        raise RuntimeError("Not the expected Asterisk lab")
    return True

def asterisk(command):
    return docker("exec",LAB,"asterisk","-rx",command)

def rules(key):
    if not re.fullmatch(r"[a-f0-9]{24}",key):
        raise ValueError("Invalid local lease")
    return {
        1:'GotoIf($[$'+'{CHANNEL(endpoint)}=101]?2:6)',
        2:'Answer()',
        3:'Set(H708=$'+'{SHA1($'+'{UNIQUEID}-'+key+')})',
        4:'Set(ID708=$'+'{H708:0:8}-$'+'{H708:8:4}-$'+'{H708:12:4}-$'+'{H708:16:4}-$'+'{H708:20:12})',
        5:'Dial(AudioSocket/127.0.0.1:19078/$'+'{ID708}/c(slin),5)',
        6:'Hangup()',
    }

def parse_route(text):
    if text.strip().startswith('There is no existence of 708@hotel-lab extension'):return {}
    result={}
    if "'708' =>" not in text or "Context 'hotel-lab'" not in text:
        raise RuntimeError("Cannot verify ownership of 708. Refusing to edit.")
    for row in text.splitlines():
        if not row.strip() or row.lstrip().startswith(("[ Context","-=")):continue
        match=re.fullmatch(r"\s*(?:'708'\s*=>)?\s*(\d+)\.\s+(.*?)\s+\[pbx_config\]\s*",row)
        if not match or int(match[1]) in result:raise RuntimeError("Unrecognized 708 entry. No changes.")
        result[int(match[1])]=match[2]
    if not result:raise RuntimeError("Empty route data")
    return result

def current():
    return parse_route(asterisk("dialplan show 708@hotel-lab"))
def check_idle():
    if not asterisk("core show channels count").strip().startswith("0 active channels"):
        raise RuntimeError("Wait for the lab call to finish.")

def restore(root):
    path=root/"lease-708.txt"
    found=current()
    if not found:
        if path.exists():path.unlink()
        return
    if not path.is_file():raise RuntimeError("708 already belongs to another route.")
    expected=rules(path.read_text(encoding="ascii").strip())
    if not found.items()<=expected.items(): raise RuntimeError("Someone else changed 708. Refusing to remove it.")
    check_idle()
    # Take the entry point out first. Never remove an entire extension by name.
    for p in sorted(found):
        check=current()
        if not check:break
        if not check.items()<=expected.items() or check.get(p)!=expected[p]:raise RuntimeError("708 changed during recovery.")
        asterisk(f"dialplan remove extension 708@hotel-lab {p}")
    if current():raise RuntimeError("708 could not be fully removed.")
    path.unlink(missing_ok=True)

@contextlib.contextmanager
def activated(root):
    check_idle()
    path=root/"lease-708.txt"
    if path.exists(): restore(root)
    if current(): raise RuntimeError("708 is occupied. No changes.")
    key=secrets.token_hex(12)
    expected=rules(key)
    with path.open("x",encoding="ascii") as f:f.write(key)
    try:
        # First priority last. No replace, reload or file edit.
        for p in (3,6,5,4,2,1):
            asterisk(f"dialplan add extension 708,{p},{expected[p]} into hotel-lab")
            if current().get(p)!=expected[p]:raise RuntimeError(f"Could not verify 708 at priority {p}")
        if current()!=expected:raise RuntimeError("708 verification failed.")
        yield expected
    finally:
        restore(root)

class Relay:
    """Only port 19078 inside the container. No host audio server, files or accounts."""
    def __init__(self):
        code=(HERE/"relay.pl").read_text("ascii")
        self.p=subprocess.Popen(["docker","exec","-i","-u","asterisk",LAB,"perl","-e",code],
             stdin=subprocess.PIPE,stdout=subprocess.PIPE,bufsize=0)
        self.lock=threading.Lock()
        try:
            if self.read()!=(0,b"READY"):raise RuntimeError("Audio relay did not start.")
        except BaseException:
            self.stop()
            raise
    def exact(self,n):
        data=bytearray()
        while len(data)<n:
            part=self.p.stdout.read(n-len(data))
            if not part:raise EOFError("Audio relay disconnected")
            data.extend(part)
        return bytes(data)
    def read(self):
        sid,n=struct.unpack("!II",self.exact(8))
        if n>65538: raise IOError("Oversize AudioSocket packet")
        return sid,self.exact(n)
    def send(self,sid,data):
        with self.lock:
            buf=struct.pack("!II",sid,len(data))+data
            while buf:
                written=self.p.stdin.write(buf)
                if not written:raise EOFError("Audio relay lost")
                buf=buf[written:]
    def stop(self):
        with contextlib.suppress(Exception):self.p.stdin.close()
        try:self.p.wait(4)
        except subprocess.TimeoutExpired:
            self.p.terminate()
            self.p.wait(4)
