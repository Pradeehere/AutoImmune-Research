# Phase 1 — Foundation and baseline

**Status: PARTIAL.** This execution refreshed [P00](P00.md), implemented defect repairs in [P01](P01.md), and verified the proposed [P02](P02.md) contracts. Human verification remains outstanding. Prior work remains available in [the November report](PHASE_01_REPORT.md).

On 2026-12-14, risk and cost outputs gained gate and policy version counts. All 105 focused analysis tests and all 1,175 P02 contract tests passed. The proposed architecture still awaits its recorded human freeze.

P00 verified a 4,760-payload backup and isolated restore and reconciled 222 raw evidence rows and 100 derived units. P01 fixed the reproduced Python failures and hardened load proof, run output isolation and unknown deployment and timing evidence. The final pinned non-Docker suite passed 2,064 tests. All 31 live Docker tests passed after Docker Desktop was started, and the real F01 gates-only CLI passed V0–V3. Clean Python and npm installs succeeded on retry. The production frontend build passed, and its versioned private snapshot passed 11 browser checks. The packaged Java benchmark started locally and answered health and order probes. The authorized lab release remains unverified. See [the P01 report](P01.md) for evidence and remaining blockers.

In the later remediation pass, the official published analysis freshness check passed after regenerating the 14 stale files. Clean Compose dependencies installed, fresh local Compose startup passed, and the benchmark release adapter verified promotion and rollback. [Current verification evidence](../evidence/FINAL_VERIFICATION.md#release-remediation-rerun)
