import json

import pytest

from pipeline.artifacts import ArtifactStore
from tools.study_inputs import policy_bounds, prepare_reviews, split_readiness


def test_split_check_rejects_overlap_and_reports_empty_holdout(tmp_path):
    path = tmp_path / "split.json"
    path.write_text(json.dumps({"protocol": "v1", "development_faults": ["F01"], "held_out_test_faults": []}))
    assert split_readiness(path)["held_out_evaluation"] == "unavailable"
    path.write_text(json.dumps({"protocol": "v1", "development_faults": ["F01"], "held_out_test_faults": ["F01"]}))
    with pytest.raises(ValueError, match="overlapping"):
        split_readiness(path)


@pytest.mark.parametrize(("cluster", "source", "error"), [
    (" family-a ", "repo-c", "overlapping fault clusters"),
    ("family-c", " REPO-B ", "at least two distinct sources"),
    ("family-c", "repo-c", None),
])
def test_prospective_split_checks_cluster_leakage_and_source_count(tmp_path, cluster, source, error):
    path = tmp_path / "split.json"
    path.write_text(json.dumps({
        "protocol": "prospective", "development_faults": ["F01"], "held_out_test_faults": ["H01", "H02"],
        "fault_provenance": {
            "F01": {"cluster": "Family-A", "source": "repo-a", "revision": "rev-a"},
            "H01": {"cluster": "family-b", "source": "repo-b", "revision": "rev-b"},
            "H02": {"cluster": cluster, "source": source, "revision": "rev-c"},
        },
    }))
    if error:
        with pytest.raises(ValueError, match=error):
            split_readiness(path)
    else:
        assert split_readiness(path)["held_out_evaluation"] == "requires_verified_frozen_inputs"


def test_blind_packets_keep_identity_mapping_outside_reviewer_directories(tmp_path):
    store = ArtifactStore(tmp_path / "artifacts")
    digest = store.put(b"unified diff\n")
    source = tmp_path / "manifest.json"
    source.write_text(json.dumps([{"run_id": "live-provider-run", "candidate_id": "named-candidate",
                                  "behavior": "Preserve the documented invariant.", "patch_sha256": digest}]))
    out = tmp_path / "review"
    assert prepare_reviews(source, store, out) == 1
    mapping = json.loads((out / "coordinator/mapping.json").read_bytes())
    token = next(iter(mapping))
    for reviewer in ("reviewer-a", "reviewer-b"):
        assert (out / reviewer / f"{token}.diff").read_bytes() == b"unified diff\n"
        assert all("live-provider-run" not in item.read_text() for item in (out / reviewer).iterdir())
    with pytest.raises(FileExistsError):
        prepare_reviews(source, store, out)


def test_policy_bounds_keep_unknown_labels_and_zero_denominators(tmp_path):
    path = tmp_path / "policies.csv"
    path.write_text("cohort,policy,metric,k,n\n"
                    "llm,B0,auto_applied,0,6\nllm,B0,udr_unsafe_of_auto,0,0\n"
                    "llm,B3,auto_applied,4,6\nllm,B3,udr_unsafe_of_auto,1,2\n")
    b0, b3 = policy_bounds(path)
    assert b0["best_case"] is None and b0["worst_case"] is None
    assert b3["unadjudicated_auto_apply"] == 2
    assert (b3["best_case"], b3["worst_case"]) == (0.25, 0.75)
