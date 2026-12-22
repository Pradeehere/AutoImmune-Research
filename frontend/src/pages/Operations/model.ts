/** The API's records (pipeline/api.py, pipeline/history.py, pipeline/releases.py) and the rules the console repeats. */
export interface Session { tenant: string; role: string; subject: string | null; expires_at?: string; csrf_token?: string }
export interface Project { id: string; slug: string; configured?: boolean; adapter?: string; revision?: string; releasable?: boolean }
export interface PlatformEvent {
  sequence: number; kind: string; subject_id: string | null; recorded_at: string; body?: Record<string, unknown>;
  severity: 'info' | 'success' | 'warning' | 'error';
}
export type JobState = 'queued' | 'running' | 'succeeded' | 'dead' | 'cancelled';
export interface Job {
  id: string; kind: string; state: JobState; attempts: number; max_attempts: number; failure: string | null; requested_by: string | null;
  created_at: string; started_at: string | null; finished_at: string | null; project: string | null; patch_sha256: string | null;
  revision: string | null; release_id: string | null; gates: Record<string, string> | null; result: 'passed' | 'failed' | 'not_validated' | null;
}
export interface GateRecord {
  status: string; seconds?: number; exit_code?: number | null; error?: string | null; log_tail?: string;
  tests?: { tests: number; failures: number; errors: number; skipped: number } | null; new_findings?: Array<Record<string, unknown>>;
}
export interface ValidationReport { gates?: Record<string, GateRecord>; baseline_target?: GateRecord; not_run_reason?: string; revision?: string }
export interface JobDetail extends Job {
  report: ValidationReport | null; timeline: PlatformEvent[]; releases: Array<{ id: string; state: string; created_at: string }>; actions: string[];
}
export interface Release {
  id: string; state: string; requested_by: string; binding_sha256: string; environment?: string; created_at?: string; updated_at?: string;
  validation_job_id?: string; release_job_id?: string | null; abort_requested_at?: string | null;
  binding: { project: string; patch_sha256: string; revision: string };
  decision: { decision: string; tier?: string; reasons: string[] };
  approval: { reviewer: string; verdict: string; comment?: string | null; recorded_at?: string; expires_at?: string } | null;
  outcome: { outcome?: string; reason?: string } | null;
}
export interface Changes { files: Array<{ path: string; op: string; added: number; removed: number }>; added: number; removed: number }
export interface ReleaseEvidence {
  release: Release; validation: (Pick<Job, 'id' | 'state' | 'requested_by' | 'created_at' | 'finished_at'> & { report: ValidationReport | null }) | null;
  diff: string | null; changes: Changes | null; integrity_problems: string[]; implications: string[]; timeline: PlatformEvent[];
}
export interface PatchItem {
  sha256: string; filename: string; project: string; revision: string; uploaded_by: string | null; uploaded_at: string; size_bytes: number;
  job_id: string | null; job_state: JobState | null;
}
export interface Incident { id: string; project: string; observed_at: string; observation: Record<string, unknown> }
export interface Page<T> { items: T[]; next_cursor: string | null }
export interface EventPage { items: PlatformEvent[]; head: number; next_before: number | null }
export interface PlatformStatus {
  jobs: Record<string, number>; releases: Record<string, number>; validations: Record<string, number>; incidents: number;
  workers: Array<{ id: string; host: string; kinds: string[]; started_at: string; last_seen_at: string; alive: boolean }>;
  worker_alive: boolean; oldest_queued_s: number | null; problems: string[]; streams: number;
}

export type ReleaseAction = 'approve' | 'reject' | 'abort';
const releaseActive = (state: string) => ['awaiting_approval', 'queued', 'running'].includes(state);
/** pipeline/releases.py TERMINAL. */
export const TERMINAL_RELEASE_STATES = ['promoted', 'rolled_back', 'aborted', 'rejected', 'unverified'];

/** Whether an action may be offered, or confirmed, for the release as shown now. Approve and reject need the reviewer
 * role and a subject (the API answers 403 without one). The API checks every rule again. */
export function actionAllowed(action: ReleaseAction, release: Release, session?: Session): boolean {
  if (action === 'abort') return (session?.role === 'admin' || session?.role === 'operator') && releaseActive(release.state);
  return session?.role === 'reviewer' && Boolean(session.subject) && release.state === 'awaiting_approval'
    && release.requested_by !== session.subject;
}

/** Why approve and reject are not offered, in the reader's words; empty when they are. */
export function whyNoVerdict(release: Release, session: Session): string {
  if (release.state !== 'awaiting_approval' || actionAllowed('approve', release, session)) return '';
  if (session.role !== 'reviewer') return `Only a reviewer can approve or reject. You are signed in as ${session.role}.`;
  if (!session.subject) return 'This credential names no person, so it cannot approve or reject.';
  return 'You requested this release, so somebody else must decide.';
}

/** A page notice. One about a release remembers the release and the state it reported. */
export type Notice = { text: string; release?: { id: string; state: string } };
/** The notice to show: one about a release goes once that release reaches a terminal state it did not report. */
export function currentNotice(notice: Notice | undefined, releases: Release[]): Notice | undefined {
  const about = notice?.release;
  if (!about) return notice;
  const now = releases.find((release) => release.id === about.id);
  return now && now.state !== about.state && TERMINAL_RELEASE_STATES.includes(now.state) ? undefined : notice;
}

const WORDS: Record<string, string> = {
  dead: 'Failed', succeeded: 'Finished', awaiting_approval: 'Awaiting approval', rolled_back: 'Rolled back',
  not_validated: 'Not validated', not_run: 'Not run', pass: 'Passed', fail: 'Failed', error: 'Could not run', timeout: 'Timed out', 'target.validate': 'Validation', 'target.release': 'Release',
};
export const words = (value: string) => WORDS[value] ?? value.charAt(0).toUpperCase() + value.slice(1).replace(/_/g, ' ');

/** One label for a job: a validation that ran to its end still says whether the patch passed. */
export function jobLabel(job: Pick<Job, 'state' | 'result'>): string {
  if (job.state !== 'succeeded' || !job.result) return words(job.state);
  return { passed: 'Passed all gates', failed: 'Stopped by a gate', not_validated: 'Not validated' }[job.result];
}
export const jobTone = (job: Pick<Job, 'state' | 'result'>) => (job.state === 'succeeded' && job.result ? job.result : job.state);

export type StepState = 'done' | 'active' | 'pending' | 'failed' | 'skipped';
export interface Step { name: string; state: StepState; note: string; at: string | null }
const VALIDATION_STEPS: Array<[string, string]> = [
  ['baseline', 'Fault reproduced on the unpatched source'], ['V0', 'V0 Compiles'], ['V1', 'V1 Target test'],
  ['V2', 'V2 Full test suite'], ['V3', 'V3 Security scan']];

/** The stages of a validation as the server reported them: nothing is guessed from elapsed time. */
export function validationSteps(job: JobDetail): Step[] {
  // Only the newest attempt counts: a job that lost its worker starts again, and while it waits for that it has none.
  const from = job.state === 'queued' ? -1 : job.timeline.map((e) => e.kind).lastIndexOf('job.running');
  const attempt = from >= 0 ? job.timeline.slice(from) : [];
  const steps: Step[] = [
    { name: 'Queued', state: 'done', note: '', at: job.created_at },
    { name: !attempt.length && job.state === 'queued' ? 'Waiting for a worker' : 'Picked up by a worker', state: attempt.length ? 'done' : job.state === 'queued' ? 'active' : 'skipped', note: '',
      at: attempt[0]?.recorded_at ?? null }];
  const unfinished = job.state === 'queued' || job.state === 'running';
  let stopped = false;
  for (const [key, name] of VALIDATION_STEPS) {
    const last = attempt.filter((e) => e.kind === 'job.progress' && e.body?.step === key).pop();
    const recorded = key === 'baseline' ? job.report?.baseline_target?.status : job.report?.gates?.[key]?.status;
    const status = recorded ?? (last ? String(last.body?.status) : undefined);
    let state: StepState;
    let note = '';
    if (status === undefined || status === 'not_run') state = stopped || !unfinished ? 'skipped' : 'pending';
    else if (status === 'running') state = job.state === 'running' ? 'active' : 'failed';
    else if (key === 'baseline') {                      // the unpatched source has to fail, or there is nothing to repair
      state = status === 'fail' && !job.report?.not_run_reason ? 'done' : 'failed';
      note = state === 'done' ? 'the test fails, as it must'
        : job.report?.not_run_reason ?? `the test ended with ${words(status).toLowerCase()}`;
    } else {
      state = status === 'pass' ? 'done' : 'failed';
      note = status === 'pass' ? '' : words(status).toLowerCase();
    }
    if (state === 'failed') stopped = true;
    steps.push({ name, state, note, at: last?.recorded_at ?? null });
  }
  steps.push({ name: 'Result recorded',
    state: job.state === 'succeeded' ? 'done' : job.state === 'dead' ? 'failed' : job.state === 'cancelled' ? 'skipped' : 'pending',
    note: job.failure ?? (job.state === 'cancelled' ? 'cancelled' : ''), at: job.finished_at });
  return steps;
}

export function releaseSteps(release: Release, timeline: PlatformEvent[]): Step[] {
  const at = (kind: string, to?: string) => timeline.find((e) => e.kind === kind && (!to || e.body?.to === to))?.recorded_at ?? null;
  const { state } = release;
  const ended = TERMINAL_RELEASE_STATES.includes(state);
  const approved = release.approval?.verdict === 'approve';
  const started = at('release.state_changed', 'running');
  const cutover = at('release.cutover_intent');
  const neverDeployed = state === 'rejected' || state === 'aborted';
  return [
    { name: 'Requested', state: 'done', note: `by ${release.requested_by}`, at: release.created_at ?? null },
    { name: 'Decision by a reviewer', state: approved ? 'done' : release.approval ? 'failed' : ended ? 'skipped' : 'active',
      note: release.approval ? `${approved ? 'approved' : 'rejected'} by ${release.approval.reviewer}` : '',
      at: release.approval?.recorded_at ?? null },
    { name: 'Deployment job started', state: started ? 'done' : ended ? 'skipped' : state === 'queued' ? 'active' : 'pending', note: '', at: started },
    { name: 'Container replacement started', state: cutover ? 'done' : ended ? 'skipped' : state === 'running' ? 'active' : 'pending', note: '', at: cutover },
    { name: 'Health window and result',
      state: state === 'promoted' ? 'done' : ended ? (neverDeployed ? 'skipped' : 'failed') : cutover ? 'active' : 'pending',
      note: ended ? words(state).toLowerCase() : '', at: ended ? release.updated_at ?? null : null },
  ];
}

const EVENT_WORDS: Record<string, string> = {
  'job.queued': 'Job queued', 'job.running': 'Job picked up by a worker', 'job.succeeded': 'Job finished', 'job.dead': 'Job failed',
  'job.cancelled': 'Job cancelled', 'release.requested': 'Release requested', 'release.cutover_intent': 'Container is being replaced',
  'release.abort_requested': 'Abort requested', 'approval.requested': 'Approval requested', 'approval.decided': 'Reviewer decision recorded',
  'patch.uploaded': 'Patch uploaded', 'project.registered': 'Project registered', 'incident.detected': 'Incident recorded',
  'session.started': 'Signed in', 'session.ended': 'Signed out', 'credential.created': 'Credential created',
  'credential.revoked': 'Credential revoked',
};
export function eventText(event: PlatformEvent): string {
  const body = event.body ?? {};
  if (event.kind === 'job.progress') {
    const step = body.step === 'baseline' ? 'Baseline test' : String(body.step);
    return `${step} ${body.status === 'running' ? 'started' : `ended: ${words(String(body.status)).toLowerCase()}`}`;
  }
  if (event.kind === 'release.state_changed') return `Release is now ${words(String(body.to)).toLowerCase()}`;
  return EVENT_WORDS[event.kind] ?? words(event.kind.replace(/\./g, ' '));
}
export function eventLink(event: PlatformEvent): string | null {
  if (!event.subject_id) return null;
  const area = event.kind.split('.')[0];
  if (area === 'job') return `/operations/jobs/${event.subject_id}`;
  return area === 'release' || area === 'approval' ? `/operations/releases/${event.subject_id}` : null;
}
export const short = (hash: string | null | undefined, n = 12) => (hash ? hash.slice(0, n) : 'unknown');
