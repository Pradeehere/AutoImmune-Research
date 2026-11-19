"""A2 false-alarm check: run the real detector against the HEALTHY baseline under steady load.

    python tools/healthy_watch.py --seconds 300 --rps 20 [--data-dir DIR]

Starts tools/load.py (default mix: normal requests plus 10% customer-less searches that a healthy app answers 400) in the background, runs detector.watch() for --seconds,
and writes <data dir>/runs/healthy-watch-<stamp>/healthy_watch.json (default data dir: $AUTOIMMUNE_DATA_DIR, else
the repository):
  result "no_incident"  -> the detector stayed quiet for the whole window (what A2 requires)
  result "incident"     -> a false alarm; the incident is saved next to it
  result "invalid"      -> the baseline was not running/healthy, or the detector reported an invalid window
The baseline is recognised by IMAGE ID (deploy.is_baseline_running): a baseline restored by ID after a rollback
counts, a container started from an older build of the tag does not.
A missing or failed check is never reported as "no_incident". The lab lock is held for the whole watch (a
concurrent run would change the container under observation), and the load generator is always stopped, even
when the watch fails or is interrupted.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from pipeline import deploy, detector, observe, provenance, record as evidence  # noqa: E402


def verdict(incident: dict | None, baseline_ok: bool) -> str:
    if not baseline_ok:
        return "invalid"
    if incident is None:
        return "no_incident"
    return "invalid" if incident.get("status") == "invalid" else "incident"


def _stop(load: subprocess.Popen) -> str:
    """Stop the load generator and return its output; never leaves it running."""
    try:
        load.terminate()
    except OSError:
        pass
    try:
        return load.communicate(timeout=10)[0] or ""
    except subprocess.TimeoutExpired:
        load.kill()
        load.communicate()
        return "(load generator did not exit cleanly)"


def main(argv: list[str] | None = None, *, popen=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seconds", type=float, default=300)
    ap.add_argument("--rps", type=float, default=20)
    ap.add_argument("--data-dir", default=None, help="where runs/ goes (default: $AUTOIMMUNE_DATA_DIR, else the repo)")
    a = ap.parse_args(argv)
    popen = popen or subprocess.Popen
    if a.rps <= 0 or a.seconds <= 0:
        ap.error("--seconds and --rps must be positive")
    cfg = deploy.load_config()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"healthy-watch-{stamp.lower()}"
    _, runs_root, _ = evidence.data_paths(a.data_dir, REPO)
    out = runs_root / run_id
    try:
        lock = deploy.LabLock(run_id).acquire()
    except deploy.LabBusy as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    try:
        out.mkdir(parents=True, exist_ok=False)
        image = deploy.current_image()
        running_id = deploy.running_image_id()
        baseline_ok = deploy.is_baseline_running() and deploy._health(cfg)["ok"]
        record = {"run_id": run_id, "started_at": stamp, "image": image, "image_id": running_id,
                  "baseline_image_id": deploy.image_id(deploy.BASELINE_TAG), "baseline_healthy_at_start": baseline_ok,
                  "window_s": a.seconds, "rps": a.rps,
                  "load": "tools/load.py default mix, incl. 10% searches without a customer (healthy answer: HTTP 400)",
                  "observer_version": observe.OBSERVER_VERSION, "provenance": provenance.collect(cfg)}
        incident, load_out = None, ""
        if baseline_ok:
            load = popen([sys.executable, str(REPO / "tools" / "load.py"), "--seconds", str(a.seconds + 20),
                          "--rps", str(a.rps)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            try:
                time.sleep(5)   # let traffic start before the first metrics window
                t0 = time.monotonic()
                incident = detector.watch(a.seconds, run_id=run_id, runs_dir=runs_root,
                                          on_check=lambda obs, fired: print(f"  +{time.monotonic() - t0:5.0f}s  "
                                                                            f"{'FIRED: ' + str(fired) if fired else 'ok'}",
                                                                            flush=True))
                record["watched_s"] = round(time.monotonic() - t0, 1)
            finally:
                load_out = _stop(load)                 # always, also on an exception or Ctrl+C (P00 finding C5)
        record.update(result=verdict(incident, baseline_ok), incident=incident,
                      load_summary=load_out.strip().splitlines()[-3:] if load_out else [],
                      ended_at=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
        (out / "healthy_watch.json").write_text(json.dumps(record, indent=2, default=str), encoding="utf-8")
        print(f"\nRESULT: {record['result']}  ({record.get('watched_s', 0)} s watched)  -> {out / 'healthy_watch.json'}")
        return 0 if record["result"] == "no_incident" else 1
    finally:
        lock.release()


if __name__ == "__main__":
    raise SystemExit(main())
