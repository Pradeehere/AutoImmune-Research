/**
 * The one recorded repair the landing page follows from failure to recovery, read from the snapshot. Nothing here
 * invents a value: what the snapshot does not hold comes back as null, and the scenes then say so or show an
 * illustration that is labelled as one.
 */
import type { CandidateRecord, EvidenceSnapshot, IncidentRecord, RunRecord } from '../../../types/evidence';
import {
  arr, candidateDeploy, deployState, featuredRunId, findCandidate, fmtGateSeconds, isObj, runMode, schemaVersion, str, toNum,
} from '../../../lib/evidence';

export interface Story {
  /** The run as the summary snapshot lists it (core fields only). */
  run: RunRecord;
  /** Up to three of its candidates, in recorded order. */
  candidates: CandidateRecord[];
}

const runs = (s: EvidenceSnapshot): RunRecord[] => (arr<RunRecord>((s as unknown as Record<string, unknown>).runs) ?? []).filter(isObj);
const candidatesOf = (r: RunRecord): CandidateRecord[] => (arr<CandidateRecord>(r.candidates) ?? []).filter(isObj);

export type Decision = 'AUTO_APPLY' | 'ESCALATE' | 'REJECT';
export const DECISIONS: Decision[] = ['AUTO_APPLY', 'ESCALATE', 'REJECT'];

/** The recorded decision of a candidate, or null when none of the three is recorded. */
export function decisionOf(c: CandidateRecord): Decision | null {
  const d = isObj(c.decision) ? str(c.decision.decision) : null;
  return d && (DECISIONS as string[]).includes(d) ? (d as Decision) : null;
}

/** A run that tells the whole story: AI-written patches, at least three candidates and at least two different decisions. */
function tellsTheStory(r: RunRecord): boolean {
  const cands = candidatesOf(r);
  const decided = new Set(cands.map(decisionOf).filter(Boolean));
  return runMode(r) === 'llm_patch' && r.is_excluded !== true && cands.length >= 3 && decided.size >= 2;
}

/**
 * The run the landing page follows. In order of preference: a run of a case study that tells the whole story (see
 * tellsTheStory), any run that does, the run the console opens first, any run with candidates. Null without one.
 */
export function pickStory(s: EvidenceSnapshot | null): Story | null {
  if (!s || !isObj(s)) return null;
  const all = runs(s);
  const caseRuns = new Set((arr<Record<string, unknown>>(s.case_studies) ?? []).filter(isObj).map((cs) => str(cs.run_id)));
  const featured = featuredRunId(s);
  const run = all.find((r) => caseRuns.has(r.run_id) && tellsTheStory(r))
    ?? all.find(tellsTheStory)
    ?? all.find((r) => r.run_id === featured && candidatesOf(r).length > 0)
    ?? all.find((r) => candidatesOf(r).length > 0);
  return run ? { run, candidates: storyCandidates(run) } : null;
}

/** Up to three candidates of a run: the first of each recorded decision, then the next ones, kept in recorded order. */
export function storyCandidates(run: RunRecord, max = 3): CandidateRecord[] {
  const cands = candidatesOf(run);
  const chosen = new Set<CandidateRecord>();
  for (const d of DECISIONS) {
    const first = cands.find((c) => decisionOf(c) === d);
    if (first && chosen.size < max) chosen.add(first);
  }
  for (const c of cands) if (chosen.size < max) chosen.add(c);
  return cands.filter((c) => chosen.has(c));
}

/** The candidate that was deployed and promoted, if the story has one. */
export function promotedOf(story: Story | null): CandidateRecord | null {
  return story?.candidates.find((c) => deployState(c) === 'promoted') ?? null;
}

/** The recorded deploy record of a candidate (health window, outcome), or null. */
export function deployOf(s: EvidenceSnapshot | null, c: CandidateRecord | null) {
  return s && c ? candidateDeploy(s, c) : null;
}

// ─── Gates ──────────────────────────────────────────────────────────────────

export type CellTone = 'success' | 'danger' | 'neutral';
export interface GateCell { status: string; word: string; tone: CellTone; time: string }

/**
 * One gate of one candidate, in words. Only a recorded "pass" is a pass; an error or a timeout is said to be
 * no pass; a gate that did not run, or has no record, is grey.
 */
export function gateCell(c: CandidateRecord, gate: string): GateCell {
  const g = isObj(c.gates) ? (c.gates as unknown as Record<string, unknown>)[gate] : null;
  const status = isObj(g) ? str(g.status) : null;
  const time = status ? fmtGateSeconds(status, isObj(g) ? g.seconds : null) : '–';
  switch (status) {
    case 'pass': return { status, word: 'passed', tone: 'success', time };
    case 'fail': return { status, word: 'failed', tone: 'danger', time };
    case 'error': return { status, word: 'tool error, not a pass', tone: 'danger', time };
    case 'timeout': return { status, word: 'timed out, not a pass', tone: 'danger', time };
    case 'not_run': return { status, word: 'not run', tone: 'neutral', time: '–' };
    case null: return { status: 'unknown', word: 'not recorded', tone: 'neutral', time: '–' };
    default: return { status, word: `status ${status}`, tone: 'neutral', time };
  }
}

// ─── The incident (run detail only) ─────────────────────────────────────────

export interface ProbeNode {
  id: string;
  /** What is asked, e.g. "GET /api/orders/search". */
  path: string;
  kind: 'health' | 'probe' | 'metrics';
  http: number | null;
  ms: number | null;
  /** Whether the answer was as expected; null when the record does not say. */
  ok: boolean | null;
  /** For a failing node: what was expected and what came back, in words. */
  expected: string | null;
  got: string | null;
}

/** The service as the illustration draws it: what the pipeline asks, without any answer. */
export const ILLUSTRATION_NODES: ProbeNode[] = [
  { id: 'health', path: '/actuator/health', kind: 'health', http: null, ms: null, ok: null, expected: null, got: null },
  { id: 'metrics', path: '/actuator/prometheus', kind: 'metrics', http: null, ms: null, ok: null, expected: null, got: null },
  { id: 'total', path: '/api/orders/1/total', kind: 'probe', http: null, ms: null, ok: null, expected: null, got: null },
  { id: 'discount', path: '/api/orders/2/discount', kind: 'probe', http: null, ms: null, ok: null, expected: null, got: null },
  { id: 'search', path: '/api/orders/search?customer=alice', kind: 'probe', http: null, ms: null, ok: null, expected: null, got: null },
  { id: 'search-none', path: '/api/orders/search', kind: 'probe', http: null, ms: null, ok: null, expected: null, got: null },
];

const short = (x: unknown, n = 80) => {
  const t = typeof x === 'string' ? x : x == null ? null : JSON.stringify(x);
  return t == null ? null : t.length > n ? `${t.slice(0, n - 1)}…` : t;
};

/**
 * The checks of the failing round as the incident recorded them: health, each probe and the metrics endpoint. A
 * node fails when its answer differs from what it expects, or when it is the endpoint the incident names.
 */
export function probeNodes(incident: IncidentRecord | null | undefined): ProbeNode[] | null {
  if (!isObj(incident) || !isObj(incident.failing_check)) return null;
  const check = incident.failing_check as Record<string, unknown>;
  const endpoint = str(incident.endpoint);
  const nodes: ProbeNode[] = [];
  const named = (path: string) => endpoint != null && path === endpoint;
  if (isObj(check.health)) {
    const h = check.health;
    const up = str(h.status) === 'UP';
    const failing = !up || named('/actuator/health');
    nodes.push({
      id: 'health', path: '/actuator/health', kind: 'health', http: toNum(h.http), ms: toNum(h.ms), ok: !failing,
      expected: failing ? 'status UP' : null, got: failing ? `HTTP ${toNum(h.http) ?? '?'}, status ${str(h.status) ?? 'not recorded'}` : null,
    });
  }
  for (const p of arr<Record<string, unknown>>(check.probes) ?? []) {
    if (!isObj(p)) continue;
    const path = str(p.path) ?? str(p.probe) ?? 'probe';
    const http = toNum(p.http);
    const wantStatus = toNum(p.expect_status);
    const wantBody = p.expect_body == null ? null : String(p.expect_body);
    const statusOk = wantStatus == null || http === wantStatus;
    const bodyOk = wantBody == null || String(p.value ?? '') === wantBody;
    const failing = !statusOk || !bodyOk || named(path);
    nodes.push({
      id: str(p.probe) ?? path, path, kind: 'probe', http, ms: toNum(p.ms), ok: !failing,
      expected: failing ? (wantStatus != null ? `HTTP ${wantStatus}` : 'the recorded answer') + (wantBody != null && !bodyOk ? `, body ${short(wantBody, 40)}` : '') : null,
      got: failing ? `HTTP ${http ?? '?'}` + (!bodyOk ? `, body ${short(p.value, 40)}` : '') : null,
    });
  }
  if (isObj(check.metrics)) {
    const m = check.metrics;
    const ok = m.error == null && toNum(m.http) === 200;
    nodes.push({ id: 'metrics', path: '/actuator/prometheus', kind: 'metrics', http: toNum(m.http), ms: toNum(m.ms), ok, expected: ok ? null : 'HTTP 200', got: ok ? null : `HTTP ${toNum(m.http) ?? '?'}` });
  }
  return nodes.length > 0 ? nodes : null;
}

/** The exception and the first frames of the service's own code, from a recorded stack trace. Empty without one. */
export function stackExcerpt(trace: string | null | undefined, frames = 3): string[] {
  if (!trace) return [];
  const lines = trace.split(/\r?\n/);
  const exception = lines.find((l) => /^(?:Caused by:\s*)?[\w$.]+(?:Exception|Error)\b/.test(l.trim()));
  const own = lines.filter((l) => /^\s*at com\.autoimmune\./.test(l)).slice(0, frames).map((l) => l.trim());
  const rest = lines.filter((l) => /^\s*at /.test(l)).length - own.length;
  return [exception?.trim(), ...own, rest > 0 ? `… ${rest} more frames` : null].filter((l): l is string => !!l);
}

/** The full record of a candidate in the run detail, for its diff. */
export function detailCandidate(detail: RunRecord | null, c: CandidateRecord): CandidateRecord | null {
  return (detail ? candidatesOf(detail) : []).find((x) => x.candidate_id === c.candidate_id) ?? null;
}

// ─── A recorded rollback, for the rollback path ─────────────────────────────

/** A case study whose candidate was rolled back, with what its health window recorded (schema 2 only). */
export function rollbackExample(s: EvidenceSnapshot | null): { runId: string; text: string | null } | null {
  if (!s) return null;
  for (const cs of arr<Record<string, unknown>>(s.case_studies) ?? []) {
    if (!isObj(cs)) continue;
    const runId = str(cs.run_id);
    const cand = runId ? findCandidate(s, { run_id: runId, candidate_id: str(cs.candidate_id) ?? '' }) : undefined;
    if (runId && cand && deployState(cand) === 'rolled back') return { runId, text: schemaVersion(s) >= 2 ? str(cs.health_result) : null };
  }
  return null;
}

export const shortRun = (id: string) => (id.length > 34 ? `${id.slice(0, 33)}…` : id);
export const fileName = (path: string) => path.split('/').pop() ?? path;
