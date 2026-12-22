import builtins
import glob
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

import pytest
import requests

from pipeline import providers
from pipeline.providers import Diagnosis, Cause, ProviderError, get_provider

REPO = Path(__file__).resolve().parents[1]
SERVICE = "app/src/main/java/com/autoimmune/orders/OrderService.java"
CONTROLLER = "app/src/main/java/com/autoimmune/orders/OrderController.java"
ENV = {"LLM_BASE_URL": "http://llm.invalid/v1", "LLM_MODEL": "test-model", "LLM_API_KEY": "not-a-real-key"}

# Shape of the F01 container log (Spring Boot 3.5, logback), trimmed. Line 46 is customer.trim() after inject.diff.
NPE_TRACE = """\
2026-10-19T05:29:06.208Z ERROR 1 --- [order-service] [nio-8080-exec-2] o.a.c.c.C.[.[.[/].[dispatcherServlet]    : Servlet.service() for servlet [dispatcherServlet] in context with path [] threw exception [Request processing failed: java.lang.NullPointerException: Cannot invoke "String.trim()" because "customer" is null] with root cause

java.lang.NullPointerException: Cannot invoke "String.trim()" because "customer" is null
\tat com.autoimmune.orders.OrderService.searchByCustomer(OrderService.java:46) ~[!/:0.1.0]
\tat com.autoimmune.orders.OrderController.search(OrderController.java:39) ~[!/:0.1.0]
\tat java.base/jdk.internal.reflect.DirectMethodHandleAccessor.invoke(DirectMethodHandleAccessor.java:103) ~[na:na]
\tat org.springframework.web.method.support.InvocableHandlerMethod.doInvoke(InvocableHandlerMethod.java:258) ~[spring-web-6.2.11.jar!/:6.2.11]
\tat org.apache.tomcat.util.threads.TaskThread$WrappingRunnable.run(TaskThread.java:63) ~[tomcat-embed-core-10.1.46.jar!/:na]
\tat java.base/java.lang.Thread.run(Thread.java:1583) ~[na:na]
"""


def sources():
    return {p: (REPO / p).read_text(encoding="utf-8") for p in (SERVICE, CONTROLLER)}


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@pytest.fixture
def no_network(monkeypatch):
    calls = []

    def fail(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("network call attempted")

    monkeypatch.setattr(providers.requests, "post", fail)
    return calls


class FakeResponse:
    def __init__(self, content):
        self._content = content

    def raise_for_status(self):
        pass

    def json(self):
        return {"choices": [{"message": {"content": self._content}}]}


def fake_llm(monkeypatch, replies):
    """Mock requests.post: returns replies in order (last one repeats). Returns the list of request bodies."""
    bodies = []

    def post(url, json=None, headers=None, timeout=None):
        bodies.append(json)
        return FakeResponse(replies[min(len(bodies), len(replies)) - 1])

    monkeypatch.setattr(providers.requests, "post", post)
    return bodies


# ---------------------------------------------------------------- rule mode

def test_rule_mode_uses_top_app_frame_of_stack_trace():
    diag = get_provider("rule").diagnose({"kind": "exception", "fault_id": "F01", "status": 500,
                                          "stack_trace": NPE_TRACE}, sources())
    assert diag.provider_mode == "rule"
    assert diag.model is None
    assert diag.oracle_localisation is False
    top = diag.causes[0]
    assert (top.rank, top.file, top.line) == (1, SERVICE, 46)
    assert "NullPointerException" in top.evidence and "searchByCustomer" in top.reason
    assert [(c.rank, c.file, c.line) for c in diag.causes[1:]] == [(2, CONTROLLER, 39)]
    assert all(not c.file.startswith(("java", "org")) for c in diag.causes)


def test_rule_mode_reads_the_deepest_cause_that_has_application_frames():
    outer = ("java.lang.IllegalStateException: wrapped\n"
             "\tat com.autoimmune.orders.OrderController.search(OrderController.java:39)\n")
    library_only = "Caused by: java.io.IOException: disk\n\tat org.example.Lib.read(Lib.java:7)\n"
    with_app = ("Caused by: java.lang.NullPointerException: x\n"
                "\tat org.example.Lib.call(Lib.java:3)\n"
                "\tat com.autoimmune.orders.OrderService.searchByCustomer(OrderService.java:46)\n")
    assert [(exc, len(frames)) for exc, frames in providers._trace_sections(outer + library_only + with_app)] == [
        ("java.lang.IllegalStateException: wrapped", 1), ("java.io.IOException: disk", 1),
        ("java.lang.NullPointerException: x", 2)]
    rule = get_provider("rule")
    diag = rule.diagnose({"kind": "exception", "stack_trace": outer + library_only}, sources())
    assert [(c.file, c.line) for c in diag.causes] == [(CONTROLLER, 39)]          # the library-only cause is skipped
    assert diag.causes[0].evidence.startswith("java.lang.IllegalStateException: wrapped | at ")
    diag = rule.diagnose({"kind": "exception", "stack_trace": outer + with_app}, sources())
    assert [(c.file, c.line) for c in diag.causes] == [(SERVICE, 46)]             # deepest, application frames only
    assert diag.causes[0].evidence.startswith("java.lang.NullPointerException: x | at ")


def test_rule_mode_probe_incident_falls_back_to_fault_json():
    incident = {"kind": "probe_mismatch", "fault_id": "F06", "endpoint": "/api/orders/2/discount",
                "status": 200, "expected": "900.00", "actual": "1000.00"}
    diag = get_provider("rule").diagnose(incident, sources())
    assert diag.oracle_localisation is True
    assert diag.to_dict()["oracle_localisation"] is True
    assert len(diag.causes) == 1
    cause = diag.causes[0]
    assert (cause.rank, cause.file, cause.line) == (1, SERVICE, None)
    assert "oracle localisation" in cause.reason
    assert '"actual": "1000.00"' in cause.evidence


def test_rule_mode_health_down_uses_config_file():
    diag = get_provider("rule").diagnose({"kind": "health_down", "fault_id": "F04", "status": 503}, {})
    assert diag.oracle_localisation is True
    assert diag.causes[0].file == "app/src/main/resources/application.properties"


def test_rule_mode_without_trace_or_fault_fails_cleanly():
    with pytest.raises(ProviderError, match="no stack trace"):
        get_provider("rule").diagnose({"kind": "probe_mismatch"}, {})


# ---------------------------------------------------------------- scripted mode

def test_scripted_mode_loads_f06_candidates():
    diag = Diagnosis(causes=[Cause(1, SERVICE, None, "r", "e")], provider_mode="rule")
    patches = get_provider("scripted").draft_patches(diag, sources(), "F06", n=None)
    kinds = [p.candidate_kind for p in patches]
    assert kinds == ["correct", "ineffective", "insecure", "overfitting", "regressive", "slow"]
    for p in patches:
        assert p.provider_mode == "scripted" and p.model is None
        assert p.applies is True, p.apply_error
        assert p.diff == (REPO / "faults/F06/candidates" / f"{p.candidate_kind}.diff").read_text(encoding="utf-8")
        assert p.candidate_kind not in p.candidate_id      # ids stay opaque to the decision engine
    assert len({p.candidate_id for p in patches}) == 6
    assert len(get_provider("scripted").draft_patches(diag, sources(), "F06")) == 3


@pytest.mark.parametrize("fault", ["F06", "F01", "F04"])
def test_every_scripted_candidate_applies_on_top_of_its_fault(fault):
    # Regression: text-mode stdin on Windows rewrote \n as \r\n and made some F04 hunks fail to apply.
    diag = Diagnosis(causes=[Cause(1, SERVICE, None, "r", "e")], provider_mode="rule")
    patches = get_provider("scripted").draft_patches(diag, {}, fault, n=None)
    assert patches and [(p.candidate_kind, p.applies, p.apply_error) for p in patches if not p.applies] == []


# ---- label / hidden-test guard (sweep TESTS-TOOLING-14a). The old spy watched only Path.read_text, and the tree it ran
# on may have no labels.json or hidden_tests at all, so the test could pass while the guarded behaviour was broken.
# The spy below watches every way the code under test can open, read, copy, list or hand a path to another program,
# a positive control proves it catches each of them, and the guard runs on a repo where both files really exist.

FORBIDDEN_MARKERS = ("labels.json", "hidden_tests")


class FileAccessSpy(list):
    def forbidden(self):
        return [p for p in self if any(m in p for m in FORBIDDEN_MARKERS)]


@pytest.fixture
def file_access_spy(monkeypatch):
    seen = FileAccessSpy()

    def note(*items):
        for item in items:
            if isinstance(item, (list, tuple)):
                note(*item)
            elif isinstance(item, (str, bytes, os.PathLike)):
                seen.append(os.fsdecode(os.fspath(item)).replace("\\", "/"))

    def wrap(owner, name, paths_of):
        real = getattr(owner, name)

        def spy(*args, **kwargs):
            note(*paths_of(args, kwargs))
            return real(*args, **kwargs)

        monkeypatch.setattr(owner, name, spy)

    first = lambda a, k: a[:1]                                   # noqa: E731
    first_two = lambda a, k: a[:2]                               # noqa: E731
    for owner, name in ((builtins, "open"), (io, "open"), (os, "open"), (os, "listdir"), (os, "scandir")):
        wrap(owner, name, first)
    for name in ("open", "read_text", "read_bytes", "iterdir"):  # Path methods: self is the first argument
        wrap(Path, name, first)
    for owner, name in ((Path, "glob"), (Path, "rglob"), (glob, "glob"), (glob, "iglob")):
        real = getattr(owner, name)                              # a pattern such as *.json names no file: record hits

        def spy(*args, _real=real, _lazy=(owner is Path or name == "iglob"), **kwargs):
            found = list(_real(*args, **kwargs))
            note(*args[:2], *found)
            return iter(found) if _lazy else found

        monkeypatch.setattr(owner, name, spy)
    for name in ("copy", "copy2", "copyfile", "copytree", "copymode", "copystat", "move"):
        wrap(shutil, name, first_two)

    class SpyPopen(subprocess.Popen):                            # subprocess.run and friends all go through Popen
        def __init__(self, args, *a, **k):
            note(args)
            super().__init__(args, *a, **k)

    monkeypatch.setattr(subprocess, "Popen", SpyPopen)
    return seen


@pytest.fixture
def planted_repo(tmp_path):
    """app/ and faults/F06 copied to tmp_path, with a labels.json and a hidden test planted where the real ones live."""
    repo = tmp_path / "repo"
    shutil.copytree(REPO / "app", repo / "app", ignore=shutil.ignore_patterns("target"))
    src, dst = REPO / "faults" / "F06", repo / "faults" / "F06"
    (dst / "candidates").mkdir(parents=True)
    for name in ("fault.json", "inject.diff"):
        shutil.copy(src / name, dst / name)
    for diff in sorted((src / "candidates").glob("*.diff")):
        shutil.copy(diff, dst / "candidates" / diff.name)
    (dst / "candidates" / "labels.json").write_text('{"correct.diff": "correct"}\n', encoding="utf-8")
    (dst / "hidden_tests").mkdir()
    (dst / "hidden_tests" / "F06HiddenTest.java").write_text("class F06HiddenTest {}\n", encoding="utf-8")
    return repo


def test_file_access_spy_catches_every_access_path(tmp_path, file_access_spy):
    cand = tmp_path / "faults" / "F99" / "candidates"
    cand.mkdir(parents=True)
    labels = cand / "labels.json"
    labels.write_text("{}", encoding="utf-8")
    hidden = tmp_path / "faults" / "F99" / "hidden_tests"
    hidden.mkdir()
    (hidden / "T.java").write_text("class T {}", encoding="utf-8")
    probes = {
        "open": lambda: open(labels, encoding="utf-8").close(),
        "io.open": lambda: io.open(labels, encoding="utf-8").close(),
        "os.open": lambda: os.close(os.open(labels, os.O_RDONLY)),
        "Path.open": lambda: labels.open(encoding="utf-8").close(),
        "Path.read_text": lambda: labels.read_text(encoding="utf-8"),
        "Path.read_bytes": lambda: labels.read_bytes(),
        "Path.iterdir": lambda: list(hidden.iterdir()),
        "os.listdir": lambda: os.listdir(hidden),
        "os.scandir": lambda: list(os.scandir(hidden)),
        "Path.glob": lambda: list(cand.glob("*.json")),
        "Path.rglob": lambda: list((tmp_path / "faults").rglob("labels.json")),
        "glob.glob": lambda: glob.glob(str(cand / "*.json")),
        "shutil.copy": lambda: shutil.copy(labels, tmp_path / "c1"),
        "shutil.copy2": lambda: shutil.copy2(labels, tmp_path / "c2"),
        "shutil.copyfile": lambda: shutil.copyfile(labels, tmp_path / "c3"),
        "shutil.copytree": lambda: shutil.copytree(hidden, tmp_path / "c4"),
        "subprocess": lambda: subprocess.run([sys.executable, "-c", "pass", str(labels)], check=True),
    }
    missed = []
    for name, probe in probes.items():
        file_access_spy.clear()
        probe()
        if not file_access_spy.forbidden():
            missed.append(name)
    assert missed == []


def test_scripted_mode_never_opens_labels_or_hidden_tests(planted_repo, file_access_spy):
    assert (planted_repo / "faults/F06/candidates/labels.json").is_file()
    assert (planted_repo / "faults/F06/hidden_tests/F06HiddenTest.java").is_file()
    diag = Diagnosis(causes=[Cause(1, SERVICE, None, "r", "e")], provider_mode="rule")
    file_access_spy.clear()
    patches = providers.ScriptedProvider(repo=planted_repo).draft_patches(diag, {}, "F06", n=None)
    assert len(patches) == 6 and all(p.applies for p in patches)
    assert any(p.endswith("faults/F06/candidates/correct.diff") for p in file_access_spy)   # the spy saw the reads
    assert file_access_spy.forbidden() == []


def test_no_provider_mode_touches_labels_or_hidden_tests(planted_repo, file_access_spy, tmp_path, monkeypatch):
    src = {SERVICE: (planted_repo / SERVICE).read_text(encoding="utf-8")}
    incident = {"kind": "probe_mismatch", "fault_id": "F06", "endpoint": "/api/orders/2/discount", "status": 200,
                "expected": "900.00", "actual": "1000.00"}
    fake_llm(monkeypatch, [json.dumps({"patches": [{"diff": F06_CORRECT, "explanation": "restore >="}]})])
    file_access_spy.clear()
    diag = providers.RuleProvider(repo=planted_repo).diagnose(incident, src)
    providers.ScriptedProvider(repo=planted_repo).draft_patches(diag, src, "F06", n=None)
    live = providers.LLMProvider("live", repo=planted_repo, cache_dir=tmp_path / "cache", env=ENV)
    (patch,) = live.draft_patches(diag, src, "F06", n=1, incident=incident)
    replay = providers.LLMProvider("replay", repo=planted_repo, cache_dir=tmp_path / "cache", env=ENV)
    (again,) = replay.draft_patches(diag, src, "F06", n=1, incident=incident)
    assert patch.applies is True and again.diff == patch.diff
    assert any(p.endswith("faults/F06/fault.json") for p in file_access_spy)
    assert file_access_spy.forbidden() == []


def test_hidden_tests_are_refused_as_source_files():
    with pytest.raises(ProviderError, match="hidden tests"):
        get_provider("rule").diagnose({"kind": "health_down", "fault_id": "F04"},
                                      {"faults/F04/hidden_tests/F04HiddenTest.java": "class X {}"})


# ---------------------------------------------------------------- replay mode

def test_replay_mode_reads_cache_and_makes_no_network_call(tmp_path, no_network):
    prov = get_provider("replay", cache_dir=tmp_path, env=ENV)
    incident = {"kind": "exception", "fault_id": "F01", "stack_trace": NPE_TRACE}
    key = prov.cache_key(prov.diagnosis_messages(incident, sources()))
    answer = {"causes": [{"rank": 1, "file": SERVICE, "line": 46, "reason": "customer is not null-checked",
                          "evidence": "NullPointerException at OrderService.java:46"}]}
    response = json.dumps(answer)
    (tmp_path / f"{key}.json").write_text(json.dumps({"key": key, "cache_key_version": providers.CACHE_KEY_VERSION,
                                                      "response": response}), encoding="utf-8")

    diag = prov.diagnose(incident, sources())

    assert no_network == []
    assert diag.provider_mode == "replay" and diag.model == "test-model"
    assert (diag.causes[0].file, diag.causes[0].line) == (SERVICE, 46)
    # cache_file / cache_later_versions (E7): every attempt says which cache file it used, and replay says whether
    # later versions of that key exist.
    assert diag.attempts == [{"attempt": 1, "cache_key": key, "raw_sha256": sha(response), "ok": True,
                              "error": None, "parse_repairs": [], "cache_file": f"{key}.json",
                              "cache_later_versions": []}]


def test_replay_cache_miss_is_a_clear_error(tmp_path, no_network):
    prov = get_provider("replay", cache_dir=tmp_path, env=ENV)
    with pytest.raises(ProviderError, match="replay cache miss"):
        prov.diagnose({"kind": "exception", "stack_trace": NPE_TRACE}, sources())
    assert no_network == []


def test_cache_key_ignores_fault_id_and_changes_with_temperature(tmp_path):
    a = get_provider("replay", cache_dir=tmp_path, env=ENV)
    b = get_provider("replay", cache_dir=tmp_path, env=ENV, temperature=0.7)
    m1 = a.diagnosis_messages({"kind": "x", "fault_id": "F01"}, {})
    m2 = a.diagnosis_messages({"kind": "x", "fault_id": "F06"}, {})
    assert m1 == m2 and "F01" not in json.dumps(m1)
    assert a.cache_key(m1) != b.cache_key(m1)


def test_llm_modes_need_env_vars(tmp_path):
    with pytest.raises(ProviderError, match="LLM_MODEL"):
        get_provider("live", cache_dir=tmp_path, env={"LLM_BASE_URL": "http://x/v1"})


# ---------------------------------------------------------------- live mode (HTTP mocked)

def test_invalid_json_is_retried_then_fails_cleanly(tmp_path, monkeypatch):
    bodies = fake_llm(monkeypatch, ["this is not json"])
    prov = get_provider("live", cache_dir=tmp_path, env=ENV)
    with pytest.raises(ProviderError) as exc:
        prov.diagnose({"kind": "exception", "stack_trace": NPE_TRACE}, sources())
    assert len(bodies) == 3                                   # first attempt + 2 retries
    assert "no valid response after 3 attempts" in str(exc.value)
    assert len(list(tmp_path.glob("*.json"))) == 3            # every response saved
    assert "That answer was invalid" in bodies[1]["messages"][-1]["content"]


def test_too_many_causes_is_retried_then_accepted(tmp_path, monkeypatch):
    cause = {"rank": 1, "file": SERVICE, "line": 46, "reason": "r", "evidence": "e"}
    four = {"causes": [dict(cause, rank=i) for i in range(1, 5)]}
    ok = {"causes": [cause]}
    bodies = fake_llm(monkeypatch, [json.dumps(four), "```json\n" + json.dumps(ok) + "\n```"])
    diag = get_provider("live", cache_dir=tmp_path, env=ENV).diagnose({"kind": "exception"}, sources())
    assert len(bodies) == 2
    assert [a["ok"] for a in diag.attempts] == [False, True]
    assert "too long" in diag.attempts[0]["error"]
    assert diag.provider_mode == "live" and diag.causes[0].line == 46
    saved = [json.loads(p.read_text(encoding="utf-8")) for p in tmp_path.glob("*.json")]
    assert {s["model"] for s in saved} == {"test-model"} and len(saved) == 2
    assert all("not-a-real-key" not in json.dumps(s) for s in saved)   # key never written to cache


def test_live_patches_are_apply_checked(tmp_path, monkeypatch):
    good = (REPO / "faults/F06/candidates/correct.diff").read_text(encoding="utf-8")
    bad = good.replace("compareTo(DISCOUNT_THRESHOLD) > 0", "compareTo(SOMETHING_ELSE) > 0")
    fake_llm(monkeypatch, [json.dumps({"patches": [{"diff": good, "explanation": "restore >="},
                                                   {"diff": bad, "explanation": "wrong context"}]})])
    diag = Diagnosis(causes=[Cause(1, SERVICE, 41, "r", "e")], provider_mode="live")
    patches = get_provider("live", cache_dir=tmp_path, env=ENV).draft_patches(diag, sources(), "F06", n=2)
    # E8: ids were positional ("F06-live-1"), so one id named different patches in different runs. They now end in
    # the first 8 hex digits of sha256(gated diff).
    assert [p.candidate_id for p in patches] == [f"F06-live-1-{sha(good)[:8]}", f"F06-live-2-{sha(bad)[:8]}"]
    assert patches[0].applies is True and patches[0].apply_error is None
    assert patches[1].applies is False and "patch does not apply" in patches[1].apply_error
    assert all(p.candidate_kind is None and p.attempts[-1]["ok"] for p in patches)


# ---- secret scan (sweep TESTS-TOOLING-14b): the original three substrings missed Groq 'gsk_' keys and other common
# formats, and the scan passed silently when cache/ was empty. The substrings are kept unchanged; key formats are added.
LEGACY_SECRET_SUBSTRINGS = ("Bearer ", "sk-", "api_key")          # case-insensitive, as before
SECRET_PATTERNS = {                                               # no leading \b: JSON escapes such as \nsk- defeat it
    "openai sk-": r"sk-(?:proj-)?[A-Za-z0-9_-]{16,}",
    "anthropic sk-ant-": r"sk-ant-[A-Za-z0-9_-]{16,}",
    "groq gsk_": r"gsk_[A-Za-z0-9]{20,}",
    "aws AKIA": r"(?:AKIA|ASIA)[0-9A-Z]{16}",
    "github ghp_": r"gh[pousr]_[A-Za-z0-9]{20,}",
    "github_pat_": r"github_pat_[A-Za-z0-9_]{20,}",
    "slack xox?-": r"xox[abposr]-[A-Za-z0-9-]{10,}",
    "google AIza": r"AIza[0-9A-Za-z_-]{35}",
    "bearer token": r"(?i)bearer\s+[A-Za-z0-9._~+/=-]{8,}",
    "huggingface hf_": r"hf_[A-Za-z0-9]{30,}",
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
}


def secret_hits(text: str) -> list[str]:
    hits = [f"substring {s!r}" for s in LEGACY_SECRET_SUBSTRINGS if s.lower() in text.lower()]
    return hits + [name for name, rx in SECRET_PATTERNS.items() if re.search(rx, text)]


# Built at run time so this file holds no key-shaped literal.
FAKE_KEYS = {
    "openai sk-": "sk-" + "proj-" + "a1B2c3D4" * 4,
    "anthropic sk-ant-": "sk-" + "ant-" + "api03-" + "Zx9_" * 10,
    "groq gsk_": "gsk" + "_" + "Q7w8E9r0" * 6,
    "aws AKIA": "AKIA" + "IOSFODNN7EXAMPL0",
    "github ghp_": "ghp" + "_" + "a" * 36,
    "github_pat_": "github" + "_pat_" + "11ABCDE" * 5,
    "slack xox?-": "xox" + "b-" + "1234567890-abcdefghij",
    "google AIza": "AI" + "za" + "Sy" + "D" * 33,
    "bearer token": "Bear" + "er " + "eyJhbGciOi.abc.def",
    "huggingface hf_": "hf" + "_" + "AbCdEfGhIj" * 4,
    "private key": "-----BEGIN " + "RSA PRIVATE KEY-----",
}


@pytest.mark.parametrize("name", sorted(FAKE_KEYS))
def test_secret_scan_detects_each_key_format(tmp_path, name):
    entry = tmp_path / "entry.json"
    entry.write_text(json.dumps({"response": "first line\n" + FAKE_KEYS[name] + " trailing"}), encoding="utf-8")
    assert name in secret_hits(entry.read_text(encoding="utf-8"))


def test_secret_scan_does_not_flag_ordinary_source_and_prompts(tmp_path):
    prov = providers.LLMProvider("replay", cache_dir=tmp_path, env={**ENV, "LLM_API_KEY": ""})
    msgs = prov.diagnosis_messages({"kind": "exception", "stack_trace": NPE_TRACE}, sources())
    assert secret_hits(json.dumps(msgs, indent=2)) == []


def test_cache_files_contain_no_secrets():
    cache_dir = REPO / "cache"
    entries = sorted(p for p in cache_dir.glob("*") if p.is_file() and p.name != ".gitkeep")
    if not entries:
        pytest.skip("cache/ has no entries: nothing was scanned, which is not a pass")
    for path in entries:
        hits = secret_hits(path.read_text(encoding="utf-8"))
        assert hits == [], f"secret pattern(s) {hits} found in {path}"


# --------------------------------------------------------------------------- prompt leakage guard (audit F-15)

def test_prompts_never_carry_fault_ids_or_oracle_words():
    """Nothing the model sees may name the fault, a candidate kind, or the oracle (roadmap S4 leakage rule)."""
    import re
    p = providers.LLMProvider("replay", env=ENV)
    incident = {"fault_id": "F06", "kind": "probe_mismatch", "rule": "probe_mismatch",
                "endpoint": "/api/orders/2/discount", "status": 200, "expected": "900.00", "actual": "1000.00"}
    diag = Diagnosis(causes=[Cause(rank=1, file=SERVICE, line=40, reason="threshold check", evidence="probe returned 1000.00")], provider_mode="replay")
    messages = (
        p.diagnosis_messages(incident, sources())
        + p.patch_messages(diag, sources(), 3, incident=incident)
    )
    text = json.dumps(messages)
    assert not re.search(r"\bF\d\d\b", text), "fault id reached the prompt"
    for word in ("hidden_tests", "HiddenTest", "labels.json", "overfitting", "regressive", "insecure",
                 "ineffective", "candidate_kind", "expected_symptom", "diagnosed_file"):
        assert word not in text, word
    assert "/api/orders/2/discount" in text
    assert "900.00" in text
    assert "1000.00" in text


# --------------------------------------------------------------------------- S2: diff structure / normalizer

F06_CORRECT = (REPO / "faults/F06/candidates/correct.diff").read_text(encoding="utf-8")
F06_HUNK_ONLY = F06_CORRECT[F06_CORRECT.index("@@"):]       # the qwen2.5-coder:7b failure shape (audit F-14)


@pytest.mark.parametrize("fault", ["F01", "F04", "F06"])
def test_every_scripted_candidate_is_structurally_valid(fault):
    for path in sorted((REPO / "faults" / fault / "candidates").glob("*.diff")):
        assert providers.validate_diff_structure(path.read_text(encoding="utf-8")) == [], path.name


def test_validator_names_each_structural_problem():
    v = providers.validate_diff_structure
    assert v("") == ["empty diff"]
    assert "no ---/+++ file header" in v(F06_HUNK_ONLY)
    assert any("no ---/+++ file header before it" in p for p in v(F06_HUNK_ONLY))
    assert "CRLF line endings" in v(F06_CORRECT.replace("\n", "\r\n"))
    assert "no trailing newline" in v(F06_CORRECT.rstrip("\n"))
    malformed = F06_CORRECT.replace("@@ -36,7 +36,7 @@", "@@ -36,7 +36,7")
    assert any("malformed header" in p for p in v(malformed))
    too_few = F06_CORRECT.replace("@@ -36,7 +36,7 @@", "@@ -36,9 +36,9 @@")
    assert any("does not match header" in p for p in v(too_few))
    too_many = F06_CORRECT.replace("@@ -36,7 +36,7 @@", "@@ -36,5 +36,5 @@")
    assert any("more body lines than header" in p for p in v(too_many))
    assert "no hunks" in v("--- a/x\n+++ b/x\n")


def test_normalizer_adds_headers_only_for_a_single_target_file():
    text, rules = providers.normalize_diff(F06_HUNK_ONLY, {SERVICE})
    assert rules == ["add_file_headers"]
    assert text == f"--- a/{SERVICE}\n+++ b/{SERVICE}\n" + F06_HUNK_ONLY
    assert providers.validate_diff_structure(text) == []
    assert providers.normalize_diff(F06_HUNK_ONLY, {SERVICE, CONTROLLER}) == (F06_HUNK_ONLY, [])
    assert providers.normalize_diff(F06_HUNK_ONLY, set()) == (F06_HUNK_ONLY, [])


def test_normalizer_is_deterministic_and_fixes_line_endings():
    crlf = F06_CORRECT.replace("\n", "\r\n").rstrip("\r\n")
    first = providers.normalize_diff(crlf, {SERVICE})
    assert first == providers.normalize_diff(crlf, {SERVICE})
    assert first == (F06_CORRECT, ["crlf_to_lf", "trailing_newline"])


def draft(monkeypatch, tmp_path, diffs, causes_files=(SERVICE,)):
    response = json.dumps({"patches": [{"diff": d, "explanation": "x"} for d in diffs]})
    fake_llm(monkeypatch, [response])
    causes = [Cause(i, f, None, "r", "e") for i, f in enumerate(causes_files, start=1)]
    diag = Diagnosis(causes=causes, provider_mode="live")
    prov = get_provider("live", cache_dir=tmp_path, env=ENV)
    return prov.draft_patches(diag, sources(), "F06", n=len(diffs)), response


def test_raw_valid_patch_is_used_unchanged(tmp_path, monkeypatch):
    (p,), response = draft(monkeypatch, tmp_path, [F06_CORRECT])
    assert p.format_status == "raw_valid" and p.format_problems == []
    assert p.diff == F06_CORRECT and p.raw_diff is None
    assert p.raw_diff_sha256 == p.diff_sha256 == sha(F06_CORRECT)
    assert p.normalizer_version is None and p.normalizer_rules == []
    assert p.raw_output_sha256 == sha(response) == p.attempts[-1]["raw_sha256"]
    assert p.applies is True


def test_headerless_hunk_is_normalized_and_both_hashes_are_kept(tmp_path, monkeypatch):
    (p,), response = draft(monkeypatch, tmp_path, [F06_HUNK_ONLY])
    assert p.format_status == "normalized"
    assert p.normalizer_rules == ["add_file_headers"]
    assert p.normalizer_version == providers.NORMALIZER_VERSION
    assert any("file header" in prob for prob in p.format_problems)
    assert p.raw_diff == F06_HUNK_ONLY and p.diff.startswith(f"--- a/{SERVICE}\n+++ b/{SERVICE}\n@@")
    assert p.raw_diff_sha256 == sha(F06_HUNK_ONLY) and p.diff_sha256 == sha(p.diff) != p.raw_diff_sha256
    assert p.raw_output_sha256 == sha(response)
    assert p.applies is True, p.apply_error           # the normalized diff really applies


def test_unfixable_diffs_are_marked_invalid_and_left_untouched(tmp_path, monkeypatch):
    miscounted = F06_CORRECT.replace("@@ -36,7 +36,7 @@", "@@ -36,9 +36,9 @@")
    patches, _ = draft(monkeypatch, tmp_path, [F06_HUNK_ONLY, miscounted], causes_files=(SERVICE, CONTROLLER))
    for p, raw in zip(patches, [F06_HUNK_ONLY, miscounted]):
        assert p.format_status == "invalid"
        assert p.diff == raw and p.raw_diff is None and p.normalizer_rules == []
        assert p.diff_sha256 == p.raw_diff_sha256 == sha(raw)
        assert p.normalizer_version == providers.NORMALIZER_VERSION and p.format_problems
        assert p.applies is False and p.apply_error     # failure is an outcome, not hidden


def test_scripted_patches_carry_no_llm_format_status():
    diag = Diagnosis(causes=[Cause(1, SERVICE, None, "r", "e")], provider_mode="rule")
    for p in get_provider("scripted").draft_patches(diag, {}, "F06", n=None):
        assert p.format_status is None and p.raw_output_sha256 is None


def test_every_attempt_records_raw_sha_and_cache_key(tmp_path, monkeypatch):
    cause = {"rank": 1, "file": SERVICE, "line": 46, "reason": "r", "evidence": "e"}
    replies = ["not json", json.dumps({"causes": [cause]})]
    fake_llm(monkeypatch, replies)
    diag = get_provider("live", cache_dir=tmp_path, env=ENV).diagnose({"kind": "exception"}, sources())
    assert [a["raw_sha256"] for a in diag.attempts] == [sha(r) for r in replies]
    assert all(len(a["cache_key"]) == 64 for a in diag.attempts)
    assert len({a["cache_key"] for a in diag.attempts}) == 2   # the retry prompt differs, so does its key


def test_transport_error_attempt_has_no_raw_sha(tmp_path, monkeypatch):
    answer = json.dumps({"causes": [{"rank": 1, "file": SERVICE, "line": 46, "reason": "r", "evidence": "e"}]})
    calls = []

    def post(url, json=None, headers=None, timeout=None):
        calls.append(json)
        if len(calls) == 1:
            raise requests.ConnectionError("refused")
        return FakeResponse(answer)

    monkeypatch.setattr(providers.requests, "post", post)
    diag = get_provider("live", cache_dir=tmp_path, env=ENV).diagnose({"kind": "exception"}, sources())
    first, second = diag.attempts
    assert first["ok"] is False and first["raw_sha256"] is None and "ConnectionError" in first["error"]
    assert second["ok"] is True and second["raw_sha256"] == sha(answer)


# --------------------------------------------------------------------------- S2: versioned cache key

def test_cache_key_includes_version_and_new_entries_record_it(tmp_path, monkeypatch):
    prov = get_provider("live", cache_dir=tmp_path, env=ENV)
    msgs = prov.diagnosis_messages({"kind": "x"}, {})
    assert prov.cache_key(msgs) != prov.cache_key(msgs, version=1)
    assert prov.cache_key(msgs) != prov.cache_key(msgs, version=providers.CACHE_KEY_VERSION + 1)

    cause = {"rank": 1, "file": SERVICE, "line": 46, "reason": "r", "evidence": "e"}
    fake_llm(monkeypatch, [json.dumps({"causes": [cause]})])
    diag = prov.diagnose({"kind": "exception"}, sources())
    (entry_path,) = tmp_path.glob("*.json")
    entry = json.loads(entry_path.read_text(encoding="utf-8"))
    assert entry["cache_key_version"] == providers.CACHE_KEY_VERSION
    assert entry["key"] == entry_path.stem == diag.attempts[0]["cache_key"]


def test_replay_of_old_key_scheme_names_the_version_mismatch(tmp_path, no_network):
    prov = get_provider("replay", cache_dir=tmp_path, env=ENV)
    incident = {"kind": "exception", "stack_trace": NPE_TRACE}
    old_key = prov.cache_key(prov.diagnosis_messages(incident, sources()), version=1)
    (tmp_path / f"{old_key}.json").write_text(json.dumps({"key": old_key, "response": "{}"}), encoding="utf-8")
    with pytest.raises(ProviderError, match="version mismatch.*cache key version 1"):
        prov.diagnose(incident, sources())
    assert no_network == []


def test_replay_entry_without_matching_version_field_is_refused(tmp_path, no_network):
    prov = get_provider("replay", cache_dir=tmp_path, env=ENV)
    incident = {"kind": "exception", "stack_trace": NPE_TRACE}
    key = prov.cache_key(prov.diagnosis_messages(incident, sources()))
    (tmp_path / f"{key}.json").write_text(json.dumps({"key": key, "response": "{}"}), encoding="utf-8")
    with pytest.raises(ProviderError, match="version mismatch.*cache_key_version=None"):
        prov.diagnose(incident, sources())


# --------------------------------------------------------------------------- recorded parse repairs, rate limits

def test_parse_json_records_every_repair():
    assert providers._parse_json('{"a": 1}') == ({"a": 1}, [])
    assert providers._parse_json('```json\n{"a": 1}\n```') == ({"a": 1}, ["code_fence_removed"])
    data, rep = providers._parse_json('{"causes":[{"rank":1}]}]')        # gpt-oss-120b's stray bracket
    assert data == {"causes": [{"rank": 1}]} and rep == ["trailing_text_ignored:']'"]
    data, rep = providers._parse_json('Here you go: {"a": 2} thanks')
    assert data == {"a": 2} and rep[0] == "leading_text_ignored" and rep[1].startswith("trailing_text_ignored")
    with pytest.raises(ValueError):
        providers._parse_json("no json here")
    with pytest.raises(ValueError):
        providers._parse_json('{"a": ')


def test_rate_limit_waits_with_retry_after_and_is_recorded(monkeypatch):
    waited = []
    monkeypatch.setattr(providers, "_sleep", lambda s: waited.append(s))
    resp = requests.Response()
    resp.status_code, resp.headers["Retry-After"] = 429, "7"
    assert providers._rate_limit_wait(requests.HTTPError(response=resp), 1) == 7.0 and waited == [7.0]
    resp.headers["Retry-After"] = "999"
    assert providers._rate_limit_wait(requests.HTTPError(response=resp), 1) == providers.RATE_LIMIT_MAX_WAIT_S
    other = requests.Response()
    other.status_code = 404
    assert providers._rate_limit_wait(requests.HTTPError(response=other), 1) is None
    assert providers._rate_limit_wait(requests.ConnectionError("x"), 1) is None


# --------------------------------------------------------------------------- normalizer v2: '@@' without ranges

SRC_PATH = "app/src/main/java/X.java"
SRC = "class X {\n    int a = 1;\n    int b = 2;\n    int c = 3;\n    int d = 4;\n}\n"


def test_rangeless_hunk_with_context_gets_correct_ranges():
    diff = f"--- a/{SRC_PATH}\n+++ b/{SRC_PATH}\n@@\n-    int b = 2;\n+    int b = 20;\n     int c = 3;\n"
    fixed, rules = providers.normalize_diff(diff, {SRC_PATH}, {SRC_PATH: SRC})
    assert "compute_hunk_ranges" in rules and providers.validate_diff_structure(fixed) == []
    assert "@@ -1,4 +1,4 @@" in fixed                      # 2 lines of added leading context + block of 2
    assert "+    int b = 20;" in fixed and "-    int b = 2;" in fixed   # content untouched


def test_zero_context_hunk_gets_real_source_context_and_markers_are_dropped():
    diff = f"--- a/{SRC_PATH}\n+++ b/{SRC_PATH}\n@@\n-    int c = 3;\n+    int c = 30;\n*** End of File"
    fixed, rules = providers.normalize_diff(diff, {SRC_PATH}, {SRC_PATH: SRC})
    assert rules == ["drop_patch_markers", "trailing_newline", "compute_hunk_ranges"]
    assert "*** End of File" not in fixed and providers.validate_diff_structure(fixed) == []
    assert "     int b = 2;" in fixed and "     int d = 4;" in fixed   # context taken from the real source


def test_rangeless_hunk_is_left_invalid_when_it_cannot_be_placed_uniquely():
    dup = "x;\nx;\n"
    diff = f"--- a/{SRC_PATH}\n+++ b/{SRC_PATH}\n@@\n-x;\n+y;\n"
    for sources in ({SRC_PATH: dup}, {}, {SRC_PATH: "nothing matches\n"}):
        fixed, rules = providers.normalize_diff(diff, {SRC_PATH}, sources)
        assert "compute_hunk_ranges" not in rules and providers.validate_diff_structure(fixed) != []


def test_full_apply_patch_format_is_converted_and_end_of_file_context_is_real():
    """gpt-oss-120b on F01: '*** Begin Patch / *** Update File: <path> / @@ / ... / *** End Patch', replacing the
    last method of the file. Context must never include the phantom line after the final newline."""
    diff = (f"*** Begin Patch\n*** Update File: {SRC_PATH}\n@@\n-    int d = 4;\n-}}\n+    int d = 40;\n+}}\n"
            "*** End Patch")
    fixed, rules = providers.normalize_diff(diff, set(), {SRC_PATH: SRC})
    assert rules[:2] == ["apply_patch_file_headers", "drop_patch_markers"] and "compute_hunk_ranges" in rules
    assert fixed.startswith(f"--- a/{SRC_PATH}\n+++ b/{SRC_PATH}\n") and providers.validate_diff_structure(fixed) == []
    assert "@@ -2,5 +2,5 @@" in fixed            # 3 context lines + lines 5-6 of a 6-line file: no phantom line 7


# =========================================================================== P01: provider evidence (E1, E7, E8)

FAULT_IDS = sorted(p.parent.name for p in (REPO / "faults").glob("F*/fault.json"))
LEAK_WORDS = ("faults/", "faults\\", "hidden", "label", "oracle", "diagnosed_file", "expected_symptom")


def app_sources():
    """Production sources the way orchestrator._source_files collects them (app/src/main, .java and .properties)."""
    root = REPO / "app" / "src" / "main"
    return {"app/" + p.relative_to(REPO / "app").as_posix(): p.read_text(encoding="utf-8")
            for p in sorted(root.rglob("*")) if p.is_file() and p.suffix in (".java", ".properties")}


def bookkeeping_incident(fault_id, kind, **extra):
    """An incident carrying the experiment bookkeeping the detector adds (fault_id, run_id, ...)."""
    incident = {"fault_id": fault_id, "run_id": f"{fault_id.lower()}-rule-live-20261119t000000z", "rule": kind,
                "kind": kind, "endpoint": "/api/orders/2/discount", "status": 200, "expected": "900.00",
                "actual": "1000.00", "evidence": [f"faults/{fault_id}/fault.json"], "stack_trace": "",
                "stack_trace_source": None}
    incident.update(extra)
    return incident


def assert_no_leak(text, where):
    assert not re.search(r"F\d\d", text), f"fault id reached {where}"
    low = text.lower()
    leaked = [w for w in LEAK_WORDS if w in low]
    assert leaked == [], f"{leaked} reached {where}"


# ---- E1: oracle localisation must not name the fault, and the patch prompt scrubs causes

def test_fault_ids_were_discovered():
    assert len(FAULT_IDS) >= 3 and {"F01", "F04", "F06"} <= set(FAULT_IDS)


@pytest.mark.parametrize("fault", FAULT_IDS)
def test_oracle_localisation_reason_names_no_fault_and_no_faults_path(fault):
    for kind in ("probe_mismatch", "health_down", "latency", "exception"):
        diag = get_provider("rule").diagnose(bookkeeping_incident(fault, kind), {})
        assert diag.oracle_localisation is True
        (cause,) = diag.causes
        assert "oracle localisation" in cause.reason          # still says, in diagnosis.json, where the file came from
        for text in (cause.reason, cause.evidence):
            assert not re.search(r"F\d\d", text) and "faults/" not in text and "fault.json" not in text, text


@pytest.mark.parametrize("fault", FAULT_IDS)
def test_patch_messages_for_every_fault_rule_diagnosis_leak_nothing(fault, tmp_path):
    src = app_sources()
    prov = providers.LLMProvider("replay", cache_dir=tmp_path, env=ENV)
    incidents = [bookkeeping_incident(fault, k) for k in ("probe_mismatch", "health_down", "latency", "exception")]
    incidents.append(bookkeeping_incident(fault, "exception", stack_trace=NPE_TRACE))   # top-frame path
    for incident in incidents:
        diag = get_provider("rule").diagnose(incident, src)
        assert_no_leak(json.dumps(prov.patch_messages(diag, src, 3, incident=incident)),
                       f"the patch prompt for {fault}/{incident['kind']}")


def test_patch_prompt_scrubs_identifying_text_from_causes(tmp_path):
    reason = "oracle localisation from faults/F06/fault.json diagnosed_file"
    evidence = "see faults\\F06\\hidden_tests\\F06HiddenTest.java, candidates/labels.json and F06TargetTest"
    diag = Diagnosis(causes=[Cause(1, SERVICE, 41, reason, evidence), Cause(2, CONTROLLER, None, "F13 too", "")],
                     provider_mode="rule", oracle_localisation=True)
    prov = providers.LLMProvider("replay", cache_dir=tmp_path, env=ENV)
    msgs = prov.patch_messages(diag, sources(), 3, incident={"kind": "probe_mismatch", "fault_id": "F06"})
    assert_no_leak(json.dumps(msgs), "the patch prompt")
    assert SERVICE in msgs[1]["content"] and CONTROLLER in msgs[1]["content"]   # cause files are kept
    assert diag.causes[0].reason == reason and diag.causes[0].evidence == evidence  # diagnosis.json keeps the original
    scrubbed, fired = providers.scrub_causes(diag.causes)
    assert fired and all(re.fullmatch(r"causes\[\d\]\.(reason|evidence): \w+", f) for f in fired)


def test_patch_prompt_refuses_a_cause_file_under_faults(tmp_path):
    prov = providers.LLMProvider("replay", cache_dir=tmp_path, env=ENV)
    for bad in ("faults/F06/hidden_tests/F06HiddenTest.java", "faults\\F06\\candidates\\labels.json",
                # review R2: Windows paths are case-insensitive, so the check must be too
                "FAULTS/F06/fault.json", "Faults\\F06\\fault.json", "./faults/F06/inject.diff",
                "app/src/test/HIDDEN_TESTS/X.java", "x/LABELS.JSON"):
        diag = Diagnosis(causes=[Cause(1, bad, None, "r", "e")], provider_mode="live")
        with pytest.raises(ProviderError, match="refusing"):
            prov.patch_messages(diag, sources(), 3)


def test_oracle_localised_reason_does_not_mention_the_fault_definition(tmp_path):
    """Review R1: after scrubbing, the prompt must not tell the model the file came from a fault definition."""
    diag = get_provider("rule").diagnose(bookkeeping_incident("F06", "probe_mismatch"), sources())
    assert diag.oracle_localisation is True
    prov = providers.LLMProvider("replay", cache_dir=tmp_path, env=ENV)
    text = json.dumps(prov.patch_messages(diag, sources(), 3, incident={"kind": "probe_mismatch", "fault_id": "F06"}))
    assert not re.search(r"(?i)fault[\s_-]*(definition|package|catalog)", text)
    assert_no_leak(text, "the patch prompt for an oracle-localised diagnosis")


def test_clean_causes_give_byte_identical_patch_prompts(tmp_path):
    """The scrub is a no-op for clean causes, so cache keys recorded by earlier runs still replay."""
    incident = {"kind": "probe_mismatch", "fault_id": "F06", "endpoint": "/api/orders/2/discount", "status": 200,
                "expected": "900.00", "actual": "1000.00"}
    diag = Diagnosis(causes=[Cause(1, SERVICE, 41, "threshold uses > instead of >=", "probe returned 1000.00"),
                             Cause(2, CONTROLLER, None, "controller passes the id through", "")],
                     provider_mode="live")
    prov = providers.LLMProvider("replay", cache_dir=tmp_path, env=ENV)
    shown = {k: incident[k] for k in ("kind", "endpoint", "status", "expected", "actual")}
    v1_user = ("Incident:\n" + json.dumps(shown, indent=2, sort_keys=True, default=str)
               + "\n\nDiagnosis:\n" + json.dumps({"causes": [asdict(c) for c in diag.causes]}, indent=2, sort_keys=True)
               + "\n\nSource files:\n" + providers._sources_block(sources()))
    assert prov.patch_messages(diag, sources(), 3, incident=incident)[1]["content"] == v1_user
    assert providers.scrub_causes(diag.causes)[1] == []


def test_llm_patches_record_prompt_version_and_scrubs(tmp_path, monkeypatch):
    fake_llm(monkeypatch, [json.dumps({"patches": [{"diff": F06_CORRECT, "explanation": "x"}]})])
    from_trace = get_provider("rule").diagnose(bookkeeping_incident("F01", "exception", stack_trace=NPE_TRACE),
                                               sources())
    from_oracle = get_provider("rule").diagnose(bookkeeping_incident("F06", "probe_mismatch"), sources())
    dirty = Diagnosis(causes=[Cause(1, SERVICE, None, "see F06", "e")], provider_mode="rule")
    prov = get_provider("live", cache_dir=tmp_path, env=ENV)
    (clean_patch,) = prov.draft_patches(from_trace, sources(), "F06", n=1)
    (oracle_patch,) = prov.draft_patches(from_oracle, sources(), "F06", n=1)
    (dirty_patch,) = prov.draft_patches(dirty, sources(), "F06", n=1)
    assert providers.PATCH_PROMPT_VERSION == 2
    assert {p.patch_prompt_version for p in (clean_patch, oracle_patch, dirty_patch)} == {2}
    assert clean_patch.prompt_scrubs == []
    # diagnosis.json keeps the note; the prompt does not (review R1 added the fault_definition rule)
    assert oracle_patch.prompt_scrubs == ["causes[0].reason: oracle", "causes[0].reason: fault_definition"]
    assert dirty_patch.prompt_scrubs == ["causes[0].reason: fault_id"]
    scripted = get_provider("scripted").draft_patches(from_oracle, {}, "F06", n=1)[0]
    assert scripted.patch_prompt_version is None and scripted.prompt_scrubs == []   # no prompt was built


# ---- E7: cache entries are never overwritten; corrupt entries and empty replies are named, not mis-filed

DIAG_A = json.dumps({"causes": [{"rank": 1, "file": SERVICE, "line": 41, "reason": "run A", "evidence": "e"}]})
DIAG_B = json.dumps({"causes": [{"rank": 1, "file": SERVICE, "line": 41, "reason": "run B", "evidence": "e"}]})
INCIDENT = {"kind": "exception", "stack_trace": NPE_TRACE}
STAMPED = r"\.\d{8}T\d{12}Z\.json"


def cache_names(cache_dir):
    return sorted(p.name for p in cache_dir.iterdir())


def block_network(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("network call attempted")
    monkeypatch.setattr(providers.requests, "post", fail)


def test_live_never_overwrites_an_existing_cache_entry(tmp_path, monkeypatch):
    live = get_provider("live", cache_dir=tmp_path, env=ENV)
    fake_llm(monkeypatch, [DIAG_A])
    first = live.diagnose(INCIDENT, sources())
    key = first.attempts[0]["cache_key"]
    original = (tmp_path / f"{key}.json").read_bytes()
    fake_llm(monkeypatch, [DIAG_B])
    second = live.diagnose(INCIDENT, sources())
    assert second.attempts[0]["cache_key"] == key and second.causes[0].reason == "run B"
    assert (tmp_path / f"{key}.json").read_bytes() == original           # run A's entry is untouched
    names = cache_names(tmp_path)                                        # and no temp file is left behind
    later = [n for n in names if n != f"{key}.json"]
    assert len(names) == 2 and len(later) == 1 and re.fullmatch(key + STAMPED, later[0]), names
    saved = json.loads((tmp_path / later[0]).read_text(encoding="utf-8"))
    assert saved["response"] == DIAG_B and saved["version_of"] == f"{key}.json"
    assert (first.attempts[0]["cache_file"], first.attempts[0]["cache_write"]) == (f"{key}.json", "created")
    assert (second.attempts[0]["cache_file"], second.attempts[0]["cache_write"]) == (later[0], "new_version")


def test_live_identical_response_reuses_the_entry(tmp_path, monkeypatch):
    live = get_provider("live", cache_dir=tmp_path, env=ENV)
    fake_llm(monkeypatch, [DIAG_A])
    live.diagnose(INCIDENT, sources())
    again = live.diagnose(INCIDENT, sources())
    key = again.attempts[0]["cache_key"]
    assert cache_names(tmp_path) == [f"{key}.json"]
    assert (again.attempts[0]["cache_file"], again.attempts[0]["cache_write"]) == (f"{key}.json", "reused_identical")


def test_live_does_not_replace_an_entry_another_run_created_meanwhile(tmp_path, monkeypatch):
    """Two runs racing on one key: the one that finishes second must not replace the first one's entry."""
    live = get_provider("live", cache_dir=tmp_path, env=ENV)
    key = live.cache_key(live.diagnosis_messages(INCIDENT, sources()))
    other = json.dumps({"key": key, "cache_key_version": providers.CACHE_KEY_VERSION, "response": DIAG_A})

    def post(url, json=None, headers=None, timeout=None):
        (tmp_path / f"{key}.json").write_text(other, encoding="utf-8")   # the other run finished first
        return FakeResponse(DIAG_B)

    monkeypatch.setattr(providers.requests, "post", post)
    diag = live.diagnose(INCIDENT, sources())
    assert (tmp_path / f"{key}.json").read_text(encoding="utf-8") == other
    assert diag.attempts[0]["cache_write"] == "new_version" and re.fullmatch(key + STAMPED, diag.attempts[0]["cache_file"])


def test_replay_uses_the_original_entry_and_records_later_versions(tmp_path, monkeypatch):
    live = get_provider("live", cache_dir=tmp_path, env=ENV)
    fake_llm(monkeypatch, [DIAG_A])
    key = live.diagnose(INCIDENT, sources()).attempts[0]["cache_key"]
    fake_llm(monkeypatch, [DIAG_B])
    later = live.diagnose(INCIDENT, sources()).attempts[0]["cache_file"]
    block_network(monkeypatch)
    diag = get_provider("replay", cache_dir=tmp_path, env=ENV).diagnose(INCIDENT, sources())
    assert diag.causes[0].reason == "run A"
    assert diag.attempts[0]["cache_file"] == f"{key}.json" and diag.attempts[0]["cache_later_versions"] == [later]


def test_replay_with_only_later_versions_is_an_error_not_a_guess(tmp_path, no_network):
    prov = get_provider("replay", cache_dir=tmp_path, env=ENV)
    key = prov.cache_key(prov.diagnosis_messages(INCIDENT, sources()))
    entry = {"key": key, "cache_key_version": providers.CACHE_KEY_VERSION, "response": DIAG_B}
    (tmp_path / f"{key}.20261119T000000000000Z.json").write_text(json.dumps(entry), encoding="utf-8")
    with pytest.raises(ProviderError, match="original entry .* is missing"):
        prov.diagnose(INCIDENT, sources())


def _valid_entry_text(key):
    return json.dumps({"key": key, "cache_key_version": providers.CACHE_KEY_VERSION, "response": DIAG_A}, indent=2)


@pytest.mark.parametrize("make_body", [
    lambda key: _valid_entry_text(key)[: len(_valid_entry_text(key)) // 2],     # truncated mid-write
    lambda key: "",                                                             # empty file
    lambda key: "[]",                                                           # not an object
    lambda key: json.dumps({"key": key, "cache_key_version": providers.CACHE_KEY_VERSION}),   # no response field
], ids=["truncated", "empty-file", "not-an-object", "no-response-field"])
def test_replay_corrupt_entry_is_a_provider_error_not_a_transport_retry(tmp_path, no_network, monkeypatch, make_body):
    prov = get_provider("replay", cache_dir=tmp_path, env=ENV)
    key = prov.cache_key(prov.diagnosis_messages(INCIDENT, sources()))
    path = tmp_path / f"{key}.json"
    path.write_text(make_body(key), encoding="utf-8")
    reads = []
    real_read_text = Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: (reads.append(self.name), real_read_text(self, *a, **k))[1])
    with pytest.raises(ProviderError, match="corrupt cache entry") as exc:
        prov.diagnose(INCIDENT, sources())
    assert path.name in str(exc.value) and "transport error" not in str(exc.value)
    assert reads.count(path.name) == 1                                  # read once, not retried three times


@pytest.mark.parametrize("content", [None, ["part"], {"text": "x"}], ids=["null", "list", "object"])
def test_null_or_non_text_content_uses_up_the_retry_budget_without_crashing(tmp_path, monkeypatch, content):
    bodies = fake_llm(monkeypatch, [content])
    with pytest.raises(ProviderError, match="no valid response after 3 attempts") as exc:
        get_provider("live", cache_dir=tmp_path, env=ENV).diagnose(INCIDENT, sources())
    assert len(bodies) == 3 and str(exc.value).count("empty response") == 3
    assert list(tmp_path.iterdir()) == []                               # nothing to cache, nothing cached


@pytest.mark.parametrize("content", ["", "   \n"], ids=["empty", "blank"])
def test_empty_string_content_is_a_failed_attempt_handled_as_before(tmp_path, monkeypatch, content):
    """An empty string was already a recorded failed attempt (invalid response, corrective retry prompt). It stays
    exactly that, so live retries are unchanged and runs recorded with such a reply still replay."""
    bodies = fake_llm(monkeypatch, [content])
    with pytest.raises(ProviderError, match="no valid response after 3 attempts") as exc:
        get_provider("live", cache_dir=tmp_path, env=ENV).diagnose(INCIDENT, sources())
    assert len(bodies) == 3 and str(exc.value).count("invalid response: no JSON object in the reply") == 3
    assert "That answer was invalid (invalid response: no JSON object in the reply)" in bodies[1]["messages"][-1]["content"]
    assert len(list(tmp_path.glob("*.json"))) == 3                      # cached, as every string reply is
    block_network(monkeypatch)
    with pytest.raises(ProviderError, match="no valid response after 3 attempts"):   # and replays identically
        get_provider("replay", cache_dir=tmp_path, env=ENV).diagnose(INCIDENT, sources())


def test_null_content_is_a_recorded_failed_attempt_then_retried(tmp_path, monkeypatch):
    bodies = fake_llm(monkeypatch, [None, DIAG_A])
    diag = get_provider("live", cache_dir=tmp_path, env=ENV).diagnose(INCIDENT, sources())
    first, second = diag.attempts
    assert len(bodies) == 2 and bodies[0] == bodies[1]                  # same prompt retried, like a transport error
    assert first["ok"] is False and first["raw_sha256"] is None and first["cache_file"] is None
    assert first["error"].startswith("empty response")
    assert second["ok"] is True and second["raw_sha256"] == sha(DIAG_A) and second["cache_write"] == "created"


def test_replay_of_a_cached_null_response_fails_cleanly(tmp_path, no_network):
    """Entries written by older code can hold response: null. Replaying one is a failed attempt, not a crash."""
    prov = get_provider("replay", cache_dir=tmp_path, env=ENV)
    key = prov.cache_key(prov.diagnosis_messages(INCIDENT, sources()))
    (tmp_path / f"{key}.json").write_text(json.dumps({"key": key, "cache_key_version": providers.CACHE_KEY_VERSION,
                                                      "response": None}), encoding="utf-8")
    with pytest.raises(ProviderError, match="no valid response after 3 attempts.*empty response"):
        prov.diagnose(INCIDENT, sources())


def test_parse_json_rejects_non_text_as_value_error():
    for bad in (None, 3, ["x"]):
        with pytest.raises(ValueError):
            providers._parse_json(bad)


# ---- E8: content-addressed LLM candidate ids, duplicates flagged

BAD_CONTEXT = F06_CORRECT.replace("compareTo(DISCOUNT_THRESHOLD) > 0", "compareTo(SOMETHING_ELSE) > 0")


def test_llm_candidate_ids_are_content_addressed_and_versioned(tmp_path, monkeypatch):
    patches, _ = draft(monkeypatch, tmp_path, [F06_CORRECT, BAD_CONTEXT])
    assert [p.candidate_id for p in patches] == [f"F06-live-1-{sha(F06_CORRECT)[:8]}",
                                                 f"F06-live-2-{sha(BAD_CONTEXT)[:8]}"]
    assert providers.CANDIDATE_ID_VERSION == 2
    assert all(p.candidate_id_version == 2 and p.duplicate_of is None for p in patches)


def test_candidate_id_hashes_the_gated_diff_not_the_raw_one(tmp_path, monkeypatch):
    (p,), _ = draft(monkeypatch, tmp_path, [F06_HUNK_ONLY])
    assert p.format_status == "normalized" and p.diff_sha256 != p.raw_diff_sha256
    assert p.candidate_id == f"F06-live-1-{p.diff_sha256[:8]}" == f"F06-live-1-{sha(p.diff)[:8]}"


def test_identical_diffs_in_one_run_are_kept_and_marked_duplicates(tmp_path, monkeypatch):
    patches, _ = draft(monkeypatch, tmp_path, [F06_CORRECT, BAD_CONTEXT, F06_CORRECT])
    assert len(patches) == 3 and len({p.candidate_id for p in patches}) == 3      # both copies stay
    assert [p.duplicate_of for p in patches] == [None, None, patches[0].candidate_id]
    assert patches[2].candidate_id == f"F06-live-3-{sha(F06_CORRECT)[:8]}"


def test_same_patch_has_the_same_content_suffix_in_live_and_replay(tmp_path, monkeypatch):
    (live_patch,), _ = draft(monkeypatch, tmp_path, [F06_CORRECT])
    block_network(monkeypatch)
    diag = Diagnosis(causes=[Cause(1, SERVICE, None, "r", "e")], provider_mode="live")
    (replayed,) = get_provider("replay", cache_dir=tmp_path, env=ENV).draft_patches(diag, sources(), "F06", n=1)
    assert live_patch.candidate_id.replace("-live-", "-replay-") == replayed.candidate_id


def test_scripted_candidate_ids_are_unchanged():
    diag = Diagnosis(causes=[Cause(1, SERVICE, None, "r", "e")], provider_mode="rule")
    for p in get_provider("scripted").draft_patches(diag, {}, "F06", n=None):
        assert p.candidate_id == f"F06-scripted-{sha(p.diff)[:8]}"
        assert p.candidate_id_version is None and p.duplicate_of is None


def test_p01_integration_G6_check_patches_is_not_fooled_by_an_enclosing_git_repository(tmp_path, monkeypatch):
    """P01 integration (finding G6, provider side): with the temp dir inside a git work tree, an unisolated
    `git apply --check` silently skips 'diff --git' patches and exits 0, so a patch that cannot apply was reported
    as applies=True. check_patches now uses the sandbox's isolated git environment."""
    import subprocess as sp
    import tempfile
    outer = tmp_path / "outer_repo"
    (outer / "tmp").mkdir(parents=True)
    assert sp.run(["git", "init", "-q", str(outer)], capture_output=True).returncode == 0
    monkeypatch.setattr(tempfile, "tempdir", str(outer / "tmp"))
    good = providers.Patch("good", F06_CORRECT, "x", "scripted")
    bad_diff = F06_CORRECT.replace("return", "return_this_context_line_does_not_exist", 1)
    assert bad_diff != F06_CORRECT
    bad = providers.Patch("bad", bad_diff, "x", "scripted")
    providers.check_patches([good, bad], "F06")
    assert good.applies is True and good.apply_error is None
    assert bad.applies is False and bad.apply_error


@pytest.mark.parametrize("reply, why", [
    ('{"causes": [{"file": "\\ud800"}]}', "surrogate"), ('{"causes":' + "[" * 200_000, "nested too deeply"),
], ids=["half a surrogate pair", "deep nesting"])
def test_an_odd_reply_is_an_invalid_answer_not_the_end_of_the_run(tmp_path, monkeypatch, reply, why):
    bodies = fake_llm(monkeypatch, [reply])
    with pytest.raises(ProviderError, match=why):                          # before: UnicodeEncodeError, RecursionError
        get_provider("live", cache_dir=tmp_path, env=ENV).diagnose({"kind": "exception", "stack_trace": NPE_TRACE}, sources())
    assert len(bodies) == 3                                                # the bounded retries, like any invalid answer


def test_a_reply_that_itself_holds_half_a_surrogate_pair_is_refused(tmp_path, monkeypatch):
    bodies = fake_llm(monkeypatch, ['{"causes": "\ud800"}'])
    with pytest.raises(ProviderError):
        get_provider("live", cache_dir=tmp_path, env=ENV).diagnose({"kind": "exception", "stack_trace": NPE_TRACE}, sources())
    assert len(bodies) == 3


# ---------------------------------------------------------------- several diagnosis samples

@pytest.mark.parametrize("named, disagree", [([SERVICE, SERVICE, CONTROLLER], True), ([CONTROLLER, SERVICE, SERVICE], True),
                                             ([SERVICE, SERVICE, SERVICE], False)])
def test_every_diagnosis_sample_is_asked_for_and_a_different_file_is_a_disagreement(tmp_path, monkeypatch, named, disagree):
    replies = [json.dumps({"causes": [{"rank": 1, "file": file, "line": 40 + n, "reason": "r", "evidence": "e"}]})
               for n, file in enumerate(named)]
    bodies = fake_llm(monkeypatch, replies)
    settings = {"cache_dir": tmp_path, "env": ENV, "n_samples": 3, "sample_temperature": 0.9}
    live = get_provider("live", **settings).diagnose({"kind": "exception"}, sources())
    assert [body["temperature"] for body in bodies] == [0.2, 0.9, 0.9]
    assert live.samples == [{"sample": n, "file": file, "line": 40 + n} for n, file in enumerate(named)]
    assert live.samples_disagree is disagree and len(live.attempts) == 3
    assert [cause.file for cause in live.causes] == [named[0]]                          # the first sample is the diagnosis
    again = get_provider("replay", **settings).diagnose({"kind": "exception"}, sources())
    assert (again.samples, again.samples_disagree) == (live.samples, disagree) and len(bodies) == 3


def test_one_sample_says_nothing_about_agreement(tmp_path, monkeypatch):
    bodies = fake_llm(monkeypatch, [json.dumps({"causes": [{"rank": 1, "file": SERVICE, "line": 1, "reason": "r", "evidence": "e"}]})])
    assert get_provider("live", cache_dir=tmp_path, env=ENV).diagnose({"kind": "exception"}, sources()).samples_disagree is None
    assert len(bodies) == 1
