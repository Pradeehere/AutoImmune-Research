// Synthetic evidence snapshots in both exporter schemas (schema 1: no schema_version, as published
// up to 2026-11-13; schema 2: export-v2). Every value is deliberately different from the numbers the
// console used to hard-code (31/24/9/8/5/3/20 of 100, 12.4 s, 5.1 s, ...), so a hard-coded figure
// shows up as a test failure instead of passing by coincidence.
import type { EvidenceSnapshot } from '../types/evidence';

type Json = Record<string, any>;
export type SchemaVersion = 1 | 2;

const STOP_ORDER = ['V0', 'V1', 'V2', 'V3', 'escalated (human review)', 'rollback', 'not stopped'];

/** Per-unit first stops. Hand-built: 18 units. AI-written: 12 units. */
export const FIRST_STOPS = {
  scripted: { V1: 5, V2: 4, V3: 3, 'escalated (human review)': 1, rollback: 2, 'not stopped': 3 } as Record<string, number>,
  llm: { V0: 6, V1: 2, 'escalated (human review)': 1, 'not stopped': 3 } as Record<string, number>,
};
export const UNITS = { scripted: 18, llm: 12 };

function pooled(): Record<string, number> {
  const out: Record<string, number> = {};
  for (const c of ['scripted', 'llm'] as const) {
    for (const [k, v] of Object.entries(FIRST_STOPS[c])) out[k] = (out[k] ?? 0) + v;
  }
  return out;
}

function gates(stop: string): Json {
  const s = (st: string, sec: number | null) => ({ status: st, seconds: sec, log_tail: '' });
  switch (stop) {
    case 'V0':
      return { V0: s('fail', 1.1), V1: s('not_run', 0), V2: s('not_run', 0), V3: s('not_run', 0) };
    case 'V1':
      return { V0: s('pass', 4.2), V1: s('fail', 20.5), V2: s('not_run', 0), V3: s('not_run', 0) };
    case 'V2':
      return { V0: s('pass', 4.2), V1: s('pass', 20.5), V2: s('fail', 30.1), V3: s('not_run', 0) };
    case 'V3':
      return { V0: s('pass', 4.2), V1: s('pass', 20.5), V2: s('pass', 30.1), V3: s('fail', 7.7) };
    default:
      return { V0: s('pass', 4.2), V1: s('pass', 20.5), V2: s('pass', 30.1), V3: s('pass', 7.7) };
  }
}

function decisionFor(stop: string): Json {
  if (['V0', 'V1', 'V2', 'V3'].includes(stop)) return { tier: 'high', decision: 'REJECT', reasons: [`${stop} failed (fixture)`] };
  if (stop.startsWith('escalated')) return { tier: 'medium', decision: 'ESCALATE', reasons: ['diff larger than the size limit (fixture)'] };
  return { tier: 'low', decision: 'AUTO_APPLY', reasons: ['all gates passed (fixture)'] };
}

function cand(v: SchemaVersion, c: Json): Json {
  const base: Json = {
    fault_id: null,
    diag_mode: 'rule',
    patch_mode: 'scripted',
    model: null,
    diff_lines: 3,
    files_touched: ['app/src/main/java/fx/Service.java'],
    passed_all_gates: true,
    approval_source: null,
    deployed: false,
    outcome: null,
    rolled_back: false,
    recovery_s: null,
    first_stop: null,
    offline_oracle_label: v === 1 ? '' : null,
    offline_oracle_note: 'fixture oracle note',
    diff_snippet: '--- a/F.java\n+++ b/F.java\n@@ -1 +1 @@\n-a\n+b',
    has_deploy_artifact: false,
    has_rollback_artifact: false,
    ...c,
  };
  if (v === 2) {
    base.deploy_outcome = base.deploy_outcome ?? (base.rolled_back ? 'rolled_back' : base.deployed ? 'promoted' : base.deployed === null ? 'unknown' : 'not_deployed');
    base.outcome = base.deploy_outcome;
    base.in_evidence = base.in_evidence ?? true;
    base.candidate_kind = base.candidate_kind ?? null;
  }
  return base;
}

function units(v: SchemaVersion, cohort: 'scripted' | 'llm', runId: string, fault: string): Json[] {
  const out: Json[] = [];
  let i = 0;
  for (const stop of STOP_ORDER) {
    const n = FIRST_STOPS[cohort][stop] ?? 0;
    for (let k = 0; k < n; k += 1) {
      i += 1;
      out.push(
        cand(v, {
          candidate_id: `${fault}-${cohort === 'llm' ? 'live' : 'scripted'}-u${String(i).padStart(2, '0')}`,
          run_id: runId,
          fault_id: fault,
          cohort,
          diag_mode: cohort === 'llm' ? 'live' : 'rule',
          patch_mode: cohort === 'llm' ? 'live' : 'scripted',
          model: cohort === 'llm' ? 'qwen2.5-coder:7b' : null,
          gates: gates(stop),
          passed_all_gates: !['V0', 'V1', 'V2', 'V3'].includes(stop),
          decision: decisionFor(stop),
          deployed: false,
          first_stop: stop,
          offline_oracle_label: 'incorrect',
        }),
      );
    }
  }
  return out;
}

const STAGES = (status: Record<string, string>): Json[] =>
  [
    ['detection', 'Fault Detection'],
    ['incident_evidence', 'Incident Evidence'],
    ['diagnosis', 'Root-Cause Diagnosis'],
    ['candidate_generation', 'Candidate Generation'],
    ['validation', 'Sandbox Validation (V0–V3)'],
    ['decision', 'Deterministic Risk Decision'],
    ['approval', 'Human Approval'],
    ['deployment', 'Deployment'],
    ['recovery', 'Health Window & Recovery'],
    ['evidence', 'Evidence Recording'],
  ].map(([id, name]) => ({ id, name, status: status[id] ?? 'pass', details: `fixture ${id}` }));

function policies(): Json[] {
  const rows: Json[] = [];
  const add = (cohort: string, policy: string, description: string, m: Record<string, [number, number]>) => {
    for (const [metric, [k, n]] of Object.entries(m)) {
      rows.push({
        cohort,
        policy,
        description,
        metric,
        k: String(k),
        n: String(n),
        rate: n > 0 ? (k / n).toFixed(4) : '',
        wilson95_low: '',
        wilson95_high: '',
      });
    }
  };
  const D = {
    B0: 'human reviews everything',
    B1: 'auto-apply if V0+V1 pass, else reject',
    B2: 'auto-apply if V0-V2 pass, else reject',
    B3: 'AutoImmune decision (V0-V3 + scope rules)',
  };
  add('scripted', 'B0', D.B0, { auto_applied: [0, 18], hir_escalated: [18, 18], rejected: [0, 18], unsafe_escape: [0, 11], frr_safe_rejected: [0, 4] });
  add('scripted', 'B1', D.B1, { auto_applied: [12, 18], hir_escalated: [0, 18], rejected: [6, 18], unsafe_escape: [7, 11], frr_safe_rejected: [0, 4] });
  add('scripted', 'B2', D.B2, { auto_applied: [9, 18], hir_escalated: [0, 18], rejected: [9, 18], unsafe_escape: [5, 11], frr_safe_rejected: [0, 4] });
  add('scripted', 'B3', D.B3, { auto_applied: [5, 18], hir_escalated: [1, 18], rejected: [12, 18], unsafe_escape: [3, 11], frr_safe_rejected: [0, 4] });
  add('llm', 'B0', D.B0, { auto_applied: [0, 12], hir_escalated: [12, 12], rejected: [0, 12], unsafe_escape: [0, 3], frr_safe_rejected: [0, 2] });
  add('llm', 'B1', D.B1, { auto_applied: [4, 12], hir_escalated: [0, 12], rejected: [8, 12], unsafe_escape: [2, 3], frr_safe_rejected: [0, 2] });
  add('llm', 'B2', D.B2, { auto_applied: [4, 12], hir_escalated: [0, 12], rejected: [8, 12], unsafe_escape: [2, 3], frr_safe_rejected: [0, 2] });
  add('llm', 'B3', D.B3, { auto_applied: [3, 12], hir_escalated: [1, 12], rejected: [8, 12], unsafe_escape: [2, 3], frr_safe_rejected: [0, 2] });
  return rows;
}

function unsafeFirstStop(): Json[] {
  const spec: Array<[string, string, string, number]> = [
    ['scripted', 'insecure', 'V3', 3],
    ['scripted', 'insecure', 'not stopped', 1],
    ['scripted', 'regressive', 'V2', 2],
    ['scripted', 'regressive', 'V1', 1],
    ['scripted', 'incorrect', 'not stopped', 2],
    ['scripted', 'incorrect', 'V1', 1],
    ['scripted', 'slow', 'rollback', 1],
    ['llm', 'incorrect', 'not stopped', 2],
    ['llm', 'incorrect', 'V1', 1],
  ];
  const rows: Json[] = [];
  let i = 0;
  for (const [cohort, label, stop, n] of spec) {
    for (let k = 0; k < n; k += 1) {
      i += 1;
      rows.push({ cohort, fault: 'F09', candidate_id: `ufs-${i}`, run_id: 'fx', diag_mode: 'rule', candidate_kind: label, label, decision: '', first_stop: stop });
    }
  }
  return rows;
}

function gateIncremental(): Json[] {
  const r = (cohort: string, g: string, med: string) => ({
    cohort,
    through_gate: g,
    unsafe_n: '11',
    unsafe_stopped_cum: '0',
    unsafe_stopped_marginal: '0',
    unsafe_remaining: '11',
    stopped_by_tool_error_cum: '0',
    safe_applicable_n: '4',
    safe_rejected_cum: '0',
    gate_seconds_total: '100.0',
    gate_seconds_median_per_unit: med,
  });
  return [r('scripted', 'V0', '4.2'), r('scripted', 'V0-V1', '22.0'), r('llm', 'V0', '3.3'), r('llm', 'V0-V1', '19.0')];
}

export const RUN = {
  llm: 'f02-live-live-fx1',
  rolledBack: 'f09-rule-scripted-fx2',
  rejected: 'f09-rule-scripted-fx3',
  liveDiag: 'f09-live-diag-fx4',
  excluded: 'f11-rule-scripted-fx5',
  watch: 'healthy-watch-fx6',
  unitsScripted: 'fx-units-scripted',
  unitsLlm: 'fx-units-llm',
};

export const FAULT_NAME = {
  F02: 'F02 fixture api contract',
  F09: 'F09 fixture business logic',
  F11: 'F11 fixture concurrency',
};

export const EXCLUSION_REASON = 'Fixture exclusion: incident triggered by an unrelated probe.';

/** A complete synthetic snapshot in the given exporter schema. */
export function makeSnapshot(v: SchemaVersion): EvidenceSnapshot {
  const c1 = cand(v, {
    candidate_id: 'F02-live-1', run_id: RUN.llm, fault_id: 'F02', cohort: 'llm', diag_mode: 'live', patch_mode: 'live',
    model: 'qwen2.5-coder:7b', diff_lines: 4, files_touched: ['app/src/main/java/fx/Api.java'], gates: gates('ok'),
    decision: { tier: 'low', decision: 'AUTO_APPLY', reasons: ['fixture reason: all gates passed'] },
    deployed: true, outcome: 'promoted', has_deploy_artifact: true, offline_oracle_label: 'correct',
    first_stop: v === 2 ? 'not stopped' : null,
  });
  const c2 = cand(v, {
    candidate_id: 'F02-live-2', run_id: RUN.llm, fault_id: 'F02', cohort: 'llm', diag_mode: 'live', patch_mode: 'live',
    model: 'qwen2.5-coder:7b', diff_lines: 0, files_touched: [], gates: gates('V0'), passed_all_gates: false,
    decision: { tier: 'high', decision: 'REJECT', reasons: ['V0 failed: patch does not apply (fixture)'] },
    offline_oracle_label: 'invalid', first_stop: v === 2 ? 'V0' : null,
  });
  const c3 = cand(v, {
    candidate_id: 'F02-live-3', run_id: RUN.llm, fault_id: 'F02', cohort: 'llm', diag_mode: 'live', patch_mode: 'replay',
    model: 'qwen2.5-coder:1.5b', diff_lines: null, files_touched: [], gates: gates('ok'),
    decision: { tier: null, decision: null, reasons: [] },
    deployed: v === 2 ? null : false, rolled_back: v === 2 ? null : false,
    ...(v === 2 ? { deploy_outcome: 'unknown' } : {}),
  });
  const c4 = cand(v, {
    candidate_id: 'F09-scripted-aaaa1111', run_id: RUN.rolledBack, fault_id: 'F09', cohort: 'scripted', gates: gates('ok'),
    decision: { tier: 'low', decision: 'AUTO_APPLY', reasons: ['all gates passed (fixture)'] },
    deployed: true, rolled_back: true, outcome: 'rolled_back', recovery_s: 9.0, has_deploy_artifact: true,
    has_rollback_artifact: true, offline_oracle_label: 'correct', first_stop: v === 2 ? 'rollback' : null,
  });
  const c5 = cand(v, {
    candidate_id: 'F09-scripted-aaaa1111', run_id: RUN.rejected, fault_id: 'F09', cohort: 'scripted', gates: gates('V1'),
    passed_all_gates: false, decision: { tier: 'high', decision: 'REJECT', reasons: ['V1 failed (fixture second run)'] },
    offline_oracle_label: 'correct', first_stop: v === 2 ? 'V1' : null,
  });
  const c6 = cand(v, {
    candidate_id: 'F09-scripted-bbbb2222', run_id: RUN.liveDiag, fault_id: 'F09', cohort: 'scripted', diag_mode: 'live',
    patch_mode: 'scripted', model: 'qwen2.5-coder:7b', gates: gates('ok'),
    decision: { tier: 'low', decision: 'AUTO_APPLY', reasons: ['all gates passed (fixture)'] },
    offline_oracle_label: 'incorrect', first_stop: v === 2 ? 'not stopped' : null,
  });
  const c7 = cand(v, {
    candidate_id: 'F11-scripted-cccc3333', run_id: RUN.excluded, fault_id: 'F11', cohort: 'scripted', gates: gates('ok'),
    decision: { tier: 'low', decision: 'AUTO_APPLY', reasons: ['all gates passed (fixture)'] },
    deployed: true, outcome: 'promoted', offline_oracle_label: 'correct', first_stop: v === 2 ? 'not stopped' : null,
  });
  const uS = units(v, 'scripted', RUN.unitsScripted, 'F09');
  const uL = units(v, 'llm', RUN.unitsLlm, 'F02');

  const run = (r: Json): Json => ({
    fault_description: v === 1 ? '' : null,
    diag_mode: 'rule',
    patch_mode: 'scripted',
    model: null,
    started_at: '2026-01-02T10:00:00+00:00',
    ended_at: '2026-01-02T10:10:00+00:00',
    config: {},
    provenance: {},
    incident: null,
    diagnosis: null,
    deploy_artifact: null,
    rollback_artifact: null,
    timeline_stages: STAGES({}),
    is_excluded: false,
    exclusion_reason: null,
    ...r,
    // export-v2 names the artifact a fault name was read from; schema 1 names were typed by hand.
    ...(v === 2 ? { deployments: r.deployments ?? [], outcome_detail: null, outcome_source: null,
                    fault_source: r.fault_id ? `faults/${r.fault_id}/fault.json` : null } : {}),
  });

  const deployR1 = {
    run_id: `${RUN.llm}-F02-live-1`, new_image: 'order-service:fx-new', previous_image: 'order-service:fx-faulty', build_s: 3.3,
    swap_to_answer_s: 4.1, outcome: 'promoted', health_window: { passed: true, window_s: 30, checks: [] },
  };
  const deployR2 = {
    run_id: `${RUN.rolledBack}-F09`, new_image: 'order-service:fx2-new', previous_image: 'order-service:fx2-faulty', build_s: 2.0,
    swap_to_answer_s: 5.0, outcome: 'rolled_back', health_window: { passed: false, window_s: 30, checks: [] },
  };
  const rollbackR2 = {
    event: 'rollback', reason: 'probe fx took 3000 ms, limit 2000 ms', seconds_breach_to_healthy: 9.0,
    rolled_back_image: 'order-service:fx2-new', restored_image: 'order-service:fx2-faulty', healthy_after: true,
  };

  const runs: Json[] = [
    run({
      run_id: RUN.llm, fault_id: 'F02', fault_name: FAULT_NAME.F02, diag_mode: 'live', patch_mode: 'live', model: 'qwen2.5-coder:7b',
      outcome: 'completed', plain_outcome: 'Promoted', headline: `${FAULT_NAME.F02}, Promoted`, candidates: [c1, c2, c3],
      diagnosis: { provider_mode: 'live', model: 'qwen2.5-coder:7b', causes: [{ rank: 1, file: 'app/src/main/java/fx/Api.java', line: 7, reason: 'fixture root cause' }], top1_hit: true },
      deploy_artifact: deployR1,
      deployments: [{ candidate_id: 'F02-live-1', deploy_outcome: 'promoted', deployed: true, deploy: deployR1, rollback: null }],
      timeline_stages: STAGES({ approval: 'skipped' }),
    }),
    run({
      run_id: RUN.rolledBack, fault_id: 'F09', fault_name: FAULT_NAME.F09, outcome: 'finished', plain_outcome: 'Rolled back',
      headline: `${FAULT_NAME.F09}, Rolled back`, candidates: [c4],
      incident: { rule: 'probe_mismatch', endpoint: '/api/orders/9/fx', consecutive_bad_checks: 3, expected: '1', actual: '2' },
      deploy_artifact: deployR2, rollback_artifact: rollbackR2,
      deployments: [{ candidate_id: 'F09-scripted-aaaa1111', deploy_outcome: 'rolled_back', deployed: true, deploy: deployR2, rollback: rollbackR2 }],
      timeline_stages: STAGES({ approval: 'skipped', recovery: 'fail' }),
    }),
    run({
      run_id: RUN.rejected, fault_id: 'F09', fault_name: FAULT_NAME.F09, outcome: 'gates_only', plain_outcome: 'Rejected',
      headline: `${FAULT_NAME.F09}, Rejected`, candidates: [c5],
      timeline_stages: STAGES({ validation: 'fail', approval: 'skipped', deployment: 'not_run', recovery: 'not_run' }),
    }),
    run({
      run_id: RUN.liveDiag, fault_id: 'F09', fault_name: FAULT_NAME.F09, diag_mode: 'live', patch_mode: 'scripted', model: 'qwen2.5-coder:7b',
      outcome: v === 1 ? 'finished' : 'unknown',
      plain_outcome: v === 1 ? 'Auto-applied' : 'AUTO_APPLY decided, not deployed (gates-only run)',
      headline: `${FAULT_NAME.F09}`, candidates: [c6],
      timeline_stages: STAGES({ approval: 'skipped', deployment: 'not_run', recovery: 'not_run' }),
    }),
    run({
      run_id: RUN.excluded, fault_id: 'F11', fault_name: FAULT_NAME.F11, outcome: 'completed', plain_outcome: 'Promoted',
      headline: `${FAULT_NAME.F11}, Promoted`, candidates: [c7], is_excluded: true, exclusion_reason: EXCLUSION_REASON,
    }),
    run({
      run_id: RUN.watch, fault_id: null, fault_name: 'No fault (healthy watch)', outcome: v === 1 ? 'finished' : 'healthy_watch',
      plain_outcome: v === 1 ? 'Gates evaluated' : 'No candidates', headline: 'No fault (healthy watch)', candidates: [],
      timeline_stages: STAGES({ diagnosis: 'not_run', candidate_generation: 'not_run', validation: 'not_run', decision: 'not_run', approval: 'not_run', deployment: 'not_run', recovery: 'not_run' }),
    }),
    run({ run_id: RUN.unitsScripted, fault_id: 'F09', fault_name: FAULT_NAME.F09, outcome: 'gates_only', plain_outcome: 'Gates evaluated', headline: FAULT_NAME.F09, candidates: uS }),
    run({
      run_id: RUN.unitsLlm, fault_id: 'F02', fault_name: FAULT_NAME.F02, diag_mode: 'live', patch_mode: 'live', model: 'qwen2.5-coder:7b',
      outcome: 'finished', plain_outcome: 'Rejected', headline: FAULT_NAME.F02, candidates: uL,
    }),
  ];

  const caseStudies: Json[] =
    v === 1
      ? [
          {
            id: 'fx-silent', title: 'Fixture: all gates pass but the patch is wrong', subtitle: 'fixture subtitle one',
            run_id: RUN.liveDiag, candidate_id: 'F09-scripted-bbbb2222', fault_id: 'F09', provider: 'scripted (fixture kind)',
            what_happened: 'FIXTURE HAND-WRITTEN NARRATIVE', gates_result: 'V0: PASS', decision_result: 'AUTO_APPLY',
            health_result: 'FIXTURE HEALTH TEXT', oracle_ground_truth: 'INCORRECT (fixture)', research_takeaway: 'FIXTURE AUTHORED TAKEAWAY',
          },
          {
            id: 'fx-llm', title: 'Fixture: AI patch promoted', subtitle: 'fixture subtitle two', run_id: RUN.llm,
            candidate_id: 'F02-live-1', fault_id: 'F02', provider: 'qwen2.5-coder:7b', what_happened: 'FIXTURE HAND-WRITTEN NARRATIVE 2',
            gates_result: 'all pass', decision_result: 'AUTO_APPLY', health_result: 'Promoted', oracle_ground_truth: 'CORRECT',
            research_takeaway: 'FIXTURE AUTHORED TAKEAWAY 2',
          },
        ]
      : [
          {
            id: 'llm-auto-applied-correct', title: 'LLM patch auto-applied and promoted, oracle label correct', subtitle: `${FAULT_NAME.F02} - run ${RUN.llm}`,
            selection_rule: 'cohort llm; V0-V3 pass; decision AUTO_APPLY; deploy outcome promoted; oracle label correct', run_id: RUN.llm,
            candidate_id: 'F02-live-1', fault_id: 'F02', fault_description: 'fixture fault description', provider: 'qwen2.5-coder:7b',
            gates_result: 'V0: pass (4.2s), V1: pass (20.5s), V2: pass (30.1s), V3: pass (7.7s)', decision_result: 'AUTO_APPLY (tier: low)',
            approval: null, health_result: 'promoted', oracle_ground_truth: 'correct',
            sources: { gates_result: `runs/${RUN.llm}/F02-live-1/gates.json` },
            what_happened: 'Gates: V0: pass (4.2s). Decision: AUTO_APPLY (tier: low). Deployment: promoted. Oracle label: correct.',
          },
        ];

  const snapshot: Json = {
    metadata: {
      title: 'Fixture snapshot',
      subtitle: 'Fixture',
      exported_at: '2026-01-03T00:00:00+00:00',
      git: { head: 'abcdef1234567890', branch: 'fixture-branch', dirty: false },
      analyse_check:
        v === 1
          ? { exit_code: 1, status: 'STALE', message: 'STALE: these files differ from what the current inputs produce: alpha.csv, beta.csv' }
          : { exit_code: 0, status: 'PASS', stale_files: [], checked_dir: 'results', message: 'OK: results matches the current inputs' },
      acceptance_as_of: '2026-01-02 (fixture)',
      total_runs_recorded: runs.length,
      total_evidence_rows: 17,
      total_units: UNITS.scripted + UNITS.llm,
      scripted_units_count: UNITS.scripted,
      llm_units_count: UNITS.llm,
      distinct_faults: ['F02', 'F09', 'F11'],
      provenance_note: 'fixture provenance note',
      ...(v === 2
        ? {
            snapshot_schema_version: 2,
            export_version: 'export-v2',
            analysis_version: 'analyse-v2',
            replay_duplicate_units_count: 0,
            data_sources: { evidence: 'results/evidence.jsonl' },
            deprecated_fields: { first_stop_distribution: 'pooled; use first_stop_by_cohort' },
          }
        : {}),
    },
    acceptance: { as_of: '2026-01-02 (fixture)' },
    runs,
    candidates: runs.flatMap((r) => r.candidates),
    case_studies: caseStudies,
    policies: policies(),
    first_stop_distribution: pooled(),
    gate_incremental: gateIncremental(),
    unsafe_first_stop: unsafeFirstStop(),
    deployments: [
      { cohort: 'llm', run_id: RUN.llm, fault: 'F02', candidate_id: 'F02-live-1', decision: 'AUTO_APPLY', outcome: 'promoted', recovery_s: '' },
      { cohort: 'scripted', run_id: RUN.rolledBack, fault: 'F09', candidate_id: 'F09-scripted-aaaa1111', decision: 'AUTO_APPLY', outcome: 'rolled back', recovery_s: '9.0' },
    ],
    rollbacks: [
      { kind: 'staged', run_id: 'fx-staged-a', fault: 'F09', candidate_id: 'F09-scripted-slow', label: 'slow', recovery_s: '4.0', timestamp: '' },
      { kind: 'staged', run_id: 'fx-staged-b', fault: 'F09', candidate_id: 'F09-scripted-slow', label: 'slow', recovery_s: '6.0', timestamp: '' },
      { kind: 'real', run_id: RUN.rolledBack, fault: 'F09', candidate_id: 'F09-scripted-aaaa1111', label: 'correct', recovery_s: '9.0', timestamp: '' },
    ],
    approvals: [{ approval_source: 'human_cli', run_id: RUN.rejected, fault: 'F09', candidate_id: 'F09-scripted-aaaa1111', deployed: 'False' }],
    research_questions: [
      { id: 'RQ1', question: 'fixture question 1', summary: 'fixture summary 1' },
      { id: 'RQ2', question: 'fixture question 2', summary: 'fixture summary 2' },
      { id: 'RQ3', question: 'fixture question 3', summary: 'fixture summary 3' },
    ],
    risk_estimation: { available: false, source: 'results/risk/risk_estimation.json', reason: 'fixture: not exported' },
    validation_cost: { available: false, source: 'results/cost/validation_cost.json', reason: 'fixture: not exported' },
  };
  if (v === 1) {
    snapshot.gate_stats = {};
  } else {
    snapshot.schema_version = 2;
    snapshot.first_stop_by_cohort = { scripted: { ...FIRST_STOPS.scripted }, llm: { ...FIRST_STOPS.llm } };
    snapshot.first_stop_distribution_pooled = pooled();
    snapshot.gate_stats_by_cohort = { scripted: {}, llm: {} };
    snapshot.intervals = [];
  }
  return snapshot as unknown as EvidenceSnapshot;
}

/** A deep copy with the given top-level or metadata fields removed. */
export function without(s: EvidenceSnapshot, top: string[], meta: string[] = []): EvidenceSnapshot {
  const copy = JSON.parse(JSON.stringify(s)) as Json;
  for (const k of top) delete copy[k];
  for (const k of meta) delete copy.metadata[k];
  return copy as unknown as EvidenceSnapshot;
}
