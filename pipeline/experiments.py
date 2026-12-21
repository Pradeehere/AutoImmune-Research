"""Experiment versions: everything a run uses that differs from the published pilot, kept in one folder.

    exp = load("faults-v2")        experiments/faults-v2/experiment.yaml, checked before anything is touched
    exp.probes, exp.loads, exp.leaks, exp.concurrency      what pipeline/monitor.py watches, for every fault alike
    exp.target_tests("F08")        the visible target test of this version; None = the published one in faults/
    exp.record()                   {"name", "sha256", ...}: goes into run.json, gates.json and every evidence row

Without an experiment a run behaves exactly as the published pilot did: config/probes.yaml, config/fault_probes.yaml and
faults/ are never changed by a version. Results of a version go to post_freeze/<name>/, never into results/.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")
_JAVA_NAME = re.compile(r"[A-Za-z_][\w.]*")
_TOP = {"version", "gates_version", "overfit_version", "observer_version", "health_window_version", "detect_timeout_s", "probes",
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

    def target_tests(self, fault_id: str) -> Path | None:
        folder = self.folder / "target_test" / fault_id
        return folder if any(folder.glob("*.java")) else None

    def record(self) -> dict:
        return {"name": self.name, "sha256": self.sha256,
                **{k: self.spec[k] for k in ("gates_version", "overfit_version", "observer_version",
                                             "health_window_version")}}


def folder_sha256(folder: Path) -> str:
    """One hash over the name and content (line endings as LF) of every file that shapes a run; notes don't count."""
    h = hashlib.sha256()
    for p in sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix != ".md"):
        h.update(p.relative_to(folder).as_posix().encode() + b"\0" + p.read_bytes().replace(b"\r\n", b"\n") + b"\0")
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
    names: set[str] = set()
    for kind in _FIELDS:
        if not isinstance(spec[kind], list):
            raise ExperimentError(f"{kind} must be a list")
        for entry in spec[kind]:
            _check(kind, entry, names)
    if not spec["probes"]:
        raise ExperimentError("an experiment needs at least one probe")
    return Experiment(name, folder, spec, folder_sha256(folder))
