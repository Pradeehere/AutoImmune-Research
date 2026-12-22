/**
 * What the particle figure shows, and why.
 *
 * The figure never invents activity. Every cue says where it comes from:
 *  - live:         a job or release the platform reports right now
 *  - recorded:     a stage of a run that finished in the past (research evidence)
 *  - illustration: a picture of how the pipeline works, not anything happening
 *  - idle:         nothing is running; the figure rests
 * Pages show the source beside the figure, so an illustration cannot be read
 * as a status.
 */
import type { ParticleAgentState } from '../ui/particle-agent';
import type { Job, JobState, Release, StepState } from '../../pages/Operations/model';

/** What the system is doing, in its own terms. */
export type AgentPhase =
  | 'quiet'
  | 'healthy'
  | 'detecting'
  | 'diagnosing'
  | 'drafting'
  | 'inspecting'
  | 'reviewing'
  | 'validating'
  | 'waiting'
  | 'awaiting_approval'
  | 'deploying'
  | 'failure'
  | 'recovered';

export type AgentSource = 'live' | 'recorded' | 'illustration' | 'idle';
/** The one colour a cue may carry: colour is kept for state. */
export type AgentTone = 'neutral' | 'info' | 'warning' | 'danger' | 'success';

export interface AgentCue {
  phase: AgentPhase;
  state: ParticleAgentState;
  source: AgentSource;
  tone: AgentTone;
  /** Short words for what is shown, e.g. "Validating job 3f2a…". */
  label: string;
}

/**
 * The figure's state for each phase. Voice and speaking are never used: the
 * app has no voice. Listening is used only where a person is typing.
 */
export const PHASE_STATE: Record<AgentPhase, ParticleAgentState> = {
  quiet: 'idle',
  healthy: 'idle',
  detecting: 'research',
  diagnosing: 'thinking',
  drafting: 'streaming',
  inspecting: 'reading',
  reviewing: 'review',
  validating: 'analyse',
  waiting: 'asleep',
  awaiting_approval: 'asleep',
  deploying: 'streaming',
  failure: 'error',
  recovered: 'idle',
};

export const PHASE_TONE: Record<AgentPhase, AgentTone> = {
  quiet: 'neutral',
  healthy: 'success',
  detecting: 'info',
  diagnosing: 'info',
  drafting: 'info',
  inspecting: 'info',
  reviewing: 'info',
  validating: 'info',
  waiting: 'neutral',
  awaiting_approval: 'warning',
  deploying: 'info',
  failure: 'danger',
  recovered: 'success',
};

export const SOURCE_LABEL: Record<AgentSource, string> = {
  live: 'Live',
  recorded: 'Recorded run',
  illustration: 'Illustration',
  idle: 'Nothing running',
};

export function cue(phase: AgentPhase, source: AgentSource, label: string): AgentCue {
  return { phase, state: PHASE_STATE[phase], source, tone: PHASE_TONE[phase], label };
}

/** The resting cue: shown whenever there is nothing live to show. */
export const QUIET: AgentCue = cue('quiet', 'idle', 'Nothing running');

/** An illustration of a phase, for teaching pages such as the landing page. */
export const illustrate = (phase: AgentPhase, label: string) => cue(phase, 'illustration', label);

const shortId = (id: string) => id.slice(0, 8);

/** A job as the platform reports it now. */
export function cueForJob(job: Pick<Job, 'id' | 'kind' | 'state' | 'result'>): AgentCue {
  const what = job.kind === 'target.release' ? 'Deployment' : 'Validation';
  const id = shortId(job.id);
  const byState: Record<JobState, AgentCue> = {
    queued: cue('waiting', 'live', `${what} ${id} is waiting for a worker`),
    running: cue(job.kind === 'target.release' ? 'deploying' : 'validating', 'live', `${what} ${id} is running`),
    succeeded:
      job.result === 'failed'
        ? cue('failure', 'live', `Validation ${id} stopped at a gate`)
        : job.result === 'not_validated'
          ? cue('waiting', 'live', `Validation ${id} could not validate the patch`)
          : cue('healthy', 'live', `${what} ${id} finished`),
    dead: cue('failure', 'live', `${what} ${id} failed`),
    cancelled: cue('quiet', 'live', `${what} ${id} was cancelled`),
  };
  return byState[job.state];
}

/** A release as the platform reports it now. Unknown states rest: nothing is guessed. */
export function cueForRelease(release: Pick<Release, 'id' | 'state'>): AgentCue {
  const id = shortId(release.id);
  switch (release.state) {
    case 'awaiting_approval':
      return cue('awaiting_approval', 'live', `Release ${id} is waiting for a reviewer`);
    case 'queued':
      return cue('waiting', 'live', `Release ${id} is queued`);
    case 'running':
      return cue('deploying', 'live', `Release ${id} is deploying`);
    case 'promoted':
      return cue('recovered', 'live', `Release ${id} was promoted`);
    case 'rolled_back':
      return cue('failure', 'live', `Release ${id} was rolled back`);
    case 'rejected':
      return cue('failure', 'live', `Release ${id} was rejected`);
    case 'unverified':
      return cue('failure', 'live', `Release ${id} could not be verified`);
    case 'aborted':
      return cue('quiet', 'live', `Release ${id} was aborted`);
    default:
      return cue('quiet', 'live', `Release ${id}: ${release.state}`);
  }
}

/**
 * One validation step (validationSteps in the operations model). A step is
 * shown as passed only once the server says so: "active" is running, never
 * success.
 */
export function cueForStep(name: string, state: StepState): AgentCue {
  switch (state) {
    case 'active':
      return cue('validating', 'live', `${name}: running`);
    case 'done':
      return cue('healthy', 'live', `${name}: passed`);
    case 'failed':
      return cue('failure', 'live', `${name}: failed`);
    case 'skipped':
      return cue('quiet', 'live', `${name}: skipped`);
    default:
      return cue('waiting', 'live', `${name}: waiting`);
  }
}

const ACTIVE_RELEASE = ['running', 'queued', 'awaiting_approval'];

/**
 * Everything at once: the selected job or release if there is one, otherwise
 * the most pressing live activity, otherwise rest. Finished work is history,
 * not activity, so it never sets the overall state.
 */
export function overallCue(
  jobs: ReadonlyArray<Pick<Job, 'id' | 'kind' | 'state' | 'result'>>,
  releases: ReadonlyArray<Pick<Release, 'id' | 'state'>>,
  selected?: { job?: Pick<Job, 'id' | 'kind' | 'state' | 'result'>; release?: Pick<Release, 'id' | 'state'> },
): AgentCue {
  if (selected?.release) return cueForRelease(selected.release);
  if (selected?.job) return cueForJob(selected.job);
  const deploying = releases.find((r) => r.state === 'running');
  if (deploying) return cueForRelease(deploying);
  const running = jobs.find((j) => j.state === 'running');
  if (running) return withCount(cueForJob(running), jobs.filter((j) => j.state === 'running').length);
  const waiting = releases.find((r) => ACTIVE_RELEASE.includes(r.state));
  if (waiting) return cueForRelease(waiting);
  const queued = jobs.find((j) => j.state === 'queued');
  if (queued) return cueForJob(queued);
  return QUIET;
}

function withCount(c: AgentCue, n: number): AgentCue {
  return n > 1 ? { ...c, label: `${c.label} (${n} jobs running)` } : c;
}

/** The recorded pipeline stages (lib/stages.ts ids), for evidence pages. */
export const STAGE_PHASE: Record<string, AgentPhase> = {
  detection: 'detecting',
  incident_evidence: 'detecting',
  diagnosis: 'diagnosing',
  candidate_generation: 'drafting',
  validation: 'validating',
  decision: 'reviewing',
  approval: 'awaiting_approval',
  deployment: 'deploying',
  recovery: 'recovered',
  evidence: 'inspecting',
};

export function cueForStage(stageId: string, label: string): AgentCue {
  return cue(STAGE_PHASE[stageId] ?? 'quiet', 'recorded', label);
}
