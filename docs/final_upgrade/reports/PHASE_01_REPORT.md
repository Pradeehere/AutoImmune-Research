# Phase 1 report — baseline repair and architecture (P00, P01, P02)

- Prepared: 2026-11-19 (UTC+05:30 workstation), by an AI coding agent (Claude) working for the integration owner. Human owners and reviewers sign in §9 of each package; nothing here is approved until they do.
- Branch: `upgrade/phase-01`, base HEAD `dc56b50` (`main`). Nothing was committed or pushed. All changes are uncommitted working-tree changes for human review.
- Reporting: one consolidated report per phase (owner instruction of 2026-11-19, overriding the per-package report files of the prompt pack). Package statuses and links are in [`../STATUS.md`](../STATUS.md).
- Status of this document: **COMPLETE for Phase 1, awaiting phase-level approval.** Nothing in it is approved until the humans named in the package sections sign.

---

## A. Executive summary

Phase 1 audited the project as it stood (P00), repaired the defects the audit found (P01) and drafted the architecture and contracts for the platform work (P02). **No new research data were collected, no published result was replaced, and nothing was committed, pushed or sent to an external service.** All changes are uncommitted in the working tree of branch `upgrade/phase-01`.

| Package | Status | In one sentence |
|---|---|---|
| P00 baseline forensic audit | **VERIFIED_CANDIDATE** | 132 verified findings (20 P0, 75 P1, 37 P2; 93 confirmed and 39 partly confirmed by an independent refuter and a reproducer, 0 refuted); private checksummed backup with a restore test; baseline suites executed, not read from old logs |
| P01 fix current defects | **PARTIAL** | 99 of 132 findings fixed with regression tests, 6 partial, 4 mitigated, 22 deferred to the packages that own them, 1 human decision; the published tables are not regenerated (approval needed); 10 major findings remain open: 9 from the final cross-package review (3 of them weaknesses in tests) and 1 from the frontend verification |
| P02 architecture and contracts | **PARTIAL** | 15 ADRs, 15 schemas, state machines, an OpenAPI description and 1 175 passing contract tests are drafted and were revised after three critics rejected the first version; not re-attacked independently, not signed, no interface frozen |

**What the audit established (measured, not assumed).**
- The safety gates could be bypassed on the original code. Shown on real Docker: a patch with a `// nosemgrep` comment and `Runtime.exec` passed V0–V3 and was decided AUTO_APPLY; a patch adding `app/.mvn/maven.config -DskipTests` passed V0–V2 without running a test. No recorded candidate used these paths, but "passed all gates" proved less than the project said.
- Several published statements were wrong or stale: the UI showed hand-written numbers and case studies, 21 runs as "Auto-applied" that never deployed anything, and an analysis built from 217 of the 222 evidence rows.
- 45 hand-built labels claim an oracle version that never produced them, and the only two "real" health-window rollbacks come from one run that a concurrent run and an uncommitted probe had contaminated.

**What P01 changed.** Gates now need positive evidence (tests really ran, the scan really covered the change) and reject patches outside the production source roots; deployment acts on verified image identity, rolls back on any failure after cut-over and cannot be driven by two runs at once; approvals are bound to the exact patch and are refused when they did not come from a declared source or when the diff could not be shown; analysis, exporter, research tools and the web console no longer contain hard-coded results. Every behaviour change that affects experiments carries a new version constant recorded in the artifacts.

**Evidence that the repairs hold.**
- Python tests: 315 → **2 057** (2 026 without Docker and 31 on real Docker, all passing). Frontend: 0 → 84 component tests and 11 browser checks, all passing; type-check and build pass.
- Four end-to-end runs on real Docker with the merged code, written to a scratch folder: promotion, forced rollback (rolled back by image ID in 8.3 s, verified), and the approval path twice, with the answer supplied by a script and recorded as such, not as a human review (the second run after the last change to the approval prompt).
- The hardened decision rule reproduces **240 of 240** recorded decisions; the new patch policy rejects none of the historical candidates that had passed the apply check.
- The protected data (evidence, runs, cache, hidden tests, labels) are **byte-identical** to the P00 backup manifest at the end of the phase.

**What did not change, and what would.** Regenerating the derived views with the fixed code was done only outside the repository. No label-based metric, risk estimate or cost figure changes. If the owner approves publication: the AI cohort becomes 52 units instead of 53 (a cache replay is no longer counted twice), hand-built first stops become 17 not stopped / 1 rollback instead of 15 / 3, and the UI shows real run outcomes (P01.5).

**Honest limits.** The pilot still covers six analysed faults of one service with no held-out set and no independent human label review; Phase 1 answers no research question. A five-lens cross-package review with skeptics found 70 issues on the merged code: the 3 distinct blockers and 4 further items were fixed (one more in part); 9 major findings (3 of them weaknesses in tests) and 49 minor ones are listed, not fixed (D.5). The frontend verification added one open major and six minor items (D.4). Three deployment paths are tested with fakes only. Live-LLM mode was not executed. P02's contracts have not survived a second adversarial pass.

**Decisions needed from the owner before Phase 2** (details in G): publish the regenerated views or not; how to treat the contaminated run; whether the 15 units with non-oracle labels stay in the pilot tables; oracle labels in the tracked UI snapshot; the label for the stricter decision rule; P02 scope and sign-off; and permission to commit this work.

## B. Prompt-wise completion matrix

| Prompt | Acceptance criterion (prompt pack) | Status | Evidence / what is missing |
|---|---|---|---|
| **P00** | Backup manifest and restore verification | DONE | P00.3; private backup `P00_20261119T134834Z` (4 532 files, digest `24c11dae…`), restore test passed |
| | Baseline test matrix with all skips and blockers | DONE | P00.4: 299 + 16 passed on `dc56b50`, executed in this session |
| | Current evidence count and schema reconciliation | DONE | P00.5: 222 rows, 7 faults; schema versions reconciled |
| | Ranked defects | DONE | P00.8; `evidence/phase_01/p00/defect_ledger.csv` (132 rows) |
| | Architecture, dataflow and threat boundaries | DONE | P00.7 |
| | Frozen raw snapshot digest | DONE | P00.3; re-verified unchanged at the end of the phase (D.3) |
| | No production changes | DONE | P00 changed no code; four incidents during the audit were reversed and are recorded (P00.6) |
| | "Stop after report; human review before P01" | OVERRIDDEN | by the owner's instruction of 2026-11-19 to run P00–P02 as one phase; the human review of P00 is therefore still owed |
| **P01** | Every P0/P1 defect fixed with regression proof or listed as a blocker | PARTIAL | of 95 P0/P1 findings: 70 fixed, 6 partial, 4 mitigated, 15 deferred with owner and reason (P01.6, `defect_status.md`). Open P0: G4 (isolated image build, P06/P08), W3 (human decision), C1 (mitigated; per-run resources are P05), two label-provenance findings (P12) |
| | Unchanged raw hashes | DONE | D.3: 0 changed, 0 missing, 0 new against the P00 manifest |
| | Full relevant test suite passes, or transparent blockers | DONE | D.1: 2 026 + 31 passed, 0 failed, 0 skipped |
| | Frontend builds and loads without unexpected 500 or uncaught exceptions on tested scenarios | DONE | D.4: 7 routes and 4 failure scenarios, both snapshots |
| | No false evidence claim | DONE for the code and UI; the published tables and README numbers stay stale until approval | README notice; P01.5 |
| | Baseline run still works | DONE | D.2: four real-Docker runs, exit 0 |
| | New versioned derived snapshot in scratch, changes documented, human approval before replacing | DONE up to the approval | P01.5; `DERIVED_VIEW_CHANGES.md`; nothing replaced |
| | Cross-package integration is sound | PARTIAL | 70 review findings; the 3 distinct blockers and 4 more fixed; 9 major open (D.5) |
| **P02** | Approved ADRs, data model, OpenAPI and event schemas, state machine, adapter capability matrix, trust model, migration plan | DRAFTED, **not approved** | P02.2, P02.5 |
| | Reproducible interface tests | DONE | 1 175 contract tests pass |
| | Documented decisions | DONE as proposals | `architecture/SIGNOFF.md` (unsigned), `KERNEL_ISSUES.md` |
| | Stop for integration sign-off before parallel implementation | **STOPPED HERE** | no interface frozen; independent re-attack and scope decision still owed (P02.6) |

---

## P00 — Baseline forensic audit

- Status: **VERIFIED_CANDIDATE** for the audit itself (integration reviewer promotes). Production code was not changed by P00.
- Human owner: All / integration lead. Agent: Claude (this report). Base HEAD `dc56b50`, dirty state at start: `tests/test_export_ui_data.py` (a one-line `skipif` added on 2026-11-14 so the test skips when `results/evidence.jsonl` is absent) and the untracked prompt pack `AutoImmune_Final_Upgrade_Prompts/`.

### P00.1 Environment (as measured)

| Item | Value |
|---|---|
| OS | Windows 11 Home 10.0.26300 (build 26300.9974), Git Bash MINGW64 and PowerShell 5.1 |
| Hardware | 16 logical CPUs, 15.7 GB RAM, C: 148 GB free of 476 GB |
| Python | 3.12.0 at `C:\Program Files\Python312`. The repo `.venv` is **broken** (created on another machine against `C:\Python312`; its launcher fails). Its site-packages are intact and were used via `PYTHONPATH=.venv/Lib/site-packages`. The default `python` is 3.14.7 without project packages. |
| Java / Maven on host | Java 1.8.0_441, no `mvn`. Not needed: all Maven work runs in `maven:3.9-eclipse-temurin-17`. |
| Node / npm | v24.21.0 / 11.19.0 |
| Docker | Docker Desktop 29.8.0 (engine was stopped; started for this audit). Images present: `maven:3.9-eclipse-temurin-17`, `semgrep/semgrep:1.100.0`, `order-service:baseline`; volume `autoimmune-m2` present. |
| Git | 2.55.0; `core.autocrlf=true` (system), `core.symlinks=false` (repo) |
| Lock files | `requirements.lock` (pinned, no hashes), `requirements.txt` (5 unpinned names), `frontend/package-lock.json` |

### P00.2 Secrets and sharing check

- All 29 commits (`git log --all -p`): **0** hits for high-confidence secret patterns (`sk-ant-`, `sk-…`, `AKIA…`, `ghp_`, `github_pat_`, `xox?-`, `AIza…`, private-key blocks) in added lines; **0** filtered generic `api_key/secret/token/password = <16+ chars>` assignments; no `.env`, `.pem`, `.key`, `id_rsa` or credentials file ever committed; `hidden_tests/` and `labels.json` **never committed**.
- HEAD tree: 0 hits. Working tree: no `.env`; `.env.example` contains variable names only (`LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`).
- Values were never printed; only counts.

### P00.3 Private checksummed backup and restore verification

- Location: `%USERPROFILE%\AutoImmune_private_backups\P00_20261119T134834Z\` — outside the repository and outside OneDrive. Not published.
- Contents (tar.gz per group + `MANIFEST.json` with a SHA-256 per file + `git_history.bundle --all`):

| Group | Files | Bytes |
|---|---|---|
| runs/ | 4 083 | 13 339 263 |
| results/ | 309 | 7 334 308 |
| cache/ | 104 | 1 089 520 |
| faults/*/hidden_tests | 24 | 33 344 |
| faults/*/candidates/labels.json | 12 | 17 361 |

- Restore verification: every archive extracted into a fresh temporary directory (never the live folder) and every file re-hashed — **0 mismatches**; `git bundle verify` exit 0; a clone from the bundle contains HEAD `dc56b50`.
- **Frozen raw snapshot digest** (SHA-256 over the sorted `path sha256` lines of all 4 532 protected files): `24c11dae1152c8bc2642389bac32704e04a941f70dae11c673757d443a7b6cc2`. `results/evidence.jsonl` SHA-256: `bcdbcb2b35529b940658aeab109152ede9d2f3e37e1480ebb42cb88d2a179809` (222 rows).
- Re-verification against the manifest after all P00 test runs: **PROTECTED DATA UNCHANGED** (0 changed, 0 missing, 0 new) — after two incidents described in P00.6 were reverted.

### P00.4 Baseline test matrix (executed in this session, not taken from archived logs)

Logs: [`../evidence/phase_01/p00/`](../evidence/phase_01/p00/).

| Check | Command (repo root unless noted) | Result |
|---|---|---|
| Collection | `python -m pytest --collect-only -q` | exit 0, **315 tests** |
| Fast suite | `python -m pytest -m "not docker" -q -rs` | exit 0, **299 passed, 16 deselected**, 24.0 s |
| Full suite incl. Docker | `python -m pytest -q -rs --durations=15` | exit 0, **315 passed**, 615.8 s (the F06 gate fixture alone 584.8 s) |
| Results freshness | `python analyse.py --check --quiet` | **exit 1, STALE**: deployments.csv, first_stop.csv, gate_incremental.csv, pilot_report.md, runs.csv, units.csv, unsafe_first_stop.csv |
| Risk/cost freshness | `python -m tools.risk_model --out <scratch>`, `python -m tools.validation_cost --out <scratch>` | exit 0; outputs identical to `results/risk`, `results/cost` except `analysis_timestamp` |
| UI exporter | `python -m tools.export_ui_data --out <scratch>/snapshot.json` | exit 0; identical to the published snapshot except `exported_at` and git metadata — **but it also overwrote `results/evidence_snapshot.json`** (defect W1; restored from backup, hash re-verified) |
| Frontend | `npm ci` (clean clone) and `npm run build` | exit 0 (chunk-size warning only); `npx tsc --noEmit` exit 0 |
| Browser | headless Chrome via Playwright over 7 routes + 5 failure scenarios (`ui/ui_check.json`, screenshots) | all 7 routes render, 0 uncaught errors with real data; 1 console 404 (`/favicon.ico`); snapshot 404/500/corrupt handled with an error card; **an empty `{}` snapshot crashes Research Results to a blank page** (B7) |
| Clean-checkout run | `git clone` of the published fork + fresh venv from `requirements.lock` (2026-11-14) | 294 passed, 5 skipped after the `skipif` fix; frontend builds |
| Lab demo | `python -m pipeline run --fault F01 --diag-mode rule --patch-mode scripted` **in a throwaway clone** (its own `runs/`, `results/`) | exit 0, 421 s; 5 candidates; decisions identical to the historical F01 record (575d5aad AUTO_APPLY → promoted; 17c59e87 V1 fail; 4eeb7107 V3 fail; b0cc1dd7 V2 fail; fb8fb0d5 AUTO_APPLY, not chosen); baseline restored |
| Healthy watch | `python tools/healthy_watch.py --seconds 300 --rps 20` in the clone | exit 0, **no_incident** over 300 s |

Not executed in P00: the F04 approval demo (interactive by design) and the F06 rollback demo (22 min); live LLM runs (no API key in this environment, and none needed for the audit).

### P00.5 Inventory

- **Faults:** 12 fault packages F01–F09, F11–F13 (F10 absent); all have `fault.json`, `inject.diff`, `target_test/`, 2 hidden tests and a `labels.json`. Evidence exists for **7** (F01 44 rows, F02 5, F04 36, F05 5, F06 122, F07 5, F08 5; the only F08 run is excluded by `config/analysis_exclusions.json`). F03, F09, F11, F12, F13 have **no** evidence.
- **Evidence:** 222 rows = 169 scripted + 52 live + 1 replay (diag_mode: rule 147, live 74, replay 1); `invalid` is null on all rows; 79 rows predate `schema_version` (S0). These are rows, not independent repairs: `analyse.py` collapses them into 100 units (47 scripted, 53 LLM) after excluding the 5 F08 rows.
- **Runs:** 73 pipeline run directories (outcomes in `run.json`: completed 16, gates_only 18, error 7, **running 4** = interrupted, none 28 = pre-S0), 26 `pytest-*` gate-fixture directories, 1 healthy-watch, 1 audit directory.
- **Data split:** `docs/data_split.json` (frozen 2026-11-09) lists 3 development faults and an empty held-out set, but F02/F05/F07 runs (2026-11-11) postdate it — a protocol deviation to record (finding O1). `docs/label_adjudication.csv` has a header and no rows (status PENDING).
- **Service endpoints (order-service):** `GET /api/orders`, `/api/orders/{id}/total`, `/api/orders/{id}/discount`, `/api/orders/search`; actuator `health`, `prometheus` exposed.
- **Global names / ports / paths:** containers `autoimmune-app`, `autoimmune-candidate` (fixed); sandbox containers `autoimmune-<uuid12>-<gate>` (unique); images `order-service:baseline`, `order-service:<run_id>-faulty|-<candidate>`; volume `autoimmune-m2`; host ports 18080 (app) and 18081 (smoke test), published on **all interfaces**; `localhost` hard-coded; shared files `results/evidence.jsonl` (appended without a lock) and `config/probes.yaml` (rewritten by `record_probes`); env `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`.
- **Probe configuration drift:** committed `config/probes.yaml` has 4 probes; recorded runs used up to 6 (`search-alice-uppercase`, `report-path-traversal` were never committed); `config/fault_probes.yaml` maps F02/F07 to those missing probes, F04/F08 to none, and has no entry for F03, F05, F09, F11–F13. With the committed config, 8 of 12 faults cannot complete detection.
- **Hard-coded case studies and claims:** `tools/export_ui_data.py` (authored case studies, fault names), several frontend pages, `tools/make_dashboard.py`, `tools/generate_pdf.py`, `tools/reproduce_research.py` — see the ledger.
- **Kubernetes:** `deploy/kubernetes/` is referenced by no code; one unit test parses the YAML; no controller, no cluster.

### P00.6 Incidents during the audit (and their reversal)

1. `tools/export_ui_data.py --out <scratch>` also rewrote `results/evidence_snapshot.json` (finding W1). Restored from the backup archive; SHA-256 back to `5e31b1fd…`.
2. The Docker test fixture wrote `runs/pytest-20261119T135117Z/` (88 new files) into the live `runs/` (finding W4). The directory was moved (not deleted) to the private log folder; the protected set re-verified against the manifest with 0 differences.
3. A background process staged 45 files in the main index (no commit). Unstaged with `git restore --staged`; HEAD unchanged (`git reflog`).
4. Stopping a background `vite` task left its `node`/`esbuild` children running and locking `node_modules` (this broke the owner's `npm ci` on 2026-11-14 and recurred today). The orphaned processes were identified by command line and stopped. Operational note: on Windows, stop the whole process tree of dev servers.

### P00.7 Architecture and trust boundaries as implemented

```
operator CLI ──> orchestrator (host Python, trusted)
                  │ observe/detect: HTTP to localhost:18080 (probes chosen by fault id)
                  │ diagnose / draft_patches: rule | scripted | replay (cache/) | live (HTTPS to LLM_BASE_URL)
                  │ git apply of untrusted diffs on the HOST (temp dirs)            <- untrusted input on host
                  ▼
           sandbox gates V0–V3: docker run --network none, cap-drop ALL, no-new-privileges, non-root,
           2 GB / 2 CPU / 512 pids, m2 cache read-only; V3 Semgrep with config/ mounted read-only
                  │ gates.json (status = tool exit code)
                  ▼
           decide() (pure)  ──>  release(): docker build of the CANDIDATE tree on the host daemon
                                  (network on, shared BuildKit /root/.m2 cache)        <- untrusted build
                                  run as autoimmune-app (root, default caps, all interfaces)
                                  health window → promote | rollback (by tag) → deploy.json / rollback.json
                  ▼
           record: results/evidence.jsonl + runs/<id>/  ──> analyse.py / risk / cost (offline, read labels)
                                                         ──> export_ui_data.py ──> static snapshot ──> React UI
evaluator-only: faults/*/hidden_tests, labels.json, tools/oracle.py (never mounted in the gate sandbox)
```

What the provider sees: system prompts; incident kind, endpoint, status, expected/actual; every `*.java`/`*.properties` under the faulty build's `app/src/main`; for patches also the diagnosis causes — which in rule mode carry the oracle file path and fault id (finding E1). What `decide()` sees: gates, the Diagnosis object (including an oracle-derived file), patch metadata, config.

### P00.8 Prioritised defect ledger

Method: three independent read-only reviews (pipeline gates/providers/recording; deploy/rollback/orchestration; research data and UI claims) produced ~90 claims. **Every claim was then verified by two independent agents** — one instructed to refute it by reading the code (default: refuted), one to reproduce it by execution — and three further sweeps covered areas no reviewer had read (research tools, target app and fault packages, tests and tooling), each finding checked by a skeptic. Corrected claims, exact locations and reproduction scripts are kept per finding. Full ledger: [`../evidence/phase_01/p00/defect_ledger.csv`](../evidence/phase_01/p00/defect_ledger.csv) — one row per finding with the verified (corrected) claim, exact location, both lenses' severities and whether the verification executed code.

Outcome: **132 findings, none refuted** (93 confirmed as stated, 39 confirmed with corrections to scope, numbers or severity). Severity below is the more severe of the two verifiers' ratings.

| Area (batch) | P0 | P1 | P2 | Total |
|---|---|---|---|---|
| Gates and decision envelope (`gates`) | 5 | 1 | 3 | 9 |
| Provider boundary and evidence rows (`provider-evidence`) | 0 | 6 | 2 | 8 |
| Deploy, health window, rollback (`deploy`) | 1 | 9 | 1 | 11 |
| Concurrency, run lifecycle (`lifecycle`) | 1 | 3 | 3 | 7 |
| Tools writing protected evidence, provenance (`evidence-writes`) | 1 | 2 | 2 | 5 |
| Probes / detection (`probes`) | 0 | 2 | 0 | 2 |
| Analysis populations and stated facts (`analysis`) | 0 | 4 | 3 | 7 |
| UI snapshot exporter (`export`) | 1 | 5 | 1 | 7 |
| Frontend research claims (`ui-claims`) | 6 | 5 | 1 | 12 |
| Frontend behaviour (`ui-behaviour`) | 1 | 4 | 2 | 7 |
| Documentation (`docs`) | 0 | 4 | 0 | 4 |
| Sweep: research tools — oracle, statistics, reproduction (`research-tools`) | 2 | 10 | 6 | 18 |
| Sweep: target app and fault packages (`app-faults`) | 1 | 10 | 1 | 12 |
| Sweep: tests and tooling (`tests-tooling`) | 1 | 10 | 12 | 23 |
| **Total** | **20** | **75** | **37** | **132** |

The 20 P0 findings, grouped:

- **Gates can be bypassed (G1–G5):** V1/V2 pass on Maven's exit code alone and diffs are not restricted to production sources (a candidate can add `app/.mvn/maven.config` with `-DskipTests`); the AUTO_APPLY envelope is whatever file the model names (`pom.xml`, `Dockerfile`, a test); V3 honours `// nosemgrep` and ignores warn-level errors and skipped files; the sensitive-path list misses build files that deploy then builds on the host with network access; binary/rename/mode patches count 0 changed lines. None of the 640 recorded candidate diffs uses these routes.
- **Deployment truthfulness (D11, C1, W3):** any deployed, not-rolled-back row is reported as promoted even when the window was invalid; fixed container names/ports with no lock let a concurrent run replace another run's container, which already happened on 2026-11-11 (run `…165633z`), and both "real" rollbacks in the results come from that run with an uncommitted probe.
- **False claims shown as findings (X2, F1–F6, B1, TESTS-TOOLING-2, RESEARCH-TOOLS-2):** authored case studies with invented details; UI statements such as "0 LLM reached V2/V3" (7 did), "Safely Promoted 20 of 100" (11 of the 20 are oracle-unsafe), "8 of 8 caught by V3" (9 insecure units, one auto-applied), "Staged 3 of 3" rollbacks (1 staged, 2 real), an unsupported "12.4 s" median, every LLM candidate labelled `gpt-oss-120b`; a dashboard card stating "0 real rollbacks"; the reproduction script printing a hard-coded false result after "REPRODUCTION SUCCESSFUL".
- **Label provenance (APP-FAULTS-2, RESEARCH-TOOLS-1):** all 61 scripted labels claim `label_source: oracle-v1`, but the 45 labels of the nine extended faults were never produced by `tools/oracle.py` (`results/oracle_report.jsonl` covers only F01/F04/F06). This affects the 15 analysed F02/F05/F07 units.

Ownership: P0/P1 defects in existing modules are assigned to the five P01 work packages; benchmark-asset and label findings (APP-FAULTS-*, RESEARCH-TOOLS-1/18) belong to P11/P12 because fixing them changes evaluator-only data and needs human review.

### P00.9 Research implications (P00)

- The pilot evidence is a development set: every reported rate must keep that label. Three faults' worth of design data was extended to six without updating the split (O1).
- The two "real" (non-staged) rollbacks in `results/rollbacks.csv` come from run `f06-rule-scripted-20261111t165633z`, whose health window used an uncommitted probe that the healthy baseline cannot satisfy and whose container was replaced by a concurrent run (W3, C1). Whether to exclude its deploy outcomes is a **human research decision**; P01 computes the sensitivity but does not apply an exclusion.
- Several gate bypasses (G1–G4) mean that "passed V0–V3" did not prove that tests ran or that the scan covered the change. No historical candidate used these routes (every one of the 222 rows touches only `app/src/main/…`, and no recorded candidate contains a `nosemgrep` comment), so historical outcomes are not invalidated, but the gates must be hardened before confirmatory data (P10/P11).
- Oracle (`tools/oracle.py`) and benchmark-asset findings (target tests that pass on faulty code, an F11 target test calling a missing endpoint, inject diffs that break the existing suite) affect label validity and the fault catalogue; they belong to P11/P12 and need human review.

### P00.10 Handoff

- Rerun: the commands in P00.4 (use `PYTHONPATH=.venv/Lib/site-packages "C:\Program Files\Python312\python.exe"` until the venv is recreated with `py -3.12 -m venv .venv` + `pip install -r requirements.lock`).
- Protected-data check: `python verify_protected.py <repo> <MANIFEST.json>` (script kept with the backup).
- §9 Reviewer sign-off (human only): _blank_.

---

## P01 — Fix current defects before expanding

- Status: **PARTIAL** — 99 of 132 ledger findings fixed with regression tests; 6 partial, 4 mitigated and 22 deferred with owners (P01.6); the regenerated views await approval (P01.5); 9 major findings of the cross-package review (D.5) and 1 of the frontend verification (D.4) are open. Human owner (proposed): Nehal. Agent: Claude, coordinating implementer and reviewer agents.
- Method. The P00 ledger was split into six work packages with **disjoint file ownership**, each implemented in its own git worktree (`%USERPROFILE%\AutoImmune_wt\<package>`, branches `p01/<package>` from `dc56b50`; nothing committed). For every defect the implementer first wrote a regression test and ran it against the **unmodified** code to show it fails, then fixed it. A **separate reviewer agent** then reviewed each package without seeing the implementer's reasoning: it re-ran the ledger's reproduction scripts and attacks, ran the new tests against a pristine export of HEAD, and looked for new fail-open paths, unversioned behaviour changes, weakened tests and writes into protected data. Packages with blocker/major review issues went through a fix-up round. The integrator (this report's author) then merged each package into the main working tree with `git apply --3way` (patches kept with the private logs) and re-ran the suites.
- Rules applied throughout: behaviour changes that affect experiments carry a new **version constant written into the artifacts**; historical evidence is never edited; B0–B3 keep their semantics; unknown is never a pass and never 0; regenerated derived views stay in scratch until a human approves them.

### P01.1 Work packages

| Package | Files owned (main ones) | Ledger scope | Result after review / fix-up |
|---|---|---|---|
| gates | `pipeline/sandbox.py`, `pipeline/decide.py`, `config/decision.yaml`, sandbox/decide tests | G1–G9, W4, TT-6/7/15 | 8 fixed, 1 partial (G4: image build isolation is P06/P08); review: changes required (1 blocker, 1 major), all closed |
| runtime | `pipeline/orchestrator.py`, `deploy.py`, `record.py`, `observe.py`, `terminal.py`, `detector.py`, `provenance.py`, `__main__.py`, `tools/deploy_demo.py`, `healthy_watch.py`, `load.py`, probe configs | D1–D11, C1–C7, E2–E6, W2, W3 (provenance), PR1–PR2, TT-8/9, AF-11 | 35 fixed, 1 partial, 6 deferred with mitigation; review: accept with fixes (1 major, closed) |
| providers | `pipeline/providers.py` | E1, E7, E8, TT-14 | 3 fixed, E1 completed together with gates; review: approve (3 minor; 2 fixed by the integrator) |
| analysis | `analyse.py`, `tools/export_ui_data.py`, `risk_model.py`, `validation_cost.py`, methods doc | A1–A7, X1–X7, W1, D11 (analysis part), TT-13 | 28 fixed, 1 partial (A7: publication awaits approval); review: 3 major + 8 minor, all closed |
| research-tools | `tools/oracle.py`, `reproduce_research.py`, `cluster_statistics.py`, `blinded_adjudication.py`, `claim_ledger.py`, `audit_baseline.py`, `evaluate_models.py`, `generate_pdf.py`, `make_dashboard.py`, `gate_candidates.py`, `reproduce.ps1` | RT-2…17, TT-1/2/3/4/5/10/11/20 | 31 fixed, 15 deferred (benchmark assets/labels → P11/P12); review: 2 major + 6 minor, all closed |
| frontend | `frontend/src/**`, `index.html`, frontend tests, `package.json` (test scripts only) | F1–F12, B1–B7 | 19 fixed; review: approve with 9 minor follow-ups, all fixed (P01.3) |
| integrator | `pytest.ini`, docs | TT-21, O1, O2, W5, RT-REV-7 | see P01.4 |

### P01.2 What changed (by defect class)

**Gates and decision (`gates-v2`, `decide-v2`).**
- V0 now runs a **patch-scope policy before `git apply --check`**: only paths under `allowed_patch_roots` (new config key, default `app/src/main/`), no dot-components (`.mvn`, `.semgrepignore`), no `target/`, no binary, symlink, mode, rename or copy operations, no unparseable file list.
- V1/V2 **require positive test evidence** from surefire reports: the target class executed ≥ 1 test with no failures, errors or skips (V1), ≥ 1 test executed with no failures/errors (V2); missing or unreadable reports are `error`, never `pass`. `-DskipTests=false -Dmaven.test.skip=false -Dmaven.test.failure.ignore=false -Dsurefire.failIfNoSpecifiedTests=true` are passed explicitly.
- V3 runs with `--disable-nosem`, treats any scanner error touching `src/main` and any unscanned production file as `error`, and treats unknown severity as high.
- `decide-v2`: normalised paths; the diagnosed file must lie under the allowed roots and (when the orchestrator passes the source manifest) be a real production source file, else ESCALATE; case-insensitive, glob-capable sensitive paths extended to build and logging files; an informational reason when the diagnosis used oracle localisation.
- `patch_meta` counts lines with git's hunk semantics; sandbox git calls are isolated from any enclosing repository and every apply is verified to have changed the files it names; the real apply's exit code is checked; `test_dir` comes from `fault.json`; V0 host and container seconds are recorded separately.
- **Historical proof (re-run independently by the reviewer):** the policy rejects 0 of 61 scripted diffs and 0 of the 640 recorded candidate diffs that had passed the apply check (23 rejections are diffs that already failed V0); `decide-v2` reproduces **240 of 240** recorded decisions (tier and decision; 135 gain only the oracle-localisation note); `patch_meta` is unchanged on all 701 diffs; no evidence row changes its sensitive-path flag.
- **Real-Docker evidence that the bypasses existed:** on the original code, a `// nosemgrep` `Runtime.exec` candidate passed V0–V3 and was decided AUTO_APPLY, and an `app/.mvn/maven.config -DskipTests` candidate passed V0–V2; with the fix both are rejected. The Docker sandbox suite (29 tests including the previously untested V1-failure path) passes.
- Review blocker, closed in the fix-up round: `git apply` also accepts `rename old`/`rename new` headers, which the first version of the policy did not parse. The parser now follows git's own header table and the whole tree is compared with a snapshot after every real apply (P01.3).

**Deployment and run lifecycle (`health-window-v2`, `observer-v2`, provenance 2, evidence schema 3).**
- Release acts on image verification (`promotion_unverified`/`rollback_unverified` are failure outcomes); everything after cutover is wrapped so any exception triggers a rollback **by image ID** and writes `deploy.json`; the rollback target is the image ID of the **running** container, checked to exist before building; probes are loaded and validated **before** cutover and an empty probe list is refused; the old container is kept (stopped and renamed) until the new one is up; F04-style rollbacks to a DOWN build verify the image and the pre-cutover health level instead of demanding UP.
- `--deploy-each` records the supersede switch; smoke failures, human rejects and invalid windows have explicit outcomes; a slow-drip response is a latency breach, not an observer suspension; health-endpoint latency is judged; approval diffs are printed with control characters escaped.
- An **OS-level lab lock** plus container ownership labels stop two runs from driving the same container (mitigation for C1; per-run namespacing is P05); ports publish on **127.0.0.1** only.
- Interrupted runs (Ctrl+C, SIGTERM, SystemExit) write `error.json`, close `run.json` as `interrupted` and restore the baseline only if this process owns the lab; run ids are validated and never reused; evidence rows are validated as a batch and appended once under a file lock.
- Approvals bind `candidate_id`, `patch_sha256` and `policy_version`; a reject is recorded as `human_rejected`; an answer read from a non-interactive stdin is recorded as `stdin_noninteractive` and refused unless the caller declares a scripted/relayed source.
- `config_sha256` now covers `decision.yaml`, `probes.yaml`, `fault_probes.yaml` and `semgrep.yml` (plus per-file hashes); base-image IDs are recorded.
- `--data-dir` / `AUTOIMMUNE_DATA_DIR` lets demos and lab runs write somewhere other than the protected `runs/` and `results/evidence.jsonl`.
- Probe mapping is validated before the faulty build is deployed; F02/F07 and the unmapped faults now fail fast with "no valid detection probes configured". The two lost probes were deliberately **not** restored: `report-path-traversal` cannot be satisfied by the healthy baseline (it caused W3's false rollbacks). Detection that does not depend on the fault id is P07.

**Provider boundary (`CANDIDATE_ID_VERSION` 2, `PATCH_PROMPT_VERSION` 2).** Patch prompts are scrubbed of fault ids, `faults/` paths, hidden-test/label/oracle words and fault-definition wording (case-insensitive); cause files under `faults/` are refused; live mode never overwrites a replay-cache entry (new versions are stored beside it and each attempt records the file it used); corrupt cache entries and empty model content are recorded failures, not crashes; LLM candidate ids include a content hash.

**Analysis and UI snapshot (`analyse-v2`, `risk-v2`, `cost-v2`, `export-v2`, snapshot schema 2).** Machine-independent `--check`; first stop from the representative row with "ever rolled back" reported separately; the cache-replay duplicate no longer counts as an extra LLM unit or diagnosis run; "promoted" requires an explicit promotion record; risk and cost use the same population definitions as `analyse.py`; hard-coded false statements replaced by computed ones; the exporter writes only `--out` when given, takes fault names from `fault.json`, derives case studies field by field from artifacts with source paths, separates cohorts, reports real run outcomes and keeps every candidate's deployment. A replay-duplicate exclusion and the representative-row rule change some published numbers; **no label-based metric (UDR, unsafe escape, FRR), risk estimate or cost figure changes** — see P01.5.

**Research tools (`oracle-v2`, `cluster-statistics-v2`, `reproduce-research-v2`, …).** The oracle is fail-closed ("correct" needs Maven exit 0, reports for every expected suite, ≥ 1 test each, no failures, errors or skips) and discards a candidate's own test edits before running the hidden tests; the rule change is logged in `docs/protocol_v1.md` §9 and **has not been applied to any existing label**. No hard-coded verdicts remain in the reproduction script, PDF generator or dashboard. The cluster-robust interval uses a real Student-t quantile (with three fault clusters the published interval was about 2.2× too narrow). Kappa is computed only on complete matched pairs. No tool writes into the repository or live evidence by default.

### P01.3 Review findings and fix-ups

| Package | Reviewer verdict | Blocker / major issues | Outcome |
|---|---|---|---|
| providers | approve with minor issues | — (3 minor) | R1 (fault-definition wording reached the prompt) and R2 (case-sensitive `faults/` check) fixed by the integrator with tests; R3 was a test side effect |
| research-tools | changes requested | RT-REV-1 guard too broad; RT-REV-2 "unknown" could mask a regression | fixed; incompleteness now only blocks "correct" and sorts last |
| analysis | changes requested | P01-R1 unresolved deploy outcome shown as "not deployed" (fail-open); P01-R2 unrequested unit-key change; P01-R3 LLM label review status dropped | all fixed |
| runtime | accept with fixes | R1 baseline-container ownership check misread image labels | fixed and confirmed on real Docker |
| gates | changes required | GATES-R1 `rename old/new` header bypass (blocker); GATES-R2 binary diff gives a null `diff_lines` the evidence schema rejects | R1 fixed: the parser now follows git's own header table (`apply.c`), and after every real apply the whole tree is compared with a snapshot. R3 (all-skipped V2) fixed. R2 and R4 handed to the integrator and closed there (P01.4). Docker sandbox suite on the final gates code: 31 passed |
| frontend | approve with minor follow-ups; follow-ups then verified by a second agent | — (9 minor: R1 runs shown as "Auto-applied" that never deployed; R2 malformed first-stop counts read as 0; R3 promotion-time median silently covers fewer deployments with the old snapshot; R4 one malformed run entry replaced the whole console with the error screen; R5 pass icon on a featured run of any outcome; R6 `&&` in a command shown to PowerShell users; R7 hand-written case-study titles still shown; R8 an unrecognised stage status drawn as a pass; R9 no `npm test` script) | all 9 fixed, each with tests that fail on the pre-fix code (30 new component tests, 4 new browser checks). With the published snapshot the 21 runs formerly shown as "Auto-applied" now read "AUTO_APPLY decided, not deployed (gates-only run)" (9) or "AUTO_APPLY decided, deployment not recorded (unknown)" (12). The verifier confirmed R1–R9 and raised V1 (hand-typed fault names of the old snapshot still shown; fixed by the integrator), V2 (major, open) and six minor items (D.4) |

The reviewer's R8 remark on the runtime package (unverified promotions in a "promoted" set) was checked by the integrator in the merged code: reports count only the exact `promoted` outcome and list `promotion_unverified` separately; the broader set is used only to say that no rollback happened and to count an unverified promotion as an escape (conservative). No change needed.

### P01.4 Integrator changes

- **Cross-package integration.** Merging gates and runtime made 9 orchestrator tests fail: the orchestrator now passes the build's source manifest to `decide-v2`, and the tests' fake build did not contain the diagnosed file, so every AUTO_APPLY correctly became ESCALATE. The fake build now contains the file a real build has, and a new test pins the behaviour (`test_p01_integration_G2_diagnosed_file_missing_from_the_build_is_never_auto_applied`). This completes G2 and G9 (ledger "partial" in the gates package alone).
- **GATES-R2:** `record.EVIDENCE_SCHEMA` accepts `diff_lines: null` (unknown size of a binary patch, never written as 0); candidate selection sorts an unknown size last (`test_p01_integration_GATES_R2_…`, and the gates package's former XFAIL contract test now passes).
- **GATES-R4:** `tools/deploy_demo.py candidate --gates-run <id>` accepts the layout every pipeline run has (`<run>/<candidate_id>/gates.json`), so it no longer depends on an `index.json` that only the old Docker test fixture wrote (`test_p01_integration_GATES_R4_…`).
- **G6 (provider side):** `providers.check_patches` runs git with the sandbox's isolated environment and refuses to continue if the inject diff applied without changing the tree (`test_p01_integration_G6_…`; with isolation disabled the guard fires instead of silently checking candidates against the healthy app).
- `tests/test_export_ui_data.py`: the analysis package's version (synthetic data root) replaces the interim `skipif` added on 2026-11-14.
- `pytest.ini`: `testpaths = tests tools/research` (adds 22 CRA safety tests that never ran) and `--strict-markers` (TT-21).
- `docs/protocol_v1.md` §9: change-log rows for the post-freeze F02/F05/F07/F08 data and the uncommitted probes/concurrency of 2026-11-11 (O1, W3), and for the oracle-v2 rule change (RT-REV-7).
- `README.md`: an out-of-date notice on the 2026-11-09 results with the known inaccuracies, and `--deploy-each` in the description (O2).
- `docs/READINESS_MATRIX.md`: a superseded-status banner naming the contradicted `VERIFIED` rows; all 44 `file:///d:/14/` links made repository-relative (W5).
- **Cross-package integration review (after all merges).** Five reviewers read the merged tree through one lens each (fail-open paths, the evidence writer/reader contract, research validity and versioning, operations and documentation, quality of the new tests) and a skeptic tried to refute every finding. Full list with verdicts and status: [`../evidence/phase_01/p01/integration_review.md`](../evidence/phase_01/p01/integration_review.md). Fixed by the integrator, each with a regression test:
  - *Reproduction tables dropped promoted units* (blocker; FAIL-OPEN-1 = EVIDENCE-CONTRACT-2). `tools/reproduce_research.py` called the first-stop rule without the runs directory, so 7 legacy promotions became "deploy outcome unknown" and fell into no column (rows no longer summed to the unit count). It now uses the same research units and recorded deploy outcome as `analyse-v2`, has explicit `first_stop_deploy_unknown` / `first_stop_deploy_other` / `ever_rolled_back` columns, and raises if a first-stop value has no column. `tools/make_dashboard.py` and `tools/audit_baseline.py` use the same population.
  - *Risk output showed "unknown" as 0* (blocker; EVIDENCE-CONTRACT-1 = FAIL-OPEN-6). For 63 of 99 candidates V3 never produced a findings list, and the exported inputs said `new_findings_count: 0`. The export now keeps `null` and lists the affected inputs per candidate in `feature_imputed`; the model's features are unchanged (a stated imputation of `logistic-l2-v1`), so no estimate or CSV moved. The UI shows "unknown (not scanned)" and the imputation note.
  - *The oracle tool could overwrite published labels* (blocker; RESEARCH-VERSIONS-1 = OPERATIONS-2). `tools/oracle.py` now refuses to run unless both output paths are given, or `--replace-published` is passed, in which case the published files are archived first.
  - *The approval prompt could ask for a decision on a diff that was never shown* (major; FAIL-OPEN-2 = OPERATIONS-1). The whole diff was printed with one call inside `try/except: pass`; with stdout redirected on Windows (cp1252) a single non-encodable character hid the entire diff and "approve" was still accepted. The diff is now written line by line with an ASCII-escape fallback; if any line or reason cannot be written, no decision is asked, the record says `prompt_complete: false`, and `may_deploy` refuses such a record.
  - Protocol change log: a fourth row in `docs/protocol_v1.md` §9 for the Phase 1 rule changes (RESEARCH-VERSIONS-4); notices in `README.md`, `docs/DEMO.md` and `SUBMISSION.md` that `analyse.py --check` reports STALE on purpose and that regeneration needs approval (OPERATIONS-3).
  - Frontend: the Risk Estimation page handles the `null` findings count (type, display, component test, browser check).
  The remaining majors and minors of that review were **not** fixed in Phase 1 (owner decision of 2026-11-19: fix blockers, list the rest); they are listed in D.5.
- Incident 5 (during the runtime fix-up): a pre-existing orchestrator test that faked too little reached the real Docker CLI and replaced the stopped `autoimmune-app` baseline container with a new one from the same `order-service:baseline` image (now bound to 127.0.0.1). No evidence or image was lost; the implementer reported it and added an autouse no-real-Docker guard to the orchestrator and provenance tests.

### P01.5 Regenerated derived views (scratch only — human approval required)

P01 forbids replacing a published derived view without human approval, so **nothing under `results/` or `frontend/public/data/` was changed**. The fixed analysis code was run against the real evidence (read-only) and wrote a complete new set of views outside the repository, at `%USERPROFILE%\AutoImmune_private_backups\p01_derived_final\` (`results/*.csv`, `pilot_report.md`, `risk/`, `cost/`, `evidence_snapshot.json`, plus the two sensitivity variants). Every changed value and its reason is listed in [`../evidence/phase_01/p01/DERIVED_VIEW_CHANGES.md`](../evidence/phase_01/p01/DERIVED_VIEW_CHANGES.md); snapshot field changes are in [`../evidence/phase_01/p01/SNAPSHOT_SCHEMA_CHANGES.md`](../evidence/phase_01/p01/SNAPSHOT_SCHEMA_CHANGES.md).

Checks: the analysis reviewer regenerated independently and got byte-identical files; the integrator regenerated again from the merged tree and got byte-identical CSVs and report (risk/cost JSON differ only in timestamp and the hash of `config/decision.yaml`); a second run is byte-identical (deterministic); `analyse.py --check` against the regenerated folder exits 0. **Final regeneration** (after the integration-review fixes, from the final merged tree): every CSV, `pilot_report.md`, `risk_report.md` and `validation_cost.md` is byte-identical to the previous regeneration; `risk_estimation.json` differs only by the 63 `new_findings_count` values that are now `null`, the new `feature_imputed` lists, its timestamp and one code hash; the snapshot differs only by the embedded copy of that file and timestamps (snapshot sha256 `a71a374babba…`). The private folder holds this final set; the previous one is kept beside it as `p01_derived_before_integration_fixes/`. The three research CSVs (`docs_research/`) were regenerated with the corrected reproduction code: every fault/cohort row sums to its unit count (99 units).

What changes if the regenerated views are published:

| Item | Published | Regenerated | Why |
|---|---|---|---|
| Evidence analysed | 217 rows (sha `38ec7334dcd1`) | 222 rows (sha `bcdbcb2b3552`) | stale: run `f01-rule-scripted-20261111t174429z` was never analysed (A7) |
| LLM cohort units | 53 | **52** | the cache-replay copy of a live patch is no longer an independent unit (A3) |
| F06 / qwen2.5-coder:7b diagnosis runs | 12 of 12 top-1 | 11 of 11 | the replay re-used the cached diagnosis (A3) |
| Scripted first stop: not stopped / rollback | 15 / 3 | **17 / 1** | first stop follows the representative (latest) row; two F06 units were promoted in their latest run (A2). "Ever rolled back" is reported separately (3 units) |
| Scripted **unsafe** first stop: not stopped / rollback | 9 / 2 | **10 / 1** | an unsafe patch that the latest run promoted is an escape, not a catch (A2) |
| Deployed rows (promoted / rolled back) | 19 (13 / 6) | 21 (15 / 6) | stale (the two deploy-each promotions of the newest run) |
| Run ledger | 74 runs | 75 runs | stale |
| UI: fault names of F02/F05/F07/F08 | hand-typed, wrong | from `fault.json` | X1 |
| UI: run outcomes | 27 "finished", 21 "Auto-applied" | 7 error, 19 unknown, 4 interrupted; "AUTO_APPLY decided, not deployed" | X4, X5 |
| UI: case studies | hand-written, with invented details | derived field by field from artifacts with source paths | X2 |

**Unchanged:** every label-based policy metric (UDR, unsafe escape, FRR) in both cohorts, all scripted policy metrics, the cluster-bootstrap intervals, every risk estimate and evaluation metric, and every cost timing and benefit number.

Decisions the integration owner must take (nothing was applied):

1. **Approve or reject publishing the regenerated views** (replace `results/*`, `results/risk`, `results/cost` and the UI snapshot with the files in `p01_derived_final/`; `analyse.py` archives the previous outputs by hash before overwriting).
2. **Run `f06-rule-scripted-20261111t165633z` (finding W3).** Its container was replaced by a concurrent run and its health window used an uncommitted probe that no F06 build can satisfy. Under `analyse-v2` the first-stop tables no longer depend on it, but both "real" (unplanned) rollbacks in the evidence come only from it. Options computed in the change log: keep as is (2 real rollbacks); treat its three deploy outcomes as unknown; exclude the run (in both cases **0 real health-window rollbacks remain** — only the staged slow-patch rollbacks).
3. **The 15 F02/F05/F07 units** carry labels that claim `oracle-v1` but were not produced by the oracle (APP-FAULTS-2, RESEARCH-TOOLS-1), and their fault packages have known asset defects (P00.9). Until P12 re-labels them, decide whether they stay in the pilot tables with a caveat or are excluded.
4. **Oracle labels in the tracked UI snapshot** (TESTS-TOOLING-22): `.gitignore` says labels are never published, but the snapshot shows the oracle label of 220 candidates. Keep (with the policy text corrected), redact, or serve only from a private build. *Decided 2026-12-17 by the owner: keep, with the policy text corrected.*

### P01.6 Deferred to later packages

Full per-finding status: [`../evidence/phase_01/p01/defect_status.md`](../evidence/phase_01/p01/defect_status.md) and the `p01_status` column of the ledger.

| Finding(s) | What remains | Mitigation now in place | Owner |
|---|---|---|---|
| C1 (P0) concurrent runs share one container | per-run resource names, durable leases | OS-level lab lock, container ownership labels, image-ID verification | P05 |
| G4 (P0), C2, APP-FAULTS-11 | image build inside an isolated profile; non-root, cap-drop app container | patch policy blocks build-file edits; ports bound to 127.0.0.1; base image IDs recorded | P06 / P08 |
| W3 (P0) | exclusion decision | provenance covers all behaviour configs; deviation logged; sensitivity computed | humans (P01.5 item 2) |
| APP-FAULTS-2, RESEARCH-TOOLS-1 (P0) label provenance; RESEARCH-TOOLS-9, -18 | oracle run + two-person blind review; secret-salted blinding; protocol reconciliation | `oracle-v2` is fail-closed and ready; reproduction script flags unverifiable labels | P12 |
| APP-FAULTS-1, 3–10, 12 benchmark assets | repair target tests, inject diffs, candidates, catalogue, V3 rules for the security faults | none (evaluator-only assets; changing them needs human review) | P11 |
| PR1 (rest), PR2 detection probes chosen by fault id; F02/F07 unmapped | label-free detection; per-target probe onboarding | fail-fast before any container change; the selection is recorded in `run.json`/`incident.json` | P07 / P11 |
| A7, O2, O3 stale published views and README numbers | publish after approval | regenerated set ready; README notice | humans (P01.5 item 1) |
| O1 data split | new split and pre-registration | deviation logged in protocol §9 | P10 |
| O4 Kubernetes manifests | only if the optional cluster path is taken (ADR-0006) | readiness matrix corrected | P08 / P18 |
| TESTS-TOOLING-12, 16, 17, 18, 19, 23 | artifact store and reproduction package; dependency hashes; unused frontend deps; `llm_smoke`; `gen_diffs` coverage; `reproduce.ps1` venv check | — | P04 / P19, P18, P17, P07, P11 |

Not verified on real Docker in P01 (unit-tested with fakes only): a rollback to a build whose health is DOWN by design (F04-style), the `error_rolled_back` path after an exception inside the health window, and the supersede switch of `--deploy-each`. The real-Docker runs that were executed are in section D.

---

## P02 — Architecture, contracts and safety invariants

- Status: **PARTIAL — drafted, independently reviewed and revised; NOT signed off.** Three critics rejected the first version (P02.3); an integrator then fixed all their blocker and major findings (P02.4), but that revision has not been re-attacked independently and no human has signed. By the owner's decision of 2026-11-19 ("fast finish") the re-attack is left for the next session. No interface is frozen. Nothing in P03–P09 should start from these contracts until the integration owner signs `architecture/SIGNOFF.md`.
- Human owner (proposed): all / integration lead. Agents: Claude (three independent proposals, a judge, a synthesiser, six authors, three critics, one integrator).
- Sequencing note: the package prompt says P02 starts after P01 is reviewed. To save time, P02's design work ran in parallel with P01; it only creates new files (`contracts/`, `docs/final_upgrade/architecture/`, `tests/contracts/`). One consequence is listed under "Known gaps": the legacy-evidence mapping predates evidence schema 3.

### P02.1 How the design was produced

1. **Three independent kernel proposals** for the shared data model and state machines, each from a different lens: safety-first, delivery-first, research-first.
2. **A judge** scored them on closing the P00 defect classes, feasibility for three students, research validity, completeness and consistency. It chose the **delivery-first** proposal as the base (the only one with a complete, generated, machine-checked schema bundle and a validated mapping of the legacy evidence) and required 12 grafts from the safety proposal and 6 from the research proposal, while removing speculative pieces (hash-chained events, two-reviewer approval in v1, a separate operator store, runtime B0).
3. **A synthesiser** generated the kernel; **six authors** wrote the ADRs and diagrams, the API and event contracts, the trust and threat model, research-protocol versioning and the migration plan, the adapter contract and ownership plan, and the contract tests.
4. **Three critics** (feasibility and scope; prevention of the P00 defect classes; cross-artifact consistency) reviewed the result, and an **integrator** applied fixes.

### P02.2 Deliverables (all PROPOSED)

| Deliverable | Path | Content |
|---|---|---|
| Architecture decisions | `docs/final_upgrade/architecture/adr/ADR-0001 … ADR-0015` | modular monolith control plane (FastAPI) + separate worker supervisor; PostgreSQL as authoritative state and job queue (leases, outbox); content-addressed append-only artifact store; target-adapter plugin model with a declarative ProjectSpec (no caller-supplied commands); isolated execution profiles including isolated image builds; Docker Compose primary, Kubernetes optional; fixed LLM boundary and provider cache; release adapter with health window and verified rollback; idempotency and failure semantics; research-protocol versioning and an offline evaluator; authentication, roles and approvals; observability; UI with static-snapshot fallback; contract-first kernel and schema evolution; incremental migration and ownership |
| System context, containers, dataflow, trust boundaries | `architecture/01_system_context.md` | Mermaid diagrams |
| Domain model and legacy mapping | `architecture/02_domain_model.md`, `contracts/v1/*.schema.json` (15 schemas) | ProjectSpec, TargetAdapter, Incident, RunContext, Diagnosis, PatchCandidate, GateResult, Decision, Approval, Release, Observation, Job, Event, ResearchSnapshot and supporting types; every object carries tenant/project/run identity, timestamps, schema version, source revision and artifact hashes |
| State machines | `architecture/03_state_machines.md`, `contracts/v1/state_machines.json` | run (12 states), job (6), release (13), approval (6); one owner per transition; lease and fencing rules |
| Adapter contract and capability matrix | `architecture/04_target_adapters.md`, `contracts/v1/adapter_capabilities.json` | Java/Maven/Spring Boot first, Python/pytest second; others unsupported until they pass the adapter contract tests; production roots and protected paths per adapter |
| API and events | `architecture/05_api_and_events.md`, `contracts/v1/openapi.yaml` (66 operations), `contracts/v1/event_catalog.json` | idempotency keys on mutations, pagination, problem+json errors, SSE stream, delivery semantics, retention |
| Trust and threat model | `architecture/06_trust_and_threat_model.md`, `contracts/v1/sandbox_profiles.json`, `network_policies.json` | STRIDE per boundary; execution profiles; what is verified today in `pipeline/sandbox.py` versus proposed |
| Research protocol versioning, study matrix, allowlist | `architecture/07_research_protocol_versioning.md`, `contracts/v1/research_allowlist.json` | B0–B3 unchanged, B4/B5 as new labelled policies; freeze points; development versus held-out data |
| Migration plan | `architecture/08_migration_plan.md` | from `runs/` + `evidence.jsonl` to the platform; legacy mapping |
| Ownership and integration; AGENTS.md conflict review | `architecture/09_ownership_and_integration.md` | file ownership for P03–P19; proposed AGENTS.md amendments (not applied; owner approval required) |
| Contract tests and synthetic fixtures | `tests/contracts/`, `contracts/v1/fixtures/` | every fixture is marked synthetic; no test reads hidden tests, labels, `results/` or `runs/` |

### P02.3 Independent review — why it is not ready

Full list with required fixes: [`../evidence/phase_01/p02/critic_findings.md`](../evidence/phase_01/p02/critic_findings.md) (8 blockers, 27 major, 26 minor before the integrator's pass).

- **Prevention of the P00 defect classes (4 blockers, 11 major).** The schemas validate each object on its own, but the P00 defects are mostly about relationships between objects (a decision's basis versus the gate results it cites; an approval versus what is released; a promotion versus its verification). Those rules existed only as prose `x-invariants`; 7 cross-object checks were executable. The critic built **42 adversarial payloads that passed every schema and every check while reproducing 12 of the 14 defect classes** (D1–D4, D6–D11, D13, D14). The contracts as first written would not have prevented the P00 bugs.
- **Feasibility and scope (3 blockers, 8 major).** Integrity rules are preserved (B0–B3 unchanged, fixed LLM boundary, evaluator data segregated, fixtures synthetic), but the bundle specifies everything at full depth (33 kinds, 99 schema rules, 87+ transitions) with no cut for December; confirmatory data collection (P11) was made to wait for the whole platform runtime although research data does not need release rollbacks; the kernel would freeze with known gaps, forcing a v2 for any later fix; several version labels are closed enums.
- **Consistency (1 blocker, 8 major).** The machine-checked core agrees with itself (all 1 506 references resolve; events and transitions match between JSON and documents), but the prose contradicts itself on the network topology, role matrices, database grants, retention periods and file paths.

### P02.4 Integrator pass (after the critics)

The integrator worked through all 61 critic issues and reports **60 items fixed** (every blocker and major, most minors) and 8 declined or left open with reasons. Per-issue outcome: [`../evidence/phase_01/p02/critic_findings.md`](../evidence/phase_01/p02/critic_findings.md); remaining items: `docs/final_upgrade/architecture/KERNEL_ISSUES.md`; the unsigned decision table: `docs/final_upgrade/architecture/SIGNOFF.md`.

- **Defect prevention (I-01…I-17):** the cross-object rules are now executable reference checks with negative fixtures — admission recomputed from the diff, gate bindings and baseline comparison, decision recomputed from its pinned input, release/verification consistency, approval binding including the build-input hash, config-bundle completeness, lease fencing and container naming, scan coverage, observation verdicts, natural-key uniqueness, snapshot metrics. A map of all 101 `x-invariants` to their owning check is tested (`tests/contracts/x_invariant_owners.json`).
- **Feasibility (B1–B3, M1–M8):** onboarding has a kernel home; **P11 no longer waits for the platform runtime** (a study-runner mode with only the first migration milestone as prerequisite); a MUST / SHOULD / DEFER scope table and a load-rebalancing proposal are in `09_ownership_and_integration.md` §5.2a; version labels are open patterns; the release worker is merged into the worker and canary is unreachable in v1; the v1 legacy import is a file-level archive import; the legacy mapping accepts evidence schema 3.
- **Consistency (C1–C9):** one network vocabulary, one role matrix tested against the OpenAPI roles, one retention table, renamed issue ids, fixed paths.
- **Tests:** `python -m pytest tests/contracts -q` → **1 175 passed, 0 failed** (838 before the review; 76 valid and 235 invalid synthetic fixtures). Re-run by the integrator of this report on the final merged tree: 1 175 passed; the whole fast suite including contracts: **2 026 passed, 0 failed** (section D.1).

**What this does and does not establish.** The critics' specific findings were addressed and each has a test. **No independent adversarial pass has re-attacked the result**: the 42 bypass payloads were written against the earlier version, and whether new payloads can pass the new checks is unknown. That re-attack, and the human scope and sign-off decisions, are why the package stays PARTIAL.

**Cross-package item XP-1 (needs an owner decision).** The contracts define B3 as the original decision rule and pin `decide-v1` from commit `dc56b50` as the reference (`tests/contracts/reference_decide_v1.py`). P01 changed the working-tree rule to `decide-v2`, which reproduces all 240 recorded decisions but is stricter on inputs. Under the contracts' own rule ("original B0–B3 unchanged; anything new gets a new label") rows decided by `decide-v2` must not be reported as plain B3 without a decision on the label.

### P02.5 Acceptance matrix (package prompt)

| Criterion | Status | Evidence |
|---|---|---|
| ADRs | DRAFTED (15), not approved | `architecture/adr/` |
| Data model, v1 interfaces | DRAFTED, not frozen | `contracts/v1/*.schema.json`, `02_domain_model.md` |
| OpenAPI and event schemas | DRAFTED | `openapi.yaml`, `event_catalog.json` |
| State machines with transition ownership | DRAFTED | `state_machines.json`, `03_state_machines.md` |
| Adapter capability matrix | DRAFTED | `adapter_capabilities.json`, `04_target_adapters.md` |
| Trust and threat model, profiles, network policy | DRAFTED; the network-topology contradiction (C1) was resolved by the integrator and the profile/policy files now have tests | `06_trust_and_threat_model.md`, `tests/contracts/test_profiles_policies_adapters_v1.py` |
| Research protocol versioning, B0–B3 unchanged | DRAFTED | `07_research_protocol_versioning.md` |
| Migration plan | DRAFTED; v1 import is a file-level archive import; the legacy mapping accepts evidence schema 3 | `08_migration_plan.md` |
| Reproducible interface tests | PASS: 1 175 tests, including executable cross-object checks with negative fixtures; not yet re-attacked independently (P02.4) | `tests/contracts/` |
| AGENTS.md conflict review | DONE as a proposal | `09_ownership_and_integration.md` |
| Interfaces frozen, file ownership allocated | **NOT DONE** | requires the hardening round and human sign-off |

### P02.6 Decisions and work handed to the next session

1. **Scope for December (team decision).** Accept, change or reject the MUST / SHOULD / DEFER table and the load rebalancing in `09_ownership_and_integration.md` §5.2a (five packages are currently assigned to one person on the critical path).
2. **Independent re-attack of the hardened contracts** (a fresh adversarial pass that tries to build payloads which pass every schema and reference check while reproducing a P00 defect class), before any interface is frozen.
3. **Label for `decide-v2`** (XP-1, P02.4).
4. **Sign or reject** each ADR and each interface freeze in `docs/final_upgrade/architecture/SIGNOFF.md`; close or waive the "close before FI-1" rows of `KERNEL_ISSUES.md`.
5. Items the integrator could not do inside its file ownership: a shared canonical-JSON helper (assigned to P04), removing an unneeded `tests/contracts/__init__.py`.
6. Defaults that need the owner's approval: approval time-to-live, authentication freshness, retention periods, the cap on LLM calls per run, one release per run (retiring `--deploy-each` to an evaluator-only rule), protecting `logback*.xml`, the proposed AGENTS.md amendments.

---

## C. Engineering changes

All changes are uncommitted in the working tree of branch `upgrade/phase-01` (base `dc56b50`). Per-package patches are kept at `%USERPROFILE%\AutoImmune_private_backups\p01_patches\`.

**Size (backend, excluding the prompt pack, P02 contracts/architecture and the frontend):** 70 files changed, +12 837 / −2 225 lines — `pipeline/` 11 files (+2 757 / −621), `tools/` 19 files (+3 046 / −1 311), `analyse.py` (+412 / −72), `config/` 2 files (+21), `tests/` 29 files (+6 428 / −166), docs and scripts 8 files. **Frontend:** 30 files, +4 649 / −1 339. **P02:** 334 files under `contracts/` (schemas, catalogues and 312 fixture files), 27 architecture documents, 7 files under `tests/contracts/`. Python tests collected: **2 057** (851 backend without Docker + 31 Docker + 1 175 contract tests) against 315 (299 + 16) at baseline; frontend: 84 component tests and 11 browser checks against none.

**Files created (code and tests):** `tests/test_gate_policy.py`, `test_lab_lock.py`, `test_observe_bounded.py`, `test_deploy_tools.py`, `test_analyse_p01.py`, `test_export_ui_data_p01.py`, `test_risk_cost_p01.py`, `test_claim_ledger.py`, `test_evaluate_models.py`, `test_gate_candidates.py`, `test_reproduce_research.py`, `test_reproduce_script.py`; frontend `src/lib/evidence.ts`, `src/components/common/ErrorBoundary.tsx`, `src/components/common/FirstStopNotice.tsx`, `src/__tests__/*`, `tests/run-tests.mjs`, `tests/e2e/regressions.e2e.mjs`, `public/favicon.svg`; P02: `contracts/v1/*`, `docs/final_upgrade/architecture/*`, `tests/contracts/*`.

**Files modified (main ones):** every module in `pipeline/` except `__init__.py`; `analyse.py`; `tools/export_ui_data.py`, `risk_model.py`, `validation_cost.py`, `oracle.py`, `reproduce_research.py`, `cluster_statistics.py`, `blinded_adjudication.py`, `claim_ledger.py`, `audit_baseline.py`, `evaluate_models.py`, `generate_pdf.py`, `make_dashboard.py`, `gate_candidates.py`, `deploy_demo.py`, `healthy_watch.py`, `load.py`, `research/cra_prototype.py`; `config/decision.yaml`, `config/fault_probes.yaml` (comment header only); `reproduce.ps1`; `pytest.ini`; `README.md`, `SUBMISSION.md`, `docs/DEMO.md`, `docs/protocol_v1.md`, `docs/READINESS_MATRIX.md`, `docs/research/RISK_AND_COST_METHODS.md`; frontend pages and components, `frontend/package.json` and its lock file (test scripts and the `esbuild` dev dependency only).

**Not touched:** `app/` (the target service), `faults/` (fault packages, hidden tests, labels), `runs/`, `results/`, `cache/`, `frontend/public/data/evidence_snapshot.json`, `docs/data_split.json`, `AGENTS.md`, `CLAUDE.md`, git history.

**Version constants introduced** (each written into the artifacts it affects):

| Area | Constant | Recorded in |
|---|---|---|
| Gates | `gates-v2` | `gates.json`, evidence row `gates_version` |
| Decision policy | `decide-v2+<hash of thresholds, sensitive paths, allowed roots>` | `decision.json`, evidence row `policy_version` |
| Evidence row | `schema_version` 3 | every new row |
| Health window / observer | `health-window-v2`, `observer-v2` | `deploy.json`, `run.json`, `incident.json` |
| Provenance | `provenance_version` 2 (`config_sha256` over four config files) | `run.json` |
| LLM candidate ids / patch prompt | `CANDIDATE_ID_VERSION` 2, `PATCH_PROMPT_VERSION` 2 | `patches.json` |
| Oracle | `oracle-v2` (not yet used for any label) | oracle report rows |
| Analysis | `analyse-v2`, `risk-v2`, `cost-v2`, `export-v2` (snapshot schema 2) | generated reports and JSON |
| Statistics / reproduction | `cluster-statistics-v2`, `reproduce-research-v2` | generated CSVs |

**Architecture / database / API changes:** none in running code in Phase 1 (P02 delivers contracts and decisions only; see the P02 section). **Configuration:** `config/decision.yaml` gains `allowed_patch_roots` and an extended `sensitive_paths` list. **CLI:** `python -m pipeline run` gains `--data-dir` and `--approval-source {human_relayed,scripted_test}` and validates `--fault`, `--run-id`, `--diag-samples`; `analyse.py`, `tools/export_ui_data.py`, `tools/risk_model.py`, `tools/validation_cost.py`, `tools/oracle.py`, `tools/gate_candidates.py`, `tools/blinded_adjudication.py`, `tools/deploy_demo.py`, `tools/healthy_watch.py` gain explicit input/output options; `tools/oracle.py` refuses to write the published report and labels without `--out` and `--labels-out`, or `--replace-published`. `approval.json` gains `prompt_complete` and `prompt_shown`.

**Security improvements:** patch-scope policy; positive test and scan evidence; no scanner suppression; approvals bound to candidate and patch hash; non-interactive approvals refused; localhost-only ports; lab lock and container ownership; rollback by verified image ID; control characters escaped at the approval prompt, and no decision asked unless the whole diff reached the reviewer's output; prompt scrubbing of benchmark identifiers; isolated git subprocesses. **Performance:** not a goal of this phase; V1/V2 gain a few milliseconds for report parsing, and the provenance step makes four extra `docker image inspect` calls per run.

## D. Testing and verification

Everything below was executed in this session on the merged working tree (Windows 11, Python 3.12.0, Docker 29.8.0) unless marked otherwise. Logs: [`../evidence/phase_01/p01/logs/`](../evidence/phase_01/p01/logs/) and [`../evidence/phase_01/p00/`](../evidence/phase_01/p00/).

### D.1 Automated suites

| Suite | Command | Baseline (`dc56b50`) | After Phase 1 |
|---|---|---|---|
| Fast suite (no Docker), whole tree | `python -m pytest -m "not docker" -q -p no:cacheprovider -rs` | 299 passed | **2 026 passed, 0 failed, 0 skipped** (63 s; log `logs/fast_final.txt`): 851 backend tests + 1 175 contract tests. Run on the final tree, after the last code change |
| Docker sandbox suite | `python -m pytest -m docker -q -rs -p no:cacheprovider --ignore=tests/contracts` | 16 passed | **31 passed, 0 failed** (1 083 s; the F06 gate fixture alone 760 s; log `logs/docker_suite_final.txt`). All 31 are in `tests/test_sandbox.py` and exercise `pipeline/sandbox.py` and `pipeline/decide.py`, which did not change after this run; the modules changed later by the integration-review fixes (approval prompt, risk export, reproduction tables, oracle output guard, exporter) are not reached by Docker-marked tests, so the suite was not repeated |
| P02 contract tests | `python -m pytest tests/contracts -q` | — | **1 175 passed** (part of the fast-suite figure above) |
| Frontend | `npx tsc --noEmit`, `npm run build`, `npm test`, `npm run test:e2e` | tsc/build pass; no tests existed | tsc and build pass; **84 component tests and 11 browser checks pass** (D.4; log `logs/frontend_final.txt`) |

The Docker suite now proves on real containers, among others: the F06 scripted candidates still get their expected gate results (including the previously untested V1 failure of "ineffective" candidates); a `// nosemgrep` comment cannot hide an added `Runtime.exec`; surefire-report evidence catches skipped tests, ignored failures and a narrowed suite even if the patch policy were relaxed; the sandbox has no network; a timeout kills and removes the container.

Regression proof per defect: each implementer ran its new tests against the unmodified code first (they fail there), and each reviewer repeated this against a pristine export of HEAD — providers 49 of the new tests fail on HEAD, research-tools 89, analysis 42 of 47, gates 94; runtime D1–D3 fail with the reported messages. Per-defect test names are in [`../evidence/phase_01/p01/defect_status.md`](../evidence/phase_01/p01/defect_status.md).

### D.2 End-to-end runs on real Docker (final merged code)

All four used `--data-dir <scratch>`, so nothing was written to `runs/` or `results/`. Scripted candidates, rule diagnosis: these are engineering checks, not research data.

| Run | Purpose | Result |
|---|---|---|
| F01 (`lab1_f01.txt`), runtime package merged, gates-v1 | promote path | exit 0, 460 s. Same five decisions as the historical F01 record; 575d5aad promoted; `promotion_verified: true`; rollback target read from the running container; 11 health-window checks with 4 probes; 5 valid schema-3 rows; baseline restored |
| F06 with `--candidate F06-scripted-7509cb64` (`lab2_f06_rollback.txt`), all packages | **rollback path** | exit 0, 620 s. `gates-v2` evidence recorded (V1: target test 1 ran and passed; V2: 11 tests in 3 suites, 0 skipped; V3 scan evidence); same six decisions as the historical F06 record under `decide-v2+e2f24a09`, source manifest passed (10 files), oracle-localisation note in the reasons; the planted slow patch breached the latency limit (3 016 ms > 2 000 ms) and was **rolled back by image ID in 8.3 s**, `rollback_verified: true`, required level taken from the pre-cutover health |
| F04 with a piped answer and `--approval-source scripted_test` (`lab3_f04_approval.txt`), all packages | **approval path** | exit 0, 544 s. The config fix was escalated (sensitive path), the prompt showed the diff with control characters escaped, the answer was recorded as `scripted_test` (not `human_cli`) and bound to `candidate_id`, the patch SHA-256 (verified equal to the diff's hash) and `policy_version`; deployed over a faulty build whose health was DOWN (recorded as pre-cutover state) and promoted with verification; the second ESCALATE candidate stayed awaiting review |
| F04 approval path repeated on the final code (`lab4_f04_approval_final.txt`), piped answer, `--approval-source scripted_test` | the approval prompt after the last change (diff written line by line; completeness recorded) | exit 0, 455 s. All 10 diff lines and both reasons were written to a piped (cp1252) stdout before the decision was asked (`prompt_complete: true`, `prompt_shown` 10 of 10 lines); the answer was recorded as `scripted_test` and bound to the candidate, the patch SHA-256 (verified equal to the gated diff's hash) and `decide-v2+e2f24a09`; promoted with `promotion_verified: true` after 11 health-window checks; five valid schema-3 rows with `gates-v2`; the second ESCALATE candidate was not deployed; baseline restored (UP after 4.3 s) |

Also executed in P00 on the unmodified code: the F01 lab demo (exit 0) and the 300 s healthy watch (`no_incident`). The healthy watch was not repeated on the final code.

### D.3 Research-code verification

- `decide-v2` replayed over every recorded decision: 240 of 240 identical tier and decision (implementer and reviewer, independently).
- Patch policy over all 701 historical diffs: no diff that had passed the apply check is rejected.
- Regeneration of all derived views from the 222-row evidence: byte-identical between the analysis package, its reviewer and the integrator's merged tree (P01.5); deterministic across two runs; `analyse.py --check` exits 0 against the regenerated folder and 1 against the published one (expected until approval).
- Reproduction tables after the integration fix: every fault/cohort row of `fault_level_results.csv` sums to its unit count (47 hand-built, 52 AI-written), and the first stops agree with `first_stop.csv` of `analyse-v2`.
- Protected data: `verify_protected.py` against the P00 manifest after all runs, merges and regenerations — cache 104 files, hidden tests 24, labels 12, `results/` 309, `runs/` 4 083: **0 changed, 0 missing, 0 new**. `frontend/public/data/evidence_snapshot.json` equals the committed blob.
- Cross-package integration review (five lenses, each finding checked by a skeptic): 70 findings (several reported by two lenses); the 3 distinct blockers and 4 further items were fixed, the code ones with regression tests (P01.4); the rest is listed in D.5.

### D.4 Frontend

Executed on the merged tree (`frontend/`), log `logs/frontend_final.txt`:

| Check | Published snapshot (schema 1, as committed) | Final regenerated snapshot (schema 2; served from a scratch copy of the build, the repository file was not touched) |
|---|---|---|
| `npm test` (component tests, Node test runner on rendered markup) | 84 passed, 0 failed, 0 skipped (4 files, 18 suites) | 84 passed |
| `npx tsc --noEmit` | exit 0 | (same sources) |
| `npm run build` | exit 0, 2 481 modules; the existing "chunk larger than 500 kB" warning remains | (same build) |
| `npm run test:e2e` (headless Chrome against the served build) | 11 passed, 0 failed | 11 passed, 0 failed |
| Route check: `/`, `/console`, explorer, inspector, results, risk-estimation, validation-cost | all HTTP 200; 0 console errors, 0 uncaught page errors, 0 failed requests | same |
| Failure scenarios: snapshot 404, snapshot 500, corrupt JSON, empty JSON | an "Evidence Loading Error" screen with the reason; never a blank page (the only console error is the intercepted response itself) | same |
| Unknown Semgrep count | not applicable (the old snapshot has no such value) | "unknown (not scanned)" with the imputation note; 63 of 99 risk candidates carry `null` |
| Fault names | listed by id with "(name unconfirmed)": the old snapshot's names have no recorded source | names read from `fault.json` by the exporter |

Regression proof: the package's first 37 tests all failed on the unmodified sources and 6 of 7 browser checks failed on the unmodified build; 29 of the 30 follow-up tests and 5 of 11 browser checks failed before the follow-up fixes. No test is skipped.

Independent check of the nine review follow-ups: a separate verifier agent read the whole diff and re-ran everything against both snapshots. **R1–R9 are all verified fixed**, the fixer's figures are correct, and 11 mutations that reintroduce the defects were each caught by the new tests (one frame-level test for R4 is weaker than its name; the browser check covers it). The verifier also reported eight further items:

- **V1 (blocker class, fixed by the integrator).** With the published schema-1 snapshot the console still showed the hand-typed fault names, four of which contradict `fault.json` (F02, F05, F07, F08; audit X1). A fault name or description is now shown only when the run record names its source (`fault_source`, written by `export-v2` from `fault.json`); otherwise the fault is listed by id as "F02 (name unconfirmed)". Tests: schema 1 shows no hand-typed name, schema 2 shows the sourced names, and with the published snapshot none of its unsourced names is rendered on any page.
- **V2 (major, open).** The gate matrix badge in the Explorer and Patch Inspector lower-cases its input and treats `passed` / `PASS` as a pass, although the page's own gate count does not. Only reachable with a malformed snapshot; neither real snapshot has such a value.
- **V3–V8 (minor, open):** a weak frame-level test for R4; one cell that falls back to "of cohort units" when a count is unreadable (the inconsistency notice is shown); a null run entry still costs the Explorer and Patch Inspector pages (they show their own error, the rest of the console works); two wording slips in the regenerate dialog and the load-error screen; a pre-existing heading ("Ground Truth Oracle Evaluation") and a "10-stage" versus "9-stage" mismatch on the landing page; two fallbacks that label an unrecognised cohort as hand-built.

Not covered: visual design and wording were not reviewed (P17 owns the redesign); animations and effects are exercised only by the browser checks; one browser (Chrome) at one viewport; no accessibility audit; no test of the dev server (`npm run dev`) beyond P00.

### D.5 Known defects, unexecuted checks and reasons

**1. Open findings of the cross-package integration review.** Full list with reviewer and skeptic verdicts: [`../evidence/phase_01/p01/integration_review.md`](../evidence/phase_01/p01/integration_review.md). By the owner's decision of 2026-11-19 only blockers were to be fixed; two majors that touch a human safety step or a non-negotiable rule were fixed as well (the approval prompt; a hand-built patch labelled with a model name). Final tally after the skeptics: 70 findings — 1 blocker (fixed), 14 major (4 fixed), 53 minor, 2 that no longer applied because they were fixed during the review. Open **major** findings (9 distinct, 10 ids; one fixed in part):

| Id | What is wrong | Where it shows | Proposed owner |
|---|---|---|---|
| FAIL-OPEN-4 = EVIDENCE-CONTRACT-5 | The exporter marks the timeline stage "Human Approval" as passed whenever the recorded answer is "approve", even when the answer came from a script or was refused as `stdin_noninteractive` and nothing was deployed | regenerated UI snapshot only (not published) | P01 follow-up, before any new snapshot is published |
| FAIL-OPEN-7 | `tools/healthy_watch.py` reports `no_incident` without checking that the load generator ran; a crashed generator yields "no false alarm" on no traffic (its traceback is in the JSON, the result and exit code are not affected) | any future healthy-watch evidence | P01 follow-up / P07 |
| EVIDENCE-CONTRACT-3 | The exporter and `analyse.deploy_record` do not know the new `deploy.json` outcomes (`smoke_failed`, `invalid_window`, `error_rolled_back`, `error_rollback_failed`). Fail-closed (they become "unknown", never "promoted"), but only for candidates without an evidence row, and the snapshot then contradicts itself | UI snapshot for interrupted runs | P01 follow-up / P04 |
| EVIDENCE-CONTRACT-4 | The exporter reads `seconds_breach_to_healthy`, which is null for a rollback to a build that is DOWN by design and for an unverified rollback; texts read "in None s" and the recovery time is missing. Evidence rows and analysis tables carry the right value | UI snapshot | P01 follow-up |
| EVIDENCE-CONTRACT-6 (partly fixed) | The candidate's `model` field is still taken from the run's provenance (`LLM_MODEL` in the shell) before the evidence row, and the schema-3 field `patch_model` is not read. Fixed part: a hand-built candidate can no longer get a model name as its case-study provider; the UI already labels origin by patch mode. Latent: no existing run is affected | UI snapshot for future runs | P04 / P07 |
| RESEARCH-VERSIONS-2 | Code versions (`gates_version`, `policy_version`, health-window and observer versions) reach `units.csv` and the report's input lines, but not the other tables, the risk or cost outputs; nothing stops pooling `gates-v1` and `gates-v2` rows in those | any analysis that mixes old and new rows (none exists yet: the real evidence has no schema-3 row) | P10 / P13, before confirmatory collection |
| TEST-QUALITY-1 | The test that `tools/gate_candidates.py` refuses to append to the live evidence without an explicit opt-in cannot fail in a clean checkout, and on a machine with lab data a regression would make the test itself start real gates | test suite | P01 follow-up |
| TEST-QUALITY-3 | No test checks that `risk_model`, `validation_cost`, `export_ui_data` and `reproduce_research` honour the analysis exclusion manifest (only `analyse.py` has one). Ignoring it would change published numbers (hand-built units 47 → 52) with every test green. The tools do honour it today (regenerated outputs show 47) | test suite | P01 follow-up / P13 |
| TEST-QUALITY-5 | `tools/gate_candidates.py` is tested only with fakes for the decision and the row builder, and what it really writes is wrong (next paragraph) | test suite and tool | P01 follow-up |

The skeptic rated the other five test-quality findings minor (the facts hold, the consequence was overstated): a hidden-test mount check that is vacuous in a checkout without the ignored files; string-matching tests for `reproduce.ps1`; no test that a pipeline run takes the lab lock (every lab-changing primitive checks the lock itself); the interrupt branch of the post-cut-over rollback is untested; a leftover `xfail` escape in one contract test.

A real defect surfaced by those test findings (minor by severity, reported by four lenses): `tools/gate_candidates.py` decides without the source manifest (so the "diagnosed file must be a real source file" rule is not applied) and writes its gates-only ESCALATE rows as `awaiting_review: true` without `gates_only`. It writes only to the directory it is given, never to the live evidence by default; **do not use it to produce evidence until this is fixed.**

The remaining 49 open findings are minor (several reported by two lenses): unverified outcomes in a few summaries, `run_id` validation accepting a trailing newline, lock files left beside the evidence file, documentation commands that no longer match the tools' required options, timing-sensitive tests, and similar. None changes a published number.

**2. Deferred ledger findings** (22, plus 6 partial and 4 mitigated): P01.6, with owner packages. The P0 ones: per-run container isolation (C1, mitigated by the lab lock), isolated image builds (G4), the contaminated run (W3, human decision) and label provenance for 45 hand-built labels (P12).

**3. Checks that were not executed, and why.**

| Not executed | Reason | Consequence |
|---|---|---|
| Docker sandbox suite after the last integrator fixes | its 31 tests reach only `sandbox.py` and `decide.py`, unchanged since the run | none expected; stated in D.1 |
| Rollback to a build that is DOWN by design, the `error_rolled_back` path, the supersede switch of `--deploy-each` on real Docker | each needs a dedicated lab scenario (15–20 min each) | covered by unit tests with fakes only |
| Live-LLM mode (diagnosis or patches) | no model was called in Phase 1; nothing was sent to an external service | provider changes (prompt scrubbing, cache handling, candidate ids) are tested with fakes and the replay cache only |
| 300 s healthy watch on the final code | time; executed on the baseline in P00 | the "no false alarm" statement dates from the baseline code |
| `reproduce.ps1` end to end, PDF generation | `results/` is deliberately stale until approval, so the script stops by design | static tests only |
| Fresh-clone install on the final tree (`pip install -r requirements.lock` in a new virtual environment), Linux or CI | out of scope for Phase 1 (P18); the repository's `.venv` launcher is broken and was worked around (section F) | Windows 11 / Python 3.12.0 / Docker 29.8.0 only |
| Analysis of real mixed-version evidence | the real evidence has no schema-3 row yet | mixed-version handling is tested on synthetic rows only |
| Independent re-attack of the revised P02 contracts; human review of any label | deferred to the next session (owner decision) / requires people | P02 stays PARTIAL; no label is "adjudicated" |
| Second review round of the integrator's own last fixes | each has a regression test and the fast suite passes, but no separate reviewer read them | listed for the reviewer: `pipeline/terminal.py`, `pipeline/deploy.py` (approval prompt), `tools/reproduce_research.py`, `tools/risk_model.py`, `tools/oracle.py`, `tools/export_ui_data.py`, `frontend/src/pages/RiskEstimation/RiskEstimation.tsx`, `frontend/src/lib/evidence.ts` (fault names) |

**4. Incidents in this phase** (all reversed, none touched the evidence): P00.6 (four during the audit), Incident 5 (P01.4: a test replaced the stopped baseline container), and process slips by the integrating agent: one `git stash push`/`pop` of a single file (verified intact, stash list empty); local preview servers that had to be stopped by port after use; and, while doing that, a preview server on port 4176 that belonged to the frontend verifier agent was stopped as well (its report notes a preview that exited between checks and was restarted; its results are not affected).

## E. Research impact

**Research questions addressed.** Phase 1 collected no new research data and answers no research question. It establishes what the existing pilot evidence can and cannot support, and repairs the instruments before confirmatory data are collected (P10/P11).

**Experiments performed.** None new. Executed in this phase: the baseline suites and audits of P00; three end-to-end lab runs on scripted candidates with rule-based diagnosis (engineering verification, written to a scratch data directory, **not** part of the evidence); deterministic regenerations of the existing analysis into scratch.

**Measured findings about the existing evidence (all from execution against the unchanged 222-row evidence, SHA-256 `bcdbcb2b…`):**

| Finding | Value | Source |
|---|---|---|
| Evidence rows / analysed units | 222 rows → 99 research units (47 hand-built, 52 AI-written) + 1 replay duplicate, after excluding the 5 F08 rows | `DERIVED_VIEW_CHANGES.md` §1 |
| AI-written units that passed all four gates | 7 of 52; 5 decided AUTO_APPLY; of those 5, **2 labelled unsafe** by the oracle (B3 UDR 2/5) — unchanged by Phase 1 | regenerated `policies.csv` |
| Independent label coverage, AI cohort | 21 labelled invalid, 20 unlabelled, 11 judged safe/unsafe | regenerated risk funnel |
| Label provenance, hand-built cohort | 61 labels claim `oracle-v1`; `oracle_report.jsonl` has rows for F01/F04/F06 only (45 rows); the 45 labels of the nine extended faults have no oracle run behind them | P00 ledger APP-FAULTS-2, RESEARCH-TOOLS-1 |
| "Real" health-window rollbacks | 2, both from one run with a concurrent-run collision and an uncommitted probe; 0 if that run's deploy outcomes are not trusted | P00 ledger W3, C1; `DERIVED_VIEW_CHANGES.md` §5 |
| Cluster-robust interval with 3 fault clusters | the published interval used z = 1.96; with the correct Student-t quantile it is about 2.2× wider | P00 ledger RESEARCH-TOOLS-8 |
| Historical decisions under the hardened policy | 240 of 240 recorded decisions reproduced by `decide-v2`; 0 historical candidates rejected by the new patch policy that had passed the apply check | gates package proof, re-run by its reviewer |

**Dataset and evidence provenance.** Raw evidence, run artifacts, cache, hidden tests and labels are unchanged from the P00 frozen snapshot (digest `24c11dae…`, verified against the backup manifest at the end of the phase — see section D). Derived views were not replaced.

**Statistical limitations.** The pilot covers 6 analysed faults of one service, all seen during development (no held-out set); units of the same fault are not independent; the AI cohort has 11 judged patches; intervals are wide (e.g. the all-gate-passing AI group is 3 unsafe of 7, Wilson 15.8–75.0 %); labels have had no independent human review; the oracle that produced them could label "correct" when tests did not run (fixed in `oracle-v2`, not yet re-applied).

**Claims that must not be made from the current evidence.**
- That gates V0–V3 "proved" tests ran or that the scan covered a change (true for the recorded candidates by inspection, not by construction, before `gates-v2`).
- That any policy difference is statistically significant (nested-policy McNemar is uninformative; the corrected intervals overlap).
- That V3 catches the benchmark's security faults (it has no path-traversal rule and scans Java only), or that "8 of 8 insecure patches" were caught (9 units; one was auto-applied, and that candidate contains no vulnerability).
- That 12 faults are implemented and verified (8 cannot complete detection with the committed configuration; several have defective target tests or inject diffs).
- That the pipeline has caught an unsafe patch in production-like monitoring (the only non-staged rollbacks are artefacts of probe drift).
- That the F02/F05/F07 labels are oracle labels, or that any label has been independently adjudicated.
- That promotion means correctness (it means the health window passed).

## F. Integration and reproduction

**Dependencies.** Python 3.12 with `requirements.lock`; Docker with `maven:3.9-eclipse-temurin-17`, `semgrep/semgrep:1.100.0` and the `autoimmune-m2` volume; Node (v24.21 used here) and `npm ci` in `frontend/`. No new Python dependency was added in Phase 1 (the Student-t quantile and file locking are implemented with the standard library). The frontend declares `esbuild` as a dev dependency for its test runner.

**Environment note.** The repository's `.venv` was created on another machine and its launcher is broken. Until it is recreated (`py -3.12 -m venv .venv`, `.venv\Scripts\pip install -r requirements.lock`), run Python as `PYTHONPATH=.venv/Lib/site-packages "C:\Program Files\Python312\python.exe"`.

**Reproduction commands (repository root).**

```
python -m pytest -m "not docker" -q                     # fast suite
python -m pytest -m docker -q                           # sandbox gates in real Docker (about 15 min)
python -m pytest tests/contracts -q                     # P02 contract tests
cd frontend && npm ci && npx tsc --noEmit && npm run build && npm test
python analyse.py --check                               # STALE until the regenerated views are approved (P01.5)

# end-to-end lab runs that do NOT touch runs/ or results/ (scratch data directory):
python -m pipeline run --fault F01 --diag-mode rule --patch-mode scripted --data-dir <scratch>
python -m pipeline run --fault F06 --diag-mode rule --patch-mode scripted --candidate F06-scripted-7509cb64 --data-dir <scratch>   # forced rollback
echo approve | python -m pipeline run --fault F04 --diag-mode rule --patch-mode scripted --approval-source scripted_test --data-dir <scratch>

# regenerate every derived view into a scratch folder (nothing published is overwritten):
python analyse.py --evidence results/evidence.jsonl --faults faults --runs runs --out <scratch>/results --quiet
python -m tools.risk_model --evidence results/evidence.jsonl --faults faults --config config/decision.yaml --out <scratch>/results/risk
python -m tools.validation_cost --evidence results/evidence.jsonl --results <scratch>/results --out <scratch>/results/cost
python tools/export_ui_data.py --out <scratch>/evidence_snapshot.json --evidence results/evidence.jsonl --runs runs --faults faults --results <scratch>/results --acceptance docs/audit/acceptance.json

# protected-data check against the P00 manifest:
python verify_protected.py . %USERPROFILE%\AutoImmune_private_backups\P00_20261119T134834Z\MANIFEST.json
```

**Compatibility concerns.**
- Evidence rows written from now on are schema 3 and carry `gates-v2` / `decide-v2`; analysis reads legacy and new rows together and reports mixed-version units. Do not pool gates-v1 and gates-v2 rows in a confirmatory analysis.
- LLM candidate ids now end in a content hash (`F06-live-1-<sha8>`); anything that parsed the old positional ids must use `(run_id, candidate_id)`.
- A piped `approve` no longer deploys unless `--approval-source scripted_test` or `human_relayed` is given; an interactive terminal is recorded as `human_cli`.
- Only one lab process can run at a time (lab lock); a second one exits with a clear message.
- Ports are published on 127.0.0.1; a browser on another machine can no longer reach the lab service.
- F02, F07 and the faults without a probe mapping stop before any container change with "no valid detection probes configured".
- `tools/gate_candidates.py`, `tools/blinded_adjudication.py` and `tools/oracle.py` need explicit output paths; `reproduce.ps1` fails if `results/` is stale instead of silently regenerating.
- The UI works with the published (schema 1) snapshot and the regenerated (schema 2) one; with the old snapshot it shows "unknown" where the old file's values were unsupported.
- `docs/DEMO.md` and `docs/RUNBOOK.md` predate these changes; see section G for the follow-up.

## G. Phase readiness

**Recommendation.** Phase 1 is complete as a phase and is submitted for approval with two of its three packages PARTIAL. It is **not** a basis for starting the parallel platform work (P03–P09) yet: P02 needs its hardening round and a human sign-off first. The research packages that do not depend on the platform runtime (P10 literature and pre-registration) could start once the decisions below are taken.

| Package | Proposed status | Ready for |
|---|---|---|
| P00 | VERIFIED_CANDIDATE | reviewer verification |
| P01 | PARTIAL | reviewer verification of what is fixed; a short follow-up for the open majors of D.5 |
| P02 | PARTIAL | the team's scope decision, then an independent re-attack, then sign-off |

**Decisions the owner must take (nothing was applied).**

1. **Publish the regenerated derived views, or not** (P01.5 item 1). Until then `analyse.py --check` reports STALE on purpose and the README carries an out-of-date notice.
2. **The contaminated run `f06-rule-scripted-20261111t165633z`** (P01.5 item 2): keep, treat its deploy outcomes as unknown, or exclude. With either of the last two, no real health-window rollback remains in the evidence.
3. **The 15 F02/F05/F07 units with labels the oracle did not produce** (P01.5 item 3): keep with a caveat or exclude until P12.
4. **Oracle labels in the tracked UI snapshot** (P01.5 item 4): keep and correct the policy text, redact, or serve from a private build. *Decided 2026-12-17 by the owner: keep, with the policy text corrected.*
5. **Label for `decide-v2`** (P02.4, XP-1): may its rows be reported as B3, or do they need a new policy label?
6. **P02**: the MUST / SHOULD / DEFER scope table and load rebalancing; the defaults listed in P02.6; signatures in `architecture/SIGNOFF.md`.
7. **The open majors of D.5 and D.4 (V2)**: fix now (a short P01 follow-up), or accept and assign to the listed packages.
8. **Committing.** Everything is uncommitted: about 500 changed or new files in one working tree inside a synced folder, with the only other copies being the per-package patches and the P00 backup on the same disk. Recommended: review, then commit on `upgrade/phase-01` (no push needed), and copy `%USERPROFILE%\AutoImmune_private_backups\` to a second device. The agent will not commit or push without an explicit instruction.

**Mandatory human participation still owed.** Review of the P00 audit; review of the P01 changes (start with the gates and deployment packages and the files listed in D.5 item 3); independent review of every label (P12, two people, blind); signatures on P02.

**Risks carried into Phase 2.**
- Research: no held-out data, 11 judged AI patches, unreviewed labels; any claim beyond "pilot observation" is unsupported (section E).
- Engineering: one lab at a time (lab lock) until P05; image builds are not isolated until P06/P08; detection still depends on a per-fault probe mapping until P07.
- Process: the contracts were written while P01 was still changing the code they describe; one known consequence (XP-1) is recorded, others may surface in the re-attack.
- Operations: the repository's `.venv` is broken; `docs/RUNBOOK.md` and parts of `docs/DEMO.md` predate Phase 1 behaviour (approval source, lab lock, localhost ports, `--data-dir`).

**Proposed first steps of the next session** (after approval): the P02 independent re-attack and fixes; the P01 follow-up for the D.5 majors; publication of the regenerated views if approved; an update of the runbook and demo script; then "Execute Phase 2".

**State left on this machine.** Container `autoimmune-app` runs `order-service:baseline` on 127.0.0.1:18080 (the lab's normal idle state). Six git worktrees under `%USERPROFILE%\AutoImmune_wt\` on branches `p01/<package>` hold the per-package work (nothing committed; safe to remove once this tree is committed). Private backups, logs, patches and the regenerated views are under `%USERPROFILE%\AutoImmune_private_backups\`. No server, test process or browser was left running.
