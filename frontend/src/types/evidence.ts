export interface GateResult {
  status: "pass" | "fail" | "error" | "timeout" | "not_run";
  seconds?: number;
  exit_code?: number | null;
  log_tail?: string;
  step?: string;
}

export interface GateSet {
  V0?: GateResult;
  V1?: GateResult;
  V2?: GateResult;
  V3?: GateResult;
  [key: string]: GateResult | undefined;
}

export interface DecisionRecord {
  tier?: "low" | "medium" | "high" | string | null;
  decision?: "AUTO_APPLY" | "ESCALATE" | "REJECT" | string | null;
  reasons?: string[];
  policy_version?: string;
  patch_meta?: {
    files_touched?: string[];
    diff_lines?: number;
  };
}

/**
 * One candidate record: a (run_id, candidate_id) pair. Candidate ids repeat across runs.
 * Schema 2 fields are optional; `deployed` / `rolled_back` null means unknown (schema 2).
 */
export interface CandidateRecord {
  candidate_id: string;
  run_id: string;
  fault_id?: string | null;
  cohort: "scripted" | "llm";
  diag_mode?: string | null;
  patch_mode?: string | null;
  model?: string | null;
  diff_lines?: number | null;
  files_touched?: string[];
  gates: GateSet;
  passed_all_gates?: boolean | null;
  decision: DecisionRecord | null;
  approval_source?: string | null;
  approval_answer?: string | null;
  deployed?: boolean | null;
  outcome?: "promoted" | "rolled back" | string | null;
  deploy_outcome?: string | null;
  rolled_back?: boolean | null;
  recovery_s?: number | null;
  first_stop?: string | null;
  first_stop_note?: string | null;
  candidate_kind?: string | null;
  in_evidence?: boolean | null;
  offline_oracle_label?: string | null;
  offline_oracle_note?: string | null;
  diff_snippet?: string | null;
  has_deploy_artifact?: boolean;
  has_rollback_artifact?: boolean;
}

export interface TimelineStage {
  id: string;
  name: string;
  /** Schema 2 adds "unknown" (not recorded either way). */
  status: "pass" | "fail" | "error" | "skipped" | "not_run" | "unknown" | string;
  details: string;
}

export interface IncidentRecord {
  rule?: string;
  rules_fired?: string[];
  kind?: string;
  endpoint?: string;
  status?: number;
  expected?: string;
  actual?: string;
  consecutive_bad_checks?: number;
  evidence?: string[];
  stack_trace?: string | null;
  fault_id?: string;
  failing_check?: any;
}

export interface DiagnosisCause {
  rank: number;
  file: string;
  line: number;
  reason: string;
  evidence?: string;
}

export interface DiagnosisRecord {
  causes?: DiagnosisCause[];
  provider_mode?: string;
  model?: string;
  oracle_localisation?: boolean;
  samples?: any[];
  samples_disagree?: boolean | null;
  top1_hit?: boolean;
  top3_hit?: boolean;
  attempts?: any[];
}

export interface RunDeployment {
  candidate_id: string;
  deploy_outcome?: string | null;
  deployed?: boolean | null;
  deploy_outcome_source?: string | null;
  swap_started_at?: string | null;
  deploy?: any;
  rollback?: any;
}

export interface RunRecord {
  run_id: string;
  fault_id?: string | null;
  fault_name?: string | null;
  fault_description?: string | null;
  /** export-v2: the artifact the fault name and description were read from. Absent in schema 1 (hand-typed names). */
  fault_source?: string | null;
  headline?: string | null;
  plain_outcome?: string | null;
  diag_mode?: string | null;
  patch_mode?: string | null;
  model?: string | null;
  started_at?: string;
  ended_at?: string;
  outcome?: string | null;
  outcome_detail?: string | null;
  config?: any;
  provenance?: {
    git_head?: string;
    git_branch?: string;
    git_dirty?: boolean;
    llm_model?: string;
    llm_base_url?: string;
    code_sha256?: string;
  };
  incident?: IncidentRecord | null;
  diagnosis?: DiagnosisRecord | null;
  candidates: CandidateRecord[];
  /** Schema 2: one entry per deployed candidate, chronological. */
  deployments?: RunDeployment[] | null;
  deploy_artifact?: any;
  rollback_artifact?: any;
  deploy_artifact_candidate_id?: string | null;
  timeline_stages: TimelineStage[];
  is_excluded?: boolean;
  exclusion_reason?: string | null;
}

export interface CaseStudy {
  id: string;
  title: string;
  subtitle: string;
  run_id: string;
  candidate_id: string;
  fault_id: string;
  provider: string;
  what_happened: string;
  gates_result: string;
  decision_result: string;
  health_result: string;
  oracle_ground_truth: string;
  /** Schema 1 only: authored text, not shown by the console. */
  research_takeaway?: string;
  /** Schema 2: the rule that selected the candidate, and the artifact behind each field. */
  selection_rule?: string;
  sources?: Record<string, string>;
  fault_description?: string | null;
  approval?: string | null;
}

/**
 * The exported evidence snapshot. Schema 1 has no schema_version; schema 2 is export-v2.
 * Any field may be missing from a partial snapshot: read it through src/lib/evidence.ts, which
 * turns a missing value into "unknown" instead of a number.
 */
export interface EvidenceSnapshot {
  schema_version?: number;
  metadata: {
    title?: string;
    subtitle?: string;
    exported_at?: string;
    snapshot_schema_version?: number;
    export_version?: string;
    analysis_version?: string;
    git?: {
      head?: string;
      branch?: string;
      dirty?: boolean | null;
      error?: string;
    };
    analyse_check?: {
      status?: string;
      exit_code?: number;
      message?: string;
      stale_files?: string[];
      checked_dir?: string;
    };
    acceptance_as_of?: string;
    total_runs_recorded?: number;
    total_evidence_rows?: number;
    total_units?: number;
    scripted_units_count?: number;
    llm_units_count?: number;
    replay_duplicate_units_count?: number;
    distinct_faults?: string[];
    provenance_note?: string;
    data_sources?: Record<string, string | null>;
    deprecated_fields?: Record<string, string>;
  };
  acceptance?: any;
  runs: RunRecord[];
  candidates: CandidateRecord[];
  case_studies?: CaseStudy[];
  policies?: Array<Record<string, string>>;
  /** Schema 1 only (pooled across cohorts). */
  gate_stats?: Record<string, any>;
  /** Schema 2. */
  gate_stats_by_cohort?: Record<string, Record<string, any>>;
  /** Pooled across cohorts; deprecated alias in schema 2. Use first_stop_by_cohort. */
  first_stop_distribution?: Record<string, number>;
  first_stop_distribution_pooled?: Record<string, number>;
  /** Schema 2: first stop of each research unit, per cohort. */
  first_stop_by_cohort?: Record<string, Record<string, number>>;
  gate_incremental?: Array<Record<string, string>>;
  unsafe_first_stop?: Array<Record<string, string>>;
  intervals?: Array<Record<string, string>>;
  deployments?: Array<Record<string, string>>;
  rollbacks?: Array<Record<string, string>>;
  approvals?: Array<Record<string, string>>;
  research_questions?: Array<{
    id: string;
    question: string;
    summary: string;
    source?: string;
  }>;
  /** Copied verbatim by tools/export_ui_data.py from results/risk/risk_estimation.json. */
  risk_estimation?: ResearchExtension<RiskEstimationData>;
  /** Copied verbatim by tools/export_ui_data.py from results/cost/validation_cost.json. */
  validation_cost?: ResearchExtension<ValidationCostData>;
}

// ─── Research extensions (RQ2 risk estimation, RQ3 validation cost) ───────────
// The console only displays these values; every number is computed by tools/risk_model.py and
// tools/validation_cost.py. Method: docs/research/RISK_AND_COST_METHODS.md.

export type Cohort = 'scripted' | 'llm';
export type GateId = 'V0' | 'V1' | 'V2' | 'V3';

export interface ResearchExtension<T> {
  available: boolean;
  source: string;
  reason?: string;
  sha256_12?: string;
  generator?: string;
  data?: T;
}

export interface SourceArtifact {
  path: string;
  sha256_12: string | null;
}

export type EstimateStatus = 'ok' | 'insufficient' | 'no_labelled_support';

export interface GroupEstimate {
  cohort: Cohort;
  group: string;
  unsafe: number;
  labelled: number;
  status: EstimateStatus;
  estimate: number | null;
  ci95_low: number | null;
  ci95_high: number | null;
}

export interface GroupFeatureSummary {
  cohort: Cohort;
  group: string;
  n: number;
  new_findings: number;
  multi_file: number;
  sensitive_path: number;
  diff_lines_median: number | null;
  diff_lines_max: number | null;
}

export interface CohortFunnel {
  raw_rows: number;
  eligible_rows: number;
  research_units: number;
  labelled_units: number;
  distinct_judged_patches: number;
  distinct_unsafe: number;
  excluded_units: Record<string, number>;
}

export interface ModelMetric {
  evaluation: 'lofo_scripted' | 'scripted_to_llm' | 'lofo_pooled';
  cohort: Cohort;
  model: 'base_rate' | 'gate_table' | 'logistic';
  n: number;
  unsafe: number;
  brier: number;
  brier_skill: number | null;
  log_loss: number;
  auc: number | null;
}

export interface RiskCandidate {
  cohort: Cohort;
  fault_id: string;
  candidate_id: string;
  run_id: string;
  model: string | null;
  diag_mode: string | null;
  gates: Record<GateId, { status: string; seconds: number | null }>;
  tier: string | null;
  decision: string | null;
  evidence_group: string;
  group_estimate: Omit<GroupEstimate, 'cohort' | 'group'>;
  model_probability: number | null;
  model_probability_note: string;
  feature_values: Record<string, number>;
  /** risk-v2: inputs whose 0 in feature_values is an imputation (the evidence row records them as unknown). */
  feature_imputed?: string[];
  inputs: {
    diff_lines: number | null;
    files_touched: string[];
    /** null when V3 produced no findings list (not run, error, timeout): unknown, never 0. */
    new_findings_count: number | null;
    sensitive_matches: string[];
  };
  oracle_label: string | null;
  judged: boolean;
}

export interface RiskEstimationData {
  schema_version: number;
  analysis: 'risk_estimation';
  analysis_timestamp: string;
  generator: string;
  methods_doc: string;
  unit_of_analysis: string;
  label_source: {
    scripted: string;
    llm: string;
    unsafe_labels: string[];
    safe_labels: string[];
    excluded_labels: string[];
    independent_adjudication: string;
  };
  funnel: Record<Cohort, CohortFunnel>;
  excluded_run_ids: string[];
  label_conflicts: number;
  min_group_n: number;
  min_group_n_rule: string;
  groups: Array<{ id: string; label: string }>;
  headline_group: string;
  empirical: {
    method: string;
    formula: string;
    interval: string;
    estimates: GroupEstimate[];
    group_feature_summary: GroupFeatureSummary[];
  };
  model: {
    method: string;
    model_version: string;
    l2: number;
    features: string[];
    feature_definitions: Record<string, string>;
    not_used: Array<{ id: string; label: string; reason: string }>;
    standardisation: string;
    coefficients_all_data: Record<string, number>;
    coefficients_note: string;
    evaluation_method: string;
    metrics: ModelMetric[];
    reliability_lofo_pooled: Array<{
      cohort: Cohort;
      bin_low: number;
      bin_high: number;
      n: number;
      mean_predicted: number;
      observed_unsafe: number;
    }>;
    allpass_separation: Array<{ evaluation: string; cohort: Cohort; n: number; unsafe: number; auc: number | null }>;
  };
  interpretation: Array<{ topic: string; text: string }>;
  limitations: string[];
  candidates: RiskCandidate[];
  source_artifacts: SourceArtifact[];
}

export interface GateTiming {
  gate: GateId;
  executions: number;
  timed: number;
  untimed: number;
  outcomes: Record<string, number>;
  median_s: number | null;
  p95_s: number | null;
  mean_s: number | null;
  total_s: number;
}

export interface GateBenefit {
  gate: GateId;
  reached: number;
  unsafe_reached: number;
  unsafe_stopped: number;
  safe_stopped: number;
  tool_error_stopped: number;
  untimed: number;
  seconds: number;
  catches_per_gate_minute: number | null;
  cumulative_seconds: number;
  cumulative_unsafe_stopped: number;
  unsafe_escaping_after: number;
}

export interface ValidationCostData {
  schema_version: number;
  analysis: 'validation_cost';
  analysis_timestamp: string;
  generator: string;
  methods_doc: string;
  definitions: Record<string, string>;
  cohorts: Record<
    Cohort,
    {
      timing: GateTiming[];
      benefit: {
        cohort: Cohort;
        judged_patches: number;
        unsafe_patches: number;
        path_anomalies: number;
        gates: GateBenefit[];
      };
      conclusions: string[];
    }
  >;
  cross_reference: {
    source: string;
    on_disk_matches: boolean;
    on_disk_note: string;
    note: string;
    rows: Array<Record<string, string>>;
  };
  source_artifacts: SourceArtifact[];
}
