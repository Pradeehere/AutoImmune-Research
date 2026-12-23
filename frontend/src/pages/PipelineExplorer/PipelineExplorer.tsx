import React, { useEffect, useMemo, useRef } from 'react';
import { RunRecord, CandidateRecord, TimelineStage } from '../../types/evidence';
import { StatusBadge } from '../../components/common/StatusBadge';
import { DiffViewer } from '../../components/common/DiffViewer';
import { GateTable } from '../../components/common/GateTable';
import { DetailMessage, DetailState, ListRow, MasterDetail, OutsideFilters } from '../../components/common/MasterDetail';
import { NamedOption } from '../../components/common/NamedOption';
import { useRunDetail } from '../../lib/data';
import { useQuery } from '../../lib/router';
import { Search, Filter, RotateCcw, Check, X, AlertTriangle, Minus, FileCode, HelpCircle, ArrowRight } from 'lucide-react';
import {
  RUN_MODE_FILTERS,
  UNKNOWN,
  deployState,
  faultName,
  runFaultName,
  filterRuns,
  fmtSecs,
  gatesPassed,
  isObj,
  runMode,
  runModeLabel,
  runOutcome,
  runOutcomeIsDerived,
  runOutcomeOptions,
  GATES,
  stageStatusKind,
  str,
  toNum,
  type CandidateRef,
  type RunMode,
  type StageStatusKind,
} from '../../lib/evidence';
import { WideTable } from '../../components/common/WideTable';
import { AgentAnchor, CAST, cue, cueForStage, type AgentCue } from '../../components/agent';
import { RecordedChip } from '../../components/research/ResearchFrame';

interface PipelineExplorerProps {
  runs: RunRecord[];
  initialRunId?: string | null;
  /** Stage to open first: a snapshot stage id (detection, ..., validation, decision, approval, deployment, recovery, evidence). */
  initialStageId?: string;
  onSelectCandidate?: (ref: CandidateRef) => void;
}

// Format timestamp safely, ensuring "Invalid Date" never occurs
function formatTimestamp(ts?: string | null): string {
  if (!ts) return 'Time unavailable';
  try {
    const d = new Date(ts);
    if (isNaN(d.getTime())) return 'Time unavailable';
    return d.toISOString().replace('T', ' ').slice(0, 19) + ' UTC';
  } catch {
    return 'Time unavailable';
  }
}

// Format short date for run list row
function formatRunDate(ts?: string | null): string {
  if (!ts) return 'Time unavailable';
  try {
    const d = new Date(ts);
    if (isNaN(d.getTime())) return 'Time unavailable';
    return d.toISOString().slice(0, 10) + ' ' + d.toISOString().slice(11, 16) + ' UTC';
  } catch {
    return 'Time unavailable';
  }
}

// Truncate ID in middle so prefix and distinguishing suffix remain visible
function truncateMiddle(str: string, maxLen: number = 24): string {
  if (!str || str.length <= maxLen) return str;
  const charsToShow = maxLen - 3;
  const frontChars = Math.ceil(charsToShow / 2);
  const backChars = Math.floor(charsToShow / 2);
  return str.slice(0, frontChars) + '...' + str.slice(str.length - backChars);
}

/** The exporter's stage ids; older panel ids are accepted as aliases. */
const STAGE_ALIASES: Record<string, string> = {
  validation_gates: 'validation',
  decision_engine: 'decision',
  human_approval: 'approval',
  health_window: 'recovery',
  provenance_record: 'evidence',
};
const stageKind = (id: string) => STAGE_ALIASES[id] ?? id;

/** Shown when a run has no timeline: every stage reads "unknown", never "pass". */
const UNRECORDED_STAGES: TimelineStage[] = [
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
].map(([id, name]) => ({ id, name, status: 'unknown', details: 'Not recorded in the snapshot' }));

const readFilters = (query: URLSearchParams) => ({
  fault: query.get('fault') ?? 'ALL', mode: query.get('mode') ?? 'ALL', outcome: query.get('outcome') ?? 'ALL', q: query.get('q') ?? '', sort: query.get('sort') ?? '',
});
const NO_FILTERS = { fault: null, mode: null, outcome: null, q: null, sort: null };

const NR = 'not recorded';

/** The deploy and rollback records of one candidate (schema 2 per candidate; schema 1 per run, matched by name). */
function deploymentOf(run: RunRecord, c: CandidateRecord | undefined): { deploy: Record<string, any> | null; rollback: Record<string, any> | null } {
  if (!c) return { deploy: null, rollback: null };
  if (Array.isArray(run.deployments)) {
    const d = run.deployments.find((x) => x?.candidate_id === c.candidate_id);
    return { deploy: isObj(d?.deploy) ? d!.deploy : null, rollback: isObj(d?.rollback) ? d!.rollback : null };
  }
  const da = isObj(run.deploy_artifact) ? run.deploy_artifact : null;
  const mine = da && str(da.run_id)?.endsWith(`-${c.candidate_id}`) ? da : null;
  const rb = isObj(run.rollback_artifact) && mine && c.rolled_back === true ? run.rollback_artifact : null;
  return { deploy: mine, rollback: rb };
}

export const PipelineExplorer: React.FC<PipelineExplorerProps> = ({ runs, initialRunId, initialStageId, onSelectCandidate }) => {
  const allRuns = useMemo(() => (Array.isArray(runs) ? runs : []), [runs]);

  // Filters, order, selection and stage are the page's address: a link or a reload shows the same view.
  const [query, setQuery] = useQuery();
  const { fault: faultFilter, mode: modeFilter, outcome: outcomeFilter, q: searchQuery, sort } = readFilters(query);
  const outcomeOptions = useMemo(() => runOutcomeOptions(allRuns), [allRuns]);
  const filteredRuns = useMemo(() => filterRuns(allRuns, readFilters(query)), [allRuns, query]);

  // The address names the open run. Without a name the page opens the featured run, or the first run the filters leave.
  const namedRunId = query.get('run');
  const namedRun = namedRunId ? allRuns.find((r) => r.run_id === namedRunId) : undefined;
  const summaryRun = namedRunId ? namedRun : filteredRuns.find((r) => r.run_id === initialRunId) ?? filteredRuns[0];
  const detail = useRunDetail(summaryRun);
  const currentRun = detail.run;
  const ready = detail.state === 'ready';
  /** A filter that excludes the open run closes it, so the list and the record beside it agree. */
  const changeFilters = (change: Record<string, string | null>) => {
    const next = new URLSearchParams(query);
    for (const [key, value] of Object.entries(change)) if (value) next.set(key, value); else next.delete(key);
    const keepsRun = filterRuns(allRuns, readFilters(next)).some((r) => r.run_id === namedRunId);
    setQuery(keepsRun ? change : { ...change, run: null, candidate: null, stage: null });
  };

  const candidates = Array.isArray(currentRun?.candidates) ? currentRun!.candidates : [];
  const namedCandidate = query.get('candidate');
  const selectedCandIdx = Math.max(0, candidates.findIndex((c) => c.candidate_id === namedCandidate));
  const currentCandidate: CandidateRecord | undefined = candidates[selectedCandIdx];
  const selectCandidate = (index: number) => setQuery({ run: currentRun?.run_id, candidate: candidates[index]?.candidate_id });

  const stages: TimelineStage[] =
    Array.isArray(currentRun?.timeline_stages) && currentRun!.timeline_stages.length > 0 ? currentRun!.timeline_stages : UNRECORDED_STAGES;
  const requestedStage = query.get('stage') ?? initialStageId;
  const activeStageIdx = Math.max(0, requestedStage ? stages.findIndex((x) => stageKind(x.id) === stageKind(requestedStage)) : 0);
  const stageNav = useRef<HTMLElement>(null);
  useEffect(() => {                                    // the stages are one scrolling row below xl: the active one stays in view
    const nav = stageNav.current;
    const active = nav?.querySelector<HTMLElement>('[aria-current="step"]');
    if (nav && active) nav.scrollLeft = active.offsetLeft - (nav.clientWidth - active.offsetWidth) / 2;
  }, [activeStageIdx, ready]);

  // Distinct faults for filter dropdown
  const distinctFaults = useMemo(() => {
    const set = new Set<string>();
    allRuns.forEach((r) => {
      if (r.fault_id) set.add(r.fault_id);
    });
    return Array.from(set).sort();
  }, [allRuns]);

  if (allRuns.length === 0) {
    return <div className="flex-1 px-8 py-12 text-sm text-text-3">No runs in this snapshot.</div>;
  }

  const toolbar = (
    <div className="flex flex-wrap items-center gap-2 sm:gap-3">
      <div className="hidden items-center gap-1.5 font-medium text-text-2 sm:flex">
        <Filter size={15} strokeWidth={1.75} aria-hidden="true" />
        <span>Filter runs:</span>
      </div>
      <label className="sr-only" htmlFor="fault-select">Filter by Fault</label>
      <select id="fault-select" value={faultFilter} onChange={(e) => changeFilters({ fault: e.target.value === 'ALL' ? null : e.target.value })}
        className="h-11 min-w-0 flex-1 basis-[calc(50%-4px)] rounded border border-line-strong bg-page px-2 text-sm text-text sm:basis-44 sm:px-3 lg:h-9 lg:flex-none lg:basis-auto">
        <option value="ALL">All Faults</option>
        <NamedOption value={faultFilter} known={['ALL', ...distinctFaults]} />
        {distinctFaults.map((f) => <option key={f} value={f}>{f}</option>)}
      </select>
      <label className="sr-only" htmlFor="mode-select">Filter by who wrote the patches</label>
      <select id="mode-select" value={modeFilter} onChange={(e) => changeFilters({ mode: e.target.value === 'ALL' ? null : e.target.value })}
        className="h-11 min-w-0 flex-1 basis-[calc(50%-4px)] rounded border border-line-strong bg-page px-2 text-sm text-text sm:basis-44 sm:px-3 lg:h-9 lg:flex-none lg:basis-auto">
        <option value="ALL">All Modes</option>
        <NamedOption value={modeFilter} known={['ALL', ...RUN_MODE_FILTERS.map((m) => m.value)]} />
        {RUN_MODE_FILTERS.map((m) => ({ ...m, count: allRuns.filter(m.matches).length })).filter((m) => m.count > 0 || m.value === modeFilter)
          .map((m) => <option key={m.value} value={m.value}>{`${m.label} (${m.count})`}</option>)}
      </select>
      <label className="sr-only" htmlFor="outcome-select">Filter by recorded outcome</label>
      <select id="outcome-select" value={outcomeFilter} onChange={(e) => changeFilters({ outcome: e.target.value === 'ALL' ? null : e.target.value })}
        className="h-11 min-w-0 flex-1 basis-[calc(50%-4px)] rounded border border-line-strong bg-page px-2 text-sm text-text sm:basis-44 sm:px-3 lg:h-9 lg:flex-none lg:basis-auto lg:max-w-[260px]">
        <option value="ALL">All Outcomes</option>
        <NamedOption value={outcomeFilter} known={['ALL', ...outcomeOptions.map((o) => o.value)]} />
        {outcomeOptions.map((o) => <option key={o.value} value={o.value}>{`${o.value} (${o.count})`}</option>)}
      </select>
      <label className="sr-only" htmlFor="sort-select">Order of the runs</label>
      <select id="sort-select" value={sort === 'newest' ? '' : sort} onChange={(e) => changeFilters({ sort: e.target.value || null })}
        className="h-11 min-w-0 flex-1 basis-[calc(50%-4px)] rounded border border-line-strong bg-page px-2 text-sm text-text sm:basis-44 sm:px-3 lg:h-9 lg:flex-none lg:basis-auto">
        <option value="">Newest first</option>
        <option value="oldest">Oldest first</option>
        <option value="fault">By fault</option>
        <option value="snapshot">Snapshot order</option>
      </select>
      <div className="relative w-full sm:w-56">
        <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-text-3" aria-hidden="true" />
        <input type="search" aria-label="Search run ID or model" placeholder="Search run ID or model" value={searchQuery}
          onChange={(e) => changeFilters({ q: e.target.value || null })}
          className="h-11 w-full rounded border border-line-strong bg-page pl-8 pr-3 text-sm text-text lg:h-9" />
      </div>
      <span className="text-text-3 tabular-nums" role="status">{filteredRuns.length} of {allRuns.length} runs</span>
      {(faultFilter !== 'ALL' || modeFilter !== 'ALL' || outcomeFilter !== 'ALL' || searchQuery || sort) && (
        <button type="button" onClick={() => setQuery(NO_FILTERS)}
          className="flex h-11 items-center gap-1.5 rounded border border-line bg-page px-3 text-text-2 hover:bg-surface-2 hover:text-text lg:h-9">
          <RotateCcw size={14} strokeWidth={1.75} aria-hidden="true" /> Clear filters
        </button>
      )}
    </div>
  );

  const list = filteredRuns.length === 0 ? (
    <p className="p-6 text-center text-sm text-text-3">No runs match the selected filters.</p>
  ) : (
    <ul role="list" className="divide-y divide-line">
      {filteredRuns.map((r) => {
        const faultDisplay = runFaultName(r) ?? (r.fault_id ? faultName(allRuns, r.fault_id) : 'No fault recorded');
        return (
          <ListRow key={r.run_id} rowKey={r.run_id} selected={r.run_id === summaryRun?.run_id}
            onOpen={() => setQuery({ run: r.run_id, candidate: null, stage: null }, r.run_id !== query.get('run'))}>
            <span className="break-words font-semibold text-text">{faultDisplay} · {runOutcome(r)}</span>
            <span className="flex flex-wrap items-center gap-2 text-text-3">
              <span>{formatRunDate(r.started_at)} · {runModeLabel(r)}</span>
              {r.is_excluded && <span className="text-xs font-semibold text-warning-ink">Excluded run</span>}
            </span>
            <code className="text-text-3" title={r.run_id}>{truncateMiddle(r.run_id, 24)}</code>
          </ListRow>
        );
      })}
    </ul>
  );

  const frame = {
    title: 'Pipeline Explorer', toolbar, list, listLabel: 'Runs list', detailOpen: query.has('run'), backLabel: 'All runs', detailKey: summaryRun?.run_id ?? '',
    onBack: () => setQuery({ run: null, candidate: null, stage: null }),
    listHeading: <><span>Historical Runs</span><span className="font-normal text-text-3">recorded evidence</span></>,
  };
  if (!currentRun || !summaryRun) {
    return (
      <MasterDetail {...frame} detail={namedRunId ? (
        <DetailMessage heading="Run Not Found" action="Show all runs" onAction={() => setQuery({ ...NO_FILTERS, run: null, candidate: null, stage: null })}>
          <p>No run with this ID is in the snapshot: <code className="break-all">{namedRunId}</code></p>
          <p className="mt-1">The address may be mistyped, or the run may be newer than the published snapshot.</p>
        </DetailMessage>
      ) : (
        <DetailMessage heading="No Matching Run" action="Clear filters" onAction={() => setQuery(NO_FILTERS)}>
          None of the {allRuns.length} recorded runs matches the selected filters.
        </DetailMessage>
      )} />
    );
  }

  const activeStage = stages[activeStageIdx] || stages[0];
  const activeKind = stageKind(activeStage?.id ?? '');
  const activeStageKind = stageStatusKind(activeStage?.status);
  const activeStageRaw = str(activeStage?.status) ?? (activeStage?.status == null ? null : String(activeStage.status));
  const outcomeText = runOutcome(currentRun);
  const faultLabel = runFaultName(currentRun) ?? (currentRun.fault_id ? faultName(allRuns, currentRun.fault_id) : 'No fault recorded');
  const mode: RunMode = runMode(currentRun);
  const riskTierText = currentCandidate?.decision?.tier ? String(currentCandidate.decision.tier).toUpperCase() : 'NOT RECORDED';
  const decision = currentCandidate?.decision?.decision ?? null;
  const decisionText = decision ?? (currentCandidate ? 'No decision recorded' : 'No candidate');
  const gatesPassedCount = currentCandidate ? gatesPassed(currentCandidate) : 'No candidate';
  const dep = deploymentOf(currentRun, currentCandidate);
  const deployText = currentCandidate ? deployState(currentCandidate) : 'No candidate';

  const recoveryTimeText = (() => {
    if (!currentCandidate) return 'No candidate';
    const sec = toNum(currentCandidate.recovery_s) ?? toNum(dep.rollback?.seconds_breach_to_healthy);
    if (sec != null) return fmtSecs(sec);
    if (currentCandidate.rolled_back === true) return ready ? NR : 'loading';
    if (currentCandidate.rolled_back === false) return 'no rollback';
    return UNKNOWN;
  })();

  const modelText =
    str(currentRun.model) ?? (mode === 'rule' ? 'none (rule diagnosis, hand-built patches)' : NR);
  const targetFilePath = currentCandidate?.files_touched?.[0] ?? null;
  const incident = currentRun.incident && typeof currentRun.incident === 'object' ? currentRun.incident : null;
  const diagnosis = currentRun.diagnosis && typeof currentRun.diagnosis === 'object' ? currentRun.diagnosis : null;
  const runSeconds = secondsBetween(currentRun.started_at, currentRun.ended_at);
  const durations = stageDurations(currentCandidate, dep.deploy);
  const activeDuration = durations[activeKind];
  const figure = stageCue(activeKind, activeStageIdx + 1, activeStageKind, activeStageRaw);

  return (
    <MasterDetail {...frame}
      detail={(
        <div className="flex flex-col">
          {!filteredRuns.includes(summaryRun) && <OutsideFilters what="run" onClear={() => setQuery(NO_FILTERS)} />}
          {/* Header: the record named, and the figure following the open stage */}
          <div className="relative isolate px-4 pb-2 pt-4 sm:px-8 sm:pt-6">
            <div aria-hidden="true" className="grid-lines pointer-events-none absolute inset-0 -z-10 opacity-50" />
            <div className="flex items-start gap-6">
              <div className="min-w-0 flex-1">
                <div className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-2">
                  <span className="eyebrow">Recorded run · execution timeline</span>
                  <RecordedChip>Historical · not live</RecordedChip>
                </div>
                <h1 className="text-[22px] font-semibold leading-tight tracking-tight text-text sm:text-[28px]">
                  {faultLabel}, {outcomeText}
                </h1>
                <div className="mt-2 flex flex-wrap items-center gap-x-6 gap-y-2 text-sm text-text-3">
                  <span>Run ID: <code className="break-all font-mono text-[13px] text-text">{currentRun.run_id}</code></span>
                  <span>Mode: <strong className="font-medium text-text-2">{runModeLabel(currentRun)}</strong></span>
                  <span>Model: <code className="font-mono text-[13px] text-text-2">{modelText}</code></span>
                  <span>Started: <span className="font-mono text-[13px] tabular-nums text-text-2">{formatTimestamp(currentRun.started_at)}</span></span>
                  {runSeconds != null && <span>Run time: <span className="font-mono text-[13px] tabular-nums text-text-2">{fmtDuration(runSeconds)}</span></span>}
                </div>
                {candidates.length === 0 && str(currentRun.outcome_detail) && (
                  <p className="mt-2 text-sm text-text-2">
                    How it ended, as recorded: <code className="text-text">{currentRun.outcome_detail}</code>
                    {/\bstep \d/.test(currentRun.outcome_detail ?? '') && '. The step number is the one of the pipeline’s own log, not a stage below.'}
                  </p>
                )}
                {namedCandidate && candidates.length > 0 && !candidates.some((c) => c.candidate_id === namedCandidate) && (
                  <p role="status" className="mt-2 text-sm text-warning-ink">
                    This run has no candidate <code className="break-all">{namedCandidate}</code>. Candidate #1 is shown.
                  </p>
                )}
                {runOutcomeIsDerived(currentRun) && (
                  <p className="mt-2 text-sm text-text-3">
                    Outcome derived from this run's candidate rows and deploy records. The outcome label stored in this snapshot is
                    not shown, because it marked runs that deployed nothing as applied.
                  </p>
                )}
                {currentRun.is_excluded && (
                  <div className="mt-3 flex items-start gap-2 rounded-lg border border-warning-line/50 bg-warning-tint/30 p-3 text-sm">
                    <AlertTriangle size={16} className="mt-0.5 flex-shrink-0 text-warning-ink" aria-hidden="true" />
                    <span className="text-text-2">
                      <strong className="text-warning-ink">Excluded run:</strong> not counted in the analysis.{' '}
                      {currentRun.exclusion_reason ?? 'No reason recorded.'}
                    </span>
                  </div>
                )}
              </div>
              <div className="hidden w-[260px] flex-shrink-0 sm:block">
                <AgentAnchor person={CAST.explorer} cue={figure} className="relative h-[160px] w-full" />
              </div>
            </div>
          </div>

          {/* Key Figures Strip */}
          <section className="my-4 px-4 sm:px-8" aria-label="Key Run Metrics">
            <div className="panel overflow-hidden">
              <div className="grid grid-cols-2 gap-px bg-line md:grid-cols-3 2xl:grid-cols-6">
                <Cell label="Candidate Deployment" tone={deployText === 'rolled back' ? 'danger' : deployText === 'promoted' ? 'success' : undefined}>{deployText}</Cell>
                <Cell label="Fault Injected">{currentRun.fault_id || 'None recorded'}</Cell>
                <Cell label="Risk Tier" tone={riskTierText === 'HIGH' ? 'danger' : riskTierText === 'MEDIUM' ? 'warning' : riskTierText === 'LOW' ? 'success' : undefined}>{riskTierText}</Cell>
                <Cell label="Gates Passed">{gatesPassedCount}</Cell>
                <Cell label="Engine Decision" tone={decision === 'REJECT' ? 'danger' : decision === 'ESCALATE' ? 'warning' : decision === 'AUTO_APPLY' ? 'success' : undefined}>{decisionText}</Cell>
                <Cell label="Rollback Recovery">{recoveryTimeText}</Cell>
              </div>
            </div>
          </section>

          {!ready && detail.state !== 'ready' ? <DetailState state={detail.state} error={detail.error} retry={detail.retry} /> : (
          <div className="grid grid-cols-1 items-start gap-6 px-4 py-4 sm:px-8 xl:grid-cols-[264px_minmax(0,1fr)]">
            {/* The timeline of the run: one step per stage, its recorded status, and a duration where one is recorded */}
            <div className="flex min-w-0 flex-col gap-3">
              <div className="flex items-center justify-between border-b border-line pb-2">
                <span className="eyebrow">Pipeline Stages ({stages.length})</span>
                <span className="font-mono text-[12px] tabular-nums text-text-3">
                  Stage {activeStageIdx + 1} of {stages.length}
                </span>
              </div>

              <nav ref={stageNav} className="relative flex gap-1.5 overflow-x-auto pb-2 xl:flex-col xl:gap-0 xl:overflow-visible xl:pb-0" aria-label="Pipeline stages">
                {/* The rail the steps hang on (wide screens) */}
                <span aria-hidden="true" className="pointer-events-none absolute bottom-6 left-[21px] top-6 hidden w-px bg-line xl:block" />
                {stages.map((stage, idx) => {
                  const isActive = activeStageIdx === idx;
                  // Only the recorded value "pass" gets the pass icon. A missing, "unknown" or unrecognised
                  // status is unknown: neutral icon, and the raw value in words under the name when there is one.
                  const kind = stageStatusKind(stage.status);
                  const rawStatus = str(stage.status) ?? (stage.status == null ? null : String(stage.status));
                  const unrecognised = kind === 'unknown' && rawStatus != null && rawStatus !== 'unknown' ? rawStatus : null;
                  const look = STAGE_LOOK[kind];
                  const Icon = look.icon;
                  const word = kind === 'skipped' && rawStatus === 'not_run' ? 'Not run' : look.word;
                  const time = durations[stageKind(stage.id)];

                  return (
                    <button
                      key={`${stage.id}-${idx}`}
                      type="button"
                      onClick={() => setQuery({ run: currentRun.run_id, stage: stage.id })}
                      className={`relative flex min-h-11 w-56 flex-shrink-0 flex-col justify-center gap-0.5 rounded-lg border px-2.5 py-2 text-left text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus xl:w-full xl:flex-shrink ${
                        isActive ? 'border-line-strong bg-selected text-text' : 'border-transparent text-text-2 hover:bg-surface-2'}`}
                      aria-current={isActive ? 'step' : undefined}
                      data-stage-status={kind}
                    >
                      <span className="flex w-full items-start gap-2.5">
                        <span aria-hidden="true" className={`relative z-[1] mt-px flex h-[22px] w-[22px] flex-shrink-0 items-center justify-center rounded-full border bg-page ${look.dot}`}>
                          <Icon size={12} strokeWidth={2.75} aria-hidden="true" />
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="flex items-baseline gap-2">
                            <span className="font-mono text-[11px] tabular-nums text-text-3">{String(idx + 1).padStart(2, '0')}</span>
                            <span className={`min-w-0 text-sm ${isActive ? 'font-semibold' : ''}`}>{stage.name}</span>
                          </span>
                          <span className="flex items-center justify-between gap-2">
                            <span className={`text-[12px] font-medium ${isActive && kind === 'pass' ? 'text-text' : look.ink}`}>{word}</span>
                            {time && <span className="font-mono text-[11px] tabular-nums text-text-3" title={time.what}>{time.text}</span>}
                          </span>
                        </span>
                      </span>
                      {/* The raw value of a status this console does not know, on its own line so it is not cut off */}
                      {unrecognised && (
                        <span className="w-full break-all pl-8 text-xs font-normal text-text-3">
                          status value: <code>{unrecognised}</code>
                        </span>
                      )}
                    </button>
                  );
                })}
              </nav>
            </div>

            <div className="flex min-w-0 flex-col gap-8">
            {/* Stage evidence */}
            <section className="panel flex min-w-0 flex-col gap-6 p-4 sm:p-5" aria-labelledby="stage-heading">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line pb-3">
                <div className="min-w-0">
                  <span className="eyebrow">
                    Stage {activeStageIdx + 1} of {stages.length}
                  </span>
                  <h2 id="stage-heading" className="mt-1 text-[20px] font-semibold tracking-tight text-text">{activeStage?.name}: Evidence &amp; Execution State</h2>
                  {activeDuration && (
                    <p className="mt-1 text-sm text-text-3">{activeDuration.what}: <span className="font-mono tabular-nums text-text-2">{activeDuration.text}</span></p>
                  )}
                </div>
                {/* An unrecognised status is shown as unknown; its raw value follows in the stage record line. */}
                <StatusBadge status={activeStageKind === 'unknown' ? 'unknown' : activeStage?.status} />
              </div>
              {activeStageKind === 'unknown' && activeStageRaw && activeStageRaw !== 'unknown' && (
                <p className="-mt-3 text-sm text-text-3">
                  Recorded status value: <code>{activeStageRaw}</code> (not a status this console knows, so it is shown as unknown)
                </p>
              )}
              {activeStage?.details && <p className="-mt-3 text-sm text-text-3">Stage record: {activeStage.details}</p>}

              {activeKind === 'detection' && (
                <div className="flex flex-col gap-6">
                  <div>
                    <h3 className={H3}>Incident Telemetry</h3>
                    {!incident && <p className="mb-2 text-sm text-text-3">No incident record is stored for this run.</p>}
                    <dl className={DL}>
                      <div>
                        <dt className={DT}>Fault Identifier</dt>
                        <dd className={DD}>
                          <code>{incident?.fault_id || currentRun.fault_id || NR}</code>
                        </dd>
                      </div>
                      <div>
                        <dt className={DT}>Detection Rule</dt>
                        <dd className={DD}>
                          <code>{incident?.rule || NR}</code>
                        </dd>
                      </div>
                      <div>
                        <dt className={DT}>Failing Endpoint</dt>
                        <dd className={DD}>
                          <code>{incident?.endpoint || NR}</code>
                        </dd>
                      </div>
                      <div>
                        <dt className={DT}>Consecutive Bad Checks</dt>
                        <dd className={DD}>{incident?.consecutive_bad_checks ?? NR}</dd>
                      </div>
                    </dl>
                  </div>

                  {incident?.evidence && incident.evidence.length > 0 && (
                    <div>
                      <h3 className={H3}>Probe Failure Evidence</h3>
                      <ul className="list-inside list-disc space-y-1.5 rounded-lg border border-danger-line/40 bg-danger-tint/30 p-4 font-mono text-[13px] text-danger-ink">
                        {incident.evidence.map((ev, i) => (
                          <li key={i}>
                            <code>{ev}</code>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {incident?.expected && (
                    <div className="grid grid-cols-1 gap-4 border-t border-line pt-4 text-sm sm:grid-cols-2">
                      <div>
                        <span className={`${DT} mb-1 block`}>Expected Response</span>
                        <div className="rounded-md border border-line bg-surface-2 p-3 font-mono text-[13px] text-success-ink">
                          <code>{incident.expected}</code>
                        </div>
                      </div>
                      <div>
                        <span className={`${DT} mb-1 block`}>Actual Response</span>
                        <div className="rounded-md border border-line bg-surface-2 p-3 font-mono text-[13px] text-danger-ink">
                          <code>{incident.actual ?? NR}</code>
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              )}

              {activeKind === 'incident_evidence' && (
                <div className="flex flex-col gap-4">
                  <h3 className={H3}>Probe Measurement History</h3>
                  {Array.isArray(incident?.failing_check?.probes) ? (
                    <WideTable label="Probe measurements">
                      <table className="w-full min-w-[480px] border-collapse text-left text-sm">
                        <thead className="border-b border-line bg-surface-2">
                          <tr>
                            <th className={TH}>Probe Name</th>
                            <th className={TH}>Path</th>
                            <th className={TH}>HTTP Code</th>
                            <th className={`${TH} text-right`}>Latency</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-line text-sm">
                          {incident!.failing_check.probes.map((p: any, i: number) => (
                            <tr key={i} className="hover:bg-surface-2/40">
                              <td className="p-3 font-medium text-text"><code>{p.probe ?? NR}</code></td>
                              <td className="p-3 text-text-2"><code>{p.path ?? NR}</code></td>
                              <td className="p-3 font-mono font-semibold tabular-nums">
                                <span className={p.http === 200 ? 'text-success-ink' : 'text-danger-ink'}>{p.http ?? NR}</span>
                              </td>
                              <td className="p-3 text-right font-mono tabular-nums text-text-2">{p.ms != null ? `${p.ms} ms` : NR}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </WideTable>
                  ) : (
                    <div className="panel-quiet p-6 text-sm text-text-3">
                      No multi-probe trace preserved for this incident.
                    </div>
                  )}
                </div>
              )}

              {activeKind === 'diagnosis' && (
                <div className="flex flex-col gap-5 text-sm">
                  <h3 className={H3}>Diagnostic Root Cause Analysis</h3>
                  <dl className={DL}>
                    <div>
                      <dt className={DT}>Diagnosis Mode</dt>
                      <dd className={DD}>{diagnosis?.provider_mode || currentRun.diag_mode || NR}</dd>
                    </div>
                    <div>
                      <dt className={DT}>Model</dt>
                      <dd className={DD}>
                        {diagnosis?.model || currentRun.model || ((diagnosis?.provider_mode || currentRun.diag_mode) === 'rule' ? 'none (rule-based)' : NR)}
                      </dd>
                    </div>
                    <div>
                      <dt className={DT}>Diagnosed Target File</dt>
                      <dd className={DD}>
                        <code className="break-all">{diagnosis?.causes?.[0]?.file || NR}</code>
                        {diagnosis?.oracle_localisation === true && (
                          <span className="mt-1 block font-sans font-medium text-warning-ink">Copied from the fault&apos;s description, not found by a diagnosis.</span>
                        )}
                      </dd>
                    </div>
                    <div>
                      <dt className={DT}>Top-1 Localisation</dt>
                      <dd className={DD}>
                        {diagnosis?.top1_hit === true ? 'hit' : diagnosis?.top1_hit === false ? 'miss' : NR}
                      </dd>
                    </div>
                  </dl>

                  {diagnosis?.causes?.[0]?.reason && (
                    <div>
                      <span className={`${DT} mb-1 block`}>Identified Root Cause</span>
                      <p className="rounded-lg border border-line bg-surface-2 p-4 leading-relaxed text-text">{diagnosis.causes[0].reason}</p>
                    </div>
                  )}
                </div>
              )}

              {activeKind === 'candidate_generation' && (
                <div className="flex flex-col gap-4 text-sm">
                  <h3 className={H3}>Candidate Patches</h3>
                  {candidates.length === 0 ? (
                    <p className="text-text-3">No candidate is recorded for this run.</p>
                  ) : (
                    <WideTable label="Candidate patches of this run">
                      <table className="w-full min-w-[480px] border-collapse text-left text-sm">
                        <thead className="border-b border-line bg-surface-2">
                          <tr>
                            <th className={TH}>Candidate</th>
                            <th className={TH}>Written By</th>
                            <th className={TH}>Diff Size</th>
                            <th className={TH}>Decision</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-line text-sm">
                          {candidates.map((c, i) => (
                            <tr
                              key={`${c.candidate_id}-${i}`}
                              className={`transition-colors ${selectedCandIdx === i ? 'bg-selected font-medium' : 'hover:bg-surface-2/60'}`}
                            >
                              <td className="p-3 text-sm text-text">
                                <button type="button" onClick={() => selectCandidate(i)} title={c.candidate_id} className="min-h-11 text-lead-ink underline underline-offset-2 lg:min-h-9">
                                  <code>Candidate #{i + 1}</code>
                                </button>
                              </td>
                              <td className="p-3 text-text-2">
                                {c.cohort === 'llm'
                                  ? `AI model (${c.patch_mode ?? 'mode not recorded'})`
                                  : `Hand-built: ${c.candidate_id.replace(/^F\d+-scripted-/, '').slice(0, 8)}`}
                                {c.offline_oracle_label && (
                                  <span
                                    className="chip ml-2"
                                    title="Post-hoc offline research label (never visible to runtime pipeline)"
                                  >
                                    post-hoc: {c.offline_oracle_label}
                                  </span>
                                )}
                              </td>
                              <td className="p-3 font-mono text-[13px] tabular-nums text-text-3">{c.diff_lines != null ? `${c.diff_lines} changed lines` : UNKNOWN}</td>
                              <td className="p-3">
                                <StatusBadge status={c.decision?.decision ?? 'not recorded'} />
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </WideTable>
                  )}
                </div>
              )}

              {activeKind === 'validation' && (
                <div className="flex flex-col gap-4 text-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-base font-semibold text-text">Execution Evidence: V0–V3 Validation Matrix</h3>
                    <span className="font-mono text-[12px] text-text-3">{currentCandidate ? `Candidate #${selectedCandIdx + 1}` : 'No candidate'}</span>
                  </div>
                  <p className="text-text-2">
                    All gates execute inside an isolated Docker sandbox with <code>--network none</code>. A timeout or tool error is not a pass.
                  </p>
                  <GateTable candidate={currentCandidate} label="Validation matrix" />
                </div>
              )}

              {activeKind === 'decision' && (
                <div className="flex flex-col gap-4 text-sm">
                  <h3 className={H3}>Deterministic Risk-Tier Decision</h3>
                  <dl className={DL}>
                    <div>
                      <dt className={DT}>Assigned Risk Tier</dt>
                      <dd className={`${DD} font-bold`}>{riskTierText}</dd>
                    </div>
                    <div>
                      <dt className={DT}>Policy Action</dt>
                      <dd className={`${DD} font-bold`}>{decisionText}</dd>
                    </div>
                  </dl>
                  <div>
                    <span className={`${DT} mb-2 block`}>Decision Engine Reasons</span>
                    <ul className="list-inside list-disc space-y-1 rounded-lg border border-line bg-surface-2 p-4 text-text-2">
                      {currentCandidate?.decision?.reasons && currentCandidate.decision.reasons.length > 0 ? (
                        currentCandidate.decision.reasons.map((r, i) => <li key={i}>{r}</li>)
                      ) : (
                        <li className="list-none text-text-3">No decision reasons recorded.</li>
                      )}
                    </ul>
                  </div>
                </div>
              )}

              {activeKind === 'approval' && (
                <div className="flex flex-col gap-4 text-sm">
                  <h3 className={H3}>Governance &amp; Approval Gate</h3>
                  <dl className={DL}>
                    <div>
                      <dt className={DT}>Policy Requirement</dt>
                      <dd className={`${DD} font-sans`}>
                        {decision === 'AUTO_APPLY'
                          ? 'Not required (AUTO_APPLY)'
                          : decision === 'ESCALATE'
                          ? 'Human approval required (ESCALATE)'
                          : decision === 'REJECT'
                          ? 'Not applicable: a REJECT is never deployed'
                          : 'Unknown: no decision recorded'}
                      </dd>
                    </div>
                    <div>
                      <dt className={DT}>Recorded Approval</dt>
                      <dd className={`${DD} font-semibold`}>
                        {currentCandidate?.approval_source ?? 'none recorded'}
                        {currentCandidate?.approval_answer ? ` (answer: ${currentCandidate.approval_answer})` : ''}
                      </dd>
                    </div>
                  </dl>
                </div>
              )}

              {activeKind === 'deployment' && (
                <div className="flex flex-col gap-4 text-sm">
                  <h3 className={H3}>Deployment Execution</h3>
                  {!dep.deploy && (
                    <p className="text-text-3">
                      No deploy record for this candidate (deployment state: {deployText}).
                      {isObj(currentRun.deploy_artifact) && ' The run has a deploy record of another candidate; select it to see that record.'}
                      {!Array.isArray(currentRun.deployments) &&
                        ' This snapshot keeps only the last deploy record of each run, so an earlier deployment of the same run has no record here.'}
                    </p>
                  )}
                  <dl className={DL}>
                    <div>
                      <dt className={DT}>Target Service</dt>
                      <dd className={`${DD} font-semibold`}>order-service</dd>
                    </div>
                    <div>
                      <dt className={DT}>New Image</dt>
                      <dd className={`${DD} break-all`}>
                        <code>{str(dep.deploy?.new_image) ?? NR}</code>
                      </dd>
                    </div>
                    <div>
                      <dt className={DT}>Previous Image Preserved</dt>
                      <dd className={`${DD} break-all`}>
                        <code>{str(dep.deploy?.previous_image) ?? NR}</code>
                      </dd>
                    </div>
                    <div>
                      <dt className={DT}>Build Time</dt>
                      <dd className={DD}>{dep.deploy ? fmtSecs(toNum(dep.deploy.build_s)) : NR}</dd>
                    </div>
                    <div>
                      <dt className={DT}>Cut-Over</dt>
                      <dd className={DD}>
                        {dep.deploy?.cutover === true ? 'yes' : dep.deploy?.cutover === false ? 'no' : NR}
                      </dd>
                    </div>
                    <div>
                      <dt className={DT}>Swap to First Answer</dt>
                      <dd className={DD}>{dep.deploy ? fmtSecs(toNum(dep.deploy.swap_to_answer_s)) : NR}</dd>
                    </div>
                  </dl>
                </div>
              )}

              {activeKind === 'recovery' && (
                <div className="flex flex-col gap-4 text-sm">
                  <h3 className={H3}>Post-Deployment Health Window</h3>
                  {!dep.deploy ? (
                    <p className="text-text-2">
                      No health window for this candidate: no deploy record (deployment state: {deployText}).
                    </p>
                  ) : (
                    <dl className={DL}>
                      <div>
                        <dt className={DT}>Health Window</dt>
                        <dd className={`${DD} font-semibold`}>
                          {isObj(dep.deploy.health_window)
                            ? dep.deploy.health_window.passed === true
                              ? 'passed'
                              : dep.deploy.health_window.passed === false
                              ? 'breached'
                              : NR
                            : NR}
                        </dd>
                      </div>
                      <div>
                        <dt className={DT}>Window Length</dt>
                        <dd className={DD}>
                          {fmtSecs(toNum(isObj(dep.deploy.health_window) ? dep.deploy.health_window.window_s : null))}
                        </dd>
                      </div>
                      <div>
                        <dt className={DT}>Recorded Outcome</dt>
                        <dd className={DD}>{str(dep.deploy.outcome) ?? NR}</dd>
                      </div>
                      <div>
                        <dt className={DT}>Rollback Event</dt>
                        <dd className={`${DD} font-sans`}>
                          {dep.rollback ? (
                            <span className="font-semibold text-danger-ink">
                              {str(dep.rollback.reason) ?? 'reason not recorded'}; restored {str(dep.rollback.restored_image) ?? NR}
                            </span>
                          ) : (
                            <span className="font-semibold text-text">No rollback recorded</span>
                          )}
                        </dd>
                      </div>
                    </dl>
                  )}
                </div>
              )}

              {activeKind === 'evidence' && (
                <div className="flex flex-col gap-4 text-sm">
                  <h3 className={H3}>Audit &amp; Evidence Provenance</h3>
                  <dl className={DL}>
                    <div>
                      <dt className={DT}>Run Artifact Path</dt>
                      <dd className={`${DD} break-all`}>
                        <code>runs/{currentRun.run_id}/</code>
                      </dd>
                    </div>
                    <div>
                      <dt className={DT}>Evidence Record</dt>
                      <dd className={DD}>
                        <code>results/evidence.jsonl</code>
                      </dd>
                    </div>
                    <div>
                      <dt className={DT}>Git Head of the Run</dt>
                      <dd className={`${DD} break-all`}>
                        <code>{str(currentRun.provenance?.git_head) ?? NR}</code>
                      </dd>
                    </div>
                    <div>
                      <dt className={DT}>Recorded Outcome</dt>
                      <dd className={DD}>
                        {str(currentRun.outcome) ?? NR}
                        {currentRun.outcome_detail ? ` (${currentRun.outcome_detail})` : ''}
                      </dd>
                    </div>
                  </dl>
                </div>
              )}
            </section>

            {/* The candidates of the run, and the diff of the one selected */}
            <section className="flex min-w-0 flex-col gap-4" aria-labelledby="candidate-diff-heading">
              <div className="flex flex-col gap-3 border-b border-line pb-3">
                <div className="flex flex-wrap items-center gap-2">
                  <FileCode size={18} className="text-text-3" aria-hidden="true" />
                  <h2 id="candidate-diff-heading" className="text-base font-semibold text-text">Candidate Diff</h2>
                  <span className="font-mono text-[12px] tabular-nums text-text-3">{candidates.length} {candidates.length === 1 ? 'candidate' : 'candidates'} in this run</span>
                </div>
                {candidates.length > 0 && (
                  <div className="flex flex-wrap gap-1.5" role="group" aria-label="Candidate patch selector">
                    {candidates.map((c, i) => {
                      const d = c.decision?.decision;
                      return (
                        <button
                          key={`${c.candidate_id}-${i}`}
                          type="button"
                          aria-pressed={selectedCandIdx === i}
                          title={c.candidate_id}
                          onClick={() => selectCandidate(i)}
                          className={`flex min-h-11 items-center gap-2 rounded-md border px-2.5 text-sm transition-colors lg:min-h-9 ${
                            selectedCandIdx === i ? 'border-line-strong bg-selected font-semibold text-text' : 'border-line text-text-2 hover:bg-surface-2'}`}
                        >
                          <span className="font-mono"><span className="sr-only">Candidate </span>#{i + 1}</span>
                          <span className={`font-mono text-[11px] ${selectedCandIdx === i && d === 'AUTO_APPLY' ? 'text-text' : d === 'AUTO_APPLY' ? 'text-success-ink' : d === 'REJECT' ? 'text-danger-ink' : d === 'ESCALATE' ? 'text-warning-ink' : 'text-text-3'}`}>
                            {d ?? 'no decision'}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>

              {currentCandidate ? (
                <div className="flex flex-col gap-3">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-text-3">
                    <span className="min-w-0">
                      Target: <code className="break-all font-mono text-[13px] text-text-2">{targetFilePath ?? NR}</code>
                    </span>
                    <span className="flex-shrink-0 whitespace-nowrap font-mono text-[12px] tabular-nums">
                      {currentCandidate.diff_lines != null ? `${currentCandidate.diff_lines} changed lines` : `changed lines: ${UNKNOWN}`}
                    </span>
                  </div>
                  {onSelectCandidate && (
                    <button
                      onClick={() => onSelectCandidate({ run_id: currentCandidate.run_id, candidate_id: currentCandidate.candidate_id })}
                      className="flex min-h-11 items-center gap-1.5 self-start rounded-md border border-line-strong px-3 text-sm font-medium text-text-2 transition-colors hover:bg-surface-2 hover:text-text lg:min-h-9"
                    >
                      <span>Open in Patch Inspector</span>
                      <ArrowRight size={14} aria-hidden="true" />
                    </button>
                  )}
                  <DiffViewer diffText={currentCandidate.diff_snippet} filePath={targetFilePath} />
                </div>
              ) : (
                <div className="panel-quiet p-8 text-center text-sm text-text-3">
                  No patch candidate recorded for this run.
                </div>
              )}
            </section>
            </div>
          </div>
          )}
        </div>
      )}
    />
  );
};

const H3 = 'mb-3 text-base font-semibold text-text';
const DL = 'grid grid-cols-1 gap-x-6 gap-y-3 border-y border-line py-3 text-sm sm:grid-cols-2';
const DT = 'text-[13px] font-medium text-text-3';
const DD = 'mt-0.5 font-mono text-[13px] tabular-nums text-text';
const TH = 'p-3 font-mono text-[11px] font-medium uppercase tracking-[0.12em] text-text-3';

/** How each recorded status looks in the timeline: an icon and a word, colour only for the state. */
const STAGE_LOOK: Record<StageStatusKind, { icon: typeof Check; word: string; ink: string; dot: string }> = {
  pass: { icon: Check, word: 'Pass', ink: 'text-success-ink', dot: 'border-success-line text-success-ink' },
  fail: { icon: X, word: 'Fail', ink: 'text-danger-ink', dot: 'border-danger-line text-danger-ink' },
  warning: { icon: AlertTriangle, word: 'Warning', ink: 'text-warning-ink', dot: 'border-warning-line text-warning-ink' },
  skipped: { icon: Minus, word: 'Skipped', ink: 'text-text-3', dot: 'border-line text-text-3' },
  unknown: { icon: HelpCircle, word: 'Unknown', ink: 'text-text-3', dot: 'border-line text-text-3' },
};

const Cell: React.FC<{ label: string; children: React.ReactNode; tone?: 'success' | 'danger' | 'warning' }> = ({ label, children, tone }) => (
  <div className="flex min-w-0 flex-col gap-1.5 bg-surface p-3 sm:px-4">
    <span className="text-[13px] font-medium text-text-3">{label}</span>
    <span className={`break-words font-mono text-base font-semibold tracking-tight sm:text-lg ${tone === 'danger' ? 'text-danger-ink' : tone === 'warning' ? 'text-warning-ink' : tone === 'success' ? 'text-success-ink' : 'text-text'}`}>
      {children}
    </span>
  </div>
);

function secondsBetween(from?: string | null, to?: string | null): number | null {
  const a = Date.parse(from ?? '');
  const b = Date.parse(to ?? '');
  return Number.isFinite(a) && Number.isFinite(b) && b >= a ? (b - a) / 1000 : null;
}

function fmtDuration(seconds: number): string {
  if (seconds < 90) return `${seconds.toFixed(1)} s`;
  const m = Math.floor(seconds / 60);
  return `${m} min ${Math.round(seconds - m * 60)} s`;
}

/**
 * Durations the record holds for a stage, and what each measures. Only recorded values: a stage without one shows none.
 * Validation: the gate seconds of the selected candidate; deployment: the image build; recovery: the health window.
 */
function stageDurations(c: CandidateRecord | undefined, deploy: Record<string, any> | null): Record<string, { text: string; what: string } | undefined> {
  const out: Record<string, { text: string; what: string } | undefined> = {};
  const gates = c && isObj(c.gates) ? GATES.map((g) => toNum((c.gates as Record<string, any>)[g]?.seconds)).filter((s): s is number => s != null && s > 0) : [];
  if (gates.length > 0) out.validation = { text: fmtDuration(gates.reduce((a, b) => a + b, 0)), what: `Gate time of the selected candidate (${gates.length} timed ${gates.length === 1 ? 'gate' : 'gates'})` };
  const build = toNum(deploy?.build_s);
  if (build != null) out.deployment = { text: fmtDuration(build), what: 'Image build time' };
  const window = toNum(isObj(deploy?.health_window) ? deploy!.health_window.window_s : null);
  if (window != null) out.recovery = { text: fmtDuration(window), what: 'Health window length' };
  return out;
}

/** The figure follows the open stage. A failed stage shows a failure, a stage that did not run shows rest; all recorded. */
function stageCue(kind: string, step: number, status: StageStatusKind, raw: string | null): AgentCue {
  const word = status === 'skipped' && raw === 'not_run' ? 'not run' : STAGE_LOOK[status].word.toLowerCase();
  const label = `Stage ${step} · ${word}`;
  if (status === 'fail') return cue('failure', 'recorded', label);
  if (status === 'pass' || status === 'warning') return cueForStage(kind, label);
  return cue('quiet', 'recorded', label);
}
