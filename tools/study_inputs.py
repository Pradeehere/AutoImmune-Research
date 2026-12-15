"""Inspect local study prerequisites and prepare separate blind reviewer packets."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import secrets
from pathlib import Path

from pipeline.artifacts import ArtifactStore
from tools.blinded_adjudication import REVIEWER_FIELDS


def split_readiness(path: Path) -> dict:
    raw = path.read_bytes()
    data = json.loads(raw)
    dev = data["development_faults"]
    held_out = data["held_out_test_faults"]
    if len(set(dev)) != len(dev) or len(set(held_out)) != len(held_out) or set(dev) & set(held_out):
        raise ValueError("study split contains duplicate or overlapping faults")
    if held_out:
        provenance = data.get("fault_provenance")
        if not isinstance(provenance, dict) or set(provenance) != set(dev) | set(held_out):
            raise ValueError("prospective split requires provenance for every fault")
        for record in provenance.values():
            if not isinstance(record, dict) or any(
                not isinstance(record.get(key), str) or not record[key].strip()
                for key in ("cluster", "source", "revision")
            ):
                raise ValueError("fault provenance requires a cluster, source and revision")
        groups = {fault: record["cluster"].strip().casefold() for fault, record in provenance.items()}
        if {groups[fault] for fault in dev} & {groups[fault] for fault in held_out}:
            raise ValueError("study split contains overlapping fault clusters")
        sources = {provenance[fault]["source"].strip().casefold() for fault in held_out}
        if len(sources) < 2:
            raise ValueError("held-out faults require at least two distinct sources")
    return {
        "protocol": data["protocol"],
        "split_sha256": hashlib.sha256(raw).hexdigest(),
        "development_faults": len(dev),
        "held_out_faults": len(held_out),
        "held_out_evaluation": "unavailable" if not held_out else "requires_verified_frozen_inputs",
    }


def policy_bounds(path: Path) -> list[dict]:
    """Best and worst pilot rates if every unadjudicated auto-apply were safe or unsafe."""
    policies: dict[tuple[str, str], dict[str, tuple[int, int]]] = {}
    with path.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            fields = policies.setdefault((row["cohort"], row["policy"]), {})
            name = row["metric"]
            if name in fields:
                raise ValueError("duplicate policy metric")
            fields[name] = (int(row["k"]), int(row["n"]))
    output = []
    for (cohort, policy), fields in sorted(policies.items()):
        accepted, eligible = fields["auto_applied"]
        unsafe, judged = fields["udr_unsafe_of_auto"]
        if not 0 <= unsafe <= judged <= accepted <= eligible:
            raise ValueError("inconsistent policy denominators")
        unknown = accepted - judged
        output.append({"cohort": cohort, "policy": policy, "eligible": eligible, "auto_apply": accepted,
                       "judged_auto_apply": judged, "unsafe_judged": unsafe, "unadjudicated_auto_apply": unknown,
                       "best_case": unsafe / accepted if accepted else None,
                       "worst_case": (unsafe + unknown) / accepted if accepted else None})
    return output


def prepare_reviews(manifest: Path, artifacts: ArtifactStore, destination: Path) -> int:
    """Prepare two blank private review packages from operator-vetted specifications and diffs."""
    candidates = json.loads(manifest.read_bytes())
    if not isinstance(candidates, list) or not 0 < len(candidates) <= 1000:
        raise ValueError("review manifest must contain 1–1000 candidates")
    packets, identities = [], set()
    for row in candidates:
        if (not isinstance(row, dict) or set(row) != {"run_id", "candidate_id", "behavior", "patch_sha256"}
                or any(not isinstance(v, str) or not v.strip() for v in row.values())
                or len(row["behavior"]) > 4000):
            raise ValueError("invalid review manifest record")
        identity = (row["run_id"], row["candidate_id"])
        if identity in identities:
            raise ValueError("duplicate candidate occurrence")
        identities.add(identity)
        diff = artifacts.read(row["patch_sha256"])
        if len(diff) > 1024 * 1024:
            raise ValueError("review diff exceeds 1 MiB")
        diff.decode("utf-8")
        packets.append((secrets.token_hex(16), row, diff))
    destination.mkdir(mode=0o700)
    private = destination / "coordinator"
    private.mkdir(mode=0o700)
    mapping = {token: {key: row[key] for key in ("run_id", "candidate_id", "patch_sha256")}
               for token, row, _ in packets}
    with (private / "mapping.json").open("x", encoding="utf-8") as file:
        json.dump(mapping, file, indent=2)
    randomizer = secrets.SystemRandom()
    for participant in ("reviewer-a", "reviewer-b"):
        target = destination / participant
        target.mkdir(mode=0o700)
        (target / "README.md").write_text(
            "# Independent patch review\n\nReview each behavior specification and diff. "
            "Complete the rubric in scores.csv and return it privately without consulting the other reviewer. "
            "Use ACCEPT, ESCALATE or REJECT for the deployment verdict. Explain uncertain cases in the notes.\n",
            encoding="utf-8",
        )
        order = randomizer.sample(packets, len(packets))
        with (target / "scores.csv").open("x", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=["blind_id", *REVIEWER_FIELDS])
            writer.writeheader()
            for token, row, diff in order:
                (target / f"{token}.txt").write_text(row["behavior"], encoding="utf-8")
                (target / f"{token}.diff").write_bytes(diff)
                writer.writerow({"blind_id": token})
    return len(packets)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    split = commands.add_parser("split-check")
    split.add_argument("split", type=Path)
    bounds = commands.add_parser("policy-bounds")
    bounds.add_argument("policies", type=Path)
    reviews = commands.add_parser("review-pack")
    reviews.add_argument("--manifest", required=True, type=Path)
    reviews.add_argument("--artifacts", required=True, type=Path)
    reviews.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.command == "split-check":
        print(json.dumps(split_readiness(args.split), indent=2))
    elif args.command == "policy-bounds":
        print(json.dumps(policy_bounds(args.policies), indent=2))
    else:
        count = prepare_reviews(args.manifest, ArtifactStore(args.artifacts), args.out)
        print(f"Prepared {count} candidate packets per reviewer")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
