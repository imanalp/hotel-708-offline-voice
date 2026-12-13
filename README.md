# Hotel 708: Offline Persian Taxi Request Lab

A portfolio snapshot of an offline hotel phone prototype. It collects a taxi pickup time in Persian, handles corrections, asks for explicit confirmation, and creates one request in a local reception queue. Reception can mark the request in progress, complete it, or cancel it.

This is a lab prototype, not a production deployment. It does not book taxis or transfer guests to a live receptionist. The example room is synthetic. No real guest data, call audio, hotel configurations, credentials, speech models, or binaries are included.

## Run the demo

Install **Python 3.12** with SQLite support. From the repository root:

```sh
python -B -m unittest discover
python -B demo.py
```

On Windows, use `py -3.12` instead of `python`. The demo starts a loopback-only panel and prints its URL. Open it on the same machine and enter these lines in the terminal:

```text
برای فردا ساعت هشت صبح تاکسی می‌خوام
فردا نه، پس‌فردا ساعت شش عصر
بله همین درسته
```

The first two lines should leave the queue empty. The third should produce one request for room 101 at 18:00 two days ahead, in Tehran time. Type `/quit` to stop the demo and discard the temporary database.

## Architecture and validation

- `dialog.py` and `prompts.py`: clarify, interpret, and confirm the request.
- `orders.py`: local SQLite queue and reception panel.
- `media.py`, `speech.py`, `bridge.py`, and `relay.pl`: offline audio and optional laboratory telephony integration.

The public snapshot includes a text demo and tests of the dialogue, confirmation, queue, panel, and lab bridge. The phone integration requires a separately configured, isolated Asterisk lab and local speech assets; do not point it at a production PBX. The text demo does not exercise microphone capture, speech recognition quality, barge-in latency, or live calls. Private audio replay fixtures and their tests are not included. Running the public demo is not evidence of production readiness.

No open-source license is granted in this repository.
