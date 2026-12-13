"""Hotel 708. Offline source launcher for an isolated local lab."""
from __future__ import annotations
import contextlib
import hashlib
import os
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))

def integrity(folder):
    table=folder/"SHA256SUMS.txt"
    if not table.is_file():
        if os.name!="nt" and folder==HERE:return
        raise RuntimeError("Missing manifest. Extract the entire ZIP into a separate folder.")
    checked=set()
    for line in table.read_text("utf8").splitlines():
        sha,name=line.split("  ",1)
        if name in checked or Path(name).is_absolute() or ".." in Path(name).parts:
            raise RuntimeError("Invalid manifest entry")
        item=folder/name
        if not item.is_file():raise RuntimeError("Missing file: "+name)
        with item.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=sha:
                raise RuntimeError("File check failed: "+name)
        checked.add(name)
    if not {"voice.pack","engine/model/am/final.mdl","engine/libvosk.dll","launch.py","dialog.py","media.py","relay.pl"}<=checked:
        raise RuntimeError("Incomplete manifest")
    print("Package integrity OK",flush=True)

@contextlib.contextmanager
def lock_lab(root):
    root.mkdir(exist_ok=True,parents=True)
    with (root/"708.lock").open("a+b") as f:
        if f.tell()==0:f.write(b"0");f.flush()
        f.seek(0)
        try:
            if os.name=="nt":
                import msvcrt
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as e:raise RuntimeError("Another 708 instance is open. Use Q there first.") from e
        try:yield
        finally:
            f.seek(0)
            if os.name=="nt":msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(f,fcntl.LOCK_UN)

def tests():
    suite=unittest.defaultTestLoader.discover(str(HERE),pattern="test_*.py")
    if not unittest.TextTestRunner().run(suite).wasSuccessful():raise RuntimeError("Self-check failed.")

def serve(root,engine,voice):
    import bridge
    from orders import Desk,panel
    from media import Call
    import webbrowser
    desk=Desk(root/"requests-708.db")
    bridge.preflight()
    with panel(desk,8768) as http:
        relay=bridge.Relay()
        calls={}
        workers=[]
        failures=[]
        closing=threading.Event()
        def listen():
            try:
                while not closing.is_set():
                    sid,data=relay.read()
                    if not data:
                        call=calls.pop(sid,None)
                        if call:call.disconnect()
                    elif len(data)==19 and data[:3]==b'\x01\x00\x10' and sid not in calls:
                        call=Call(sid,data[3:].hex(),relay,desk,voice,engine)
                        calls[sid]=call
                        workers[:]=[w for w in workers if w.is_alive()]
                        worker=threading.Thread(target=call.run,daemon=True)
                        workers.append(worker)
                        worker.start()
                    elif sid in calls and data[0]==16:
                        calls[sid].feed(data[3:])
                    elif sid in calls and data[0] in (0,255):
                        calls[sid].disconnect()
            except Exception as exc:
                if not closing.is_set():failures.append(exc)
        listener=threading.Thread(target=listen,daemon=True)
        try:
            with bridge.activated(root) as lease:
                listener.start()
                desk.status="آمادهٔ آزمایش"
                web=threading.Thread(target=http.serve_forever,daemon=True)
                web.start()
                print("708 READY   http://127.0.0.1:8768/   room 101   |   Q after call to stop",flush=True)
                if os.name=="nt":
                    with contextlib.suppress(Exception):webbrowser.open("http://127.0.0.1:8768/")
                try:
                    next_check=time.monotonic()+15
                    next_clean=time.monotonic()+3600
                    while True:
                        if failures:raise failures[0]
                        if os.name=="nt":
                            import msvcrt
                            if msvcrt.kbhit() and msvcrt.getwch().lower() in ('q','ض'):
                                if calls or not bridge.asterisk("core show channels count").strip().startswith("0 active channels"):
                                    print("End the test call first, then press Q.",flush=True)
                                else:break
                        t=time.monotonic()
                        if t>=next_clean:desk.clean();next_clean=t+3600
                        if t>=next_check and not calls:
                            if bridge.current()!=lease:raise RuntimeError("Lab route changed. 708 stopped.")
                            next_check=t+15
                        time.sleep(.10)
                except KeyboardInterrupt:
                    pass
                finally:
                    desk.status="متوقف"
                    http.shutdown()
                    web.join(2)
        finally:
            closing.set()
            for call in list(calls.values()):call.disconnect()
            relay.stop()
            if listener.is_alive():listener.join(3)
            for w in list(workers):w.join(4)
    print("708 removed. Original lab routes retained.",flush=True)

def main():
    os.chdir(HERE)
    if (HERE / "SHA256SUMS.txt").is_file(): integrity(HERE)
    args=sys.argv[1:]
    if args not in ([],["--test"],["--check"],["--restore"],["--start"]):raise RuntimeError("Unknown command")
    if args==["--test"]:tests();return
    root=Path(os.environ["LOCALAPPDATA"])/"Hotel708SourceLab" if os.name=="nt" else HERE/".lab"
    if args==['--restore']:
        import bridge
        with lock_lab(root):
            if bridge.preflight(start=False):
                bridge.restore(root)
            print("No active 708 route from this lab.",flush=True)
        return
    tests()
    import speech
    from media import Bank
    if args != ["--start"]:
        raise RuntimeError("Audio replay fixtures are not included in the public snapshot. Use --test or demo.py.")
    voice=Bank()
    voice.verify()
    engine=speech.Engine()
    try:
        with lock_lab(root):serve(root,engine,voice)
    finally:engine.close()

if __name__=="__main__":
    try:main()
    except subprocess.CalledProcessError:
        print("Docker lab unavailable. Open Docker Desktop, wait until it is running and try again.")
        sys.exit(1)
    except Exception as e:
        print("708 stopped:",type(e).__name__,str(e))
        sys.exit(1)
