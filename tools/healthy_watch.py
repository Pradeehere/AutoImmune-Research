"""A2 false-alarm check: run the real detector against the HEALTHY baseline under steady load.

    python tools/healthy_watch.py --seconds 300 --rps 20 [--data-dir DIR] [--experiment faults-v4]

Starts tools/load.py (default mix: normal requests plus 10% customer-less searches that a healthy app answers 400) in the background, runs detector.watch() for --seconds,
and writes <data dir>/runs/healthy-watch-<stamp>/healthy_watch.json (default data dir: $AUTOIMMUNE_DATA_DIR, else
lab/; with --experiment NAME post_freeze/NAME/, never the published pilot's runs/):
  result "no_incident"  -> the detector stayed quiet for the whole window (what A2 requires)
  result "incident"     -> a false alarm; the incident is saved next to it
  result "invalid"      -> the baseline was not running/healthy, or the detector reported an invalid window
  result "invalid_no_load" -> the detector stayed quiet, but there is no proof that the load generator produced
                           traffic: it could not be started, it exited with an error before it was stopped, it
                           printed no LOAD_SUMMARY line, it got no 2xx response (P01 follow-up, FAIL-OPEN-7), or
                           its last line is much older than the end of the window (it stopped sending).
                           load_check.reason in healthy_watch.json says which; the exit code is 1.
The baseline is recognised by IMAGE ID (deploy.is_baseline_running): a baseline restored by ID after a rollback
counts, a container started from an older build of the tag does not.
A missing or failed check is never reported as "no_incident": "no false alarm" is only claimed for a window in
which tools/load.py demonstrably sent requests and got at least one 2xx response (its last LOAD_SUMMARY line,
tools/load.py). The lab lock is held for the whole watch (a concurrent run would change the container under
observation), and the load generator is always stopped, even when the watch fails or is interrupted.
--experiment NAME watches with that version's probes and active monitor (its reference is measured first, before the
load starts). healthy_watch.json then also lists every check with its measurements. checks_fired counts single checks
that fired a rule: the detector needs several in a row, but in a health window one is enough for a rollback.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from pipeline import deploy, detector, experiments, observe, provenance, record as evidence  # noqa: E402
from pipeline.monitor import Monitor  # noqa: E402
from tools.load import REPORT_EVERY_S, parse_summary  # noqa: E402


def load_check(output: str, exit_code: int | None, start_error: str | None = None, watched_s: float = 0) -> dict:
    """Did the load generator demonstrably produce traffic? ok only when it started, did not exit with an error
    before it was stopped (exit_code: its return code at that moment, None = still running), and its last
    LOAD_SUMMARY reports at least one request sent and at least one 2xx response, and covers the watched time: it
    prints one every REPORT_EVERY_S, so an older one means that it stopped sending."""
    s = parse_summary(output)
    out = {"ok": False, "reason": None, "exit_code_before_stop": exit_code, "summary": s}
    if start_error is not None:
        out["reason"] = f"load generator could not be started: {start_error}"
    elif exit_code not in (None, 0):
        out["reason"] = f"load generator exited with code {exit_code} before it was stopped"
    elif s is None:
        out["reason"] = "load generator printed no LOAD_SUMMARY line: nothing is known about the traffic"
    elif type(s.get("sent")) is not int or s["sent"] < 1:
        out["reason"] = "load generator reports no request sent"
    elif type(s.get("success_2xx")) is not int or s["success_2xx"] < 1:
        out["reason"] = (f"load generator got no 2xx response ({s.get('sent')} sent, {s.get('responses')} HTTP "
                         f"responses, {s.get('errors')} without a response)")
    elif (type(s.get("responses")) is not int or type(s.get("errors")) is not int
          or not s["success_2xx"] <= s["responses"] <= s["sent"]
          or s["errors"] != s["sent"] - s["responses"]):
        out["reason"] = "load generator reported inconsistent request counts"
    elif watched_s > 0 and (not isinstance(s.get("elapsed_s"), (int, float))
                            or s["elapsed_s"] < watched_s - 1.5 * REPORT_EVERY_S):
        out["reason"] = (f"the last report of the load generator covers {s.get('elapsed_s')} s of the {watched_s:.0f} s "
                         "watched: nothing is known about the traffic after it")
    else:
        out.update(ok=True, reason=f"{s['sent']} requests sent, {s['success_2xx']} 2xx responses "
                                   "(last LOAD_SUMMARY of the load generator)")
    return out


def verdict(incident: dict | None, baseline_ok: bool, load: dict | None = None) -> str:
    """load: load_check() of this window (None when no load was started). "no_incident" needs proof of traffic."""
    if not baseline_ok:
        return "invalid"
    if incident is not None:
        return "invalid" if incident.get("status") == "invalid" else "incident"
    if not (load or {}).get("ok"):
        return "invalid_no_load"
    return "no_incident"


def _stop(load: subprocess.Popen, log) -> str:
    """Stop the load generator and return what it wrote to log (a file: a pipe that nobody reads fills up after some
    minutes, and then the generator hangs in print and sends nothing); never leaves it running."""
    ended = _end(load)
    log.seek(0)
    return log.read() + ended


def _end(load: subprocess.Popen) -> str:
    try:
        load.terminate()
    except OSError:
        pass
    try:
        return load.communicate(timeout=10)[0] or ""
    except subprocess.TimeoutExpired:
        load.kill()
        rest = load.communicate()[0] or ""
        return rest + "\n(load generator did not exit cleanly)"


def main(argv: list[str] | None = None, *, popen=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seconds", type=float, default=300)
    ap.add_argument("--rps", type=float, default=20)
    ap.add_argument("--data-dir", default=None, help="where runs/ goes (default: $AUTOIMMUNE_DATA_DIR, else lab/)")
    ap.add_argument("--experiment", default=None, metavar="NAME", help="watch with this version's monitor")
    a = ap.parse_args(argv)
    popen = popen or subprocess.Popen
    if a.rps <= 0 or a.seconds <= 0:
        ap.error("--seconds and --rps must be positive")
    cfg = deploy.load_config()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"healthy-watch-{stamp.lower()}"
    try:
        exp = experiments.load(a.experiment, REPO) if a.experiment else None
        folder = experiments.data_dir(exp, a.data_dir, REPO) if exp else evidence.work_dir(a.data_dir, REPO)
        if exp is None:
            experiments.refuse_mix(folder / "runs", None)
    except experiments.ExperimentError as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    runs_root = folder / "runs"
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
        incident, load_out, checked, how = None, "", None, {}
        checks = []
        if exp and baseline_ok:
            monitor = Monitor(exp, cfg)
            record |= {"experiment": exp.record(), "observer_version": exp.spec["observer_version"],
                       "reference": monitor.measure_reference()}
            how = {"probes": exp.probes, "exercise": lambda: monitor.exercise(running_id),
                   "observer_version": exp.spec["observer_version"]}
        if baseline_ok:
            log = tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace")
            try:
                load = popen([sys.executable, str(REPO / "tools" / "load.py"), "--seconds", str(a.seconds + 20),
                              "--rps", str(a.rps)], stdout=log, stderr=subprocess.STDOUT, text=True)
            except OSError as e:                       # no traffic, so no window is watched (FAIL-OPEN-7)
                load, checked = None, load_check("", None, start_error=f"{type(e).__name__}: {e}")
            if load is not None:
                exit_before_stop = None
                try:
                    time.sleep(5)   # let traffic start before the first metrics window
                    t0 = time.monotonic()

                    def on_check(obs: dict, fired: list[dict]) -> None:
                        t_s = round(time.monotonic() - t0)
                        checks.append({"t_s": t_s, "fired": fired,
                                       **({"exercise": obs["exercise"]} if "exercise" in obs else {})})
                        print(f"  +{t_s:5d}s  {'FIRED: ' + str(fired) if fired else 'ok'}", flush=True)
                    incident = detector.watch(a.seconds, run_id=run_id, runs_dir=runs_root, on_check=on_check, **how)
                    record["watched_s"] = round(time.monotonic() - t0, 1)
                finally:
                    exit_before_stop = load.poll()     # None = still running, as it should be (it runs 20 s longer)
                    load_out = _stop(load, log)        # always, also on an exception or Ctrl+C (P00 finding C5)
                checked = load_check(load_out, exit_before_stop, watched_s=record["watched_s"])
            log.close()
        record |= {"checks": len(checks), "checks_fired": sum(1 for c in checks if c["fired"])}
        if exp:
            record["check_list"] = checks
        record.update(result=verdict(incident, baseline_ok, checked), incident=incident, load_check=checked,
                      load_summary=load_out.strip().splitlines()[-3:] if load_out else [],
                      ended_at=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
        (out / "healthy_watch.json").write_text(json.dumps(evidence.without_private_paths(record), indent=2, default=str),
                                                encoding="utf-8")
        print(f"\nRESULT: {record['result']}  ({record.get('watched_s', 0)} s watched, {len(checks)} checks, "
              f"{record['checks_fired']} fired)  -> {out / 'healthy_watch.json'}")
        if checked is not None and not checked["ok"]:
            print(f"  load check: {checked['reason']}")
        return 0 if record["result"] == "no_incident" else 1
    finally:
        lock.release()


if __name__ == "__main__":
    raise SystemExit(main())
