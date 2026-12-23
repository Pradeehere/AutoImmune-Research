// What the particle figure in every page header of the operations console shows: the live state of the workspace, or of
// the job or release a page is about. It reads the same lists the overview always read (running jobs, queued jobs, the
// newest releases), once for the whole console, and the overview and the release lists share them.
import React, { createContext, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { AgentAnchor, CAST, SOURCE_LABEL, TONE_DOT, cue, cueForJob, cueForStep, overallCue, type AgentCue } from '../../components/agent';
import { ErrorBoundary } from '../../components/common/ErrorBoundary';
import { useResource, type Resource } from './client';
import type { Job, JobDetail, Page, Release, Step } from './model';

export const NEWEST_RELEASES = 100;
export const RELEASES_PATH = `/v1/releases?limit=${NEWEST_RELEASES}`;
export const RUNNING_PATH = '/v1/jobs?state=running&limit=10';
export const QUEUED_PATH = '/v1/jobs?state=queued&limit=10';

interface Live {
  releases: Resource<Release[]>;
  running: Resource<Page<Job>>;
  queued: Resource<Page<Job>>;
  /** The job or release the open page is about, as the platform reports it. */
  focus?: AgentCue;
  setFocus: (focus: AgentCue | undefined) => void;
}
const LiveContext = createContext<Live | null>(null);

/** Inside the signed-in console: loads the live lists once, for the header figure and the pages that show them. */
export const LiveProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const releases = useResource<Release[]>(RELEASES_PATH, ['release']);
  const running = useResource<Page<Job>>(RUNNING_PATH, ['job']);
  const queued = useResource<Page<Job>>(QUEUED_PATH, ['job']);
  const [focus, setFocus] = useState<AgentCue>();
  const value = useMemo(() => ({ releases, running, queued, focus, setFocus }), [releases, running, queued, focus]);
  return <LiveContext.Provider value={value}>{children}</LiveContext.Provider>;
};

/** The newest releases: the console's shared list, or (outside the console, in tests) a request of its own. */
export function useReleaseList(): Resource<Release[]> {
  const live = useContext(LiveContext);
  const own = useResource<Release[]>(live ? null : RELEASES_PATH, ['release']);
  return live?.releases ?? own;
}
/** Running and queued jobs, shared the same way. */
export function useActiveJobLists(): { running: Resource<Page<Job>>; queued: Resource<Page<Job>> } {
  const live = useContext(LiveContext);
  const running = useResource<Page<Job>>(live ? null : RUNNING_PATH, ['job']);
  const queued = useResource<Page<Job>>(live ? null : QUEUED_PATH, ['job']);
  return live ? { running: live.running, queued: live.queued } : { running, queued };
}

const itemsOf = (page: unknown): Job[] | undefined => {
  const items = (page as Page<Job> | undefined)?.items;
  return Array.isArray(items) ? items : undefined;
};

/**
 * The workspace as a cue. Only when all three lists were read can it say that nothing runs; until then, or when one
 * could not be read, the figure rests and says so. Nothing is guessed.
 */
export function workspaceCue(running: unknown, queued: unknown, releases: unknown, failed: boolean): AgentCue {
  const r = itemsOf(running);
  const q = itemsOf(queued);
  if (r && q && Array.isArray(releases)) return overallCue([...r, ...q], releases as Release[]);
  return cue('quiet', 'live', failed ? 'The live state could not be read' : 'Reading the live state');
}

/** A job page: the gate that is running now, while the job runs; otherwise the job itself. */
export function jobCue(job: Pick<JobDetail, 'id' | 'kind' | 'state' | 'result'>, steps: Step[] | null): AgentCue {
  const gates = steps ? steps.slice(2, -1) : [];
  const gate = job.state === 'running' ? gates.find((step) => step.state === 'active') : undefined;
  // The baseline step is named for what it must show ("Fault reproduced ..."); while it runs, that is not yet known.
  return gate ? cueForStep(gate === gates[0] ? 'Baseline test on the unpatched source' : gate.name, 'active') : cueForJob(job);
}

/** Says which job or release the open page is about, for as long as it is open. Renders nothing. */
export const FocusCue: React.FC<{ cue: AgentCue }> = ({ cue: shown }) => {
  const setFocus = useContext(LiveContext)?.setFocus;
  const latest = useRef(shown);
  latest.current = shown;
  const key = `${shown.phase}|${shown.state}|${shown.source}|${shown.tone}|${shown.label}`;
  useEffect(() => { setFocus?.(latest.current); }, [setFocus, key]);
  useEffect(() => () => setFocus?.(undefined), [setFocus]);
  return null;
};

/** The current cue of the header figure; null outside the console. */
export function useHeaderCue(): { cue: AgentCue; about: 'record' | 'workspace' } | null {
  const live = useContext(LiveContext);
  if (!live) return null;
  if (live.focus) return { cue: live.focus, about: 'record' };
  const { running, queued, releases } = live;
  const failed = [running, queued, releases].some((list) => list.error && list.data === undefined);
  return { cue: workspaceCue(running.data, queued.data, releases.data, failed), about: 'workspace' };
}

/** The words beside the figure: where its state comes from, and what it is. They are the figure's caption. */
export const CueCaption: React.FC<{ cue: AgentCue; className?: string }> = ({ cue: shown, className = '' }) => (
  <span className={`flex min-w-0 flex-col gap-1 ${className}`} data-agent-source={shown.source}>
    <span className="flex items-center gap-2 font-mono text-[11px] uppercase tracking-[0.14em] text-text-3">
      <span aria-hidden="true" className={`h-1.5 w-1.5 flex-shrink-0 rounded-full ${TONE_DOT[shown.tone]} ${
        shown.source === 'live' && shown.tone === 'info' ? 'animate-pulse motion-reduce:animate-none' : ''}`} />
      {SOURCE_LABEL[shown.source]}
    </span>
    {shown.label && shown.label !== SOURCE_LABEL[shown.source] && <span className="break-words text-sm leading-snug text-text-2">{shown.label}</span>}
  </span>
);

/** The compact figure of a page header, with its caption beside it. */
export const HeaderFigure: React.FC = () => {
  const shown = useHeaderCue();
  if (!shown) return null;
  return (
    <ErrorBoundary label="The figure" fallback={() => null}>
      <div data-header-figure="" className="flex min-w-0 items-center gap-3 sm:max-w-[20rem]">
        {/* The caption sits right beside the figure, so the anchor's own is off. */}
        <AgentAnchor person={CAST.operations} cue={shown.cue} caption={false} priority={1} fill={0.92} className="relative h-16 w-16 flex-shrink-0 sm:h-20 sm:w-20" />
        <span className="flex min-w-0 flex-col gap-1">
          <span className="eyebrow">{shown.about === 'record' ? 'This record' : 'Workspace'}</span>
          <CueCaption cue={shown.cue} />
        </span>
      </div>
    </ErrorBoundary>
  );
};
