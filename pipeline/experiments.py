"""Experiment versions: everything a run uses that differs from the published pilot, kept in one folder.

    exp = load("faults-v4")        experiments/faults-v4/experiment.yaml, checked before anything is touched
    exp.probes, exp.loads, exp.leaks, exp.concurrency      what pipeline/monitor.py watches, for every fault alike
    exp.target_tests("F08")        the visible target test of this version; None = the published one in faults/
    exp.record()                   {"name", "sha256", ...}: goes into run.json and gates.json (an evidence row has its run_id)
    exp.signals                    the names of the active signals; unmeasured(exercises, exp.signals) says which were not measured
    data_dir(exp, given)           where its results go; one folder never holds two methods

Without an experiment a run behaves exactly as the published pilot did: config/probes.yaml, config/fault_probes.yaml and
faults/ are never changed by a version. Results of a version go to post_freeze/<name>/, never into results/.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from pipeline.record import DATA_DIR_ENV

REPO = Path(__file__).resolve().parents[1]
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")
_JAVA_NAME = re.compile(r"[A-Za-z_][\w.]*")
_TOP = {"version", "gates_version", "security_rules", "overfit_version", "observer_version", "health_window_version", "detect_timeout_s", "probes",
        "loads", "leaks", "concurrency"}
_NUMBER = (int, float)
_FIELDS: dict[str, dict] = {     # list -> {field: accepted types}; a field in OPTIONAL may be missing, any other must be there
    "probes": {"name": str, "path": str, "expect_status": (int, list), "expect_body": str, "record_body": bool},
    "loads": {"name": str, "path": str, "expect_status": (int, list), "expect_body": str, "uri": str,
              "control_path": str, "control_uri": str, "warm_up": int, "requests": int, "parallel": int, "batches": int,
              "max_slowdown": _NUMBER, "min_extra_ms": _NUMBER},
    "leaks": {"name": str, "path": str, "expect_status": (int, list), "metric": str, "requests": int,
              "max_growth_per_request": _NUMBER},
    "concurrency": {"name": str, "class": str, "method": str, "args": list, "threads": int, "rounds": int,
                    "timeout_s": int},
}
OPTIONAL = {"expect_body", "record_body"}
ACTIVE = ("loads", "leaks", "concurrency")       # the lists that pipeline/monitor.py measures actively
LIMITS = {"warm_up": 1000, "requests": 1000, "parallel": 16, "batches": 10, "threads": 16, "rounds": 1_000_000,
          "timeout_s": 300}


class ExperimentError(ValueError):
    """An experiment version that does not exist or is not usable as written."""


@dataclass(frozen=True)
class Experiment:
    name: str
    folder: Path
    spec: dict
    sha256: str

    @property
    def probes(self) -> list[dict]:
        return self.spec["probes"]

    @property
    def loads(self) -> list[dict]:
        return self.spec["loads"]

    @property
    def leaks(self) -> list[dict]:
        return self.spec["leaks"]

    @property
    def concurrency(self) -> list[dict]:
        return self.spec["concurrency"]

    @property
    def signals(self) -> list[str]:
        """The names of everything the active monitor has to measure in each exercise."""
        return [entry["name"] for kind in ACTIVE for entry in self.spec[kind]]

    def target_tests(self, fault_id: str) -> Path | None:
        folder = self.folder / "target_test" / fault_id
        return folder if any(folder.glob("*.java")) else None

    def record(self) -> dict:
        return {"name": self.name, "sha256": self.sha256,
                **{k: self.spec[k] for k in ("gates_version", "security_rules", "overfit_version", "observer_version",
                                             "health_window_version")}}


def unmeasured(exercises: list[dict], signals: list[str]) -> dict[str, dict]:
    """{signal: {"checks": in how many exercises it was not measured, "of": how many there were, "reason": the last one}}
    over results of Monitor.exercise(); a signal that was always measured is left out. A signal that a result doesn't
    mention was not measured either. checks == of means never measured, also when there was no exercise at all."""
    out: dict[str, dict] = {}
    for name in signals:
        missed, reason = 0, "no check got as far as measuring it"
        for exercise in exercises:
            entry = next((e for kind in ACTIVE for e in exercise.get(kind) or [] if e.get("name") == name), None)
            if entry is None or "note" in entry:
                missed, reason = missed + 1, entry["note"] if entry else "it was not attempted"
        if missed or not exercises:
            out[name] = {"checks": missed, "of": len(exercises), "reason": reason}
    return out


def never_measured(missing: dict[str, dict]) -> list[str]:
    """The signals of an unmeasured() result that no exercise measured: nothing is known about them."""
    return [name for name, m in missing.items() if m["checks"] == m["of"]]


def method_of(run_dir: Path) -> dict | None:
    """{"name", "sha256"} of the version a finished or running run used, {} for the pilot's method, None if unreadable."""
    for name in ("run.json", "healthy_watch.json"):
        try:
            meta = json.loads((run_dir / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        used = meta.get("experiment") if isinstance(meta, dict) else None
        return {k: used.get(k) for k in ("name", "sha256")} if isinstance(used, dict) else {}
    return None


def refuse_mix(runs_root: Path, exp: Experiment | None) -> None:
    """One folder, one method: rows of different methods in one evidence file would be counted together. Rows whose run
    is not in the folder (its folder was deleted, or the file was copied here) could come from any method, so they are
    refused as well."""
    mine = {"name": exp.name, "sha256": exp.sha256} if exp else {}
    for run_dir in sorted(p for p in Path(runs_root).glob("*") if p.is_dir()):
        theirs = method_of(run_dir)
        if theirs is not None and theirs != mine:
            def called(m: dict) -> str:
                return f"{m['name']} ({str(m['sha256'])[:8]})" if m else "the published pilot's method"
            raise ExperimentError(f"{runs_root} already holds a run made with {called(theirs)}: {run_dir.name}. This run uses "
                                  f"{called(mine)}; choose another --data-dir")
    evidence = Path(runs_root).parent / "results" / "evidence.jsonl"
    unknown = sorted(run_id for run_id in _run_ids(evidence) if method_of(Path(runs_root) / run_id) is None)
    if unknown:
        raise ExperimentError(f"{evidence} holds rows of {len(unknown)} run(s) that are not in {runs_root}: "
                              f"{', '.join(unknown[:3])}. Nobody can tell which method made them; choose another --data-dir")


def _run_ids(evidence: Path) -> set[str]:
    ids = set()
    for line in evidence.read_text(encoding="utf-8").splitlines() if evidence.is_file() else []:
        if line.strip():
            try:
                run_id = json.loads(line).get("run_id")
            except (ValueError, AttributeError):
                run_id = None
            ids.add(run_id if isinstance(run_id, str) and run_id else "(a row without a run id)")
    return ids


def data_dir(exp: Experiment, given: Path | str | None = None, repo: Path = REPO) -> Path:
    """Where this version's results go: --data-dir, else AUTOIMMUNE_DATA_DIR, else post_freeze/<name>/. The repository's
    own runs/ and results/ hold the published pilot and are refused."""
    folder = Path(given or os.environ.get(DATA_DIR_ENV, "").strip() or Path(repo) / "post_freeze" / exp.name)
    if folder.resolve() == Path(repo).resolve():
        raise ExperimentError(f"--experiment {exp.name}: choose another --data-dir; the repository's runs/ and results/ "
                              "hold the published pilot")
    refuse_mix(folder / "runs", exp)
    return folder


def folder_sha256(folder: Path, *more: Path) -> str:
    """One hash over the name and content (line endings as LF) of every file that shapes a run, here the folder and the
    security rules; notes don't count."""
    h = hashlib.sha256()
    files = [(p.relative_to(folder).as_posix(), p) for p in sorted(folder.rglob("*")) if p.is_file() and p.suffix != ".md"]
    for name, p in [*files, *((p.name, p) for p in more)]:
        h.update(name.encode() + b"\0" + p.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()


def _check(kind: str, entry, names: set) -> None:
    fields = _FIELDS[kind]
    if not isinstance(entry, dict):
        raise ExperimentError(f"{kind}: every entry must be a mapping")
    where = f"{kind} entry {entry.get('name')!r}"
    if set(entry) - set(fields) or set(fields) - set(entry) - OPTIONAL:
        raise ExperimentError(f"{where}: unknown {sorted(set(entry) - set(fields))}, "
                              f"missing {sorted(set(fields) - set(entry) - OPTIONAL)}")
    for name, value in entry.items():
        kinds = fields[name]
        if not isinstance(value, kinds) or (isinstance(value, bool) and kinds is not bool):
            raise ExperimentError(f"{where}: {name} has the wrong type ({type(value).__name__})")
        if name in LIMITS and not 1 <= value <= LIMITS[name]:
            raise ExperimentError(f"{where}: {name} must be 1 to {LIMITS[name]}")
        if name in ("path", "control_path", "uri", "control_uri") and not value.startswith("/"):
            raise ExperimentError(f"{where}: {name} must start with '/'")
        if name in ("class", "method") and not _JAVA_NAME.fullmatch(value):
            raise ExperimentError(f"{where}: {name} is not a Java name")
    statuses = entry.get("expect_status", 200)
    statuses = statuses if isinstance(statuses, list) else [statuses]
    if not statuses or any(isinstance(s, bool) or not isinstance(s, int) or not 100 <= s <= 599 for s in statuses):
        raise ExperimentError(f"{where}: expect_status must be one HTTP status or a list of them")
    if entry.get("record_body") is False and entry.get("expect_body") is not None:
        raise ExperimentError(f"{where}: a body that is not recorded cannot be compared")
    if kind == "concurrency" and (not entry["args"] or any(not isinstance(a, int) or isinstance(a, bool)
                                                           for a in entry["args"])):
        raise ExperimentError(f"{where}: args must be whole numbers")
    if entry["name"] in names:
        raise ExperimentError(f"{where}: the name is used twice")
    names.add(entry["name"])


def load(name: str, repo: Path = REPO) -> Experiment:
    folder = Path(repo) / "experiments" / str(name)
    if not isinstance(name, str) or not NAME.fullmatch(name) or not (folder / "experiment.yaml").is_file():
        raise ExperimentError(f"--experiment {name!r}: there is no experiments/{name}/experiment.yaml")
    try:
        spec = yaml.safe_load((folder / "experiment.yaml").read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ExperimentError(f"experiments/{name}/experiment.yaml cannot be read: {exc}") from None
    if not isinstance(spec, dict) or set(spec) != _TOP:
        raise ExperimentError(f"experiments/{name}/experiment.yaml must have exactly these keys: {sorted(_TOP)}")
    if spec["version"] != name:
        raise ExperimentError(f"experiments/{name}/experiment.yaml says version {spec['version']!r}")
    limit = spec["detect_timeout_s"]
    if isinstance(limit, bool) or not isinstance(limit, int) or not 10 <= limit <= 900:
        raise ExperimentError("detect_timeout_s must be 10 to 900 seconds")
    rules = Path(repo) / "config" / str(spec["security_rules"])
    if not re.fullmatch(r"semgrep[a-z0-9-]*\.yml", str(spec["security_rules"])) or not rules.is_file():
        raise ExperimentError(f"security_rules must name a semgrep*.yml in config/, not {spec['security_rules']!r}")
    names: set[str] = set()
    for kind in _FIELDS:
        if not isinstance(spec[kind], list):
            raise ExperimentError(f"{kind} must be a list")
        for entry in spec[kind]:
            _check(kind, entry, names)
    if not spec["probes"]:
        raise ExperimentError("an experiment needs at least one probe")
    return Experiment(name, folder, spec, folder_sha256(folder, rules))
