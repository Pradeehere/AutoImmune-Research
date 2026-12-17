# AutoImmune final upgrade — status tracker

Only the integration reviewer can promote a package to VERIFIED. An agent never marks its own work approved.
Owners are the proposals from `AutoImmune_Final_Upgrade_Prompts/00_READ_FIRST.md` until the team confirms them.
Reporting is consolidated per phase (owner instruction, 2026-11-19): each package links to its section of the phase report.

## 2026-12-14 implementation status

The superseding directive removed execution pauses. The original independent verification requirements still determine whether a prompt can be marked VERIFIED. [Execution state](EXECUTION_STATE.md) · [Master implementation report](reports/MASTER_IMPLEMENTATION_REPORT.md)

| Prompt | Status | Scope reviewed or implemented | Report |
|---|---|---|---|
| P00 | PARTIAL | Historical audit and protected evidence verification | [P00](reports/P00.md) |
| P01 | PARTIAL | Baseline fixes and evidence provenance regressions | [P01](reports/P01.md) |
| P02 | PARTIAL | Contract tests passed. Human freeze pending. | [P02](reports/P02.md) |
| P03 | PARTIAL | Local target onboarding | [P03](reports/P03.md) |
| P04 | PARTIAL | PostgreSQL and evidence | [P04](reports/P04.md) |
| P05 | PARTIAL | Durable queue and worker | [P05](reports/P05.md) |
| P06 | PARTIAL | Validation isolation | [P06](reports/P06.md) |
| P07 | PARTIAL | Incident correlation | [P07](reports/P07.md) |
| P08 | PARTIAL | Lab release controls | [P08](reports/P08.md) |
| P09 | PARTIAL | Conservative semantic selection | [P09](reports/P09.md) |
| P10 | PARTIAL | Literature and study readiness | [P10](reports/P10.md) |
| P11 | PARTIAL | External benchmark and live study | [P11](reports/P11.md) |
| P12 | PARTIAL | Blinded review | [P12](reports/P12.md) |
| P13 | PARTIAL | Paired policy outputs | [P13](reports/P13.md) |
| P14 | PARTIAL | Risk estimation | [P14](reports/P14.md) |
| P15 | PARTIAL | Validation cost | [P15](reports/P15.md) |
| P16 | PARTIAL | Private API | [P16](reports/P16.md) |
| P17 | PARTIAL | Browser operations | [P17](reports/P17.md) |
| P18 | PARTIAL | Local infrastructure | [P18](reports/P18.md) |
| P19 | PARTIAL | Research draft and reproduction | [P19](reports/P19.md) |

## 2026-12-15 continuation

All 20 prompts remain **PARTIAL**, and none is VERIFIED. This session made the following changes:

- connected authenticated release end to end: API, durable request, reviewer approval, release worker, the existing lab adapter, reconciliation and audit events;
- added adversarial runtime isolation tests and capped container swap at the memory limit (`gates-v3`);
- gave lab containers a swap cap, a PID limit, a capability drop and `no-new-privileges`;
- recorded why V0–V3 did not run when a baseline target test does not fail by assertion;
- fixed three release defects found in code review and a job heartbeat that stopped after one error;
- ran two concurrent projects (exits 0, 0), a worker killed during gating (exit 0), the live Python adapter validation (exit 0), a bounded API load check (exit 0, after an exit 0 and an exit 1 on earlier code) and the browser release walkthrough (exit 0) on `f9b0073`, which has the code of `a8a472a`, where the full Docker suite also passed as one command (39 of 39);
- added the console release workflow and reran the suites listed in the [verification evidence](evidence/FINAL_VERIFICATION.md#2026-12-15-final-verification), which also records what was not rerun.

Each report now ends with a per-criterion table (PASS, FAIL, NOT_RUN, BLOCKED). The following remain BLOCKED:

- evaluator separation from the host account;
- VM-backed isolation;
- held-out data;
- human reviews;
- the second-machine install by a person (the README steps passed on a fresh GitHub-hosted Windows machine on 2026-12-17, without Docker or a database).

[Execution state](EXECUTION_STATE.md) · [Release and isolation evidence](evidence/RELEASE_AND_ISOLATION_2026-12-15.md)

## 2026-12-17 final runs

All 20 prompts remain **PARTIAL**, and none is VERIFIED. On 2026-12-17 the final suites ran on `6df41ae` with a clean tree: non-Docker 2,250 passed, 1 skipped (exit 0), and the Docker suite as one command 39 passed, 2,251 deselected, exit 0. `6df41ae` adds:

- a worker loop that survives a PostgreSQL error: it logs it, waits 5 s doubling to at most 60 s, and claims again. The retry is logged but has no limit;
- the overfitting check (`overfit-v1`): a host check after V3 that flags a patch adding an equality test on a value the visible target test uses. It is recorded beside V0–V3 in `gates-v4` gate reports, is not a gate, and escalates instead of rejecting. Decision policy `decide-v3` requires it to pass for AUTO_APPLY;
- corrections to these reports after a check of their values against the raw logs.

Outstanding after the release, by owner decision of 2026-12-17: the overfitting check result is not yet in `evidence.jsonl`, the analysis tables, the snapshot, the dashboard or the console. Adding it will make `analyse.py --check` and `reproduce_research.py --check` stale until their outputs are regenerated. After the final runs, `5f55e5b` added assertions on the recorded `overfit` entry to the Docker scripted-candidate cases and corrected a stale test comment. Those 16 cases passed in Docker on that commit (exit 0, 816.82 s, run by another session; the log's commit header was written after the run), so their assertions held; the quiet log prints no per-case values. The assertions are that F06's overfitting candidate is flagged, that F01's and F04's overfitting candidates pass the check as partial fixes it cannot see, and that the check is `not_run` when V3 does not pass. The flag-to-ESCALATE decision is still tested only with a simulated Docker client.

Research CSVs: after the final runs, on owner instruction, the three `docs/research/*.csv` files were regenerated on `b8d77e1` with `python tools/reproduce_research.py` (the dashboard was written to a private file, so `results/` did not change), and `--check` then exited 0. They now count 52 AI-written units, not 53, and report nested-policy counts without a McNemar test. Criteria rescored: P14 #1 and P19 #2 from FAIL to BLOCKED, because what remains is independent or human reproduction; P13 #5 stays FAIL. Later the same day, on owner instruction, the 53-unit, oracle and McNemar claims in the `docs/research/` prose were corrected to the generated outputs and the two PDFs regenerated; the per-model LLM table and the "0 of 53 correct" claim were wrong, since the oracle labels 4 correct. Later still, on owner instruction and split across agents, the remaining claim text was re-checked and corrected in 33 documents, including the paper's deployment counts (21 deployed rows: 15 promoted, 3 rolled back in staged runs, 3 unknown; not 13 deployments and 2 rollbacks), and the PDFs regenerated. Then, on owner instruction, `results/risk/` and `results/cost/` were regenerated with the current tools (no estimate changed; the risk files now count 52 LLM units, not 53) and `docs/audit/acceptance.json` was updated to the current figures, with no status changed. Then, also on owner instruction, the UI exporter was fixed (`export-v4`: a run whose fault cannot be resolved gets no fault name instead of the word "unknown") and the committed UI snapshot `frontend/public/data/evidence_snapshot.json`, an older schema-1 export, was replaced by a current export. The console tests pass on it (95 of 95), and a second regeneration of risk, cost and the snapshot matched apart from generation timestamps. P13 #5 now passes; its claim text is checked by reading, not generated by a tool. The release gate on research output freshness is now PASS. After that commit, on owner instruction, both suites ran again on `68e4309` with a clean tree, the PostgreSQL test database and the Docker lab: non-Docker 2,251 passed and 1 skipped (exit 0; the 45 database tests that had been skipped passed, and the skip needs symbolic links), Docker 39 passed (exit 0). The hosted CI workflow had never run, because it started only on pull requests and by hand; a push trigger for `main` was added, and the first hosted run (`7156cb4`, GitHub Actions run 50015590797) passed every step; the per-test counts were not read, because GitHub serves job logs only to signed-in users. By owner decision the oracle labels stay in the tracked UI snapshot, with the policy text corrected (TESTS-TOOLING-22). Compose after `0002_release` passed all 15 checks on this machine on 2026-12-17 (`dc6eaf7`): configuration, migration to `0002_release`, row-level security enabled and forced on both release tables, a healthy API running as a non-root user, the web pages, and authenticated and unauthenticated requests through the proxy, then a clean teardown. The second hosted CI run (`dc6eaf7`) passed, and a live LLM smoke test with the owner's Ollama Cloud key (kept in the gitignored `.env`) reached the service, but `gpt-oss:120b` was refused with 402 Payment Required, so no live run existed at that point. Later that day, on owner instruction, the live provider was switched to Groq's free tier with the same model (`openai/gpt-oss-120b`): a smoke test passed, and three live runs (F01, F04, F06; code `77c9f37`) were written to a private data folder, labelled by the offline oracle in a private view, and published as a separate, descriptive post-freeze set in `post_freeze/2026-12-17_live_groq/`, outside every pilot table. F01 was correct and promoted. F04 was a misdiagnosis whose patch makes the health indicator always report UP: it passed V0–V3 and the overfitting check, was auto-applied and promoted, and the oracle labels it incorrect. F06 did not apply and was rejected at V0. Each response held one patch, under a patch prompt that asks for "between 1 and 3"; that wording comes from an unlogged change during the pilot (`56d0c5b`), now logged in protocol §9 and as PD-13. Then, on owner instruction, four criteria that had not run were run: a new prompt-injection test (P06 #6, PASS; it found and fixed a crash on an extra field in a diagnosis cause), a 600 s false-alarm watch of the healthy service under load (P07 #2, no incident, PASS), the worker's memory and CPU through a real validation and release (P05 #12, at most 47.2 MiB, PASS) and a reduced-motion walk of the operations view (P17 #4, PASS). Following the README word for word in a new virtual environment then failed at test collection, because `requirements.lock` lacks the platform packages; the install instruction now names `requirements-platform.txt`, and a new workflow runs those steps on a fresh GitHub-hosted Windows machine, where they passed (2,223 passed, 48 skipped). The full Docker suite then passed here: 41 passed (the earlier 39 and the 2 new prompt-injection tests) in 27 min 52 s, exit 0, started on `5cda5a3` with a clean tree (the two commits made meanwhile changed only documentation and the workflow). The one test that skips on this laptop, `test_artifact_store_refuses_a_symlinked_artifact` (this account cannot create symbolic links without Developer Mode), ran and passed on the fresh GitHub-hosted Windows machine (run 50111341875 on `91fd7bf`: 1 passed).

## Historical 2026-12-08 execution checkpoint

The current directive requires individual reports. The refreshed [P00](reports/P00.md) audit and [P01](reports/P01.md) repairs are **PARTIAL**, based on `e6ed346`, with independent sign-off unrecorded. The integration owner directed work on P01. P02–P19 are **BLOCKED for this execution** at the P01 review checkpoint. The table below preserves earlier Phase 1 assessments. No prompt was promoted to VERIFIED. See [execution state](EXECUTION_STATE.md) and [interim master report](reports/MASTER_IMPLEMENTATION_REPORT.md).

Statuses: NOT_STARTED / IN_PROGRESS / VERIFIED_CANDIDATE / PARTIAL / BLOCKED / FAILED / VERIFIED (reviewer only).

| ID | Owner (proposed) | Status | Base / merged commit | Report | Reviewer | Blockers | Approved date |
|---|---|---|---|---|---|---|---|
| P00 | All / integration lead | VERIFIED_CANDIDATE | base `dc56b50` (branch `upgrade/phase-01`, uncommitted) | [PHASE_01_REPORT.md § P00](reports/PHASE_01_REPORT.md#p00--baseline-forensic-audit); ledger [`evidence/phase_01/p00/defect_ledger.csv`](evidence/phase_01/p00/defect_ledger.csv) | — | none for the audit; 132 findings handed to P01/P11/P12 | — |
| P01 | Nehal | PARTIAL | base `dc56b50` (uncommitted) | [PHASE_01_REPORT.md § P01](reports/PHASE_01_REPORT.md#p01--fix-current-defects-before-expanding); per-finding status [`evidence/phase_01/p01/defect_status.md`](evidence/phase_01/p01/defect_status.md); cross-package review [`evidence/phase_01/p01/integration_review.md`](evidence/phase_01/p01/integration_review.md) | — | 99 of 132 findings fixed; 22 deferred to owner packages; 10 major review findings open (report D.5 and D.4); owner decisions 1–5 and 7 of report section G | — |
| P02 | All / integration lead | PARTIAL | base `dc56b50` (uncommitted) | [PHASE_01_REPORT.md § P02](reports/PHASE_01_REPORT.md#p02--architecture-contracts-and-safety-invariants); critics' findings [`evidence/phase_01/p02/critic_findings.md`](evidence/phase_01/p02/critic_findings.md) | — | drafted and revised, not re-attacked independently, not signed (`architecture/SIGNOFF.md`); scope decision and XP-1 open | — |
| P03 | Agni | NOT_STARTED | — | `reports/PHASE_02_REPORT.md` | — | P02 sign-off | — |
| P04 | Nehal | NOT_STARTED | — | `reports/PHASE_02_REPORT.md` | — | P02 sign-off | — |
| P05 | Nehal | NOT_STARTED | — | `reports/PHASE_02_REPORT.md` | — | P03, P04 | — |
| P06 | Agni | NOT_STARTED | — | `reports/PHASE_02_REPORT.md` | — | P02 sign-off | — |
| P07 | Agni | NOT_STARTED | — | `reports/PHASE_02_REPORT.md` | — | P03, P06 | — |
| P08 | Nehal | NOT_STARTED | — | `reports/PHASE_02_REPORT.md` | — | P03–P07 | — |
| P09 | Agni | NOT_STARTED | — | `reports/PHASE_02_REPORT.md` | — | P03, P06, P07 | — |
| P10 | Pradeep | NOT_STARTED | — | `reports/PHASE_03_REPORT.md` | — | — | — |
| P11 | Agni / research operator | NOT_STARTED | — | `reports/PHASE_03_REPORT.md` | — | P06, P07, P09, P10 | — |
| P12 | Human reviewers + Pradeep | NOT_STARTED | — | `reports/PHASE_03_REPORT.md` | — | real human reviewers required | — |
| P13 | Pradeep | NOT_STARTED | — | `reports/PHASE_03_REPORT.md` | — | P10–P12 | — |
| P14 | Nehal / research | NOT_STARTED | — | `reports/PHASE_03_REPORT.md` | — | P10–P12 | — |
| P15 | Agni / research | NOT_STARTED | — | `reports/PHASE_03_REPORT.md` | — | P10–P12 | — |
| P16 | Nehal | NOT_STARTED | — | `reports/PHASE_04_REPORT.md` | — | P04–P08 | — |
| P17 | Pradeep | NOT_STARTED | — | `reports/PHASE_04_REPORT.md` | — | P02, P16 | — |
| P18 | All | NOT_STARTED | — | `reports/PHASE_04_REPORT.md` | — | P03–P09, P16–P17 | — |
| P19 | All + guide | NOT_STARTED | — | `reports/PHASE_04_REPORT.md` | — | P12–P15, P18 | — |

## Phase log

| Phase | Packages | State | Report | Date |
|---|---|---|---|---|
| 1 | P00, P01, P02 | complete, **awaiting phase-level approval**; nothing committed or pushed; published results unchanged | [reports/PHASE_01_REPORT.md](reports/PHASE_01_REPORT.md) | 2026-11-19 |

The historical sign-off pause was superseded by the 2026-12-14 execution directive.
