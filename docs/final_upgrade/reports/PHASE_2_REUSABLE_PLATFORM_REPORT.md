# Phase 2 — Reusable platform

Remediation verified a pinned Maven target end to end through the PostgreSQL queue, worker and Docker validation gates. The separate benchmark release adapter verified promotion and rollback under real loopback probes. See [current integration evidence](../evidence/FINAL_VERIFICATION.md#release-remediation-rerun).

**Status: PARTIAL.** Implemented pinned local source onboarding, PostgreSQL persistence, immutable evidence import, a leased queue and failed-test incident records. Real PostgreSQL checks exercised migrations, import, transaction rollback, queue recovery and stale claim fencing. The release pause check and the offline semantic selection rule also have regression coverage.

On 2026-12-15 an authenticated API request reached the release worker, which ran the existing lab adapter in Docker. The worker promoted an approved fix and rolled back a slow candidate by image ID in 5.3 s. A new worker reconciled a release whose worker was killed mid-window. Hostile containers did not reach planted evaluator material. Memory, PID and scratch limits held after swap was capped at the memory limit (`gates-v3`). Physical evaluator separation, VM-backed isolation, routed canaries and per-project lab isolation remain open. [Release and isolation evidence](../evidence/RELEASE_AND_ISOLATION_2026-12-15.md)

Current Docker execution, remote onboarding, complete adapter certification, generic release and independently measured semantic validation remain outstanding. [P03](P03.md) · [P04](P04.md) · [P05](P05.md) · [P06](P06.md) · [P07](P07.md) · [P08](P08.md) · [P09](P09.md)
