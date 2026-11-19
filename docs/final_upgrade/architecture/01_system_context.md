# 01 System context, containers, components and trust boundaries (kernel-v1)

> **Status: Proposed — pending integration sign-off.** Written 2026-11-19 by an AI agent for package P02 (ADR task). Nothing here is implemented unless marked **EXISTS**. Every container, component and network below is **PROPOSED**.
>
> **Normative sources.** The kernel ([`contracts/v1/*.schema.json`](../../../contracts/v1/), [`state_machines.json`](../../../contracts/v1/state_machines.json), [02](02_domain_model.md), [03](03_state_machines.md)) is normative for names, fields, states and owners. This document and the ADRs never override it.
>
> **Diagrams.** The Mermaid diagrams use C4 conventions (Person, Software system, Container, Component) drawn as flowcharts, because Mermaid's native C4 syntax is experimental. They were checked structurally by a script but **not rendered** with a Mermaid renderer (none was installed; see section 14).

## 1. Scope and reading order

AutoImmune becomes a validation-gated repair control plane for explicitly onboarded lab targets. A model is used only in `diagnose()` and `draft_patches()`. Every decision is deterministic and versioned. Evaluator-only data never reaches the runtime.

Read in this order:
1. this document;
2. the ADRs (section 2);
3. [02 domain model](02_domain_model.md) and [03 state machines](03_state_machines.md);
4. the sibling P02 documents.

Sibling P02 documents present when this was finished (all PROPOSED, written concurrently by other P02 tasks; this task neither wrote nor validated them):
- [`contracts/v1/openapi.yaml`](../../../contracts/v1/openapi.yaml)
- [`contracts/v1/event_catalog.json`](../../../contracts/v1/event_catalog.json)
- [`contracts/v1/adapter_capabilities.json`](../../../contracts/v1/adapter_capabilities.json)
- [04 target adapters](04_target_adapters.md)
- [05 API and events](05_api_and_events.md)
- [07 research protocol versioning](07_research_protocol_versioning.md)
- [08 migration plan](08_migration_plan.md)
- [09 ownership and integration](09_ownership_and_integration.md)

The ADRs record the architectural decisions. Those documents hold the detailed contracts, mappings and ownership.

Code citations (`file:line`) in this document and in the ADRs refer to the committed P02 base `dc56b50`. P01 is rewriting parts of `pipeline/` in the uncommitted working tree, so line numbers there differ.

## 2. ADR index

All ADRs have status **Proposed — pending integration sign-off**.

| ADR | Decision | Main defects | Owner packages |
|---|---|---|---|
| [ADR-0001](adr/ADR-0001-modular-monolith-control-plane-and-worker-supervisor.md) | Modular-monolith FastAPI control plane plus a trusted worker supervisor that also runs the release job kinds (logical owner release_worker, M4); one image; coordination only through PostgreSQL (not microservices) | D6, D7, D9, D10 | P05, P16, P18 |
| [ADR-0002](adr/ADR-0002-postgresql-authoritative-state-and-job-queue.md) | PostgreSQL authoritative; jobs claimed with `FOR UPDATE SKIP LOCKED`, leases with fencing tokens, transactional outbox; no Redis/Kafka in v1 | D6, D9, D10, D12 | P04, P05 |
| [ADR-0003](adr/ADR-0003-content-addressed-append-only-artifact-store.md) | Content-addressed write-once artifact store (runtime and evaluator stores separate), SHA-256 manifests; local volume, S3-compatible optional | D10, D11, D12 | P04, P06, P18 |
| [ADR-0004](adr/ADR-0004-target-adapter-plugin-model-and-declarative-projectspec.md) | Reviewed in-tree target adapters plus a closed declarative ProjectSpec; protected paths admitted before execution; no caller-supplied commands | D1–D5, D13, D14 | P03, P06 |
| [ADR-0005](adr/ADR-0005-isolated-execution-profiles-and-isolated-image-builds.md) | Runner profiles `validate` / `scan` / `build`, lab-only deploy context; package in `build`, copy-only image assembly from the adapter template; digests not tags | D1, D4, D5, D6, D12 | P06, P03, P08 |
| [ADR-0006](adr/ADR-0006-docker-compose-primary-kubernetes-optional.md) | Docker Compose primary; Kubernetes/Argo optional with promotion criteria K1–K8 | D5, D6, D12 | P18, P08 |
| [ADR-0007](adr/ADR-0007-fixed-llm-boundary-provider-modes-and-provider-cache.md) | Fixed two-stage LLM boundary, `LlmCall` ledger, modes live/replay/scripted/rule, tenant- and project-scoped versioned provider cache that is never a label store | D13, D14 | P07, P04, P06 |
| [ADR-0008](adr/ADR-0008-release-adapter-canary-health-window-verified-rollback.md) | Release adapter: blue/green slots behind a per-environment proxy, optional canary, health window, verified promotion and rollback, reconciliation | D5–D9 | P08 |
| [ADR-0009](adr/ADR-0009-idempotency-concurrency-and-failure-semantics.md) | At-least-once jobs, exactly-once effects only where enforced; idempotency keys; lock per environment, namespaces per run; failure taxonomy; error contract | D6, D9, D10 | P04, P05, P08, P16 |
| [ADR-0010](adr/ADR-0010-research-protocol-versioning-and-offline-evaluator.md) | Three planes; separate offline evaluator; insert-only protocols and sealed snapshots; B0–B3 frozen, B4/B5 separate | D11, D12, D14 | P10–P15, P04 |
| [ADR-0011](adr/ADR-0011-authentication-authorization-rbac-and-approvals.md) | OIDC or local Argon2id accounts, server sessions, RBAC with separation of duties, content-bound single-use approvals | D7 | P16, P08, P17 |
| [ADR-0012](adr/ADR-0012-observability-opentelemetry-and-prometheus.md) | OTel traces, Prometheus metrics and structured logs as optional ops telemetry, kept separate from decision evidence (`Observation`) | D8, D9, D13 | P07, P18 |
| [ADR-0013](adr/ADR-0013-ui-live-console-with-static-snapshot-fallback.md) | Live console plus a static, digest-verified snapshot fallback; no silent fallback; public site static-only | D11 | P16, P17 |
| [ADR-0014](adr/ADR-0014-contract-first-kernel-v1-and-schema-evolution.md) | Closed JSON Schema 2020-12 kernel bundle is normative; versioned evolution in `contracts/v2` | D10, D11, D13, D14 | integration owner |
| [ADR-0015](adr/ADR-0015-incremental-migration-file-ownership-and-integration-sequence.md) | Strangler migration, file ownership, integration sequence, AGENTS.md amendment list | all | integration owner |

## 3. System context (C4 level 1)

```mermaid
flowchart TB
    classDef person fill:#dbe9f6,stroke:#1f4e79,color:#0b2540
    classDef system fill:#1f4e79,stroke:#0b2540,color:#ffffff
    classDef external fill:#eeeeee,stroke:#666666,color:#222222

    operator["Operator<br/>[Person]<br/>onboarding requests, runs, cancel, kill switch on"]
    reviewer["Reviewer<br/>[Person]<br/>verdicts on content-bound approvals"]
    admin["Admin<br/>[Person]<br/>registration, environments, release mode, reconcile"]
    researcher["Research operator<br/>[Person]<br/>benchmark staging, oracle, sealed snapshots"]
    adjudicator["Human adjudicators<br/>[Person]<br/>blind review, P12"]
    viewer["Public viewer or jury<br/>[Person]<br/>read-only"]

    ai["AutoImmune<br/>[Software system, PROPOSED kernel-v1]<br/>validation-gated repair control plane"]
    pub["Public research site<br/>[Software system, static files]<br/>public_ok snapshot bundle"]

    git["Git host<br/>[External system]<br/>allowlisted https, pinned commits"]
    llm["LLM provider<br/>[External system]<br/>OpenAI-compatible, live mode only"]
    target["Onboarded target services<br/>[Lab-owned systems]<br/>order-service and later targets"]
    idp["Identity provider<br/>[External system, optional]<br/>OIDC"]
    regs["Image and package registries<br/>[External systems]<br/>pulls by digest, dependency seed"]

    operator -->|"HTTPS, session"| ai
    reviewer -->|"HTTPS, verdict echoes binding hash"| ai
    admin -->|"HTTPS, session"| ai
    researcher -->|"offline evaluator CLI"| ai
    researcher -->|"blinded review pack"| adjudicator
    adjudicator -->|"verdicts"| researcher
    viewer -->|"HTTPS GET only"| pub
    ai -->|"exports sealed public_ok bundle"| pub
    ai -->|"git fetch of a pinned commit"| git
    ai -->|"diagnose and draft requests only"| llm
    ai -->|"probes, metrics, lab releases"| target
    ai -.->|"optional login"| idp
    ai -->|"setup pulls, seed step"| regs

    class operator,reviewer,admin,researcher,adjudicator,viewer person
    class ai,pub system
    class git,llm,target,idp,regs external
```

| Actor or system | Interaction | Trust |
|---|---|---|
| Operator, Reviewer, Admin | Authenticated browser or authenticated CLI through the API (ADR-0011) | Authenticated, never trusted for decision content. The server re-derives decisions and bindings. |
| Research operator | Offline evaluator CLI with the `ai_evaluator` role (ADR-0010) | The only principal with evaluator-plane access |
| Human adjudicators | Receive blinded packs and return verdicts through the research operator (P12) | Real humans only; never agents |
| Public viewer / jury | Static site only (ADR-0013) | Anonymous |
| Git host | Source of target code (ADR-0004) | Untrusted bytes; host allowlist |
| LLM provider | Diagnose and draft calls (ADR-0007) | Untrusted output; receives allowlisted prompts only |
| Target services | Observed and released by the platform (ADR-0008) | Untrusted behaviour (candidate code runs there) |
| Registries | Toolchain, base images and dependency seed (ADR-0005) | Pinned by digest or hash |

## 4. Containers (C4 level 2)

```mermaid
flowchart LR
    classDef container fill:#2e6aa3,stroke:#112233,color:#ffffff
    classDef store fill:#f5e6c8,stroke:#8a6d1f,color:#222222
    classDef untrusted fill:#f8d7d7,stroke:#aa3333,color:#222222
    classDef external fill:#eeeeee,stroke:#666666,color:#222222
    classDef optional fill:#e8e8f8,stroke:#555577,color:#222222,stroke-dasharray:4 3

    browser["Browser SPA<br/>[React, TS, Vite]<br/>live mode or snapshot mode"]
    llm["LLM provider<br/>[External]"]
    git["Git host<br/>[External]"]

    subgraph dockerhost["Docker host: Docker Desktop WSL2 VM or Linux VM, one Compose project"]
        web["edge_proxy<br/>[Reverse proxy and static UI]<br/>TLS local certificate, 127.0.0.1:8443<br/>/api/* to api"]
        api["api<br/>[FastAPI control plane]<br/>commands, queries, SSE<br/>DB role ai_api, no Docker socket"]
        worker["worker<br/>[Python worker supervisor]<br/>jobs, detector, reaper,<br/>release.execute / release.reconcile under environment lease<br/>DB role ai_worker, Docker Engine"]
        db[("postgres<br/>[PostgreSQL 16]<br/>schemas runtime, research, evaluator")]
        rtstore[("runtime artifact store<br/>[named volume, content-addressed]")]
        evstore[("evaluator artifact store<br/>[named volume]")]
        runner["runner containers<br/>[ephemeral]<br/>profiles validate, scan, build<br/>network none, no secrets, no socket"]
        subgraph labenv["lab environment, one per Environment"]
            envproxy["env_proxy<br/>[container, pinned digest]<br/>on ai-lab-slug and ai-probe-slug"]
            slots["blue and green slots<br/>[target images by digest]"]
        end
        evaluator["evaluator<br/>[one-shot CLI, Compose profile evaluator]<br/>DB role ai_evaluator, ai-evaluator network,<br/>Docker socket for oracle-eval only in its profile"]
        obs["observability<br/>[Compose profile]<br/>otel-collector, jaeger, prometheus"]
    end

    browser -->|"HTTPS, cookie, CSRF, SSE"| web
    web -->|"HTTP on ai-edge"| api
    api -->|"SQL, CAS, outbox"| db
    api -->|"read, download allowlist"| rtstore
    worker -->|"claim jobs, fenced writes"| db
    worker -->|"write-once"| rtstore
    worker -->|"create, upload workspace, collect reports"| runner
    worker -->|"HTTPS, egress allowlist"| llm
    worker -->|"HTTPS fetch, host allowlist"| git
    worker -->|"probes and health window via ai-probe-slug"| envproxy
    worker -->|"release jobs: ensure networks, proxy, route; start by image ID"| slots
    envproxy -->|"ai-lab-slug"| slots
    evaluator -->|"evaluator and research schemas"| db
    evaluator -->|"read-write"| evstore
    evaluator -->|"read sealed runtime export"| rtstore
    api -.->|"OTLP, metrics"| obs
    worker -.->|"OTLP, metrics"| obs

    class web,api,worker container
    class db,rtstore,evstore store
    class runner,slots untrusted
    class llm,git external
    class obs,evaluator optional
```

| Container | Kernel owner(s) | Runs untrusted code? | Holds secrets | ADR |
|---|---|---|---|---|
| `edge_proxy` | none | no | TLS private key (local certificate) | 0006, 0011, 0013 |
| `api` | `control_plane_api` | no | session/CSRF signing key, `ai_api` DB password | 0001, 0011 |
| `worker` | `worker`, `detector`, `reaper`, and the logical owner `release_worker` (release job kinds, M4) | no (launches runners, the build runner and lab slots) | provider key, git `credentials_ref` secrets, `ai_worker` DB password, registry credentials if any | 0001, 0005, 0007, 0008 |
| `env_proxy` (one per Environment) | none | no (routes untrusted traffic) | none | 0008 |
| runner (ephemeral) | none | **yes** | none (kernel const `secrets: false`) | 0005 |
| lab slots | none | **yes** (candidate service) | none | 0008 |
| `postgres` | none | no | role passwords | 0002 |
| artifact stores | none | no | none | 0003 |
| `evaluator` | not a runtime owner | runs hidden tests inside its own oracle sandbox (Docker socket only in the `evaluator` Compose profile, never concurrently with runtime jobs; M6) | `ai_evaluator` DB password | 0010 |
| observability | none | no | none | 0012 |

## 5. Components (C4 level 3)

### 5.1 Control plane API

```mermaid
flowchart TB
    classDef comp fill:#dfeaf6,stroke:#2e6aa3,color:#111111
    classDef store fill:#f5e6c8,stroke:#8a6d1f,color:#222222

    subgraph apic["api container: FastAPI control plane"]
        mw["request middleware<br/>session cookie, CSRF, rate limit, trace context, problem+json errors"]
        authz["authn and RBAC<br/>viewer, operator, reviewer, admin, separation of duties"]
        rmeta["meta routes<br/>health, version, session"]
        rproj["project routes<br/>onboarding requests, projects, spec versions, environments, adapters, policies"]
        rinc["incident routes<br/>manual and failed_test triggers, dismiss"]
        rrun["run routes<br/>start with Idempotency-Key, cancel, context, candidates, gates, decisions, jobs, artifacts"]
        rappr["approval routes<br/>approve or reject with echoed binding_sha256"]
        rrel["release routes<br/>status, observations, kill switch, reconcile"]
        revt["event routes<br/>JSON pages and SSE per stream, Last-Event-ID"]
        rres["research routes<br/>sealed snapshots, team and public_ok"]
        svc["command services<br/>CAS transitions R1 R13 R14 R21 R22, A2 A3 A7, J1a J3"]
        idem["idempotency store<br/>24 h, request hash"]
        repo["tenant-scoped repositories<br/>runtime and research schemas only"]
        artr["artifact reader<br/>hash verified on read"]
        val["contract validator<br/>contracts/v1, local registry"]
    end
    db[("PostgreSQL")]
    rt[("runtime artifact store")]

    mw --> authz
    authz --> rmeta
    authz --> rproj
    authz --> rinc
    authz --> rrun
    authz --> rappr
    authz --> rrel
    authz --> revt
    authz --> rres
    rproj --> svc
    rinc --> svc
    rrun --> svc
    rappr --> svc
    rrel --> svc
    svc --> idem
    svc --> val
    svc --> repo
    revt --> repo
    rres --> repo
    rrun --> artr
    repo --> db
    idem --> db
    artr --> rt

    class mw,authz,rmeta,rproj,rinc,rrun,rappr,rrel,revt,rres,svc,idem,repo,artr,val comp
    class db,rt store
```

The API performs only the transitions that the kernel assigns to `control_plane_api`:

| Machine | Transitions |
|---|---|
| Run | R1, R13, R14, R21, R22 |
| Job | J1a, J3 |
| Approval | A2, A3, A7 |

It can set `Release.abort_requested_at` and `Environment.kill_switch`, but never moves a Release ([03 §4](03_state_machines.md)). The route surface is the sibling draft [`contracts/v1/openapi.yaml`](../../../contracts/v1/openapi.yaml).

### 5.2 Worker supervisor and release worker

```mermaid
flowchart TB
    classDef comp fill:#dfeaf6,stroke:#2e6aa3,color:#111111
    classDef pure fill:#d9ead3,stroke:#38761d,color:#111111
    classDef edge fill:#fdf2d0,stroke:#b8860b,color:#111111

    subgraph wk["worker container: trusted worker supervisor"]
        sup["supervisor<br/>N slots as child processes, heartbeat 15 s, self-fencing"]
        claim["job claimer<br/>FOR UPDATE SKIP LOCKED, token from fencing_seq"]
        hprep["run.prepare<br/>acquire source, SourceManifest, RunContext with 11 config units"]
        hbase["run.baseline<br/>baseline V1 must fail, V2 and V3 must pass"]
        hdiag["run.diagnose<br/>model egress allowed"]
        hdraft["run.draft<br/>model egress allowed, then scope-v1 admission"]
        hval["candidate.validate<br/>V0 to V3, V4 when enabled"]
        hdec["run.decide<br/>DecisionInput, Decision, CandidateSelection, Approval PENDING"]
        dom["domain kernel<br/>gate_verdict, scope-v1, B3 decide-v1, select-v1.1, canonical hashing"]
        adp["target adapters<br/>java-maven, python-pytest: plan commands, parse evidence"]
        prov["provider boundary<br/>live, replay, scripted, rule, LlmCall ledger, leak check, scoped cache"]
        rl["runner launcher<br/>profiles validate and scan, workspace upload, output cap"]
        det["detector loop<br/>Observation, Incident, fingerprint dedup"]
        reap["reaper<br/>maintenance.reap: leases, approvals, stalls, labelled cleanup"]
        wst["store<br/>fenced transactions, outbox, artifact writer"]
    end

    subgraph rw["release job kinds: same worker process, logical owner release_worker (M4)"]
        rclaim["release job claimer"]
        lease["environment lease manager<br/>token re-check with 20 s margin"]
        rsm["release state machine<br/>L0 to L20, compensation on BaseException"]
        pre["preflight recheck<br/>binding, expiry, admission, build inputs, baseline digest"]
        bld["isolated build<br/>build runner, template image, image ID digest"]
        radp["release adapter<br/>ensure_network, ensure_proxy, ensure_slot, route, running_digest, remove_owned"]
        mon["release monitor<br/>health window Observations"]
        rec["reconciler<br/>keyed on cutover_intent_at"]
        rst["store<br/>fenced Release and Environment writes"]
    end

    sup --> claim
    claim --> hprep
    claim --> hbase
    claim --> hdiag
    claim --> hdraft
    claim --> hval
    claim --> hdec
    hprep --> adp
    hbase --> rl
    hval --> rl
    rl --> adp
    hbase --> dom
    hval --> dom
    hdraft --> dom
    hdec --> dom
    hdiag --> prov
    hdraft --> prov
    hprep --> wst
    hbase --> wst
    hdiag --> wst
    hdraft --> wst
    hval --> wst
    hdec --> wst
    det --> wst
    reap --> wst
    rclaim --> lease
    lease --> rsm
    rsm --> pre
    rsm --> bld
    rsm --> radp
    rsm --> mon
    rsm --> rec
    rsm --> rst
    pre --> dom

    class sup,claim,hprep,hbase,hdiag,hdraft,hval,hdec,det,reap,wst,rclaim,lease,rsm,pre,bld,radp,mon,rec,rst comp
    class dom pure
    class prov,adp edge
```

**Component rules.**

- `domain` is pure: no I/O. For B3 it wraps decide-v1 exactly as committed at `dc56b50` (`tests/contracts/reference_decide_v1.py` pins it); the working-tree `pipeline/decide.py` of another package now reports `decide-v2`, which would be a new policy label, never B3.
- `provider boundary` is the only component with model egress, and only inside `run.diagnose` / `run.draft` jobs (`Job.model_egress`).
- `target adapters` never decide a status. `gate_verdict()` does (S-G2).
- The release job kinds share `domain` for the admission re-check (S-G5); the logical owner `release_worker` owns every Release transition except the reaper's bound-exhausted UNVERIFIED end (L22.*).

## 6. Dataflow and trust boundaries

Zones are trust levels. Every arrow that crosses a zone border is labelled with its flow id (F*) and its trust boundary (TB*). Red dashed zones hold untrusted code, data or actors. The purple zone is evaluator-restricted.

```mermaid
flowchart LR
    classDef dfnode fill:#ffffff,stroke:#333333,color:#111111

    subgraph Z0["Z0 Internet, anonymous"]
        anon["public viewer"]
    end
    subgraph Z9["Z9 public static hosting"]
        pubsite["public_ok bundle, static files"]
    end
    subgraph Z1["Z1 authenticated user devices"]
        ub["browser or authenticated CLI"]
    end
    subgraph Z2["Z2 control plane"]
        web2["edge_proxy"]
        api2["api"]
    end
    subgraph Z3["Z3 trusted workers, Docker Engine privilege"]
        wk2["worker: jobs, detector, reaper"]
        rw2["worker: release job kinds"]
        dock["Docker Engine socket"]
    end
    subgraph Z4["Z4 runtime and research data"]
        db2[("runtime and research schemas")]
        rt2[("runtime artifact store")]
    end
    subgraph Z5["Z5 untrusted execution"]
        run2["runner: repository and candidate code"]
    end
    subgraph Z6["Z6 lab environment"]
        lab2["environment proxy, candidate and baseline slots"]
    end
    subgraph Z7["Z7 external services"]
        llm2["LLM provider"]
        git2["Git host"]
    end
    subgraph Z8["Z8 evaluator plane, restricted"]
        ev2["offline evaluator"]
        evdb[("evaluator schema and store: hidden tests, labels, oracle, blind mapping")]
        orc["oracle sandbox"]
    end

    anon -->|"F17 GET static files (TB1)"| pubsite
    ub -->|"F1 login and commands, F8 verdict with binding hash (TB2)"| web2
    web2 --> api2
    api2 -->|"F12 SSE: ids, states, codes, digests (TB2)"| ub
    api2 -->|"F2 Run, Job, Event in one transaction (TB3)"| db2
    api2 -->|"F2a allowlisted artifact reads (TB3)"| rt2
    wk2 -->|"F3 claim and fenced writes"| db2
    wk2 -->|"F4 fetch pinned commit, untrusted bytes (TB6)"| git2
    wk2 -->|"F5 workspace upload and command plan (TB4)"| run2
    run2 -->|"F5r reports and inventories, size-capped, untrusted (TB4)"| wk2
    wk2 -->|"F6 allowlisted prompt after leak check (TB5)"| llm2
    llm2 -->|"F6r model text, untrusted (TB5)"| wk2
    wk2 -->|"F7 write-once artifacts"| rt2
    rw2 -->|"F9 package in build profile (TB4)"| run2
    rw2 -->|"F10 slots and route by digest (TB7)"| lab2
    lab2 -->|"F11 probe and metric responses, untrusted (TB7)"| wk2
    lab2 -->|"F11b health window responses, untrusted (TB7)"| rw2
    wk2 -->|"F18 create, upload, inspect, remove (TB9)"| dock
    rw2 -->|"F18 build, run, inspect, route (TB9)"| dock
    db2 -->|"F13 sealed runtime export, one way (TB8)"| ev2
    rt2 -->|"F13 artifact bytes, read-only (TB8)"| ev2
    ev2 --> evdb
    ev2 -->|"F14 hidden tests run only here"| orc
    ev2 -->|"F15 sealed snapshots, labels stay evaluator_only (TB8)"| db2
    ev2 -->|"F16 export public_ok bundle (TB1)"| pubsite

    class anon,pubsite,ub,web2,api2,wk2,rw2,dock,run2,lab2,llm2,git2,ev2,orc dfnode
    style Z0 fill:#fdecea,stroke:#aa3333,stroke-width:2px,stroke-dasharray:6 4
    style Z5 fill:#fdecea,stroke:#aa3333,stroke-width:2px,stroke-dasharray:6 4
    style Z6 fill:#fdecea,stroke:#aa3333,stroke-width:2px,stroke-dasharray:6 4
    style Z7 fill:#fdecea,stroke:#aa3333,stroke-width:2px,stroke-dasharray:6 4
    style Z8 fill:#f1e8f8,stroke:#674ea7,stroke-width:2px,stroke-dasharray:6 4
    style Z1 fill:#fff8e6,stroke:#b8860b,stroke-width:2px
    style Z9 fill:#fff8e6,stroke:#b8860b,stroke-width:2px
    style Z2 fill:#eaf3ea,stroke:#38761d,stroke-width:2px
    style Z3 fill:#eaf3ea,stroke:#38761d,stroke-width:2px
    style Z4 fill:#eaf3ea,stroke:#38761d,stroke-width:2px
```

### Flow catalogue

| Flow | From -> to | Payload | Boundary |
|---|---|---|---|
| F1 | user -> api | Login, commands (start run, cancel, onboarding request, kill switch on) with `Idempotency-Key` | TB2 |
| F2, F2a | api -> runtime data | CAS transitions with outbox Event; allowlisted artifact reads | TB3 |
| F3 | worker <-> runtime data | Job claim; fenced fact writes (GateResult, Diagnosis, Decision, Approval PENDING) | inside the trusted zone |
| F4 | worker -> Git host | Fetch of the pinned commit; bytes are untrusted | TB6 |
| F5, F5r | worker <-> runner | Workspace tar plus adapter argv; back: JUnit XML, Semgrep JSON, inventories (size-capped, parsed as data) | TB4 |
| F6, F6r | worker <-> LLM provider | Allowlisted prompt after `prompt_leak_check`; back: untrusted model text | TB5 |
| F7 | worker -> artifact store | Write-once bytes (diffs, logs, reports, prompts `raw_restricted`) | inside the trusted zone |
| F8 | reviewer -> api | Verdict with echoed `binding_sha256` | TB2 |
| F9 | worker (release job kinds) -> runner | Package step in the `build` profile | TB4 |
| F10 | worker (release job kinds) -> env_proxy and slots | Ensure networks, proxy and slots; route; start by image ID (Docker API, not a network path into the lab) | TB7 |
| F11, F11b | lab -> env_proxy -> worker | Probe, readiness and metric responses (untrusted, bounded), only through the env_proxy probe listener on `ai-probe-{slug}` | TB7 |
| F12 | api -> user | SSE Events: ids, states, codes, digests only (no diffs, logs, prompts, secrets) | TB2 |
| F13 | runtime data -> evaluator | Sealed runtime export, one way | TB8 |
| F14 | evaluator -> oracle sandbox | Hidden tests, inside the evaluator plane only | inside Z8 |
| F15 | evaluator -> research schema | Sealed snapshots; labelled datasets stay `evaluator_only` | TB8 |
| F16, F17 | evaluator -> public site -> anonymous viewer | `public_ok` aggregates only | TB1 |
| F18 | workers -> Docker Engine | Container and image operations (root-equivalent privilege) | TB9 |

## 7. Trust boundary register (threat summary)

The normative boundary list is [06 section 4](06_trust_and_threat_model.md) (ids B1-B12). The TB ids below are kept for the diagrams of this document only; mapping (C6): TB1 = B1, TB2 = B2, TB3 = B3, TB4 = B6, TB5 = B4/B5, TB6 = B7, TB7 = B8/B9, TB8 = B10, TB9 = B8 (Docker privilege).

This is a summary per boundary. The full threat model and the network policy are separate P02 deliverables; P06 owns the security acceptance tests.

| TB | Between | Untrusted input crossing | Main threats | Controls (ADR) | Residual risk |
|---|---|---|---|---|---|
| TB1 | Internet <-> public static site | Anonymous HTTP requests | Disclosure of non-public data; defacement | Static files only, no API, no cookies; bundle is `public_ok` (aggregates, allowlisted claims, no tables, diffs, labels or reviewer ids); build refuses synthetic or legacy files; digest verification in the browser (0013) | Hosting account compromise; a wrong bundle signed off by a human |
| TB2 | User devices <-> control plane | Credentials, every request field, the browser itself | Spoofed approvals (D7); CSRF; XSS through model or repo text; IDOR across tenants; replayed requests | TLS via the edge proxy (local certificate); Argon2id local passwords (OIDC is v2); `__Host-` HttpOnly SameSite=Strict session; `X-CSRF-Token`; RBAC plus SoD; echoed binding hash; auth freshness; closed-schema validation; `Idempotency-Key`; tenant derived from the principal (404 otherwise); `BoundedText` rendered as plain text; rate limits; problem+json without internals (0009, 0011) | No MFA in v1 |
| TB3 | Control plane <-> runtime data | SQL built by the API | Injection; privilege escalation to release or evaluator data | Parameterised SQL; role `ai_api` without evaluator `USAGE` and without Release/lease writes; CAS; insert-only and terminal-row triggers (0002) | An API compromise can read runtime rows |
| TB4 | Trusted workers <-> runner | Repository code, candidate diff, everything the runner returns | Sandbox escape; resource exhaustion; network exfiltration; **evidence forgery** (e.g. `-DskipTests`, scanner suppressions, report tampering by code running inside the test JVM); cache poisoning | Kernel `RunnerProfile` consts (network none, no socket, no secrets, no evaluator mounts, non-root, cap drop, no-new-privileges); limits and timeouts; output size cap; protected build, test and scanner files (scope-v1); positive evidence via `gate_verdict()`; per-project read-only dependency cache (0004, 0005) | Container escape on the shared Docker VM; report tampering from inside the test process is out of scope by the v1 assumption in [06 section 1](06_trust_and_threat_model.md) (candidates non-adversarial for evidence integrity); the cheap cross-check of the runner console summary against the JUnit XML counts is in the contract (`TestEvidence.runner_summary`) |
| TB5 | Worker <-> LLM provider | Model output | Prompt injection; leakage of evaluator facts to the model; key leakage; unbounded cost | No tools; parse as bounded data; allowlisted prompt inputs; `prompt_leak_check`; egress host allowlist; key only in `worker`; `LlmCall` ledger and budget (0007) | Source excerpts leave the lab, which is accepted per project at registration (consent/licence); the provider may retain prompts |
| TB6 | Worker <-> Git host | Repository bytes | SSRF; oversized or bomb repositories; symlink, traversal or special files; git hooks or filters; credential forwarding | `https` host allowlist; pinned commit; size and count limits; `RejectedEntry` refusal; no hooks, filters or LFS executed; manifest built without executing code; `credentials_ref` secret never forwarded (0004, 0005) | Vulnerabilities in the git client itself |
| TB7 | Workers <-> lab environment | Behaviour and responses of the candidate service | Candidate reaching platform processes; false health; stale or foreign image; lateral movement | Slots only on `internal` `ai-lab-{slug}` (members: env_proxy and slots only); trusted observers only on `ai-probe-{slug}` through the env_proxy; no trusted process and no edge_proxy on a lab network (deny rule X-14, NT-13); image by digest; lease fencing and labels; bounded responses; missing telemetry = breach; `foreign_image` breach; verified terminal states (0006, 0008) | A frozen worker's single stale Docker action ([03 §8.3](03_state_machines.md)) |
| TB8 | Runtime plane <-> evaluator plane | Labels, hidden tests, oracle output, blind mappings (outward); runtime export (inward) | Label leakage into decisions or prompts (D12, D14); tuning on held-out data | Separate schema, role, volume and credentials; runners and runtime roles cannot see the evaluator plane; `SourceManifest` refuses evaluator paths; labelled snapshots `evaluator_only`; labels-after-inputs proof; protocol freeze (0003, 0010) | Humans who have seen labels may still tune policies; made visible by the freeze and deviation records, not made impossible |
| TB9 | Platform processes <-> Docker Engine | none (trusted callers), but the privilege is root-equivalent | Worker compromise becomes host compromise | Only `worker` (including the release job kinds) gets the socket at runtime; the `evaluator` gets it only inside its own Compose profile for oracle-eval runners and never concurrently with runtime jobs (M6); `api`, runners and slots never do; labelled, namespaced, idempotent operations (0001, 0005) | Accepted for owner-approved lab repositories only; third-party repositories need stronger isolation first (P06) |

## 8. Network zones (PROPOSED Compose and runtime networks)

One vocabulary everywhere (C1): the normative list is `contracts/v1/network_policies.json` `docker_networks` ([06 section 8.1](06_trust_and_threat_model.md) is generated from it).

| Network | Members | `internal` | Purpose |
|---|---|---|---|
| `ai-edge` | `edge_proxy`, `api` | no (`edge_proxy` publishes 127.0.0.1:8443) | Browser to API (`/api/*` -> api `/*`) |
| `ai-control` | `api`, `worker`, `postgres`, observability profile | yes | DB and internal endpoints (`/metrics`) |
| `ai-egress` | `worker`, `egress_proxy` | no | Allowlisted model endpoint and git hosts (application allowlist; Docker Desktop cannot filter egress); egress proxy upstream for the dependency seed |
| `ai-seed` | `deps_seed`, `egress_proxy` | yes | Dependency seed only through the allowlisting proxy |
| `ai-evaluator` | `evaluator`, evaluator schema access | yes | Evaluator plane; no member of `ai-control` except through the database role boundary |
| `ai-probe-{slug}` (created at runtime) | `env_proxy`, `worker` (detector, release monitor) | yes | Probes, health window, candidate smoke listener |
| `ai-lab-{slug}` (created at runtime) | `env_proxy`, slots | yes | Serving traffic; candidate code has no egress and no route to any trusted process |
| none | Runner containers, oracle-eval runners | n/a | `network: none` (kernel const) |

## 9. Secrets and credentials inventory

| Secret | Held by | Stored as | Never in |
|---|---|---|---|
| LLM provider key | `worker` | Environment variable or Compose secret file (git-ignored) | DB, logs, artifacts, `RunContext`, Events, runners, prompts |
| Git credentials (`ProjectSource.credentials_ref`, `secret:<name>`) | `worker` | Worker-side secret | API, DB values, logs, prompts, runners |
| Session and CSRF signing key | `api` | Compose secret | Other services, logs |
| DB role passwords (`ai_api`, `ai_worker`, `ai_evaluator`, migrator; no `ai_release` in v1, M4) | One per process | Compose secrets | Images, repository |
| Registry credentials (if any) | `worker` (release job kinds) | Compose secret | Runners, lab slots |
| User passwords | DB | Argon2id hashes only | Logs, Events |
| Service tokens (`serviceToken`) | Benchmark harness, CI | Hashed in DB; plaintext shown once | Logs |
| TLS private key | `edge_proxy` | Volume or secret | Repository |
| Bootstrap enrollment token | Host console, once | Single-use hash in DB, 15-minute expiry | Logs |

## 10. Defect traceability (D1–D14 -> ADR)

| Defect | Structural prevention or detection | ADR |
|---|---|---|
| D1 PASS = exit code | Positive evidence in `GateResult` (tests executed, failed = 0, required ids, inventory, baseline comparison); `inconclusive` status | 0005, 0014 |
| D2 patch scope | Adapter `default_protected` plus scope-v1 admission before execution; re-admission at preflight | 0004 |
| D3 model-supplied envelope | `DecisionInput` from pinned objects; `DiagnosedFile` resolved in the `SourceManifest` | 0004, 0010 |
| D4 blindable scan | `--disable-nosem`, scanner errors of any level block a pass, coverage complete, ruleset as a pinned read-only config unit, `.semgrep*` protected | 0005 |
| D5 host build | Package in `build` (network none, read-only seed); copy-only template image; digests | 0005, 0008 |
| D6 global names, no locks | `resource_namespace`, `EnvironmentLease` with fencing, internal per-environment networks, `foreign_image` breach | 0006, 0008, 0009 |
| D7 spoofable approvals | Authenticated reviewer, SoD, content binding, echoed hash, single use, TTL | 0011 |
| D8 unverified release outcomes | Release machine with verified terminals, `UNVERIFIED` plus quarantine, compensation on `BaseException` | 0008 |
| D9 interrupted runs | Durable jobs, leases, reaper, reconciliation keyed on cutover intent | 0001, 0002, 0009 |
| D10 non-atomic evidence, reusable ids | Transactions, UUIDv7, unique keys, idempotency keys, write-once artifacts | 0002, 0003, 0009 |
| D11 stale or hard-coded UI | Sealed digest-addressed snapshots; UI renders snapshot values with provenance only; unknown never 0 | 0010, 0013 |
| D12 evidence writes, evaluator mixing | Separate evaluator schema, store and role; tools write sealed snapshots, never into `results/` | 0003, 0010 |
| D13 unhashed behaviour config | `RunContext.config_bundle` with exactly 11 hashed units | 0004, 0012, 0014 |
| D14 fault identity leakage | No fault ids in runtime kinds (closed objects, ban-list); runtime rule mode without oracle; per-fault probes moved to the evaluator; prompt leak check | 0004, 0007, 0010 |

## 11. Kernel issues found while writing the ADRs

The kernel files were **not edited**. Issues already reported by sibling P02 files are cross-referenced rather than duplicated (KI-* in `adapter_capabilities.json`; K-R* in [07 §13](07_research_protocol_versioning.md)).

| Id | Kind | Issue | Proposed handling |
|---|---|---|---|
| ADR-KI-1 | process / freeze anchor | The kernel self-declares "PROPOSED ... not frozen until the owner approves": `x-status` in all 15 `*.schema.json` files, plus the status lines of 02 and 03. `git status` shows `?? contracts/` and `?? docs/final_upgrade/` (untracked). The workflow treats the kernel as frozen, but there is no immutable commit anchor for that freeze. | The integration owner commits the bundle, records the commit hash in `STATUS.md`, and updates the status markers. Only the owner may edit kernel files. |
| ADR-KI-2 (**closed** by M4/C3: no `ai_release` role; `ai_worker` writes `build_log`/`build_output`/`image_manifest` write-once) | inconsistency | The [03 §8.9 trust matrix](03_state_machines.md) gives `ai_release` only **R** on runtime artifacts. But `CandidateBuild.build_log` is a `RuntimeArtifactRef` produced in `BUILDING`, a state owned only by `release_worker`. The same applies to roles `build_output` / `image_manifest` if those are recorded. | Grant `ai_release` write-once on the runtime store for roles `build_log`, `build_output`, `image_manifest` (ADR-0006 assumes this). |
| ADR-KI-3 | naming | One isolated build profile has two names: `RunnerProfile.profile` / `AdapterCommand.profile` use `build`, while `CandidateBuild.profile` uses `build-isolated` (next to `legacy_host_build`). No mapping is stated. | Document "`build` runner profile = `CandidateBuild.profile build-isolated`" now (ADR-0005); align the names in `contracts/v2`. |
| ADR-KI-4 | gap | The network-enabled dependency-seed step that fills `RunnerProfile.dependency_cache` is not contracted: no profile, no record of the inputs (build-files hash), the fetched content or the registry allowlist. `CandidateBuild.cache = readonly_seed` cannot be traced to its contents. Same as sibling **ADP-07**. | Interim: seed manifest stored as a `config` artifact referenced from the `runner_profiles` unit (ADR-0005). v2: a typed seed record. |
| ADR-KI-5 | gap | The provider cache has no kernel kind and no scope rule. `LlmCall.cache_key` is a run-independent content address and `replay_of_cache_entry_sha256` exists, but there is no cache-entry kind, no tenant/project scoping and no dedicated `ArtifactRole`. A replay link therefore cannot be resolved to a scoped entry by contract. | Interim: the runtime-schema index table in ADR-0007, keyed `(tenant_id, project_id, cache_key_version, cache_key)`, outside the kernel. v2: a `ProviderCacheEntry` kind, or an explicit owner decision that it stays outside the kernel. |
| ADR-KI-6 (**closed for v1**: `auth.*` event types and the `/v1/auth/*` operations) | gap | No `Event.event_type` for authentication and user management: login success or failure, role grant or revoke, user created or disabled, session revoked, admin bootstrap. This is related to sibling **ADP-11** (no onboarding or registration events). Security-relevant access changes have no kernel audit record. | Interim: a separate append-only auth audit table (ADR-0011) with `security` retention. v2: extend the enum. |

Related sibling issues the ADRs depend on: ADP-03 (no deploy fields for Python, hence `python-pytest` is source-only), ADP-08 (`Slug` up to 32 characters versus 20 in `resource_namespace`; ADR-0009 proposes refusing slugs over 20) and ADP-10 (no `ProjectSource` subdirectory; order-service is registered through a `local_lab` root mapping to `app/`).

## 12. AGENTS.md amendments

[ADR-0015](adr/ADR-0015-incremental-migration-file-ownership-and-integration-sequence.md) holds the consolidated list. They affect *Stack*, *Layout*, *Gates*, *Decision* (pre-gate admission), *Deploy and rollback* and approvals; *LLM boundary* and *Integrity rules* gain additions only. AGENTS.md was **not** edited. Each amendment needs owner approval, and none removes an integrity protection.

## 13. Open questions for sign-off

1. Accept or reject each of ADR-0001 to ADR-0015 individually.
2. Kernel freeze anchor commit (ADR-KI-1).
3. Second deployable service: a second Spring Boot service on `java-maven` (sibling OD-ADP-01), or a kernel v2 change for Python deploy (ADR-0004).
4. Public console: static hosting only (ADR-0013 decision), or internet exposure of `/v1/public/*` through a proxy allowlist (rejected alternative; needs a P18 review).
5. Default authentication for the lab (`local_password` proposed), whether MFA is needed for any non-loopback exposure, approval TTL (4 h) and `auth_freshness_s`.
6. Retention values (operational 90 days, jobs 30 days) ([02 §7b](02_domain_model.md)).
7. Evidence cut-over date at which `results/evidence.jsonl` is frozen (ADR-0015).
8. Code layout. ADR-0015 adopts the kernel `EngineRef.code_sha256` roots (`pipeline/`, `contracts/`, `adapters/`, `worker/`) and the [09 §2](09_ownership_and_integration.md) layout. `pipeline/provenance.py` must be extended to hash those roots before they carry run behaviour (09 §1).
9. Environment proxy product (Traefik file provider or nginx), decided by a P08 spike.
10. ~~Whether report tampering from inside the test process (TB4) needs a mitigation before confirmatory data collection~~ Settled by the v1 assumption in 06 section 1 plus the runner-summary cross-check (m8).
11. Default worker slot count (2) and `max_concurrent_validations`, measured on team laptops (P18).

## 14. How this document was checked (2026-11-19)

Commands were run from the repository root with the project's Python:

```text
PYTHONPATH=.venv/Lib/site-packages "/c/Program Files/Python312/python.exe" -B <scratchpad>/p02adr/check_docs.py .
```

The script lives in the session scratchpad, outside the repository, and is not a deliverable. It checks every `docs/final_upgrade/architecture/01_system_context.md` and `adr/ADR-*.md` file for:

- relative links that resolve to existing files;
- Mermaid blocks with balanced `subgraph` / `end` pairs and quoted labels without `;` or `#`;
- every edge endpoint declared as a node;
- the required ADR headings and the exact status line;
- every kernel term in a curated list (states, enums, kind and field names used in the ADRs) being present in `contracts/v1/`.

Its output is reported in the P02 return. The diagrams were **not rendered**: no Mermaid renderer is installed, and none was installed for this task.

Not verified by anything in this task: PostgreSQL behaviour, Docker isolation, the workspace-transfer method on Docker Desktop, proxy routing, authentication, and any timing or capacity figure. Those are acceptance items of P04–P08, P16 and P18.
