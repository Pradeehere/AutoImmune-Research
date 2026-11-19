# ADR-0012: Observability with OpenTelemetry traces, Prometheus metrics and structured logs, kept separate from decision evidence

| Field | Value |
|---|---|
| Status | Proposed — pending integration sign-off |
| Date | 2026-11-19 |
| Package | P02 |
| Deciders | Integration owner and team. **Not signed.** Drafted by an AI agent. |
| Implementation | **PROPOSED.** Target-side observation EXISTS (`pipeline/observe.py`, `pipeline/detector.py`); platform telemetry does not. Owner package: P07. P18 handles Compose profiles and alerts. |
| Defects addressed | Supports D8 (missing telemetry never good), D9 (stall visibility), D13 (detector and probes are hashed config units) |
| Kernel references | `observation.schema.json` (`Observation`, `MetricsResult`, `Breach`); `event.schema.json` (`correlation_id`); `gate_result.schema.json#/$defs/GateTiming`; `project_spec.schema.json#/$defs/HealthContract`, `MetricsSpec`, `DetectionPolicy` |
| Wraps | `pipeline/observe.py` (`check()` line 140, `scrape()` 126, `parse_prometheus()` 92, `suspension()` 31); `pipeline/detector.py` (`evaluate()`, `evaluate_metrics()`, `watch()`); `pipeline/terminal.py` (console output) |

## Context

What exists today:

- **Target-side observation.** The detector and the health window read the target's `/actuator/health`, the probe URLs and `/actuator/prometheus` directly. They compute window statistics (`window_stats`, `histogram_quantile`) and detect observer suspension.
- **Timing records.** Run timing lives in `run.json` and `gates.json`, in seconds with 0.1 s precision (kernel legacy flag `timing_precision_100ms`).
- **No platform telemetry.** There is no tracing and no platform metrics. Logs are console prints from `pipeline/terminal.py` plus files.

What is needed:

- **P07:** traces that link incident, gate and release; redacted structured logs; Prometheus metrics.
- **P15:** real wall time, CPU time, memory and cold/warm cache per gate.
- **P18:** monitoring alerts.

## Decision

1. **Two telemetry concerns that never mix.**

   | Concern | What | Source of truth | May drive decisions? |
   |---|---|---|---|
   | Decision evidence about targets | Readiness, probes, latency, target metrics read by the deterministic detector and release monitor | Immutable `Observation` rows (kernel) | **Yes**: only these |
   | Platform operations telemetry | Traces, metrics and logs of `api` and `worker` (including the release job kinds) | OTel and Prometheus backends (optional) | **Never** |

   Decision logic never reads a Prometheus TSDB, collector or tracing backend. Those can drop, aggregate or delay samples outside the contract, and a scrape gap must not look like health. The detector and release monitor scrape the target's `MetricsSpec.path` themselves, as `observe.scrape()` does today, and record `MetricsResult.available`. Missing telemetry is a breach when `telemetry_required` is set.

2. **Tracing (OpenTelemetry SDK for Python).**
   - One trace per API request and one span tree per job execution.
   - The W3C `traceparent` is stored on the `Job` at enqueue and resumed by the worker, so an incident, its run, the gates, the decision, the approval and the release join through `Event.correlation_id` (the 32-hex trace id).
   - Runner containers are spans around launch, wait and collect. No tracing code runs inside runners.
   - **Span attributes:** tenant, project, run, job, candidate and release ids (UUIDs), `gate_id`, status, reason code.
   - **Never in spans:** prompts, diffs, source, logs, secrets or personal data.
   - **Export:** OTLP to an OTel Collector in the Compose `observability` profile, then Jaeger all-in-one for viewing. Without the profile the exporter is disabled. Exporting is best-effort and never blocks a job.

3. **Metrics (`prometheus-client`).**
   - `/metrics` on `api` and `worker`, reachable on the internal network only.
   - Proposed series:
     - job queue depth by `job_kind` and status;
     - claim latency (`queue_ms`) and job duration;
     - gate `wall_ms` histograms by gate and status;
     - `LlmCall` counts by mode and outcome;
     - release state counts, lease takeovers, stale-write rejections;
     - reaper actions;
     - HTTP rate, latency and status by route template.
   - The Prometheus server in the `observability` profile scrapes these. A minimal alert set (DB down, queue stalled, worker lease losses, quarantined environment) is defined by P18.

4. **Logs.**
   - Structured JSON lines to stdout, each with `trace_id`, `run_id` and `job_id` where known.
   - A deterministic redaction filter (keys, `Authorization`, `Cookie`, `password`, `LLM_API_KEY`-like patterns) runs before emission.
   - Tool and gate logs (Maven, pytest, Semgrep) are **artifacts** (role `gate_log`, full content), not platform logs.
   - `pipeline/terminal.py` remains for the legacy CLI only.

5. **Research timing comes from GateResult, not from traces.**
   - `GateTiming` records `wall_ms`, `queue_ms`, `cpu_ms`, `max_rss_bytes`, `cache_state` and `abandoned`, measured from the runner's cgroup/Docker stats by the worker.
   - `RunContext.environment_fingerprint` records host OS, Docker version, CPU count and memory.
   - Traces are for operations debugging and are not a research data source (P15).

6. **Target health contracts are project data.** `HealthContract` (readiness, probes, latency limit, metrics) and `DetectionPolicy` (poll interval, consecutive failures, cooldown, `auto_run`) live in the ProjectSpec. They are pinned as config units `probes` and `detector` in `RunContext` (D13). The Actuator paths are order-service data, not code.

7. **Sampling.** Every job is traced (low volume). API read requests are sampled at a configurable ratio (proposed 10%). Errors are always recorded.

## Alternatives considered

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| Logs only | Least work | Cannot link incident to release across processes (P07 acceptance) | Rejected |
| Hosted SaaS (Datadog, Honeycomb, Grafana Cloud) | Rich UI | Cost; research data leaves the lab; offline demo impossible | Rejected |
| ELK / Loki + Grafana stack | Powerful log search | Several heavy containers on laptops; no measured need | Rejected; Grafana optional later |
| Decisions read from Prometheus (Argo-analysis style) | Reuses one pipeline | Scrape gaps and retention can hide breaches; decisions would depend on ops tooling | Rejected for Compose; in the optional K8s path, analysis results must be mirrored into Observations (ADR-0006) |
| **OTel + Prometheus as an optional ops profile; decision evidence as immutable Observations** | Clear separation; works offline; low default footprint | Two mechanisms to explain | **Chosen** |

## Consequences

**Positive**
- Operators can follow one incident through every process.
- A broken telemetry pipeline cannot make a bad candidate look healthy.
- Gate cost data for RQ3 is exact and lives in the evidence itself.

**Negative**
- Without the `observability` profile there are no traces or dashboards, only logs, `/metrics` endpoints and Events. That is acceptable for the laptop default.
- Developers must keep spans and logs free of sensitive content, so P07 adds a redaction test.

## Verification (planned; not executed)

| Check | Owner |
|---|---|
| One trace id visible on the run's Events, from `run.requested` to `release.state_changed PROMOTED` | P07 |
| Kill the metrics endpoint of the target during a window: an Observation verdict breach with `Breach.code` `metrics_unavailable`, leading to `RollbackRecord.reason_code` `telemetry_missing`; never ok | P07/P08 |
| Healthy target over an agreed window: no spurious incident | P07 |
| Log redaction test with planted secrets | P07 |
| GateTiming fields populated, or explicitly null when unmeasured (never imputed 0) | P15 |
