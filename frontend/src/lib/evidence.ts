// Read-only accessors for the evidence snapshot. Every figure the console shows goes through
// here, so that
//   - a value missing from the snapshot comes back as null and is rendered as "unknown",
//     never as 0 or as a hard-coded fallback;
//   - the two cohorts (hand-built and AI-written patches) are never pooled;
//   - both exporter schemas work: schema 1 (no schema_version, published up to 2026-11-13) and
//     schema 2 (export-v2, see docs/final_upgrade/evidence/phase_01/p01/SNAPSHOT_SCHEMA_CHANGES.md).
// Nothing here computes a research result the snapshot does not already contain, except
// counts, sums and medians over rows the snapshot lists, which the pages label with their n.
import type { CandidateRecord, Cohort, EvidenceSnapshot, RunRecord } from '../types/evidence';

export const UNKNOWN = 'unknown';
export const COHORT_ORDER: Cohort[] = ['llm', 'scripted'];
export const COHORT_NAME: Record<Cohort, string> = { llm: 'AI-written', scripted: 'Hand-built' };

/** First-stop categories in pipeline order, as analyse.py writes them. */
export const STOP_ORDER = ['V0', 'V1', 'V2', 'V3', 'escalated (human review)', 'rollback', 'not stopped'] as const;
export const GATES = ['V0', 'V1', 'V2', 'V3'] as const;
export type Gate = (typeof GATES)[number];

type Obj = Record<string, unknown>;

export function isObj(x: unknown): x is Obj {
  return typeof x === 'object' && x !== null && !Array.isArray(x);
}

/** A finite number from a number or a numeric string; anything else (including '') is null. */
export function toNum(x: unknown): number | null {
  if (typeof x === 'number') return Number.isFinite(x) ? x : null;
  if (typeof x === 'string' && x.trim() !== '') {
    const n = Number(x);
    return Number.isFinite(n) ? n : null;
  }
  return null;
}

/** A non-empty string, else null. */
export function str(x: unknown): string | null {
  return typeof x === 'string' && x.trim() !== '' ? x : null;
}

export function arr<T = unknown>(x: unknown): T[] | null {
  return Array.isArray(x) ? (x as T[]) : null;
}

// ─── Formatting: null is always "unknown" ────────────────────────────────────

export function fmtNum(n: number | null | undefined, digits = 0): string {
  return n == null ? UNKNOWN : n.toFixed(digits);
}

export function fmtPct(k: number | null | undefined, n: number | null | undefined, digits = 1): string {
  if (k == null || n == null) return UNKNOWN;
  if (n === 0) return 'undefined (n = 0)';
  return `${((k / n) * 100).toFixed(digits)}%`;
}

/** "k of n (p%)", or "unknown" when either side is missing. */
export function kOfN(k: number | null | undefined, n: number | null | undefined): string {
  if (k == null || n == null) return UNKNOWN;
  return n === 0 ? `${k} of 0` : `${k} of ${n} (${fmtPct(k, n)})`;
}

export function fmtSecs(x: number | null | undefined): string {
  return x == null ? UNKNOWN : `${x.toFixed(1)} s`;
}

export function median(values: number[]): number | null {
  const v = values.filter((x) => Number.isFinite(x)).sort((a, b) => a - b);
  if (v.length === 0) return null;
  const m = Math.floor(v.length / 2);
  return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
}

/** "median X s (n = N)", or "not recorded (n = 0)". */
export function fmtMedian(values: number[]): string {
  const m = median(values);
  return m == null ? 'not recorded (n = 0)' : `median ${m.toFixed(1)} s (n = ${values.length})`;
}

// ─── Snapshot shape ──────────────────────────────────────────────────────────

/** 1 for snapshots without a schema_version (exported up to 2026-11-13). */
export function schemaVersion(s: EvidenceSnapshot): number {
  return toNum((s as unknown as Obj).schema_version) ?? toNum(meta(s).snapshot_schema_version) ?? 1;
}

export function meta(s: EvidenceSnapshot | null | undefined): Obj {
  const m = (s as unknown as Obj | null | undefined)?.metadata;
  return isObj(m) ? m : {};
}

/**
 * The parts every page needs. A snapshot without them cannot be displayed meaningfully, so
 * App shows an explanation instead of rendering pages with invented emptiness.
 */
export function snapshotProblems(x: unknown): string[] {
  if (!isObj(x)) return ['the file is not a JSON object'];
  const problems: string[] = [];
  if (!isObj(x.metadata)) problems.push('metadata is missing');
  if (!Array.isArray(x.runs)) problems.push('runs is missing');
  if (!Array.isArray(x.candidates)) problems.push('candidates is missing');
  return problems;
}

// ─── Metadata ────────────────────────────────────────────────────────────────

export function unitCounts(s: EvidenceSnapshot): { total: number | null; scripted: number | null; llm: number | null } {
  const m = meta(s);
  return { total: toNum(m.total_units), scripted: toNum(m.scripted_units_count), llm: toNum(m.llm_units_count) };
}

export function cohortUnits(s: EvidenceSnapshot, c: Cohort): number | null {
  const u = unitCounts(s);
  return c === 'llm' ? u.llm : u.scripted;
}

export interface AnalyseCheck {
  status: string; // PASS / STALE / NOT_CHECKED / ... or "UNKNOWN"
  staleFiles: string[] | null;
  message: string | null;
}

/** analyse.py --check status as recorded at export; the stale file list from schema 2's field or the schema 1 message. */
export function analyseCheck(m: Obj | null | undefined): AnalyseCheck {
  const ac = isObj(m?.analyse_check) ? (m!.analyse_check as Obj) : null;
  const status = str(ac?.status)?.toUpperCase() ?? 'UNKNOWN';
  const message = str(ac?.message);
  let staleFiles = arr<string>(ac?.stale_files)?.filter((f) => typeof f === 'string') ?? null;
  if (staleFiles === null && message && status === 'STALE') {
    // "STALE: these files differ from what the current inputs produce: a.csv, b.md"
    const after = message.slice(message.lastIndexOf(':') + 1);
    const files = after.split(',').map((f) => f.trim()).filter((f) => /^[\w./-]+\.[a-z]+$/i.test(f));
    staleFiles = files.length > 0 ? files : null;
  }
  return { status, staleFiles, message };
}

export interface Currency { state: 'current' | 'outdated' | 'unverified'; detail: string }

/**
 * Whether the recorded check still speaks for the evidence of the checkout this console was built from. The check ran at
 * export; a later run or a changed evidence file makes the snapshot outdated, and without those files nothing is known.
 */
export function snapshotCurrency(m: Obj | null | undefined): Currency {
  const build = isObj(m?.build_check) ? (m!.build_check as Obj) : null;
  const missing = arr<string>(build?.unexported_runs);
  const matches = build?.evidence_matches;
  if (matches === false || (missing && missing.length > 0)) {
    const parts = [];
    if (missing && missing.length > 0) parts.push(`${missing.length} recorded ${missing.length === 1 ? 'run is' : 'runs are'} not in this snapshot (${missing.slice(0, 3).join(', ')}${missing.length > 3 ? ', …' : ''})`);
    if (matches === false) parts.push('the evidence file has changed since the export');
    return { state: 'outdated', detail: parts.join('; ') };
  }
  if (missing && matches === true) return { state: 'current', detail: 'no later run was recorded and the evidence file was unchanged when this console was built' };
  return { state: 'unverified', detail: 'this console was built without the run records, so later changes are not known' };
}

export function gitInfo(m: Obj): { head: string; short: string; branch: string } {
  const g = isObj(m.git) ? (m.git as Obj) : {};
  const head = str(g.head) ?? UNKNOWN;
  return { head, short: head === UNKNOWN ? UNKNOWN : head.slice(0, 10), branch: str(g.branch) ?? UNKNOWN };
}

/** Review status of the oracle labels as the risk analysis records it; null when the snapshot does not say. */
export function labelReviewStatus(s: EvidenceSnapshot): string | null {
  const re = (s as unknown as Obj).risk_estimation;
  const data = isObj(re) && isObj(re.data) ? (re.data as Obj) : null;
  const ls = data && isObj(data.label_source) ? (data.label_source as Obj) : null;
  return str(ls?.independent_adjudication);
}

// ─── First stops (per research unit) ─────────────────────────────────────────

export interface FirstStops {
  /**
   * Units per first-stop category. A listed count that is not a whole number >= 0 is null (unknown).
   * Null as a whole when the snapshot has no per-cohort first stops or they fail a consistency check.
   */
  byCohort: Record<Cohort, Record<string, number | null>> | null;
  /** Where the split came from, for the page footnote. */
  source: string | null;
  /**
   * What is wrong with the snapshot's first-stop data (an unreadable count, or counts that contradict the
   * unit counts or the pooled table). The pages show these in a notice. Empty when the data is consistent
   * or simply absent.
   */
  problems: string[];
}

/** A whole number >= 0 from a number or numeric string; anything else is null. */
export function toCount(x: unknown): number | null {
  const n = toNum(x);
  return n != null && Number.isInteger(n) && n >= 0 ? n : null;
}

const shown = (v: unknown): string => (typeof v === 'string' ? `"${v}"` : String(JSON.stringify(v)));

type StopCounts = Record<Cohort, Record<string, number | null>>;

/** Each cohort's first stops must add up to its unit count (metadata); without the count nothing can be checked. */
function unitMismatches(by: StopCounts, s: EvidenceSnapshot): string[] {
  const out: string[] = [];
  for (const c of COHORT_ORDER) {
    const counts = Object.values(by[c]);
    const units = cohortUnits(s, c);
    if (units == null || counts.some((v) => v == null)) continue;
    const sum = (counts as number[]).reduce((a, b) => a + b, 0);
    if (sum !== units) out.push(`${COHORT_NAME[c]}: the first stops add up to ${sum} units, but metadata records ${units} units`);
  }
  return out;
}

/** Per category, the two cohorts must add up to the pooled table (a category either side omits has no unit). */
function pooledMismatches(by: StopCounts, pooled: Obj, pooledName: string): string[] {
  const out: string[] = [];
  const own = (o: object, k: string) => Object.prototype.hasOwnProperty.call(o, k);
  for (const k of new Set([...Object.keys(pooled), ...Object.keys(by.scripted), ...Object.keys(by.llm)])) {
    const p = own(pooled, k) ? toCount(pooled[k]) : 0;
    if (p == null) {
      out.push(`${pooledName}["${k}"] is not a count (${shown(pooled[k])})`);
      continue;
    }
    const a = own(by.scripted, k) ? by.scripted[k] : 0;
    const b = own(by.llm, k) ? by.llm[k] : 0;
    if (a == null || b == null) continue; // already reported as unreadable
    if (a + b !== p) out.push(`"${k}": ${a} hand-built + ${b} AI-written first stops, but ${pooledName} records ${p}`);
  }
  return out;
}

/**
 * First stop of each research unit, per cohort.
 * Schema 2: `first_stop_by_cohort`. Schema 1 has no cohort split, but sets `first_stop` only on
 * the record that represents each unit, so counting those records per cohort reproduces it.
 * Both are cross-checked: each cohort must add up to its unit count, and the two cohorts to the pooled
 * table when the snapshot has one. A failed check gives `byCohort: null` plus the reasons in `problems`,
 * so the pages show a notice and "unknown" instead of numbers that contradict each other.
 */
export function firstStops(s: EvidenceSnapshot): FirstStops {
  const top = s as unknown as Obj;
  const raw = top.first_stop_by_cohort;
  const absent: FirstStops = { byCohort: null, source: null, problems: [] };
  if (raw != null) {
    if (!isObj(raw) || !isObj(raw.scripted) || !isObj(raw.llm)) {
      return { ...absent, problems: ['first_stop_by_cohort is not of the form {scripted: {...}, llm: {...}}'] };
    }
    const unreadable: string[] = [];
    const by: StopCounts = { scripted: {}, llm: {} };
    for (const c of ['scripted', 'llm'] as const) {
      for (const [k, v] of Object.entries(raw[c] as Obj)) {
        by[c][k] = toCount(v);
        if (by[c][k] == null) unreadable.push(`first_stop_by_cohort.${c}["${k}"] is not a count (${shown(v)})`);
      }
    }
    const pooled = top.first_stop_distribution_pooled;
    const mismatches = [...unitMismatches(by, s), ...(isObj(pooled) ? pooledMismatches(by, pooled, 'first_stop_distribution_pooled') : [])];
    if (mismatches.length > 0) return { byCohort: null, source: null, problems: [...unreadable, ...mismatches] };
    return { byCohort: by, source: 'first_stop_by_cohort', problems: unreadable };
  }
  if (schemaVersion(s) >= 2) return absent;
  const pooled = top.first_stop_distribution;
  const cands = arr<CandidateRecord>(top.candidates);
  if (!isObj(pooled) || !cands) return absent;
  const by: StopCounts = { scripted: {}, llm: {} };
  for (const c of cands) {
    const stop = str(c?.first_stop);
    if (!stop || (c.cohort !== 'scripted' && c.cohort !== 'llm')) continue;
    by[c.cohort][stop] = (by[c.cohort][stop] ?? 0) + 1;
  }
  const mismatches = [...pooledMismatches(by, pooled, 'first_stop_distribution'), ...unitMismatches(by, s)];
  if (mismatches.length > 0) return { byCohort: null, source: null, problems: mismatches };
  return { byCohort: by, source: 'candidates[].first_stop of the unit records (schema 1)', problems: [] };
}

/** Where the first-stop figures come from, for a page footnote; says so when they failed a check or are absent. */
export function firstStopSource(fs: FirstStops): string {
  if (fs.source) return fs.source;
  return fs.problems.length > 0 ? 'none: the first-stop counts failed a consistency check (see the notice)' : 'not in this snapshot (unknown)';
}

export interface FunnelRow {
  stop: string;
  /** Units whose first stop is this category; null when unknown. */
  stopped: number | null;
  /** Units that reached this gate (for V0-V3), i.e. were not stopped by an earlier gate; null when unknown. */
  reached: number | null;
  /** Units of the cohort (the caller's count from metadata); null when unknown. */
  n: number | null;
}

/**
 * Per-cohort attrition: for each first-stop category, how many units stopped there and how many reached it.
 * `n` is the cohort's unit count from metadata; without it no denominator is derived from the table.
 * A category the table does not list counts as 0 only when the listed counts add up to `n`, i.e. every unit
 * is accounted for (analyse.py omits empty categories). Otherwise it is unknown, and so is every later
 * "reached" figure that depends on it.
 */
export function funnel(fs: FirstStops, c: Cohort, n: number | null): FunnelRow[] {
  const d = fs.byCohort?.[c] ?? null;
  const counts = d ? Object.values(d) : [];
  const sum = d && counts.every((v) => v != null) ? (counts as number[]).reduce((a, b) => a + b, 0) : null;
  const complete = sum != null && n != null && sum === n;
  let remaining: number | null = n;
  return STOP_ORDER.map((stop) => {
    const listed = d != null && Object.prototype.hasOwnProperty.call(d, stop);
    const stopped = d == null ? null : listed ? d[stop] : complete ? 0 : null;
    const isGate = (GATES as readonly string[]).includes(stop);
    const reached = isGate ? remaining : null;
    if (isGate) remaining = remaining != null && stopped != null ? remaining - stopped : null;
    return { stop, stopped, reached, n };
  });
}

// ─── Tables copied from analyse.py ───────────────────────────────────────────

export function rows(s: EvidenceSnapshot, key: string): Obj[] | null {
  const r = arr<Obj>((s as unknown as Obj)[key]);
  return r ? r.filter(isObj) : null;
}

export function policyMetric(s: EvidenceSnapshot, c: Cohort, policy: string, metric: string): { k: number | null; n: number | null } | null {
  const row = rows(s, 'policies')?.find((r) => r.cohort === c && r.policy === policy && r.metric === metric);
  return row ? { k: toNum(row.k), n: toNum(row.n) } : null;
}

export function policyKofN(s: EvidenceSnapshot, c: Cohort, policy: string, metric: string): string {
  const m = policyMetric(s, c, policy, metric);
  return m ? kOfN(m.k, m.n) : UNKNOWN;
}

export interface LabelStops {
  cohort: Cohort;
  label: string;
  total: number;
  byStop: Record<string, number>;
  /** Stopped by V0-V3. */
  gateStopped: number;
}

/** Oracle-unsafe units by label and first stop (analyse.py unsafe_first_stop), per cohort. */
export function unsafeByLabel(s: EvidenceSnapshot): LabelStops[] | null {
  const r = rows(s, 'unsafe_first_stop');
  if (!r) return null;
  const map = new Map<string, LabelStops>();
  for (const row of r) {
    const cohort = row.cohort === 'llm' ? 'llm' : row.cohort === 'scripted' ? 'scripted' : null;
    const label = str(row.label) ?? UNKNOWN;
    const stop = str(row.first_stop) ?? UNKNOWN;
    if (!cohort) continue;
    const key = `${cohort}|${label}`;
    const e = map.get(key) ?? { cohort, label, total: 0, byStop: {}, gateStopped: 0 };
    e.total += 1;
    e.byStop[stop] = (e.byStop[stop] ?? 0) + 1;
    if ((GATES as readonly string[]).includes(stop)) e.gateStopped += 1;
    map.set(key, e);
  }
  return [...map.values()].sort((a, b) => COHORT_ORDER.indexOf(a.cohort) - COHORT_ORDER.indexOf(b.cohort) || a.label.localeCompare(b.label));
}

/** "V3: 3 · not stopped: 1", in pipeline order. */
export function stopBreakdown(byStop: Record<string, number>): string {
  const known = STOP_ORDER.filter((k) => byStop[k]).map((k) => `${k}: ${byStop[k]}`);
  const other = Object.keys(byStop)
    .filter((k) => !(STOP_ORDER as readonly string[]).includes(k))
    .map((k) => `${k}: ${byStop[k]}`);
  return [...known, ...other].join(' · ') || UNKNOWN;
}

/** Oracle-unsafe units of a cohort whose first stop is `stop`; null without the table. */
export function unsafeAtStop(s: EvidenceSnapshot, c: Cohort, stop: string): number | null {
  const r = rows(s, 'unsafe_first_stop');
  if (!r) return null;
  return r.filter((x) => x.cohort === c && x.first_stop === stop).length;
}

/**
 * Execution time of one gate from the validation-cost analysis: the median over executions with a
 * recorded duration, and how many executions had one. (analyse.py's per-unit median counts an
 * untimed execution as 0 s, so it is not used here.) Null when the analysis is not in the snapshot.
 */
export function gateTiming(s: EvidenceSnapshot, c: Cohort, gate: Gate): { median: number | null; timed: number | null; executions: number | null } | null {
  const vc = (s as unknown as Obj).validation_cost;
  const data = isObj(vc) && vc.available === true && isObj(vc.data) ? (vc.data as Obj) : null;
  const cohorts = data && isObj(data.cohorts) ? (data.cohorts as Obj) : null;
  const timing = cohorts && isObj(cohorts[c]) ? arr<Obj>((cohorts[c] as Obj).timing) : null;
  const row = timing?.find((t) => isObj(t) && t.gate === gate);
  return row ? { median: toNum(row.median_s), timed: toNum(row.timed), executions: toNum(row.executions) } : null;
}

export function fmtGateTiming(t: ReturnType<typeof gateTiming>): string {
  if (!t) return UNKNOWN;
  return `${t.median == null ? 'no timed execution' : `${t.median.toFixed(1)} s`} (${fmtNum(t.timed)} of ${fmtNum(t.executions)} executions timed)`;
}

export interface RollbackSummary {
  total: number;
  staged: number[];
  real: number[];
  other: number[];
  /** Rows of each kind, including those without a recovery time. */
  counts: { staged: number; real: number; other: number };
}

/** Rollback events (analyse.py rollbacks.csv): staged demonstrations vs real health-window rollbacks. */
export function rollbackSummary(s: EvidenceSnapshot): RollbackSummary | null {
  const r = rows(s, 'rollbacks');
  if (!r) return null;
  const out: RollbackSummary = { total: r.length, staged: [], real: [], other: [], counts: { staged: 0, real: 0, other: 0 } };
  for (const row of r) {
    const kind = row.kind === 'staged' ? 'staged' : row.kind === 'real' ? 'real' : 'other';
    out.counts[kind] += 1;
    const sec = toNum(row.recovery_s);
    if (sec != null) out[kind].push(sec);
  }
  return out;
}

/** The run entries that are objects (a malformed entry such as null is skipped, never dereferenced). */
function runList(s: EvidenceSnapshot): RunRecord[] {
  return (arr<RunRecord>((s as unknown as Obj).runs) ?? []).filter((r) => isObj(r));
}

/**
 * Recorded deploy.json documents: one per deployed candidate in schema 2 (runs[].deployments). Schema 1
 * keeps a single run-level record, the last deployment of each run, so earlier deployments of a
 * deploy-each run are not in the snapshot: see deployScope.
 */
export function deployRecords(s: EvidenceSnapshot): Obj[] {
  const out: Obj[] = [];
  for (const run of runList(s)) {
    const deps = arr<Obj>((run as unknown as Obj).deployments);
    if (deps) {
      for (const d of deps) if (isObj(d) && isObj(d.deploy)) out.push(d.deploy as Obj);
    } else if (isObj(run.deploy_artifact)) {
      out.push(run.deploy_artifact as Obj);
    }
  }
  return out;
}

/** swap_to_answer_s of deployments whose deploy.json outcome is "promoted". */
export function promotedSwapSeconds(s: EvidenceSnapshot): number[] {
  return deployRecords(s)
    .filter((d) => d.outcome === 'promoted')
    .map((d) => toNum(d.swap_to_answer_s))
    .filter((x): x is number => x != null);
}

export interface DeployScope {
  /** True when some run has no per-candidate deployments list, i.e. only its last deployment is recorded (schema 1). */
  lastPerRunOnly: boolean;
  /** Candidate rows of the runs that are recorded as promoted. */
  promotedCandidates: number;
}

/** Which deployments the snapshot's deploy records cover. */
export function deployScope(s: EvidenceSnapshot): DeployScope {
  const runs = runList(s);
  return {
    lastPerRunOnly: runs.some((r) => !Array.isArray((r as unknown as Obj).deployments)),
    promotedCandidates: runs.reduce((k, r) => k + (runCandidates(r) ?? []).filter((c) => deployState(c) === 'promoted').length, 0),
  };
}

/**
 * The caveat for a figure computed from `n` promoted deploy records. Schema 1 holds only each run's last
 * deployment, so promoted deployments of deploy-each runs are missing; the note gives n against the number
 * of candidate rows recorded as promoted. Null when every deployment has its own record (schema 2).
 */
export function deployScopeNote(s: EvidenceSnapshot, n: number): string | null {
  const scope = deployScope(s);
  if (!scope.lastPerRunOnly) return null;
  return `last deployment per run only; n = ${n} of ${scope.promotedCandidates} candidates recorded as promoted`;
}

// ─── Faults ──────────────────────────────────────────────────────────────────

export interface FaultInfo {
  id: string;
  name: string;
  /** The name without the id in front, for places that show the id beside it. */
  short: string;
  description: string | null;
  runs: number;
  excludedRuns: number;
}

/**
 * A run's fault name or description, only when the run record says where it was read from (`fault_source`,
 * written by export-v2 from faults/<id>/fault.json). In schema-1 snapshots these two fields were typed by hand
 * and four of the names are wrong (audit X1: F02, F05, F07, F08), so without a source they are never shown
 * (P01 follow-up verification V1).
 */
function sourcedFaultField(r: RunRecord | null | undefined, field: 'fault_name' | 'fault_description'): string | null {
  if (!isObj(r)) return null;
  const o = r as unknown as Obj;
  if (!str(o.fault_source)) return null;
  const v = str(o[field]);
  return v && v !== UNKNOWN ? v : null;
}

/** The fault name of one run for display; null when the snapshot does not give a sourced name. */
export function runFaultName(r: RunRecord | null | undefined): string | null {
  return sourcedFaultField(r, 'fault_name');
}

function unnamedFault(runs: RunRecord[], faultId: string): string {
  const typed = runs.some((r) => isObj(r) && r.fault_id === faultId && str((r as unknown as Obj).fault_name));
  return typed ? `${faultId} (name unconfirmed)` : `${faultId} (name not recorded)`;
}

/** Faults named by the snapshot (metadata.distinct_faults and the runs), with names and counts from the runs. */
export function faultCatalog(s: EvidenceSnapshot): FaultInfo[] {
  const runs = (arr<RunRecord>((s as unknown as Obj).runs) ?? []).filter((r) => isObj(r));
  const ids = new Set<string>(arr<string>(meta(s).distinct_faults)?.filter((x) => typeof x === 'string') ?? []);
  for (const r of runs) if (str(r?.fault_id)) ids.add(r.fault_id as string);
  return [...ids].sort().map((id) => {
    const fr = runs.filter((r) => r?.fault_id === id);
    const named = fr.map((r) => runFaultName(r)).find(Boolean) ?? null;
    const desc = fr.map((r) => sourcedFaultField(r, 'fault_description')).find(Boolean) ?? null;
    const name = named ?? unnamedFault(fr, id);
    return { id, name, short: name.startsWith(`${id} `) ? name.slice(id.length + 1) : name, description: desc, runs: fr.length, excludedRuns: fr.filter((r) => r.is_excluded).length };
  });
}

export function faultName(runs: RunRecord[] | null | undefined, faultId: string | null | undefined): string {
  if (!faultId) return 'No fault recorded';
  const fr = (runs ?? []).filter((r) => isObj(r) && r.fault_id === faultId);
  return fr.map((r) => runFaultName(r)).find(Boolean) ?? unnamedFault(fr, faultId);
}

// ─── Runs ────────────────────────────────────────────────────────────────────

/** Runs that contributed evidence rows (schema 2 `in_evidence`); null when the snapshot does not record it. */
export function evidenceRunCount(s: EvidenceSnapshot): number | null {
  const cands = arr<CandidateRecord>((s as unknown as Obj).candidates);
  if (!cands || !cands.some((c) => typeof (c as unknown as Obj)?.in_evidence === 'boolean')) return null;
  return new Set(cands.filter((c) => isObj(c) && (c as unknown as Obj).in_evidence === true).map((c) => c.run_id)).size;
}

/** The candidate rows of a run that are objects; null when the run has no candidates list. */
function runCandidates(r: RunRecord): CandidateRecord[] | null {
  const list = arr<CandidateRecord>((r as unknown as Obj).candidates);
  return list ? list.filter((c) => isObj(c)) : null;
}

/**
 * The outcome of a schema-1 run, derived from what the run records. Schema 1's `plain_outcome` is not
 * used: it called runs "Auto-applied" that deployed nothing. Its raw `outcome` is used only for
 * `gates_only` (written by the pipeline: such a run deploys nothing); `finished` and `deployed` are the
 * old exporter's fallbacks for a run without a recorded outcome, so they say nothing.
 *
 *  1. Deployments recorded on the candidate rows (deployed / rolled_back / outcome), else the run-level
 *     deploy and rollback artifacts: "Promoted", "Rolled back" or "Deployed: 2 promoted, 1 rolled back".
 *  2. Nothing deployed on record: the decisions of the candidate rows, with "not deployed" only for a
 *     gates-only run and "unknown whether it was deployed" otherwise.
 *  3. Nothing usable: "unknown".
 */
function derivedRunOutcome(r: RunRecord): string {
  const o = r as unknown as Obj;
  const cands = runCandidates(r);
  let promoted = 0;
  let rolledBack = 0;
  let outcomeUnknown = 0;
  for (const c of cands ?? []) {
    const state = deployState(c);
    if (c.rolled_back === true || state === 'rolled back') rolledBack += 1;
    else if (state === 'promoted') promoted += 1;
    else if (c.deployed === true) outcomeUnknown += 1;
  }
  if (promoted + rolledBack + outcomeUnknown === 0) {
    // No candidate row records a deployment: the run-level artifacts (the run's last deployment) still may.
    const da = isObj(o.deploy_artifact) ? (o.deploy_artifact as Obj) : null;
    const artifactOutcome = str(da?.outcome)?.replace(/_/g, ' ') ?? null;
    if (isObj(o.rollback_artifact) || artifactOutcome === 'rolled back') rolledBack = 1;
    else if (artifactOutcome === 'promoted') promoted = 1;
    else if (da) return `Deploy record with outcome ${artifactOutcome ?? 'not recorded'}`;
  } else if (rolledBack === 0 && isObj(o.rollback_artifact)) {
    rolledBack = 1; // a rollback record of the run that no candidate row carries
  }
  if (promoted + rolledBack + outcomeUnknown > 0) {
    if (rolledBack === 0 && outcomeUnknown === 0) return 'Promoted';
    if (promoted === 0 && outcomeUnknown === 0) return 'Rolled back';
    const parts = [
      promoted > 0 ? `${promoted} promoted` : null,
      rolledBack > 0 ? `${rolledBack} rolled back` : null,
      outcomeUnknown > 0 ? `${outcomeUnknown} unknown` : null,
    ].filter(Boolean);
    return `Deployed: ${parts.join(', ')}`;
  }
  if (cands == null) return UNKNOWN;
  if (cands.length === 0) return 'No candidates';
  const decisions = cands.map((c) => str(isObj(c.decision) ? c.decision.decision : null));
  const gatesOnly = str(o.outcome) === 'gates_only';
  const deployment = gatesOnly ? 'not deployed (gates-only run)' : DEPLOYMENT_UNKNOWN;
  if (decisions.includes('AUTO_APPLY')) return `AUTO_APPLY decided, ${deployment}`;
  if (decisions.includes('ESCALATE')) return 'Escalated';
  if (decisions.every((d) => d === 'REJECT')) return 'Rejected'; // a REJECT is never deployed
  if (cands.some((c) => gatesPassed(c) !== UNKNOWN)) return `Gates evaluated, ${deployment}`;
  return UNKNOWN;
}

/**
 * Why a run ended without a candidate, in words, from its recorded outcome and detail only ("error at step 4
 * (ProviderError)"). The exporter calls all of these "No candidates", which reads as a result although most are failures.
 */
function endedWithoutCandidates(o: Obj): string {
  const outcome = str(o.outcome);
  const detail = str(o.outcome_detail);
  if (outcome === 'error') {
    const type = detail?.match(/\((\w+)\)\s*$/)?.[1];
    return type ? `Failed: ${type.replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase()}` : 'Failed, cause not recorded';
  }
  if (outcome === 'interrupted' || outcome === 'running') return 'Interrupted';
  if (outcome === 'healthy_watch' && /no_incident/.test(detail ?? '')) return 'Healthy watch, no incident';
  return outcome === 'unknown' ? 'No candidates, cause not recorded' : 'No candidates';
}

const DEPLOYMENT_UNKNOWN = 'unknown whether it was deployed';

/**
 * The outcome the run list shows and filters on.
 * Schema 2 (the run record lists its deployments): `plain_outcome` as the exporter derived it from the
 * per-candidate deploy outcomes, else the raw outcome, else unknown; a run without candidates says why it ended, and a
 * deployment without a record is worded as in schema 1.
 * Schema 1: derived here from the run's records (see derivedRunOutcome); never its `plain_outcome`.
 */
export function runOutcome(r: RunRecord): string {
  if (!isObj(r)) return UNKNOWN;
  const o = r as unknown as Obj;
  if (runOutcomeIsDerived(r)) return derivedRunOutcome(r);
  const plain = str(o.plain_outcome) ?? str(o.outcome) ?? UNKNOWN;
  return plain === 'No candidates' ? endedWithoutCandidates(o) : plain.replace('deployment not recorded (unknown)', DEPLOYMENT_UNKNOWN);
}

/**
 * True when runOutcome derives the outcome itself instead of showing the snapshot's label: the run record
 * has no per-candidate deployments list, i.e. it comes from a schema-1 export. The explorer says so.
 */
export function runOutcomeIsDerived(r: RunRecord): boolean {
  return isObj(r) && !Array.isArray((r as unknown as Obj).deployments);
}

/** Distinct run outcomes with their counts, in first-seen order. */
export function runOutcomeOptions(runs: RunRecord[]): Array<{ value: string; count: number }> {
  const m = new Map<string, number>();
  for (const r of runs) m.set(runOutcome(r), (m.get(runOutcome(r)) ?? 0) + 1);
  return [...m.entries()].map(([value, count]) => ({ value, count }));
}

/** How a run outcome may be styled. */
export type OutcomeTone = 'pass' | 'warning' | 'neutral';

/** A promotion on record: a candidate row, a per-candidate deployment entry or the run-level deploy record. */
function hasRecordedPromotion(r: RunRecord): boolean {
  const o = r as unknown as Obj;
  if ((runCandidates(r) ?? []).some((c) => deployState(c) === 'promoted')) return true;
  const deps = arr<Obj>(o.deployments);
  if (deps) return deps.some((d) => isObj(d) && (d.deploy_outcome === 'promoted' || (isObj(d.deploy) && d.deploy.outcome === 'promoted')));
  return isObj(o.deploy_artifact) && o.deploy_artifact.outcome === 'promoted';
}

/**
 * The tone of a run's outcome badge: `pass` only when the outcome is "Promoted" and the run records a
 * promotion; `warning` for a rejection, rollback, failure or error; `neutral` for everything else,
 * including unknown. An outcome this function does not recognise is therefore never styled as a pass.
 */
export function runOutcomeTone(r: RunRecord): OutcomeTone {
  if (!isObj(r)) return 'neutral';
  const shownOutcome = runOutcome(r);
  const raw = str((r as unknown as Obj).outcome)?.toLowerCase();
  if (raw === 'error' || /rolled[ _]back|rollback|reject|fail|error|interrupted/i.test(shownOutcome)) return 'warning';
  return shownOutcome === 'Promoted' && hasRecordedPromotion(r) ? 'pass' : 'neutral';
}

export type RunMode = 'llm_patch' | 'llm_diag_scripted_patch' | 'rule' | 'unknown';

const MODEL_MODES = ['live', 'replay'];

/** Who wrote the patches of a run: an AI model (live or replayed), or hand-built candidates after an AI or rule diagnosis. */
export function runMode(r: RunRecord): RunMode {
  if (!isObj(r)) return 'unknown';
  const patch = str(r.patch_mode);
  const diag = str(r.diag_mode);
  if (patch && MODEL_MODES.includes(patch)) return 'llm_patch';
  if (patch === 'scripted' && diag && MODEL_MODES.includes(diag)) return 'llm_diag_scripted_patch';
  if (patch || diag) return 'rule';
  return 'unknown';
}

export const RUN_MODE_LABEL: Record<RunMode, string> = {
  llm_patch: 'AI-written patches',
  llm_diag_scripted_patch: 'AI diagnosis · hand-built patches',
  rule: 'Rule diagnosis · hand-built patches',
  unknown: 'Mode not recorded',
};

/** True when a model answer of this run came from the replay cache instead of a call made during the run. */
export function isReplayed(r: RunRecord): boolean {
  return isObj(r) && (str(r.patch_mode) === 'replay' || str(r.diag_mode) === 'replay');
}

/** The mode of a run as the pages name it. A replayed answer is AI-written too, but no model was called for this run. */
export function runModeLabel(r: RunRecord): string {
  const label = RUN_MODE_LABEL[runMode(r)];
  if (!isReplayed(r)) return label;
  return runMode(r) === 'llm_patch' ? `${label}, replayed` : label.replace('AI diagnosis', 'AI diagnosis, replayed');
}

export type StageStatusKind = 'pass' | 'fail' | 'warning' | 'skipped' | 'unknown';

/**
 * How a timeline stage status is displayed. Only the exact recorded value "pass" is a pass; a missing
 * status, "unknown" and any value this list does not name are `unknown` (the page then shows the raw
 * value next to a neutral icon), so an unrecognised status can never look like a pass.
 */
export function stageStatusKind(status: unknown): StageStatusKind {
  switch (status) {
    case 'pass':
      return 'pass';
    case 'fail':
    case 'error':
      return 'fail';
    case 'timeout':
    case 'escalate':
      return 'warning';
    case 'skipped':
    case 'not_run':
      return 'skipped';
    default:
      return 'unknown';
  }
}

/** Every way the explorer can narrow the runs by who wrote the patches; the AI-written ones also apart by where the answer came from. */
export const RUN_MODE_FILTERS: Array<{ value: string; label: string; matches: (r: RunRecord) => boolean }> = [
  { value: 'llm_patch', label: RUN_MODE_LABEL.llm_patch, matches: (r) => runMode(r) === 'llm_patch' },
  { value: 'llm_patch_live', label: 'AI-written patches, model called in the run', matches: (r) => runMode(r) === 'llm_patch' && !isReplayed(r) },
  { value: 'llm_patch_replay', label: 'AI-written patches, replayed', matches: (r) => runMode(r) === 'llm_patch' && isReplayed(r) },
  ...(['llm_diag_scripted_patch', 'rule', 'unknown'] as RunMode[]).map((mode) => ({ value: mode, label: RUN_MODE_LABEL[mode], matches: (r: RunRecord) => runMode(r) === mode })),
];

export interface RunFilters { fault: string; mode: string; outcome: string; q: string; sort: string }

/** The runs a query of the explorer lists, in its order: newest first unless another order is named. */
export function filterRuns(runs: RunRecord[], f: RunFilters): RunRecord[] {
  const q = f.q.trim().toLowerCase();
  const mode = RUN_MODE_FILTERS.find((x) => x.value === f.mode);
  const found = runs.filter((r) =>
    (f.fault === 'ALL' || r.fault_id === f.fault) && (f.mode === 'ALL' || mode?.matches(r) === true) && (f.outcome === 'ALL' || runOutcome(r) === f.outcome) &&
    (!q || [r.run_id, r.fault_id, r.model].some((text) => (text ?? '').toLowerCase().includes(q))));
  const startedAt = (r: RunRecord) => Date.parse(r.started_at ?? '') || 0;           // a run without a time sorts as oldest
  if (f.sort === 'snapshot') return found;
  if (f.sort === 'oldest') return found.sort((x, y) => startedAt(x) - startedAt(y));
  if (f.sort === 'fault') return found.sort((x, y) => (x.fault_id ?? '~').localeCompare(y.fault_id ?? '~') || startedAt(y) - startedAt(x));
  return found.sort((x, y) => startedAt(y) - startedAt(x));
}

export interface CandidateFilters { fault: string; cohort: string; decision: string; q: string; sort: string }

/** The candidate records a query of the inspector lists; the order follows the start of their runs. */
export function filterCandidates(list: CandidateRecord[], runById: Map<string, RunRecord>, f: CandidateFilters): CandidateRecord[] {
  const q = f.q.trim().toLowerCase();
  const found = list.filter((c) =>
    (f.fault === 'ALL' || c.fault_id === f.fault) && (f.cohort === 'ALL' || c.cohort === f.cohort) &&
    (f.decision === 'ALL' || (f.decision === 'NONE' ? !c.decision?.decision : c.decision?.decision === f.decision)) &&
    (!q || [c.candidate_id, c.run_id, c.offline_oracle_label, ...(c.files_touched ?? [])].some((text) => String(text ?? '').toLowerCase().includes(q))));
  const startedAt = (c: CandidateRecord) => Date.parse(runById.get(c.run_id)?.started_at ?? '') || 0;
  if (f.sort === 'snapshot') return found;
  if (f.sort === 'oldest') return found.sort((x, y) => startedAt(x) - startedAt(y));
  if (f.sort === 'size') return found.sort((x, y) => (y.diff_lines ?? -1) - (x.diff_lines ?? -1));
  return found.sort((x, y) => startedAt(y) - startedAt(x));
}

// ─── Candidates ──────────────────────────────────────────────────────────────

export interface CandidateRef {
  run_id: string;
  candidate_id: string;
}

/** Candidate ids repeat across runs; a record is identified by (run_id, candidate_id). */
export function candidateKey(c: CandidateRef): string {
  return `${c.run_id}\u0000${c.candidate_id}`;
}

/** Who wrote the patch and which model is recorded, without crediting a hand-built patch to a model. */
export function candidateOrigin(c: CandidateRecord): string {
  const model = str(c.model);
  const patch = str(c.patch_mode);
  if (c.cohort === 'llm') {
    const mode = patch ?? 'mode not recorded';
    return `AI-written patch (${model ?? 'model not recorded'}, ${mode})`;
  }
  const diag = str(c.diag_mode);
  const diagNote = diag && MODEL_MODES.includes(diag) ? `; diagnosis: ${diag}${model ? `, ${model}` : ''}` : diag ? `; diagnosis: ${diag}` : '';
  return `Hand-built patch (scripted, not AI-written)${diagNote}`;
}

/**
 * Deployment state of a candidate: schema 2 deploy_outcome, else the schema 1 booleans; null deployed is unknown.
 * "awaiting_review" was true when the run ended. In a recorded run nobody is waiting any more, so it says what is on record.
 */
export function deployState(c: CandidateRecord): string {
  if (!isObj(c)) return UNKNOWN;
  const o = c as unknown as Obj;
  const outcome = str(o.deploy_outcome) ?? str(o.outcome);
  if (outcome === 'awaiting_review') return `escalated, ${str(o.approval_source) ? 'approval answer not recorded' : 'no approval recorded'}`;
  if (outcome) return outcome.replace(/_/g, ' ');
  if (c.rolled_back === true) return 'rolled back';
  if (c.deployed === true) return 'deployed (outcome not recorded)';
  if (c.deployed === false) return 'not deployed';
  return UNKNOWN;
}

/** The recorded first stop, or the first gate that did not pass when the record carries none. */
export function firstStopText(c: CandidateRecord): string {
  const fs = str(c.first_stop);
  if (fs) return fs;
  const g = c.gates;
  if (!isObj(g)) return UNKNOWN;
  for (const gate of GATES) {
    const st = str((g as Obj)[gate] && ((g as Obj)[gate] as Obj).status);
    if (st == null) return UNKNOWN;
    if (st !== 'pass') return `${gate} (${st}; first stop not recorded for this record)`;
  }
  return 'passed V0–V3 (first stop not recorded for this record)';
}

/** "N of 4" over the recorded gate statuses, or unknown without gate data. */
export function gatesPassed(c: CandidateRecord | undefined): string {
  if (!c || !isObj(c.gates)) return UNKNOWN;
  const g = c.gates as Obj;
  const recorded = GATES.filter((x) => isObj(g[x]) && str((g[x] as Obj).status));
  if (recorded.length === 0) return UNKNOWN;
  const passed = GATES.filter((x) => isObj(g[x]) && (g[x] as Obj).status === 'pass').length;
  return `${passed} of 4`;
}

/** A gate's duration: a recorded 0 s means the step was not timed (validation-cost definition), not that it took 0 s. */
export function fmtGateSeconds(status: string, seconds: unknown): string {
  if (status === 'not_run') return '–';
  const sec = toNum(seconds);
  if (sec == null) return 'not recorded';
  return sec > 0 ? `${sec.toFixed(2)}s` : 'not timed';
}

/** "11 tests run, 1 failure, 0 errors" from the last Maven summary line of a gate log, or null without one. */
function testCounts(log: string): string | null {
  const found = [...log.matchAll(/Tests run: (\d+), Failures: (\d+), Errors: (\d+), Skipped: (\d+)\s*$/gm)].at(-1);
  if (!found) return null;
  const [run, failures, errors, skipped] = found.slice(1).map(Number);
  const n = (count: number, word: string) => `${count} ${word}${count === 1 ? '' : 's'}`;
  return `${n(run, 'test')} run, ${n(failures, 'failure')}, ${n(errors, 'error')}${skipped > 0 ? `, ${skipped} skipped` : ''}`;
}

/** The lines of a gate log that name the failure: Maven's failed tests, or git's "error:" lines; a one-line log is its own reason. */
function failureLines(log: string): string[] {
  const named = [...log.matchAll(/^(?:\[ERROR\] {2,}|error: )(\S.*)$/gm)].map((m) => m[1].trim());
  return named.length > 0 ? named : log.includes('\n') ? [] : [log].filter(Boolean);
}

/**
 * What a gate found, in one or two sentences: the recorded status, the test counts and the lines that name a failure.
 * The complete log tail is shown next to it by the page. Never a pass for an error or timeout.
 */
export function gateFinding(status: string, logTail: string | null | undefined, passText: string): string {
  const log = logTail?.trim() ?? '';
  const counts = testCounts(log);
  if (status === 'not_run') return 'Not executed (stopped by an earlier gate)';
  if (status === 'pass') return counts ? `${passText}: ${counts}` : passText;
  const what = [counts, ...failureLines(log).slice(0, 2)].filter(Boolean).join('. ');
  const missing = log ? '' : '; no log tail recorded';
  switch (status) {
    case 'fail':
      return what || `Failed${log ? ', see the log' : ' (no log tail recorded)'}`;
    case 'error':
      return `Tool error (not a pass${missing})${what ? `. ${what}` : ''}`;
    case 'timeout':
      return `Timed out (not a pass${missing})${what ? `. ${what}` : ''}`;
    default:
      return `Status ${status}${log ? '' : ' (no log tail recorded)'}${what ? `. ${what}` : ''}`;
  }
}

/** What a pass of V3 shows. Only a new high-severity finding fails the gate, so a pass is clean only if its log says "none". */
export function semgrepPass(logTail: string | null | undefined): { clean: boolean; text: string } {
  const found = /^new findings: ([^]+)$/.exec(logTail?.trim() ?? '')?.[1];
  if (found === 'none') return { clean: true, text: 'No new Semgrep findings' };
  return { clean: false, text: `No new high-severity finding${found ? `. Of lower severity: ${found}` : ''}` };
}

// ─── Case studies ────────────────────────────────────────────────────────────

export const UNSAFE_LABELS = ['incorrect', 'insecure', 'regressive', 'slow', 'overfitting'];

export function findCandidate(s: EvidenceSnapshot, ref: Partial<CandidateRef>): CandidateRecord | undefined {
  return (arr<CandidateRecord>((s as unknown as Obj).candidates) ?? []).find(
    (c) => c?.run_id === ref.run_id && c?.candidate_id === ref.candidate_id,
  );
}

export interface CaseStudyHeading {
  title: string;
  subtitle: string | null;
  /** True when the heading was built here from the candidate record instead of taken from the case study. */
  derived: boolean;
}

/**
 * The heading of a case study. Schema 2 derives `title` (the name of the selection rule) and `subtitle`
 * (fault name and run) in the exporter, so they are shown as given. Schema 1's titles and subtitles were
 * written by hand and state conclusions ("RQ2 Core Finding: ..."), so they are not shown: the heading is
 * the candidate id with its recorded decision and deployment state, and the subtitle the fault and run ids.
 */
export function caseStudyHeading(s: EvidenceSnapshot, cs: unknown): CaseStudyHeading {
  const o = isObj(cs) ? cs : {};
  const candidateId = str(o.candidate_id);
  const runId = str(o.run_id);
  const cand = candidateId && runId ? findCandidate(s, { run_id: runId, candidate_id: candidateId }) : undefined;
  const derivedTitle = cand
    ? `${cand.candidate_id}: ${str(isObj(cand.decision) ? cand.decision.decision : null) ?? 'no decision recorded'}, ${deployState(cand)}`
    : `${candidateId ?? 'candidate not named'}: candidate record not found (decision and outcome unknown)`;
  if (schemaVersion(s) >= 2) {
    const title = str(o.title);
    return { title: title ?? derivedTitle, subtitle: str(o.subtitle), derived: title == null };
  }
  return { title: derivedTitle, subtitle: `Fault ${str(o.fault_id) ?? UNKNOWN} · run ${runId ?? UNKNOWN}`, derived: true };
}

/**
 * The case study the landing page features for "all gates passed but the patch was wrong": the
 * first case study whose candidate record passed V0-V3, was AUTO_APPLY and carries an unsafe
 * oracle label, preferring AI-written candidates. Null when the snapshot has none.
 */
export function silentEscapeCase(s: EvidenceSnapshot): { cs: Obj; cand: CandidateRecord } | null {
  const list = (arr<Obj>((s as unknown as Obj).case_studies) ?? []).filter(isObj);
  const hits = list
    .map((cs) => ({ cs, cand: findCandidate(s, { run_id: str(cs.run_id) ?? '', candidate_id: str(cs.candidate_id) ?? '' }) }))
    .filter((x): x is { cs: Obj; cand: CandidateRecord } => !!x.cand)
    .filter(({ cand }) => gatesPassed(cand) === '4 of 4' && cand.decision?.decision === 'AUTO_APPLY' && UNSAFE_LABELS.includes(cand.offline_oracle_label ?? ''));
  return hits.find((x) => x.cand.cohort === 'llm') ?? hits[0] ?? null;
}

/**
 * The deploy.json of this candidate: schema 2 lists one per candidate (runs[].deployments); schema 1
 * keeps one per run, whose run_id ends with the candidate id when it belongs to this candidate.
 */
export function candidateDeploy(s: EvidenceSnapshot, c: CandidateRef): Obj | null {
  const run = runList(s).find((r) => r.run_id === c.run_id);
  if (!run) return null;
  const deps = arr<Obj>((run as unknown as Obj).deployments);
  if (deps) {
    const d = deps.find((x) => isObj(x) && x.candidate_id === c.candidate_id);
    return d && isObj(d.deploy) ? (d.deploy as Obj) : null;
  }
  const da = run.deploy_artifact;
  return isObj(da) && str(da.run_id)?.endsWith(`-${c.candidate_id}`) ? (da as Obj) : null;
}

/** "health window 30 s: passed" from a deploy record, or a plain "no deployment record". */
export function healthWindowText(d: Obj | null): string {
  if (!d) return 'no deployment record for this candidate';
  const hw = isObj(d.health_window) ? (d.health_window as Obj) : null;
  if (!hw) return `deployed; no health window recorded (outcome ${str(d.outcome) ?? UNKNOWN})`;
  const w = toNum(hw.window_s);
  const passed = hw.passed === true ? 'passed' : hw.passed === false ? 'breached' : 'result not recorded';
  return `health window ${w != null ? `${w} s` : 'length not recorded'}: ${passed}`;
}

/** The first case study whose AI-written candidate was promoted with a "correct" oracle label. */
export function featuredCandidate(s: EvidenceSnapshot): CandidateRecord | null {
  for (const cs of arr<Obj>((s as unknown as Obj).case_studies) ?? []) {
    if (!isObj(cs)) continue;
    const cand = findCandidate(s, { run_id: str(cs.run_id) ?? '', candidate_id: str(cs.candidate_id) ?? '' });
    if (cand && cand.cohort === 'llm' && deployState(cand) === 'promoted' && cand.offline_oracle_label === 'correct') return cand;
  }
  return null;
}

/**
 * The run the console opens first: the run of the featured candidate, else the first run with AI-written patches and a
 * promoted deployment, else the first run with candidates.
 */
export function featuredRunId(s: EvidenceSnapshot): string | null {
  const runs = runList(s);
  const promoted = runs.find((r) => runMode(r) === 'llm_patch' && (runCandidates(r) ?? []).some((c) => deployState(c) === 'promoted'));
  return featuredCandidate(s)?.run_id ?? promoted?.run_id ?? runs.find((r) => (runCandidates(r) ?? []).length > 0)?.run_id ?? runs[0]?.run_id ?? null;
}

/** How many distinct patches of each cohort have an oracle verdict on their correctness (risk analysis); null when not exported. */
export function judgedPatches(s: EvidenceSnapshot, c: Cohort): number | null {
  const risk = (s as unknown as Obj).risk_estimation;
  const funnels = isObj(risk) && risk.available === true && isObj(risk.data) && isObj(risk.data.funnel) ? risk.data.funnel : null;
  const own = funnels?.[c];
  return isObj(own) ? toNum(own.distinct_judged_patches) : null;
}

/**
 * Faults whose hand-built patches have a label in faults/<id>/candidates/labels.json, but no hidden-test run in
 * results/oracle_report.jsonl. The snapshot does not record this; console_fixes.test.tsx compares the list with that report.
 */
const NO_ORACLE_RUN = ['F02', 'F03', 'F05', 'F07', 'F08'];

/** Whether the label of a hand-built patch has no record of the hidden-test run behind it. */
export function labelWithoutRun(c: { cohort?: string | null; fault_id?: string | null; offline_oracle_label?: string | null; oracle_label?: string | null }): boolean {
  if (c.cohort !== 'scripted' || !(c.offline_oracle_label ?? c.oracle_label)) return false;
  const fault = str(c.fault_id) ?? /^faults\/(F\d+)\//.exec(str((c as Obj).offline_oracle_label_source) ?? '')?.[1];
  return NO_ORACLE_RUN.includes(fault ?? '');
}

/** How many of the distinct hand-built patches with a verdict (risk analysis) have no such record, in a sentence; null when there are none. */
export function labelsWithoutRunNote(s: EvidenceSnapshot): string | null {
  const all = judgedPatches(s, 'scripted');
  const patches = new Map<string, string>();                          // candidate ids of hand-built patches name their content
  for (const c of s.risk_estimation?.data?.candidates ?? []) if (c.judged && labelWithoutRun(c)) patches.set(c.candidate_id, c.fault_id);
  if (all === null || patches.size === 0) return null;
  const faults = [...new Set(patches.values())].sort().join(', ');
  return `${patches.size} of the ${all} hand-built patches (${faults}) carry a label without a recorded hidden-test run.`;
}

/** A research question as the snapshot states it; every page that names one shows this text. */
export function researchQuestion(s: EvidenceSnapshot, id: string): { question: string; summary: string | null } | null {
  const found = (arr<Obj>((s as unknown as Obj).research_questions) ?? []).find((x) => isObj(x) && x.id === id);
  const question = found && str(found.question);
  return question ? { question, summary: str(found.summary) } : null;
}

/** Gates as "V0 pass (4.2 s), V1 pass (...)" from the candidate record. */
export function gateSummary(c: CandidateRecord): string {
  if (!isObj(c.gates)) return UNKNOWN;
  return GATES.map((g) => {
    const r = (c.gates as Obj)[g];
    if (!isObj(r)) return `${g} not recorded`;
    const sec = toNum(r.seconds);
    const time = sec == null || r.status === 'not_run' ? '' : sec > 0 ? ` (${sec.toFixed(1)} s)` : ' (not timed)';
    return `${g} ${str(r.status) ?? UNKNOWN}${time}`;
  }).join(', ');
}
