# ADR-0006: Docker Compose is the primary install; Kubernetes/Argo Rollouts is an optional extension with explicit promotion criteria

| Field | Value |
|---|---|
| Status | Proposed — pending integration sign-off |
| Date | 2026-11-19 |
| Package | P02 |
| Deciders | Integration owner and team. **Not signed.** Drafted by an AI agent. |
| Implementation | **PROPOSED.** No Compose file exists yet. Owner package: P18. P08 uses it for the lab release adapter. |
| Defects addressed | D5, D6 (network and namespace separation); supports D12 (separate volumes and roles) |
| Kernel references | `project_spec.schema.json#/$defs/Environment` (`deploy_mode`: `none`, `lab_container`, `compose_canary`); [03 §8.9 trust matrix](../03_state_machines.md) |
| Relates to | `deploy/kubernetes/` (`canary-rollout.yaml`, `crd-autoimmune-repair.yaml`, `networkpolicy.yaml`, `rbac.yaml`, `service.yaml`) |

## Context

- **Hardware and team.** Windows laptops with Docker Desktop (WSL2 backend), 3 students, target freeze in the second week of December 2026. The jury demo must work offline.
- **Planned workload.** About 2 concurrent isolated jobs and about 10 read-only viewers (P18 example SLO). Maven builds dominate CPU and memory.
- **Existing Kubernetes manifests.** `deploy/kubernetes/` has an Argo `Rollout` with 10 replicas, a `CustomResourceDefinition`, RBAC, a `NetworkPolicy` and Services. Nothing shows that a controller, a cluster or Argo analysis was ever exercised (00_READ_FIRST). They are untested examples.

## Decision

1. **Docker Compose v2 is the primary, supported install** for development, the private lab and the jury demo: one `docker compose up` after a documented `.env` setup.
2. **Compose services** (PROPOSED names; images pinned by digest):

   | Service | Role | Volumes | Networks | Published ports |
   |---|---|---|---|---|
   | `postgres` | PostgreSQL (ADR-0002) | `ai-pgdata` | `ai-control` | none by default (127.0.0.1 only in a dev override) |
   | `migrate` | One-shot Alembic upgrade, then exit | none | `ai-control` | none |
   | `api` | FastAPI control plane | runtime artifact store: read + write-once for the upload roles `test_source` and `diff` (uploadInputArtifact) | `ai-control`, `ai-edge` | none (behind `edge_proxy`) |
   | `worker` | Worker supervisor: worker, detector, reaper, and the release job kinds `release.execute` / `release.reconcile` / `benchmark.stage` (logical owner `release_worker`; no separate release container or DB role in v1, M4) | runtime store, read + write-once (incl. `build_log`, `build_output`, `image_manifest`); Docker Engine socket | `ai-control`, `ai-egress`, `ai-probe-{slug}` (attached at runtime) | none |
   | `edge_proxy` | Reverse proxy and static UI; TLS with a local certificate, always; `/api/*` -> `api` `/*` | none | `ai-edge` | `127.0.0.1:8443` by default |
   | `egress_proxy` | Allowlisting forward proxy for the dependency seed only (PROPOSED) | none | `ai-egress`, `ai-seed` | none |
   | `otel-collector`, `jaeger`, `prometheus` | Profile `observability` only (ADR-0012) | own | `ai-control` | none, or 127.0.0.1 |
   | `evaluator` | Profile `evaluator`, one-shot offline CLI (ADR-0010); mounts the Docker socket only in this profile, for oracle-eval runners, never concurrently with runtime jobs (M6) | evaluator store, read-write; runtime store, read-only | `ai-evaluator` | none |

3. **Compose declares the platform, not runtime resources.**
   - Runners and lab environments are created at runtime by `worker` (release job kinds for lab environments) through the Docker Engine. That covers per-environment networks `ai-lab-{slug}` and `ai-probe-{slug}`, the environment reverse proxy `env_proxy` and the blue/green slots.
   - Each resource has a namespaced name and `io.autoimmune.*` labels, and the reaper removes resources by label (ADR-0009).
   - Compose never uses fixed container names for runtime resources (D6).
4. **Network zones** (normative list: `contracts/v1/network_policies.json`; tables in [01 §8](../01_system_context.md) and [06 §8.1](../06_trust_and_threat_model.md)).
   - Runners: network `none`.
   - **Lab networks.** Each environment has an `internal` Docker network `ai-lab-{slug}`, holding only `env_proxy` and the slots. Candidate services therefore have no internet egress and cannot reach any platform process.
   - **Probe networks.** Each environment also has an `internal` network `ai-probe-{slug}`, holding only `env_proxy` and `worker` (detector, release monitor). Trusted processes reach targets only through the proxy and never share a network with candidate code.
   - `api` and `edge_proxy` are never attached to a lab or probe network (deny rule X-14).
   - **`ai-control`** is `internal`; **`ai-seed`** is `internal` and reaches package registries only through `egress_proxy`.
   - **`ai-egress`.** `worker` is the only application service on the `ai-egress` network (plus `egress_proxy` as the seed upstream), which it needs for the allowlisted model endpoint and git hosts. Docker Desktop cannot filter container egress, so the allowlist is enforced in application code (HTTP client allowlist). On a Linux VM, P18 may add host firewall rules (`DOCKER-USER` chain).
5. **Secrets.**
   - Values come from a git-ignored `.env` or from Compose `secrets:` files outside the repository.
   - The provider key goes only to `worker`.
   - The session signing key goes only to `api`.
   - Each DB role has its own password.
   - No secret is baked into an image or written to the DB, logs or artifacts.
6. **Development mode.** `api` and `worker` may also run as host Python processes against Compose `postgres` while debugging, with the same code (`http://127.0.0.1:8000`, loopback only). Trust claims hold only for the Compose deployment.
7. **Kubernetes/Argo stays optional.** `deploy/kubernetes/` is labelled "examples, not supported" until **all** the promotion criteria below hold.

### Criteria to promote Kubernetes from optional to supported

| # | Criterion | Evidence required |
|---|---|---|
| K1 | The Compose path has passed P08 and P18 acceptance first | Signed P08/P18 reports |
| K2 | A **measured** need that Compose cannot meet, e.g. workers on more than one host, or a real traffic split across replicas with at least `min_requests` per canary step | Measurement in a P18 report |
| K3 | A disposable cluster exists (kind/k3d/minikube or a campus cluster) | Cluster version and setup script |
| K4 | The CNI enforces `NetworkPolicy`, shown by a negative test (some default laptop CNIs do not enforce it) | Test output |
| K5 | A Kubernetes release adapter implements the **same** kernel release machine: cutover intent before the first weight change, `Verification` by running digest from pod status, missing analysis data counted as a breach, reconciliation from controller state; Argo analysis results are recorded as AutoImmune `Observation`s, not trusted on their own | Contract tests plus the P08 failure matrix on the cluster |
| K6 | Runners on Kubernetes are at least as isolated as the Docker profiles: no service-account token automount, deny-all `NetworkPolicy`, PodSecurity `restricted`, no secrets | Negative tests |
| K7 | A named owner with budget left before the feature freeze, without displacing P13–P15 research work | Updated `STATUS.md` |
| K8 | A new ADR, signed by the integration owner, partially supersedes this one | ADR |

## Alternatives considered

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| **Docker Compose primary** | Matches Docker Desktop on every laptop; one command; offline; low memory overhead | Single host; no HA; no native egress filtering on Docker Desktop | **Chosen** |
| Kubernetes primary (kind/k3d on laptops) with Argo Rollouts | Real canary controller, `NetworkPolicy`, RBAC | Memory pressure next to Maven builds on laptops; NetworkPolicy enforcement depends on the CNI; operating the controller and Argo; learning curve; 3-week budget; YAML alone proves nothing | Optional (criteria above) |
| Plain `docker run` scripts (extend the status quo) | Nothing new to learn | No declarative topology; hard to reproduce on a second machine (P18 acceptance) | Rejected |
| Docker Swarm | Compose-like syntax, overlay networks | Little gain on one node; another orchestrator to explain | Rejected |
| Nomad / Podman Compose | Lighter alternatives | New to the team; Podman on Windows has weaker parity with Docker Desktop | Rejected |

## Consequences

**Positive**
- A reproducible install on any team laptop and on a Linux VM (P18).
- The jury demo can run fully offline with replay mode and the static snapshot.

**Negative**
- One host and no high availability. The paper and UI must not claim HA or production scale.
- WSL2 memory must be sized (`.wslconfig`) for Postgres, workers, Maven runners and the lab environment. The budget below (m9) is computed from the limits in `sandbox_profiles.json` and proposed service limits; P18 measures the real peaks at IC-1/IC-2 on every team laptop, not first at IC-5.

  | Item | Limit (MB) | Count (default) | Subtotal (MB) |
  |---|---|---|---|
  | runner (validate/scan/build profile, `memory_mb`) | 2048 | `max_concurrent_validations` | 2048 x N |
  | lab slot (runtime-lab `--memory 1024m`) | 1024 | 2 (blue + green) per environment | 2048 |
  | `env_proxy` | 64 | 1 per environment | 64 |
  | `postgres` | 512 | 1 | 512 |
  | `api` | 256 | 1 | 256 |
  | `worker` (supervisor, Python) | 512 | 1 | 512 |
  | `edge_proxy` | 64 | 1 | 64 |
  | Docker Desktop VM overhead (estimate) | 1024 | 1 | 1024 |
  | **Total** | | N = 1 / N = 2 | **6528 / 8576** |

  Rule: default `max_concurrent_validations = 1` when the WSL2 VM has less than 8 GB; 2 needs at least 10 GB. Minimum `.wslconfig` for an 8 GB laptop is not enough for N = 2 (Docker Desktop's default is 50 % of RAM = 4 GB): set `[wsl2] memory=7GB` and `swap=4GB` on 16 GB laptops and keep N = 1 on 8 GB laptops (no lab release concurrently with validation there). The observability profile is off by default.
- For a VM deployment, Docker Engine on Linux is used. Docker Desktop licence terms (education use is permitted) are checked by P18 if the context changes.

## AGENTS.md impact (needs owner approval)

*Stack: Docker for sandbox and deployment* stays. Add: "Docker Compose is the supported install; Kubernetes manifests are unsupported examples unless promoted by ADR".

## Verification (planned; not executed)

| Check | Owner |
|---|---|
| Clean-checkout install from the docs on a second machine | P18 |
| `api` has no Docker socket mount; runners have no network; DB port not published by default | P18 |
| Failure matrix: worker kill, DB restart, disk full, broken image | P18 |
