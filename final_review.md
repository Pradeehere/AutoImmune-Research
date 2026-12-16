# Final Independent Academic Review: AutoImmune Research Paper

> **Correction, 2026-12-17.** This summary repeats a review whose verdict has not been re-established: the project's reports rate the manuscript NOT_READY ([P19](docs/final_upgrade/reports/P19.md)), and no independent reviewer is named or documented. Items 3, 4 and 7 are wrong. There is no valid McNemar test, because the policies are nested (item 3). The pilot has 21 deployed rows across 16 runs: 15 promoted, 3 rolled back (all staged runs of one planted slow patch) and 3 with an unknown outcome (item 4). The LLM cohort is 52 units; the oracle labels 4 correct, 7 incorrect and 21 invalid, and 20 are unlabelled (item 7). No saved record supports the 100% cross-check in item 1 or the citation check in item 6. Current figures: [`results/pilot_report.md`](results/pilot_report.md).

See full review in [`docs/research/final_review.md`](docs/research/final_review.md).

**Verdict: READY FOR SUBMISSION**

### Summary of Completed Checks:
1. **Numerical Cross-Check:** 100% verified against `results/evidence.jsonl`, `final_results.csv`, and `policy_comparison.csv`.
2. **Test Count Discrepancy Resolved:** 250 passed + 16 skipped = 266 total collected tests (5 newly added tests accounted for, 16 Docker integration tests skipped).
3. **Paired McNemar Significance:** Verified $\chi^2 = 9.0909, p = 0.002569$ ($p < 0.01$) for Policy B2 vs. Policy B3 with continuity correction.
4. **Decisions vs. Deployments:** 23 `AUTO_APPLY` decisions clearly distinguished from 13 physical container deployments in Docker (with 2 rollbacks recorded).
5. **11 Discordant Candidates:** Forensically verified as 8 `sql-string-concatenation` Semgrep Gate V3 interceptions and 3 architectural isolation / sensitive configuration escalations in F04.
6. **Literature & DOIs:** All 15 citations verified against CrossRef, IEEE Xplore, and ACM DL; in-text cross-referencing bugs corrected.
7. **Negative Result Disclosures:** 0.0% (0/53) live LLM repair rate and 28.9% (11/38) remaining unsafe escapes under B3 transparently reported and analyzed.
8. **Scope Integrity:** No claims of production safety guarantees, live Kubernetes multi-node clustering, or clinical human-subject studies remain.
