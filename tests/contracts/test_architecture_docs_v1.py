"""Document checks for the P02 architecture docs (review items M2, C2, C6, C7, m11). Status: PROPOSED.

Previously these checks lived in scratch scripts outside the repository. They pin:
  * every relative Markdown link in docs/final_upgrade/architecture/** resolves;
  * Mermaid blocks balance `subgraph` / `end`;
  * no stale path (contracts/openapi.v1.yaml, tests/contract/) and no colliding issue id (bare KI-n, KA-n, K-n)
    remains outside the issue register;
  * 02 section 9 is exactly the rule index generated from contracts/v1/*.schema.json;
  * the fixture counts quoted in 02 section 8 and ADR-0014 are the real counts;
  * the 06 section 10.2 RBAC table agrees with each operation's x-autoimmune-roles in contracts/v1/openapi.yaml;
  * README.md indexes every P02 file.
Run tools/regenerate: `python -B tests/contracts/test_architecture_docs_v1.py --write` rewrites the generated index.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
ARCH = REPO / "docs" / "final_upgrade" / "architecture"
V1 = REPO / "contracts" / "v1"
DOCS = sorted(ARCH.rglob("*.md"))
REGISTER = ARCH / "KERNEL_ISSUES.md"
BEGIN = "<!-- BEGIN GENERATED RULE INDEX (tests/contracts/test_architecture_docs_v1.py regenerates and compares) -->"
END = "<!-- END GENERATED RULE INDEX -->"


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# ------------------------------------------------------------------------------------------------ links and Mermaid
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")


@pytest.mark.parametrize("doc", DOCS, ids=lambda p: p.relative_to(ARCH).as_posix())
def test_relative_links_resolve(doc):
    broken = []
    for target in LINK_RE.findall(text(doc)):
        if re.match(r"^[a-z]+:", target) or target.startswith("#"):
            continue
        path = target.split("#", 1)[0]
        if path and not (doc.parent / path).resolve().exists():
            broken.append(target)
    assert not broken, broken


@pytest.mark.parametrize("doc", DOCS, ids=lambda p: p.relative_to(ARCH).as_posix())
def test_mermaid_blocks_balance_subgraphs(doc):
    for block in re.findall(r"```mermaid\n(.*?)```", text(doc), re.S):
        lines = [l.strip() for l in block.splitlines()]
        opens = sum(l.split(" ", 1)[0] in ("subgraph", "alt", "opt", "loop", "par", "critical", "rect", "break")
                    for l in lines)
        assert opens == sum(l == "end" for l in lines), doc.name


# ------------------------------------------------------------------------------------------------ stale ids and paths
STALE = [r"contracts/openapi\.v1\.yaml", r"tests/contract/", r"(?<![A-Z-])KI-\d+\b", r"(?<![A-Z-])KA-\d\b",
         r"(?<![A-Z-])K-\d\b", r"(?<![A-Z-])OD-\d+\b"]


@pytest.mark.parametrize("doc", [d for d in DOCS if d != REGISTER] + [V1 / "openapi.yaml", V1 / "event_catalog.json",
                                                                     V1 / "adapter_capabilities.json", V1 / "sandbox_profiles.json"],
                         ids=lambda p: p.name)
def test_no_stale_paths_or_colliding_issue_ids(doc):
    """C6/C7: every issue id carries its list prefix (API-, ADP-, ADR-KI-, SEC-KI-, CAP-, OD-ADP-, OD-SEC-); the old
    ids survive only in KERNEL_ISSUES.md's 'was' column."""
    hits = sorted({m.group(0) for pat in STALE for m in re.finditer(pat, text(doc))})
    assert not hits, hits


# ------------------------------------------------------------------------------------------------ generated rule index
def rule_index_markdown() -> str:
    lines = []
    for path in sorted(V1.glob("*.schema.json")):
        doc = json.loads(text(path))
        entries = []

        def walk(node, ptr, entries=entries):
            if isinstance(node, dict):
                rules, invs = node.get("x-schema-rules", []), node.get("x-invariants", [])
                if rules or invs:
                    entries.append((ptr or "#", rules, invs))
                for k, v in node.items():
                    walk(v, f"{ptr}/{k}")
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, f"{ptr}/{i}")

        walk(doc, "")
        if not entries:
            continue
        lines.append(f"### {path.name}")
        lines.append("")
        for ptr, rules, invs in entries:
            lines.append(f"- `{ptr}`")
            lines += [f"  - rule: {r}" for r in rules]
            lines += [f"  - invariant: {i}" for i in invs]
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _with_index(doc_text: str) -> str:
    head, rest = doc_text.split(BEGIN, 1)
    _, tail = rest.split(END, 1)
    return head + BEGIN + "\n" + rule_index_markdown() + END + tail


def test_02_rule_index_is_generated_from_the_schemas():
    doc = text(ARCH / "02_domain_model.md")
    assert doc == _with_index(doc), "02 section 9 is stale: run this file with --write"


# ------------------------------------------------------------------------------------------------ fixture counts
def _counts() -> tuple[int, int]:
    fx = V1 / "fixtures" / "synthetic"
    return len(list(fx.glob("*.json"))), len(list((fx / "invalid").glob("*.json")))


@pytest.mark.parametrize("doc", ["02_domain_model.md", "adr/ADR-0014-contract-first-kernel-v1-and-schema-evolution.md", "README.md"])
def test_quoted_fixture_counts_are_real(doc):
    valid, invalid = _counts()
    found = re.findall(r"(\d+) valid and (\d+) invalid synthetic fixtures", text(ARCH / doc))
    assert found, f"{doc}: no fixture count statement"
    assert all((int(a), int(b)) == (valid, invalid) for a, b in found), (found, valid, invalid)
    assert not re.search(r"\b(43/43|113/113|562/562)\b", text(ARCH / doc)) or "superseded" in text(ARCH / doc)


# ------------------------------------------------------------------------------------------------ RBAC table (C2)
ROLE_COLUMNS = ["public", "viewer", "operator", "reviewer", "admin"]


def _rbac_rows() -> list[dict]:
    doc = text(ARCH / "06_trust_and_threat_model.md")
    section = doc.split("### 10.2 RBAC matrix", 1)[1].split("### 10.3", 1)[0]
    rows = [l for l in section.splitlines() if l.startswith("|")]
    header = [c.strip() for c in rows[0].strip("|").split("|")]
    out = []
    for line in rows[2:]:
        cells = [c.strip() for c in line.strip("|").split("|")]
        out.append(dict(zip(header, cells)))
    return out


def _operations() -> dict[str, dict]:
    doc = yaml.safe_load(text(V1 / "openapi.yaml"))
    return {op["operationId"]: op for item in doc["paths"].values() for m, op in item.items() if isinstance(op, dict) and "operationId" in op}


def test_rbac_table_matches_openapi_roles():
    """06 section 10.2 is generated from, and must agree with, openapi x-autoimmune-roles (the enforceable source)."""
    ops = _operations()
    rows = _rbac_rows()
    assert rows and "Operations" in rows[0]
    checked = 0
    for row in rows:
        names = re.findall(r"`([a-zA-Z]+)`", row["Operations"])
        for name in names:
            assert name in ops, f"unknown operation {name}"
            want = {r for r in ROLE_COLUMNS if row[r].startswith("yes")}
            got = set(ops[name]["x-autoimmune-roles"])
            assert got == want, (row["Action"], name, sorted(got), sorted(want))
            checked += 1
    assert checked >= 20, checked


# ------------------------------------------------------------------------------------------------ README index
def p02_files() -> list[str]:
    files = [p for p in V1.glob("*") if p.is_file()]
    files += [p for p in ARCH.rglob("*.md")]
    files += [p for p in (REPO / "tests" / "contracts").glob("*") if p.is_file() and p.suffix in (".py", ".json")]
    return sorted(p.relative_to(REPO).as_posix() for p in files)


def test_readme_indexes_every_p02_file():
    readme = text(ARCH / "README.md")
    missing = [f for f in p02_files() if f not in readme]
    assert not missing, missing
    for folder in ("contracts/v1/fixtures/synthetic/", "contracts/v1/fixtures/synthetic/invalid/", "contracts/v1/fixtures/legacy/"):
        assert folder in readme, folder


if __name__ == "__main__" and "--write" in sys.argv:
    target = ARCH / "02_domain_model.md"
    target.write_text(_with_index(text(target)), encoding="utf-8", newline="\n")
    print("rewrote", target)
