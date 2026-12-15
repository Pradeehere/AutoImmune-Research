"""tools/evaluate_models.py (RESEARCH-TOOLS-12): no evaluator ground truth in the prompt, no "oracle" naming for the
regex heuristic, faulty sources in the prompt. Offline: the provider is a stub that only builds the real prompt."""
import json
from pathlib import Path

import pytest

from pipeline.providers import LLMProvider
from tools import evaluate_models as em

SYMPTOM = "SENTINEL-SYMPTOM returns 1000.00 instead of 900.00"
CATEGORY = "SENTINEL-CATEGORY"
DESCRIPTION = "SENTINEL-DESCRIPTION threshold changed"
SVC = "app/src/main/java/com/autoimmune/orders/OrderService.java"


def fake_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    main = repo / "app" / "src" / "main" / "java" / "com" / "autoimmune" / "orders"
    main.mkdir(parents=True)
    (main / "OrderService.java").write_text("class OrderService { boolean d(int t) { return t >= 1000; } }\n",
                                            encoding="utf-8")
    (main / "OrderController.java").write_text("class OrderController {}\n", encoding="utf-8")
    (repo / "app" / "src" / "main" / "resources").mkdir(parents=True)
    (repo / "app" / "src" / "main" / "resources" / "application.properties").write_text("a=b\n", encoding="utf-8")
    fault = repo / "faults" / "F06"
    fault.mkdir(parents=True)
    (fault / "fault.json").write_text(json.dumps({
        "id": "F06", "category": CATEGORY, "description": DESCRIPTION, "expected_symptom": SYMPTOM,
        "diagnosed_file": SVC}), encoding="utf-8")
    (fault / "inject.diff").write_text(
        f"--- a/{SVC}\n+++ b/{SVC}\n@@ -1 +1 @@\n"
        "-class OrderService { boolean d(int t) { return t >= 1000; } }\n"
        "+class OrderService { boolean d(int t) { return t > 1000; } }\n", encoding="utf-8")
    return repo


class CapturingProvider(LLMProvider):
    seen: list = []

    def __init__(self, mode, repo=None, env=None, **kw):
        super().__init__(mode, repo=repo, env=env, cache_dir=Path(repo) / "no-cache")

    def diagnose(self, incident, source_files):
        CapturingProvider.seen.append({"incident": incident, "sources": source_files,
                                       "messages": self.diagnosis_messages(incident, source_files)})
        raise RuntimeError("offline test: no model call")


@pytest.fixture
def run(tmp_path, monkeypatch):
    CapturingProvider.seen = []
    monkeypatch.setattr(em, "LLMProvider", CapturingProvider)
    repo = fake_repo(tmp_path)
    out = tmp_path / "out" / "eval.jsonl"
    records = em.run_model_eval(["stub-model"], ["F06"], out, repo=repo)
    return records, out, CapturingProvider.seen


def test_prompt_carries_no_evaluator_ground_truth(run):
    records, out, seen = run
    assert len(seen) == 1
    prompt = json.dumps(seen[0]["messages"])
    for secret in (SYMPTOM, CATEGORY, DESCRIPTION, "SENTINEL", "F06"):
        assert secret not in prompt, secret


def test_prompt_shows_the_faulty_build_and_all_production_files(run):
    _, _, seen = run
    sources = seen[0]["sources"]
    assert "return t > 1000" in sources[SVC]           # inject.diff applied: the fault is in the code shown
    assert "app/src/main/resources/application.properties" in sources
    assert not [p for p in sources if "/test/" in p or p.startswith("faults/")]


def test_records_name_the_regex_check_a_heuristic_never_oracle(run):
    records, out, _ = run
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert rows == records and len(rows) == 1
    for key in rows[0]:
        assert "oracle" not in key, key
    assert rows[0]["security_heuristic"] in ("not_evaluated", "probe_match", "no_probe_match")
    assert rows[0]["harness_version"] == em.HARNESS_VERSION
    assert rows[0]["research_grade"] is False


def test_docstring_says_it_is_not_a_research_grade_evaluation():
    doc = em.__doc__.lower()
    assert "not a research-grade evaluation" in doc
    assert "independent oracle evaluation" not in doc


def test_existing_output_is_never_deleted(tmp_path):
    out = tmp_path / "eval.jsonl"
    out.write_text('{"keep": true}\n', encoding="utf-8")
    assert em.main(["--output", str(out), "--models", "m", "--faults", "F06"]) == 2
    assert out.read_text(encoding="utf-8") == '{"keep": true}\n'
