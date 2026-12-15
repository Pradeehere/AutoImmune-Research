# Phase 3 — Research

**Status: PARTIAL.** Verified primary literature identifiers, added a split readiness check and private reviewer packet preparation, reproduced pilot policy/risk/cost outputs, and computed missing-label sensitivity bounds. Remediation regenerated the published analysis with the canonical command. The official freshness check and independent byte-for-byte reproduction passed.

On 2026-12-15 the official freshness check passed, a separate private regeneration by the agent matched all 15 `results/` outputs byte for byte, and the raw evidence and split checksums were unchanged. The one-click `tools/reproduce_research.py --check` exited 1. The three committed `docs/research/*.csv` files predate `reproduce-research-v2`: the current tool counts 52 AI-written units, not 53, and drops the McNemar test on nested policies. A private regeneration passed. Replacing the committed files is left to the research owner, as the [reproduction guide](../../research/REPRODUCIBILITY.md) now records. The claim ledger regenerated with 604 claims. No research threshold, split or raw evidence was changed.

The current split contains zero held-out faults, and genuine independent adjudication is outstanding. There were no new live provider runs or ablations. [P10](P10.md) · [P11](P11.md) · [P12](P12.md) · [P13](P13.md) · [P14](P14.md) · [P15](P15.md)
