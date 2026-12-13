"""Loopback-only text demo. Starts no phone services and keeps no database."""
import tempfile
import threading
from pathlib import Path
from uuid import uuid4

from dialog import Dialog
from orders import Desk, now, panel


def main():
    with tempfile.TemporaryDirectory() as tmp:
        desk = Desk(Path(tmp) / 'synthetic.db')
        desk.status = 'آزمایش متنی'
        with panel(desk, 0) as web:
            thread = threading.Thread(target=web.serve_forever, daemon=True)
            thread.start()
            try:
                print(f'Panel: http://127.0.0.1:{web.server_port}/', flush=True)
                print('Synthetic Persian text only. /new resets the call. /quit closes the lab.')
                call, key = Dialog(now()), uuid4().hex
                while True:
                    line = input('> ').strip()
                    if line == '/quit':
                        break
                    if line == '/new':
                        call, key = Dialog(now()), uuid4().hex
                        continue
                    if call.terminal:
                        print('Use /new or /quit.')
                        continue
                    reply = call.hear(line, now())
                    if reply.kind == 'save':
                        saved = desk.commit(key, call, lambda: True)
                        if saved != key:
                            print('No new row.')
                            continue
                    print(reply.text, flush=True)
                    call.played(reply)
            finally:
                web.shutdown()
                thread.join()


if __name__ == '__main__':
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        pass
