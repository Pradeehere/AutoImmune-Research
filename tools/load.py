"""Steady HTTP load on autoimmune-app for detector demos.

    python tools/load.py --seconds 330 --rps 20

Request mix (weights): order list, totals, discounts, searches by name, and --no-customer-share of searches
without a customer (a buggy client). Healthy, those get 400; with F01 injected they get 500.
Prints a status summary every 30 s and at the end. Requests go to 127.0.0.1, the only interface the app's
port is published on.

Machine-readable summary (P01 follow-up, FAIL-OPEN-7): a line

    LOAD_SUMMARY {"sent": n, "responses": n, "success_2xx": n, "errors": n, "status_counts": {...}, ...}

is printed after the first 2xx response, with every 30 s report and at the end (also on Ctrl+C). "responses" counts
every HTTP answer (any status), "success_2xx" the 2xx answers, "errors" the requests that got no HTTP answer
(connection error, timeout). A caller that stops the generator (tools/healthy_watch.py) reads the LAST such line
with parse_summary(); a process killed by TerminateProcess (Windows) cannot print a final line, so the last periodic
one is what is known. No line at all means nothing is known about the traffic, never "it ran".
"""
import argparse
import json
import random
import sys
import time
from collections import Counter
from pathlib import Path

import requests

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from pipeline.observe import base_url, load_config  # noqa: E402

MIX = [("/api/orders", 3), ("/api/orders/1/total", 2), ("/api/orders/2/total", 2), ("/api/orders/3/total", 1),
       ("/api/orders/1/discount", 2), ("/api/orders/2/discount", 2), ("/api/orders/3/discount", 1),
       ("/api/orders/search?customer=alice", 2), ("/api/orders/search?customer=bob", 1)]
SUMMARY_PREFIX = "LOAD_SUMMARY "
REPORT_EVERY_S = 30


def summary(counts: Counter, sent: int, elapsed_s: float, final: bool) -> dict:
    """Counts of one load run. Integer keys of counts are HTTP statuses; other keys are exception names."""
    responses = sum(n for k, n in counts.items() if isinstance(k, int))
    return {"sent": sent, "responses": responses,
            "success_2xx": sum(n for k, n in counts.items() if isinstance(k, int) and 200 <= k < 300),
            "errors": sent - responses,
            "status_counts": {str(k): n for k, n in sorted(counts.items(), key=lambda kv: str(kv[0]))},
            "elapsed_s": round(elapsed_s, 1), "final": final}


def summary_line(s: dict) -> str:
    return SUMMARY_PREFIX + json.dumps(s, sort_keys=True)


def parse_summary(text: str) -> dict | None:
    """Read the last LOAD_SUMMARY, or return None if it is absent or malformed."""
    for line in reversed((text or "").splitlines()):
        if line.startswith(SUMMARY_PREFIX):
            try:
                doc = json.loads(line[len(SUMMARY_PREFIX):])
            except json.JSONDecodeError:
                return None
            return doc if isinstance(doc, dict) else None
    return None


def main(argv: list[str] | None = None, *, session=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, required=True)
    ap.add_argument("--rps", type=float, default=20)
    ap.add_argument("--no-customer-share", type=float, default=0.1)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args(argv)
    if args.rps <= 0 or args.seconds <= 0 or not 0 <= args.no_customer_share <= 1:
        ap.error("--seconds and --rps must be positive and --no-customer-share between 0 and 1")
    rng = random.Random(args.seed)
    url = base_url(load_config())
    paths, weights = zip(*MIX)
    session = session or requests.Session()
    counts: Counter = Counter()
    start = last_report = time.monotonic()
    i = 0
    first_success_reported = False
    try:
        while time.monotonic() - start < args.seconds:
            path = "/api/orders/search" if rng.random() < args.no_customer_share else rng.choices(paths, weights)[0]
            try:
                code = session.get(url + path, timeout=5).status_code
                counts[code] += 1
            except requests.RequestException as e:
                code = None
                counts[type(e).__name__] += 1
            i += 1
            if not first_success_reported and code is not None and 200 <= code < 300:
                first_success_reported = True       # proof of traffic even if the caller stops us within 30 s
                print(summary_line(summary(counts, i, time.monotonic() - start, False)), flush=True)
            time.sleep(max(0.0, start + i / args.rps - time.monotonic()))
            if time.monotonic() - last_report >= REPORT_EVERY_S:
                last_report = time.monotonic()
                print(f"load t={last_report - start:.0f}s sent={i} {dict(sorted(counts.items(), key=str))}", flush=True)
                print(summary_line(summary(counts, i, last_report - start, False)), flush=True)
    finally:                                         # normal end, Ctrl+C or SystemExit: the counts are still printed
        elapsed = time.monotonic() - start
        print(f"load done: {i} requests in {elapsed:.0f}s {dict(sorted(counts.items(), key=str))}", flush=True)
        print(summary_line(summary(counts, i, elapsed, True)), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
