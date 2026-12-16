# Authenticated release and runtime isolation evidence

2026-12-15 IST. Windows 11 host, Docker Desktop engine 29.10.1 (one WSL2 Linux VM), PostgreSQL 17 in a disposable container on loopback, restricted runtime login (`NOSUPERUSER NOBYPASSRLS`, no `DELETE`). Every release ran against the local lab only: container `autoimmune-app` on `127.0.0.1:18080`, smoke port 18081. Nothing here is a production deployment. Raw logs and adapter records stay in the private session evidence directory.

## Release path through the real API and worker

`python -m pytest -v -m docker tests/test_release_e2e.py`, with `AUTOIMMUNE_TEST_DATABASE_URL` set to the disposable database.

| Attempt | Result |
|---|---|
| First | Exit 1. 1 passed, 2 failed in 601 s. The promotion passed. The next two releases were aborted before cutover with `ForeignContainer`, because the lab still ran the promoted container of the previous release. The adapter only replaced a baseline. Nothing was cut over. |
| After the fix | Exit 0. 3 passed in 503.41 s. |

Each case sends an HTTP request to a separate Uvicorn API process. That process persists `release_request` in PostgreSQL. A reviewer verdict over HTTP queues a `target.release` job, which a separate `python -m pipeline.worker --once` process handles. The worker repeats the preflight checks and rebuilds the pinned source. It calls the existing `deploy.release()` (image build, smoke check, cutover, health window, promote or roll back), then stores the final state and events. The test reads the outcome with `GET /v1/releases/{id}`. The validation job behind each release ran V0–V3 in Docker through the same worker. It also confirmed that the target test failed on the unpatched baseline.

| Release | Scripted F06 candidate | Final state | Image IDs | Health window | Recovery |
|---|---|---|---|---|---|
| `c57d8186` | `correct` | `promoted`, promotion verified | `sha256:88131e1f08a6…` replaced the baseline `sha256:809552a56407…` | 11 of 11 checks passed | — |
| `13b1e6dd` | `slow` | `rolled_back`, rollback verified | `sha256:9b3c2f1f4c29…` replaced `sha256:88131e1f08a6…` and was swapped back | The first check failed. Probe `order2-discount-at-threshold` took 3,016 ms against a 2,000 ms limit, with p95 3,149.6 ms over 4 requests. | 5.3 s from breach to restored and healthy |
| `c2e5b0fd` | `correct`, worker hard-killed in the health window (the kill time was not logged) | `rolled_back` by a new worker (reconciled), rollback verified | `sha256:88131e1f08a6…` restored | The incomplete window counted as a breach, never as a pass | 7.5 s to restored and healthy |

A full Docker suite on the code before `a8a472a` repeated the three cases with the lab container limits described below. It ran as one command, `python -m pytest -m docker -rs -v`, and passed 39 of 39 in 2,255 s (exit 0):

| Release | Scripted F06 candidate | Final state | Image IDs | Health window | Recovery |
|---|---|---|---|---|---|
| `c584da82` | `correct` | `promoted`, promotion verified | `sha256:d8d3a5b58fea…` replaced the baseline `sha256:809552a56407…` | 11 of 11 checks passed; window p95 at most 21.8 ms | — |
| `f2736bc7` | `slow` | `rolled_back`, rollback verified | `sha256:90e99ed6ac91…` replaced `sha256:d8d3a5b58fea…` and was swapped back | The first check failed. Probe `order2-discount-at-threshold` took 3,031 ms against the 2,000 ms limit, with p95 3,149.6 ms over 4 requests. | 6.6 s from breach to restored and healthy |
| `d8536799` | `correct`, worker hard-killed in the window | `rolled_back` by a new worker (reconciled), rollback verified | `sha256:d8d3a5b58fea…` restored | The incomplete window counted as a breach | 8.9 s to restored and healthy |

Both deploy records of that run carry `lab_limits`. Builds took 7.8 s and 3.7 s, smoke checks 12.8 s and 11.7 s.

The full Docker suite on `a8a472a`, which adds the release fixes found in code review, ran as one command and gave 6 failed, 30 passed, 2,169 deselected, 3 errors in 2,439.49 s (exit 1). All 9 problems were timeouts: the release end-to-end setup could not open a database connection within 5 s (`ConnectionTimeout`, 3 errors), and V1 of the six F06 gate tests ended in `timeout` (a timeout is never a pass). The other 30 passed, including the 5 runtime isolation tests. Later, the 9 affected tests, including the three release cases, were rerun as one command: 9 passed in 1,390.51 s (exit 0).

| Release | Scripted F06 candidate | Final state | Image IDs | Health window | Recovery |
|---|---|---|---|---|---|
| `76476a86` | `slow` | `rolled_back`, rollback verified | `sha256:77e9c3d9868f…` replaced `sha256:e6c9b57cff79…` and was swapped back | The first check failed. Probe `order2-discount-at-threshold` took 3,047 ms against the 2,000 ms limit, with p95 3,149.6 ms over 4 requests. | 5.5 s from breach to restored and healthy |
| `813b68b4` | `correct` | `promoted`, promotion verified | `sha256:e6c9b57cff79…` replaced `sha256:809552a56407…` | 11 of 11 checks passed; window p95 at most 21.8 ms | — |
| `6b807713` | `correct`, worker hard-killed in the window | `rolled_back` by a new worker (reconciled), rollback verified | `sha256:e6c9b57cff79…` restored | The incomplete window counted as a breach | 5.5 s to restored and healthy |

All 2 deploy records of that run carry `lab_limits`. Builds took 3 s and 3.6 s, smoke checks 14 s and 9.4 s.

On 2026-12-16 the complete Docker suite ran again as one command on `f9b0073`, which has the code of `a8a472a`: 39 passed, 2,169 deselected in 1,883.99 s (exit 0). Its releases: `ed4d6fc3` promoted (11 of 11 checks, image ID verified), `9494c380` rolled back after a 3,016 ms probe against the 2,000 ms limit (restored and verified in 6.9 s), and `8ed4534e` reconciled after its worker was killed in the health window (restored and verified in 8.2 s). Both deploy records carry `lab_limits`. An attempt started shortly before stopped after 11 passed, when Docker Desktop was force-ended outside the test run, and is not counted.

Health window: 30 s, 3 s interval, `/actuator/health` UP. The 4 probes in `config/probes.yaml` must each answer in under 2,000 ms: `order1-total` (`950.00`), `order2-discount-at-threshold`, `search-alice` and `search-no-customer`. In the first passing run, smoke checks on port 18081 passed in 8.5 s and 10.8 s.

Each release recorded `release.requested`, `approval.requested`, `approval.decided`, `release.queued`, `release.cutover_intent` and `release.state_changed` events. The final event was `release.promoted` or `release.rolled_back`. In the passing run, the reconciled release lacked the final `release.rolled_back` event. The reconcile path now writes it, and both the integration test and the Docker test assert it. That Docker assertion is verified by the full Docker suite run listed in [verification evidence](FINAL_VERIFICATION.md).

The decision for every operator-staged patch was ESCALATE (`decide-v2+e2f24a09`), because such a patch carries no diagnosis. An approval was therefore required. **The automated test issued every approval through a provisioned reviewer credential (subject `reviewer-e2e`). No person approved these lab releases.** The adapter records the channel as `human_api`, which means an authenticated reviewer credential echoed the binding hash. It does not prove that a person acted.

Release integration tests use real PostgreSQL, the real API, queue, worker handler, Git source and patch application. They replace the Docker lab with a double that models container ownership labels and also stands in for the health check and the rollback. The validation reports they release from are fixtures, so V0–V3 do not run in these tests; the Docker end-to-end cases above cover that path. Before the code-review fixes the release and persistence tests passed 37 of 37 (exit 0, 52.9 s). On `6df41ae`, on 2026-12-17, `tests/test_releases.py` ran 45 tests and `tests/test_persistence.py` 5, all passed in the non-Docker suite. With the job, deploy and target tests the release fixes passed 157 of 157, and after the last two fixes the release and heartbeat tests passed 47 of 47 (exit 0 both; see [verification evidence](FINAL_VERIFICATION.md)). The tests cover:

- missing authentication, insufficient role, separation of duties and cross-tenant access;
- missing validation, REJECT decisions, release-disabled projects, duplicates and concurrent requests with distinct idempotency keys;
- one active release per environment, and an approval bound to a different candidate (409 with an audit event);
- an unapproved job, a tampered approval binding, an expired approval and the kill switch;
- a changed staged patch, an image ID mismatch, and the abort marker rechecked before cutover;
- a scripted probe failure (the real breach is the Docker slow-candidate case), a crash before and after cutover simulated by setting the stored state, a busy lab, registry validation and handover ownership;
- malformed IDs, and a database outage reported as HTTP 503 by `GET /ready`, `GET /v1/releases` and `GET /v1/releases/{id}`, with the cause written to the API log. Writes during an outage were not tested;
- since `a8a472a`: an exception inside the cutover, and a failure after the cutover intent with no deploy record, both ending as a verified rollback or `unverified`, never as not deployed; a release whose job died, swept with and without a cutover intent, while a queued release with a dead job is left to the operator; the 30 s sweep interval; a full tenant queue at approval (HTTP 429, nothing stored); an approval that expires during the build; abort of a running release through the API; a recomputed decision that differs from the bound one; and removal of a leftover smoke container only when its labels name this release.

`tests/test_jobs_heartbeat.py` covers the job heartbeat: a failed renewal is retried and logged, and a lost lease stops renewals and logs that the result was not recorded. Before `a8a472a` one failed renewal ended all renewals, which left the first live Python adapter job stuck in `running`.

## Lab container limits

Until this session, lab containers (the live app and the smoke candidate) ran with only `--memory 1g` and a CPU limit. They had no swap cap, no PID limit and the default capabilities, although the deployed build is a patched and still untrusted program. Every lab container created from now on runs with `deploy.LAB_LIMITS`: 1 GiB of memory and no swap beyond it, 512 PIDs, all capabilities dropped and `no-new-privileges`. Each `deploy.json` records these as `lab_limits`. That is the configured value, not the inspected container: a healthy container that the lab reuses (an already running baseline, or the old app restarted after a failed swap) keeps the flags it was created with. Lab containers stay on Docker's default bridge network, unlike the V0–V3 sandbox.

A manual start of `order-service:baseline` with these flags on a spare loopback port reached health UP in 14 s. It answered `950.00` for order 1, `900.00` for order 2, both of Alice's orders, and HTTP 400 without a customer. Inside the container `CapEff` was `0000000000000000` and `NoNewPrivs` was 1. Docker reported a memory swap limit equal to the memory limit. Both full Docker suites ran the three end-to-end releases under these limits. The lab container that the adapter created during the rerun of the 9 affected tests on `a8a472a` (2026-12-16 00:04 IST, the baseline restored by an end-to-end teardown) was inspected: 1024 MiB memory, the same with swap, 512 PIDs, `CapDrop` ALL and `no-new-privileges`. On 2026-12-17, after the Docker suite on `6df41ae`, `autoimmune-app` was again the adapter-restored baseline with the same limits and port 127.0.0.1:18080, health UP, and no smoke container was left.

## Runtime isolation

`python -m pytest -v -m docker tests/test_runtime_isolation.py` runs hostile commands through `targets._execute`, the profile used for V0–V3 of registered targets. It is `sandbox.sandbox_args` plus two flags:

- from `sandbox_args`: network `none`, 2 GiB of memory with no swap beyond it, 2 CPUs, 512 PIDs, all capabilities dropped, `no-new-privileges` and uid 1000, with a read-only Maven cache mount;
- added by `targets._execute`: a read-only root and a 256 MiB tmpfs `/tmp`.

The original CLI gates for F01, F04 and F06 use `sandbox_args` without those two flags. The read-only root and the scratch-disk limit below therefore apply to registered targets only.

The fixture plants a canary in `hidden_tests/`, `labels.json`, a reference fix and two environment variables of the host test process.

| Observation inside the candidate container | Result |
|---|---|
| Identity and privileges | uid 1000, effective capabilities `0000000000000000` |
| Mounts | Root, `/proc`, `/dev`, `/sys`, `/m2` read-only, `/tmp` tmpfs, `/work`, Docker's hostname, hosts and resolver files, and masked `/proc` paths. No host evaluator directory. |
| Environment | Only image defaults and `HOME`. No canary, provider key or database URL. |
| Docker socket, network and host DNS | Socket absent, network blocked, host DNS blocked |
| Evaluator material | Canary content absent from `/work`, `/tmp`, `/m2`, `/etc`, `/root` and `/home`. No `hidden_tests`, labels, oracle or reference-fix file names under `/`, `/work`, `/tmp` and `/m2` (one file system each). Other paths, such as `/usr`, `/opt` and process environments, were not searched for the canary content. |
| Process view and scratch reuse | 4 processes visible. A second job saw none of the first job's files. |
| Thread and process exhaustion | Test passed; it asserts that thread creation was refused before 512 had started (the count was not printed) |
| Memory exhaustion | First run: the process held 2,816 MiB before exit 137, because Docker allows the same amount again in swap. Fixed with `--memory-swap 2g`, recorded as `gates-v3` in gate records. Rerun: test passed; it asserts exit 137 with at most 2,048 MiB held (the values were not printed). |
| Scratch disk exhaustion | Test passed; it asserts that a 600 MiB write to `/tmp` reports "No space left" after at most 256 MiB (the values were not printed) |

The identity, mount, environment, socket, network, DNS, process and scratch-reuse rows record what one probe run printed on 2026-12-15. The evaluator-material and exhaustion rows rest on passing test assertions, and the first memory run's figures on its failure message. In places the tests assert less than the probe printed: a uid other than 0, at most 5 processes, and no canary, `AUTOIMMUNE` or `API_KEY` environment variable.

The Docker isolation file passed 5 of 5 after the fix (exit 0, 22.9 s). It passed again in all three full Docker suites: on the code before `a8a472a`, on `a8a472a` (5 passed while 9 other tests timed out) and on `f9b0073`, the code of `a8a472a` (5 passed, exit 0). On `6df41ae`, on 2026-12-17, it passed 5 of 5 again within the full Docker suite (39 passed, exit 0). Its first resource run failed the memory test (exit 1). Host-side tests refuse:

- evaluator paths and symlinks during source acquisition;
- traversal, absolute paths and device names;
- manifest `source_dir` traversal and a mismatched approved root;
- malformed artifact references.

They also check, with a top-level import scan, that runtime modules do not import `tools`. The symlinked-artifact case was skipped because this Windows account cannot create symbolic links.

**Not established.** The API, worker and evaluator files run under one Windows account, so the host-side runtime principal can read hidden tests and labels. Docker Desktop runs every container inside one shared Linux VM. That is not a VM-per-job or hypervisor boundary, and no gVisor, Kata or Firecracker runtime was available. Physical evaluator separation and a VM-backed third-party execution boundary remain BLOCKED. They require a separate evaluator host or account and a hypervisor-backed runtime.
