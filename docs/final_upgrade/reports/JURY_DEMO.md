---
marp: true
paginate: true
---

# AutoImmune

An Empirical Study of Validation-Gated Deployment Strategies for LLM-Generated Software Patches

Local engineering demonstration and retrospective pilot

---

## The decision problem

- A passing reproducer shows the observed failure was addressed under a specific check.
- Compilation, regression tests and static analysis add different forms of evidence.
- Candidate decisions, deployments and independently assessed correctness have different denominators.

---

## Demonstrated private workflow

1. Open the local Validation Operations page and sign in.
2. Register a pinned, operator-approved target.
3. Stage a diff by SHA-256 and queue a validation job.
4. Follow the committed event stream and inspect job status.

The browser verification demonstrated queueing and cancellation against live PostgreSQL and FastAPI. Use the staged screenshots when the private environment is unavailable.

---

## Validation and release limits

- The local worker executes fixed adapter commands with networking disabled.
- The historical F01 gate run passed V0–V3 in Docker.
- On 2026-12-14 the run verified the benchmark JAR and HTTP health. It did not execute a live release or rollback.
- On 2026-12-15, an authenticated API request reached the release worker and the existing lab adapter in Docker. One release was promoted, a slow candidate was rolled back in 5.3 s, and a killed worker's release was reconciled. On `a8a472a` the three cases were repeated with the lab container limits (rerun after database connect timeouts broke their setup in the full suite): release `813b68b4` was promoted, `76476a86` rolled back in 5.5 s and `6b807713` reconciled in 5.5 s. Approvals came from the test's reviewer credential, not from a person. This was a loopback lab only: no traffic canary and no production.

---

## RQ1 through RQ3

| Question | Retrospective observation |
|---|---|
| Policy and review | LLM B3 recorded 5 auto-apply decisions among 52 research units, with 2 unsafe among the 5 judged auto-applies |
| Risk estimation | The offline LLM cohort had 11 distinct judged patches |
| Validation cost | LLM V3 ran 7 times with 65.1 recorded seconds in total |

These observations come from the development pilot. See P13–P15 for eligibility and version information.

---

## Research readiness

- The analysis used 222 raw evidence rows from the preserved pilot.
- The current split has zero held-out faults.
- Independent reviewer records, confirmatory model experiments and an external replication are outstanding.

The publication draft is NOT_READY.
