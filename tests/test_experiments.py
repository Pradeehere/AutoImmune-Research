"""Experiment versions (pipeline/experiments.py) and the shipped faults-v3: strict loading, and nothing that would
tell the detector or a model which fault was planted."""
import json
import re
import shutil
from pathlib import Path

import pytest
import yaml

from pipeline import experiments, overfit_v3

ROOT = Path(__file__).resolve().parents[1]
FAULTS = sorted(p.parent.name for p in (ROOT / "faults").glob("F*/fault.json"))


@pytest.fixture
def repo(tmp_path):
    shutil.copytree(ROOT / "experiments" / "faults-v3", tmp_path / "experiments" / "faults-v3")
    (tmp_path / "config").mkdir()
    shutil.copy2(ROOT / "config" / "semgrep-v2.yml", tmp_path / "config")
    return tmp_path


def change(repo, edit):
    path = repo / "experiments" / "faults-v3" / "experiment.yaml"
    spec = yaml.safe_load(path.read_text(encoding="utf-8"))
    edit(spec)
    path.write_text(yaml.safe_dump(spec), encoding="utf-8")


def test_the_shipped_version_loads_and_watches_the_same_signals_for_every_fault():
    exp = experiments.load("faults-v3")
    assert exp.record() == {"name": "faults-v3", "sha256": exp.sha256, "gates_version": "gates-v6",
                            "security_rules": "semgrep-v2.yml",
                            "overfit_version": overfit_v3.VERSION, "observer_version": "observer-v4",
                            "health_window_version": "health-window-v4"}
    settings = "\n".join(line.split("#")[0] for line in
                         (exp.folder / "experiment.yaml").read_text(encoding="utf-8").splitlines())
    assert not [f for f in FAULTS if f in settings]              # no setting names a fault
    assert len(exp.probes) == 8 and exp.loads and exp.leaks and exp.concurrency


def test_open_configuration_and_files_are_never_recorded():
    probes = {p["name"]: p for p in experiments.load("faults-v3").probes}
    assert probes["closed-actuator-env"]["record_body"] is False
    assert probes["report-path-traversal"]["record_body"] is False


@pytest.mark.parametrize("name, faults", [("faults-v3", ["F07", "F08", "F09"]), ("faults-v4", ["F07", "F08", "F09", "F11"])])
def test_the_visible_tests_belong_to_the_fault_and_differ_from_the_hidden_ones(name, faults):
    exp = experiments.load(name)
    own = [f for f in FAULTS if exp.target_tests(f)]
    assert own == faults
    for fault in own:
        meta = json.loads((ROOT / "faults" / fault / "fault.json").read_text(encoding="utf-8"))
        names = [p.stem for p in exp.target_tests(fault).glob("*.java")]
        assert names == [meta["target_test"].rsplit(".", 1)[-1]]
        visible = (exp.target_tests(fault) / f"{names[0]}.java").read_text(encoding="utf-8")
        for hidden in (ROOT / "faults" / fault / "hidden_tests").rglob("*.java"):
            assert hidden.stem not in visible and hidden.read_text(encoding="utf-8") != visible


def test_faults_v4_is_faults_v3_with_another_visible_test_for_f11():
    """The runs of the other 11 faults with faults-v3 stay valid for faults-v4 only while this holds."""
    def settings(name):
        return {k: v for k, v in experiments.load(name).spec.items() if k != "version"}

    def files(name):
        folder = ROOT / "experiments" / name
        return {p.relative_to(folder).as_posix(): p.read_bytes().replace(b"\r\n", b"\n") for p in folder.rglob("*")
                if p.is_file() and p.name not in ("README.md", "experiment.yaml")}
    assert settings("faults-v3") == settings("faults-v4")
    old, new = files("faults-v3"), files("faults-v4")
    assert set(new) - set(old) == {"target_test/F11/F11TargetTest.java"} and all(new[name] == old[name] for name in old)


@pytest.mark.parametrize("fault", FAULTS)
def test_a_visible_test_asks_only_for_addresses_that_exist(fault):
    """F11's published test asks for one that neither the healthy nor the faulty service has, so no patch can pass it."""
    java = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "app/src/main/java").rglob("*.java"))
    added = re.findall(r"^\+(?!\+)(.*)", (ROOT / "faults" / fault / "inject.diff").read_text(encoding="utf-8"), re.M)
    routes = re.findall(r'@GetMapping(?:\("([^"]*)"\))?', java + "\n".join(added))
    known = [re.compile("/api/orders" + re.sub(r"\{\w+\}", "[^/]+", route)) for route in routes]
    exp = experiments.load("faults-v4")
    visible = "".join(p.read_text(encoding="utf-8") for p in (exp.target_tests(fault) or ROOT / "faults" / fault / "target_test").glob("*.java"))
    asked = [path.split("?")[0] for path in re.findall(r'get\("(/api/[^"]*)"', visible)]
    assert [path for path in asked if not any(route.fullmatch(path) for route in known)] == []


def test_the_hash_covers_every_file_but_the_notes(repo):
    before = experiments.load("faults-v3", repo).sha256
    folder = repo / "experiments" / "faults-v3"
    (folder / "NOTES.md").write_text("text", encoding="utf-8")
    test = next((folder / "target_test" / "F08").glob("*.java"))
    test.write_bytes(test.read_bytes().replace(b"\r\n", b"\n"))      # the line endings of a checkout don't count
    assert experiments.load("faults-v3", repo).sha256 == before
    test.write_bytes(test.read_bytes() + b"\n// changed\n")
    changed = experiments.load("faults-v3", repo).sha256
    assert changed != before
    rules = repo / "config" / "semgrep-v2.yml"                       # the rules of gate V3 are part of the version
    rules.write_bytes(rules.read_bytes() + b"\n# changed\n")
    assert experiments.load("faults-v3", repo).sha256 not in (before, changed)


@pytest.mark.parametrize("edit, message", [
    (lambda s: s.update(version="faults-v9"), "says version"),
    (lambda s: s.update(extra=1), "exactly these keys"),
    (lambda s: s.pop("leaks"), "exactly these keys"),
    (lambda s: s.update(probes=[]), "at least one probe"),
    (lambda s: s.update(security_rules="semgrep-none.yml"), "must name a semgrep"),
    (lambda s: s.update(security_rules="../app/pom.xml"), "must name a semgrep"),
    (lambda s: s.update(detect_timeout_s=0), "10 to 900"),
    (lambda s: s.update(loads={}), "must be a list"),
    (lambda s: s["probes"].append("x"), "must be a mapping"),
    (lambda s: s["probes"][0].update(fault="F08"), "unknown"),
    (lambda s: s["probes"][0].pop("path"), "missing"),
    (lambda s: s["probes"][0].update(path="api"), "must start with"),
    (lambda s: s["probes"][0].update(expect_status=99), "one HTTP status"),
    (lambda s: s["probes"][0].update(expect_status=[]), "one HTTP status"),
    (lambda s: s["probes"][0].update(expect_status=True), "wrong type"),
    (lambda s: s["probes"][0].update(expect_body=950.0), "wrong type"),
    (lambda s: s["probes"][0].update(record_body=False), "cannot be compared"),
    (lambda s: s["probes"][1].update(name=s["probes"][0]["name"]), "used twice"),
    (lambda s: s["loads"][0].update(parallel=0), "must be 1 to"),
    (lambda s: s["loads"][0].update(requests=10**6), "must be 1 to"),
    (lambda s: s["concurrency"][0].update({"class": "a; rm -rf /"}), "not a Java name"),
    (lambda s: s["concurrency"][0].update(args=["1"]), "whole numbers"),
])
def test_a_version_that_is_not_usable_as_written_is_refused(repo, edit, message):
    change(repo, edit)
    with pytest.raises(experiments.ExperimentError, match=message):
        experiments.load("faults-v3", repo)


@pytest.mark.parametrize("name", ["", "missing", "../faults-v3", "Faults-V2", "faults-v3/", None])
def test_an_unknown_name_is_refused(repo, name):
    with pytest.raises(experiments.ExperimentError, match="there is no experiments/"):
        experiments.load(name, repo)
