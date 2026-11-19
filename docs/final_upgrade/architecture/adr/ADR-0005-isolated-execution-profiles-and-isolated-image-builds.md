# ADR-0005: Isolated execution profiles (validate, scan, build) and a lab-only deploy context; images are built inside the isolated profile

| Field | Value |
|---|---|
| Status | Proposed — pending integration sign-off |
| Date | 2026-11-19 |
| Package | P02 |
| Deciders | Integration owner and team. **Not signed.** Drafted by an AI agent. |
| Implementation | **PROPOSED.** Owner package: P06. P03 owns the command plans, P08 the image assembly and digests at release. |
| Defects addressed | D1, D4, D5, D6, D12 |
| Kernel references | `run_context.schema.json#/$defs/RunnerProfile`, `RunnerConfig`, `GatePlanItem`; `gate_result.schema.json#/$defs/GateRunner`; `release.schema.json#/$defs/CandidateBuild`; `common.schema.json#/$defs/AdapterImages`, `BuildEvidence`, `TestEvidence`, `ScanEvidence`; [03 §4 L1–L4](../03_state_machines.md) |
| Replaces / wraps | `pipeline/sandbox.py` `sandbox_args()` (line 68), `_maven()`, `_semgrep()`, `_git_apply()`; `pipeline/deploy.py` `build_image()` (line 119); `app/Dockerfile` as the deploy recipe |

## Context

**Gates today.** `sandbox_args()` already applies:

- `--network none`, `--memory 2g`, `--cpus 2`, `--pids-limit 512`;
- `--cap-drop ALL`, `no-new-privileges`;
- a non-root user.

The remaining gaps:

| Gap | Where | Defect |
|---|---|---|
| The workspace is bind-mounted read-write from a host temp directory | `sandbox.py` | — |
| One Maven cache volume, `autoimmune-m2`, is shared read-only by every run and every project | `sandbox.py:40` | — |
| `git apply` of the untrusted diff runs on the host | `_git_apply` | — |
| Images are referenced by tag | `sandbox.py:38-39` | — |
| Semgrep runs without `--disable-nosem`; a `.semgrepignore` or skipped file is not detected | `_semgrep` | D4 |
| PASS is only the tool exit code, so a run in which no test executed can pass | `sandbox.py` | D1 |
| The release image is built by `docker build -t <tag> <patched tree>` on the host, with network | `deploy.build_image()` | D5 |
| That build uses the **candidate-editable** `app/Dockerfile`, whose `RUN --mount=type=cache,target=/root/.m2` gives a shared, writable BuildKit cache, then `mvn package -DskipTests` | `app/Dockerfile` | D5 |

Docker Desktop on Windows runs containers in a WSL2 VM. A container is not a strong boundary against kernel exploits.

## Decision

### Four execution contexts

Three of them are kernel runner profiles (`RunnerProfile.profile`). The fourth is the release worker's access to a lab environment. The brief's "test" profile is the kernel profile `validate`.

| Context | Kernel name | Used for | Executes untrusted code? | Network | Inputs / mounts |
|---|---|---|---|---|---|
| validate | `RunnerProfile.profile = validate`; `GateRunner.profile = validate` | V0 compile (plus `git apply` in a fresh workspace), V1 reproducers, V2 suite minus reproducers, V4 when enabled | yes: candidate code and tests run | `none` | Workspace copy (scratch, read-write); per-project dependency cache read-only; output directory with a size cap |
| scan | `scan` | V3 Semgrep, baseline once per run and then each candidate | no: the scanner parses code | `none` | Tree read-only; ruleset = RunContext config unit `scanner_rules`, mounted read-only |
| build | `build` (recorded as `CandidateBuild.profile = build-isolated`) | Release package step (e.g. jar) | yes: compilation | `none` | Admitted tree; read-only seed cache |
| deploy | not a runner profile; release job kinds in the `worker` process (logical owner `release_worker`, M4) | Running the candidate image in a lab environment | yes: the candidate service runs | per-environment lab network only; no host network; no internet egress intended | none from the host; image by digest only |

### Constraints common to all runner profiles

These are kernel `RunnerProfile` consts:

- `network: none`;
- `docker_socket: false`, `secrets: false`, `evaluator_mounts: false`;
- `no_new_privileges: true`, `cap_drop_all: true`;
- non-root `user` (uid:gid);
- `read_only_root` where the toolchain allows it, with explicit tmpfs scratch.

Resources and naming:

- CPU, memory, pids and disk come from `ProjectSpec.limits`; timeouts from `GatePlanItem.timeout_s`.
- A timeout or a tool error is never PASS.
- Docker's default seccomp profile stays on; `seccomp=unconfined` and `--privileged` are forbidden.
- Container names are prefixed with `RunContext.resource_namespace` (`ai-<slug>-<run12>`) and carry `io.autoimmune.*` labels for reaping.
- Toolchain images are pinned by digest (`AdapterImages.build_test`, `scan`, `runtime_base` are `ImageRef` with `@sha256:`).

### Evidence, not exit codes (D1, D4)

The runner returns reports (JUnit XML, Semgrep JSON with `paths.scanned` and `errors`) and the test inventory. The kernel `gate_verdict()` applies the GateResult rules. In particular:

- **V1/V2 PASS** requires at least one report, `executed >= 1`, `failed = errored = 0`, the required ids present and passed, and an inventory. A run with `-DskipTests` therefore cannot pass.
- **V3 PASS** requires:
  - `suppressions_disabled` (`--disable-nosem`);
  - no scanner error of any level;
  - nothing skipped;
  - `coverage_complete`;
  - rules loaded;
  - a findings list.

### Images are built inside the isolated profile (D5)

1. **Package (untrusted compilation).**
   - The adapter's `package` command runs in a `build` runner: network `none`, per-project read-only seed cache.
   - Input: the exact admitted tree. Protected build files are unchanged from the baseline, which V0 `build_files_unchanged` and the L1 admission re-check confirm.
   - Output: one build artifact, whose hash is recorded as `CandidateBuild.build_artifact_sha256`.
2. **Image assembly (trusted, copy-only).**
   - The release worker runs `docker build --network none`.
   - The build context contains only the build artifact and the adapter's Dockerfile **template**. No repository files, no candidate Dockerfile.
   - The template only `COPY`s the artifact onto the digest-pinned `runtime_base`. No `RUN` step executes candidate code, and no BuildKit cache mount is shared across projects.
   - Recorded fields: `dockerfile_source = adapter_template`, `network = none`, `cache = readonly_seed`, `recipe_sha256`, `build_input_sha256`. Approvals bind `build_input_sha256` (S-G7).
3. **Digest semantics.**
   - In the local lab, `ImageDigest` is the content-addressed image ID (`sha256:...` from `docker image inspect`). `pipeline/deploy.py` already records image IDs (`image_id()`).
   - Containers are started by ID, never by a mutable tag.
   - Verification compares the running container's `.Image` with the expected digest.
   - Registry `RepoDigests` are needed only for the optional Kubernetes path (ADR-0006).

### Dependency acquisition (separate and trusted; PROPOSED)

- **Launcher (m15, one name everywhere: `deps-seed`).** In v1 the dependency seed is run by the host-only admin CLI `deps-seed` (operator-initiated, at project registration or when the baseline build files change); it writes the seed manifest as a `config` artifact referenced from the `runner_profiles` config unit. It is never a worker job in v1 (no job_kind exists for it); v2 proposal: job_kind `project.deps_seed`. The `deps-seed` profile in `contracts/v1/sandbox_profiles.json` names the same launcher. It fetches dependencies **for the baseline build files at the pinned commit**. Network is limited to an allowlist of package registries.
- It writes a per-project content-addressed volume (`RunnerProfile.dependency_cache` pattern `ai-<slug>-deps-<12hex>`), which is mounted read-only into runners.
- The cache is never shared across projects and is never writable by a runner.
- Candidates cannot add dependencies, because build files are protected.
- The kernel has no contract for this network-enabled step and no record of what was fetched. The sibling adapter file reports this as ADP-07; this ADR reports it too. The sibling file [`contracts/v1/adapter_capabilities.json`](../../../../contracts/v1/adapter_capabilities.json) proposes, per adapter, an onboarding-only seed from the protected baseline build files, keyed by the build-files hash:
  - `mvn dependency:go-offline` for `java-maven`;
  - a wheels-only `pip install --only-binary=:all:` for `python-pytest`, so installing runs no repository code.

  This ADR adopts that proposal. Until a v2 field exists, P06 stores the seed manifest (build-files hash plus the hashes of the fetched files) as an artifact with role `config` and references its hash in the `runner_profiles` config unit.

### Workspace transfer (PROPOSED; P06 validates on Windows)

The worker never bind-mounts host paths of repository content into runners. Instead it:

1. creates the runner container;
2. uploads the workspace as a tar through the Docker API (`docker cp` / archive upload);
3. starts the container;
4. downloads only the size-capped output directory.

This behaves the same whether the worker runs on the host or inside a Compose container. On Docker Desktop, bind-mount paths are resolved on the Docker VM, not inside the worker container. If P06 measures unacceptable overhead, the fallback is a per-run named volume (namespaced, deleted at job end).

### Isolation boundary statement

- Containers on Docker Desktop are accepted only for **owner-approved lab repositories** registered by an admin (support level `supported` or `experimental`).
- Internet-supplied or third-party repositories are **not accepted**. A stronger runtime (gVisor/Kata/dedicated VM) must first be evaluated and independently reviewed (P06).
- Public untrusted execution is blocked.

## Alternatives considered

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| Host `docker build` with the repo Dockerfile (status quo) | Simple | Candidate controls the recipe; network on; shared writable cache (D5) | Rejected |
| BuildKit `RUN` compile inside `docker build --network none` with a context-limited template | One step | Compilation runs inside the daemon's builder, with different limits and logs than the gates; harder to cap pids/disk/time; cache mount semantics | Rejected: same isolation is cheaper through the `build` runner |
| Kaniko / buildah rootless inside a runner | No daemon access needed for the image build | Extra images and tooling; awkward on Docker Desktop; copy-only assembly already removes untrusted `RUN` steps | Deferred |
| gVisor / Kata / Firecracker for every runner | Much stronger boundary | Not readily available on Docker Desktop for Windows; outside the 3-week scope | Required before third-party repos; not v1 |
| One VM per run | Strongest practical isolation | Minutes per run; laptop resources | Rejected for v1 |
| **Kernel runner profiles plus copy-only image assembly from adapter templates** | Same hardened profile for gates and build; D1/D4/D5 closed structurally; digest-pinned | Needs a seed step per project; offline builds only | **Chosen** |

## Consequences

**Positive**
- The repository and the candidate can no longer influence how the image is built or which dependencies are used.
- Every build is reproducible from `build_input_sha256`.

**Negative**
- Projects whose tests need network (external services) are unsupported in v1.
- Packaging is limited to what adapter templates support.
- First-time setup needs `deps-seed` per project. Docker Desktop memory must fit Maven builds plus the platform; P18 measures this.

**Residual risks**
- Container escape on the shared Docker VM. A worker compromise is equal to host lab compromise (ADR-0001).
- No egress filtering exists on Docker Desktop. The model and git egress allowlists are enforced in application code (ADR-0006, ADR-0007).

## AGENTS.md impact (needs owner approval)

- *Gates*: keep "run inside Docker with --network none". Add: PASS requires positive execution evidence, V1 requires the baseline reproducer to fail first (S-G1), and V3 runs with suppressions disabled and full coverage.
- *Deploy and rollback*: "Build a new image from the patched source" becomes "compile in the isolated `build` profile; assemble the image from the adapter template; reference images by digest". "Keep the previous image tag" becomes "keep the previous image digest".

## Verification (planned; not executed)

| Check | Owner |
|---|---|
| Negative tests: outbound network denied, no Docker socket, no secrets in env, no evaluator mount, resource exhaustion and timeout cleanup, path escape in a diff | P06 |
| `-DskipTests` via any route gives V1/V2 `inconclusive` or `fail`, never `pass` | P06 |
| A `nosemgrep` comment or a skipped file blocks a V3 pass | P06 |
| An image built twice from the same `build_input_sha256` has a recorded digest; the running digest is verified | P08 |
| Workspace transfer works with the worker in a container on Windows Docker Desktop | P06 |
