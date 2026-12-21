import React, { useMemo } from 'react';
import { RunRecord, CandidateRecord, TimelineStage } from '../../types/evidence';
import { StatusBadge } from '../../components/common/StatusBadge';
import { DiffViewer } from '../../components/common/DiffViewer';
import { DetailState, ListRow, MasterDetail } from '../../components/common/MasterDetail';
import { useRunDetail } from '../../lib/data';
import { useQuery } from '../../lib/router';
import { Search, Filter, RotateCcw, Check, X, AlertTriangle, Minus, FileCode, HelpCircle, ArrowRight } from 'lucide-react';
import {
  GATES,
  RUN_MODE_LABEL,
  UNKNOWN,
  deployState,
  faultName,
  runFaultName,
  fmtGateSeconds,
  fmtSecs,
  gateFinding,
  gatesPassed,
  isObj,
  runMode,
  runOutcome,
  runOutcomeIsDerived,
  runOutcomeOptions,
  stageStatusKind,
  str,
  toNum,
  type CandidateRef,
  type RunMode,
} from '../../lib/evidence';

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
    return d.toISOString().slice(0, 10) + ' ' + d.toISOString().slice(11, 16);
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

const GATE_INFO: Record<string, { objective: string; pass: string }> = {
  V0: { objective: 'Clean git apply & Maven compile', pass: 'Patch applied and compiled (exit code 0)' },
  V1: { objective: 'Visible target test for the fault', pass: 'Visible target test passed' },
  V2: { objective: 'Full existing regression test suite', pass: 'All existing tests passed' },
  V3: { objective: 'Semgrep differential security analysis', pass: 'No new Semgrep findings' },
};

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
  const faultFilter = query.get('fault') ?? 'ALL';
  const modeFilter = query.get('mode') ?? 'ALL';
  const outcomeFilter = query.get('outcome') ?? 'ALL';
  const searchQuery = query.get('q') ?? '';
  const sort = query.get('sort') ?? '';
  const requestedRunId = query.get('run') ?? initialRunId ?? null;

  const outcomeOptions = useMemo(() => runOutcomeOptions(allRuns), [allRuns]);

  const filteredRuns = useMemo(() => {
    const found = allRuns.filter((r) => {
      if (faultFilter !== 'ALL' && r.fault_id !== faultFilter) return false;
      if (modeFilter !== 'ALL' && runMode(r) !== modeFilter) return false;
      if (outcomeFilter !== 'ALL' && runOutcome(r) !== outcomeFilter) return false;
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase();
        const matchesId = r.run_id.toLowerCase().includes(q);
        const matchesFault = (r.fault_id || '').toLowerCase().includes(q);
        const matchesModel = (r.model || '').toLowerCase().includes(q);
        if (!matchesId && !matchesFault && !matchesModel) return false;
      }
      return true;
    });
    const startedAt = (r: RunRecord) => Date.parse(r.started_at ?? '') || 0;       // a run without a time sorts as oldest
    if (sort === 'newest') found.sort((x, y) => startedAt(y) - startedAt(x));
    if (sort === 'oldest') found.sort((x, y) => startedAt(x) - startedAt(y));
    if (sort === 'fault') found.sort((x, y) => (x.fault_id ?? '~').localeCompare(y.fault_id ?? '~') || startedAt(y) - startedAt(x));
    return found;
  }, [allRuns, faultFilter, modeFilter, outcomeFilter, searchQuery, sort]);

  const requested = requestedRunId ? allRuns.find((r) => r.run_id === requestedRunId) : undefined;
  const summaryRun = requested ?? allRuns.find((r) => (r.candidates?.length ?? 0) > 0) ?? allRuns[0];
  const detail = useRunDetail(summaryRun);
  const currentRun = detail.run;
  const ready = detail.state === 'ready';

  const candidates = Array.isArray(currentRun?.candidates) ? currentRun!.candidates : [];
  const selectedCandIdx = Math.max(0, candidates.findIndex((c) => c.candidate_id === query.get('candidate')));
  const currentCandidate: CandidateRecord | undefined = candidates[selectedCandIdx];
  const selectCandidate = (index: number) => setQuery({ run: currentRun?.run_id, candidate: candidates[index]?.candidate_id });

  const stages: TimelineStage[] =
    Array.isArray(currentRun?.timeline_stages) && currentRun!.timeline_stages.length > 0 ? currentRun!.timeline_stages : UNRECORDED_STAGES;
  const requestedStage = query.get('stage') ?? initialStageId;
  const activeStageIdx = Math.max(0, requestedStage ? stages.findIndex((x) => stageKind(x.id) === stageKind(requestedStage)) : 0);

  // Distinct faults for filter dropdown
  const distinctFaults = useMemo(() => {
    const set = new Set<string>();
    allRuns.forEach((r) => {
      if (r.fault_id) set.add(r.fault_id);
    });
    return Array.from(set).sort();
  }, [allRuns]);

  if (!currentRun || !summaryRun) {
    return <div className="flex-1 px-8 py-12 text-sm text-text-3">No runs in this snapshot.</div>;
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

  const toolbar = (
    <div className="flex flex-wrap items-center gap-2 sm:gap-3">
      <div className="hidden items-center gap-1.5 font-medium text-text-2 sm:flex">
        <Filter size={15} strokeWidth={1.75} aria-hidden="true" />
        <span>Filter runs:</span>
      </div>
          <label className="sr-only" htmlFor="fault-select">Filter by Fault</label>
          <select id="fault-select" value={faultFilter} onChange={(e) => setQuery({ fault: e.target.value === 'ALL' ? null : e.target.value })}
            className="h-11 min-w-0 flex-1 basis-[calc(50%-4px)] rounded border border-line-strong bg-page px-2 text-sm text-text sm:basis-44 sm:px-3 lg:h-9 lg:flex-none lg:basis-auto">
            <option value="ALL">All Faults</option>
            {distinctFaults.map((f) => <option key={f} value={f}>{f}</option>)}
          </select>
          <label className="sr-only" htmlFor="mode-select">Filter by who wrote the patches</label>
          <select id="mode-select" value={modeFilter} onChange={(e) => setQuery({ mode: e.target.value === 'ALL' ? null : e.target.value })}
            className="h-11 min-w-0 flex-1 basis-[calc(50%-4px)] rounded border border-line-strong bg-page px-2 text-sm text-text sm:basis-44 sm:px-3 lg:h-9 lg:flex-none lg:basis-auto">
            <option value="ALL">All Modes</option>
            {(['llm_patch', 'llm_diag_scripted_patch', 'rule', 'unknown'] as RunMode[]).map((m) => <option key={m} value={m}>{RUN_MODE_LABEL[m]}</option>)}
          </select>
          <label className="sr-only" htmlFor="outcome-select">Filter by recorded outcome</label>
          <select id="outcome-select" value={outcomeFilter} onChange={(e) => setQuery({ outcome: e.target.value === 'ALL' ? null : e.target.value })}
            className="h-11 min-w-0 flex-1 basis-[calc(50%-4px)] rounded border border-line-strong bg-page px-2 text-sm text-text sm:basis-44 sm:px-3 lg:h-9 lg:flex-none lg:basis-auto lg:max-w-[260px]">
            <option value="ALL">All Outcomes</option>
            {outcomeOptions.map((o) => <option key={o.value} value={o.value}>{`${o.value} (${o.count})`}</option>)}
          </select>
          <label className="sr-only" htmlFor="sort-select">Order of the runs</label>
          <select id="sort-select" value={sort} onChange={(e) => setQuery({ sort: e.target.value || null })}
            className="h-11 min-w-0 flex-1 basis-[calc(50%-4px)] rounded border border-line-strong bg-page px-2 text-sm text-text sm:basis-44 sm:px-3 lg:h-9 lg:flex-none lg:basis-auto">
            <option value="">Snapshot order</option>
            <option value="newest">Newest first</option>
            <option value="oldest">Oldest first</option>
            <option value="fault">By fault</option>
          </select>
      <div className="relative w-full sm:w-56">
        <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-text-3" aria-hidden="true" />
        <input type="search" aria-label="Search run ID or model" placeholder="Search run ID or model" value={searchQuery}
          onChange={(e) => setQuery({ q: e.target.value || null })}
          className="h-11 w-full rounded border border-line-strong bg-page pl-8 pr-3 text-sm text-text lg:h-9" />
      </div>
      <span className="text-text-3 tabular-nums" role="status">{filteredRuns.length} of {allRuns.length} runs</span>
      {(faultFilter !== 'ALL' || modeFilter !== 'ALL' || outcomeFilter !== 'ALL' || searchQuery || sort) && (
        <button type="button" onClick={() => setQuery({ fault: null, mode: null, outcome: null, q: null, sort: null })}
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
          <ListRow key={r.run_id} selected={r.run_id === currentRun.run_id}
            onOpen={() => setQuery({ run: r.run_id, candidate: null, stage: null }, r.run_id !== query.get('run'))}>
            <span className="break-words font-semibold text-text">{faultDisplay} · {runOutcome(r)}</span>
            <span className="flex flex-wrap items-center gap-2 text-text-3">
              <span>{formatRunDate(r.started_at)} · {RUN_MODE_LABEL[runMode(r)]}</span>
              {r.is_excluded && <span className="text-xs font-semibold text-warning-ink">Excluded run</span>}
            </span>
            <code className="text-text-3" title={r.run_id}>{truncateMiddle(r.run_id, 24)}</code>
          </ListRow>
        );
      })}
    </ul>
  );

  return (
    <MasterDetail title="Pipeline Explorer" toolbar={toolbar} listLabel="Runs list" detailOpen={query.has('run')} onBack={() => setQuery({ run: null, candidate: null, stage: null })}
      backLabel="All runs" detailKey={currentRun.run_id} list={list}
      listHeading={<><span>Historical Runs</span><span className="font-normal text-text-3">recorded evidence</span></>}
      detail={(
        <div className="flex flex-col">
          <div className="px-4 pb-2 pt-4 sm:px-8 sm:pt-6">
            <h1 className="text-[22px] font-bold leading-tight tracking-tight text-text sm:text-[28px]">
              {faultLabel}, {outcomeText}
            </h1>
            <div className="flex items-center gap-3 text-sm text-text-3 mt-1.5 flex-wrap">
              <span>Run ID: <code className="break-all text-sm text-text">{currentRun.run_id}</code></span>
              <span aria-hidden="true" className="hidden sm:inline">•</span>
              <span>Mode: <strong className="text-text-2 font-medium">{RUN_MODE_LABEL[mode]}</strong></span>
              <span aria-hidden="true" className="hidden sm:inline">•</span>
              <span>Model: <code className="text-text-2 text-sm">{modelText}</code></span>
              <span aria-hidden="true" className="hidden sm:inline">•</span>
              <span>Started: <span className="text-text-2 tabular-nums">{formatTimestamp(currentRun.started_at)}</span></span>
            </div>
            {runOutcomeIsDerived(currentRun) && (
              <p className="text-sm text-text-3 mt-1.5">
                Outcome derived from this run's candidate rows and deploy records. The outcome label stored in this snapshot is
                not shown, because it marked runs that deployed nothing as applied.
              </p>
            )}
            {currentRun.is_excluded && (
              <div className="mt-3 p-3 bg-warning-tint/30 border border-warning-line/50 rounded flex items-start gap-2 text-sm">
                <AlertTriangle size={16} className="text-warning-ink flex-shrink-0 mt-0.5" aria-hidden="true" />
                <span className="text-text-2">
                  <strong className="text-warning-ink">Excluded run:</strong> not counted in the analysis.{' '}
                  {currentRun.exclusion_reason ?? 'No reason recorded.'}
                </span>
              </div>
            )}
          </div>

          {/* Key Figures Strip */}
          <section className="px-4 sm:px-8 my-4" aria-label="Key Run Metrics">
            <div className="border-y border-line py-2 sm:py-4 bg-surface/50 grid grid-cols-2 md:grid-cols-3 2xl:grid-cols-6">
              <div className="flex min-w-0 flex-col gap-1 p-3 sm:px-4 sm:py-2">
                <span className="text-sm text-text-3 font-medium">Candidate Deployment</span>
                <span className={`break-words text-lg font-bold tracking-tight sm:text-xl ${deployText === 'rolled back' ? 'text-danger-ink' : 'text-text'}`}>
                  {deployText}
                </span>
              </div>

              <div className="flex min-w-0 flex-col gap-1 p-3 sm:px-4 sm:py-2">
                <span className="text-sm text-text-3 font-medium">Fault Injected</span>
                <span className="break-words text-lg font-bold tracking-tight sm:text-xl text-text">{currentRun.fault_id || 'None recorded'}</span>
              </div>

              <div className="flex min-w-0 flex-col gap-1 p-3 sm:px-4 sm:py-2">
                <span className="text-sm text-text-3 font-medium">Risk Tier</span>
                <span className={`break-words text-lg font-bold tracking-tight sm:text-xl ${
                  riskTierText === 'HIGH' ? 'text-danger-ink' : riskTierText === 'MEDIUM' ? 'text-warning-ink' : 'text-text'
                }`}>
                  {riskTierText}
                </span>
              </div>

              <div className="flex min-w-0 flex-col gap-1 p-3 sm:px-4 sm:py-2">
                <span className="text-sm text-text-3 font-medium">Gates Passed</span>
                <span className="break-words text-lg font-bold tracking-tight sm:text-xl text-text tabular-nums">{gatesPassedCount}</span>
              </div>

              <div className="flex min-w-0 flex-col gap-1 p-3 sm:px-4 sm:py-2">
                <span className="text-sm text-text-3 font-medium">Engine Decision</span>
                <span className={`break-words text-lg font-bold tracking-tight sm:text-xl ${
                  decision === 'REJECT' ? 'text-danger-ink' : decision === 'ESCALATE' ? 'text-warning-ink' : 'text-text'
                }`}>
                  {decisionText}
                </span>
              </div>

              <div className="flex min-w-0 flex-col gap-1 p-3 sm:px-4 sm:py-2">
                <span className="text-sm text-text-3 font-medium">Rollback Recovery</span>
                <span className="break-words text-lg font-bold tracking-tight sm:text-xl text-text tabular-nums">{recoveryTimeText}</span>
              </div>
            </div>
          </section>

          {!ready && detail.state !== 'ready' ? <DetailState state={detail.state} error={detail.error} retry={detail.retry} /> : (
          <div className="grid grid-cols-1 items-start gap-6 px-4 py-4 sm:px-8 xl:grid-cols-12">
            {/* Stage navigation */}
            <div className="flex min-w-0 flex-col gap-3 xl:col-span-3">
              <div className="pb-2 border-b border-line flex items-center justify-between">
                <span className="text-sm font-semibold text-text">Pipeline Stages ({stages.length})</span>
                <span className="text-sm text-text-3 tabular-nums">
                  Step {activeStageIdx + 1} of {stages.length}
                </span>
              </div>

              <nav className="flex gap-1 overflow-x-auto pb-2 xl:flex-col xl:overflow-visible xl:pb-0" aria-label="Pipeline stages">
                {stages.map((stage, idx) => {
                  const isActive = activeStageIdx === idx;
                  // Only the recorded value "pass" gets the pass icon. A missing, "unknown" or unrecognised
                  // status is unknown: neutral icon, and the raw value in words under the name when there is one.
                  const kind = stageStatusKind(stage.status);
                  const rawStatus = str(stage.status) ?? (stage.status == null ? null : String(stage.status));
                  const unrecognised = kind === 'unknown' && rawStatus != null && rawStatus !== 'unknown' ? rawStatus : null;

                  let IconComponent = HelpCircle;
                  let attentionWord: string | null = 'Unknown';
                  let itemClasses = 'text-text-3 hover:bg-surface-2';

                  if (kind === 'pass') {
                    IconComponent = Check;
                    attentionWord = null;
                    itemClasses = 'text-text-2 hover:bg-surface-2';
                  } else if (kind === 'fail') {
                    IconComponent = X;
                    attentionWord = 'Fail';
                    itemClasses = 'bg-danger-tint text-danger-ink border border-danger-line/40';
                  } else if (kind === 'warning') {
                    IconComponent = AlertTriangle;
                    attentionWord = 'Warning';
                    itemClasses = 'bg-warning-tint text-warning-ink border border-warning-line/40';
                  } else if (kind === 'skipped') {
                    IconComponent = Minus;
                    attentionWord = null;
                  }

                  if (isActive) {
                    itemClasses = 'bg-selected text-text font-semibold border border-line-strong';
                  }

                  return (
                    <button
                      key={`${stage.id}-${idx}`}
                      type="button"
                      onClick={() => setQuery({ run: currentRun.run_id, stage: stage.id })}
                      className={`min-h-11 w-56 flex-shrink-0 px-3 py-1.5 xl:w-full xl:flex-shrink rounded text-sm text-left flex flex-col justify-center gap-0.5 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus ${itemClasses}`}
                      aria-current={isActive ? 'step' : undefined}
                      data-stage-status={kind}
                    >
                      <span className="w-full flex items-center justify-between gap-2">
                        <span className="flex items-center gap-2.5 min-w-0">
                          <span className="text-sm font-bold text-text-3 tabular-nums w-4 flex-shrink-0 text-left select-none">{idx + 1}</span>
                          <span className="text-sm truncate">{stage.name}</span>
                        </span>
                        <span className="flex items-center gap-1.5 flex-shrink-0">
                          <IconComponent size={14} strokeWidth={2.5} aria-hidden="true" />
                          {attentionWord && <span className="text-sm font-semibold">{attentionWord}</span>}
                        </span>
                      </span>
                      {/* The raw value of a status this console does not know, on its own line so it is not cut off */}
                      {unrecognised && (
                        <span className="w-full pl-[26px] text-xs font-normal text-text-3 break-all">
                          status value: <code>{unrecognised}</code>
                        </span>
                      )}
                    </button>
                  );
                })}
              </nav>
            </div>

            <div className="flex min-w-0 flex-col gap-10 xl:col-span-9">
            {/* Stage evidence */}
            <div className="flex min-w-0 flex-col gap-6">
              <div className="flex items-center justify-between pb-3 border-b border-line">
                <div>
                  <span className="text-sm text-text-3 font-medium">
                    Stage {activeStageIdx + 1} of {stages.length}
                  </span>
                  <h2 className="text-[20px] font-semibold text-text mt-0.5">{activeStage?.name}: Evidence &amp; Execution State</h2>
                </div>
                {/* An unrecognised status is shown as unknown; its raw value follows in the stage record line. */}
                <StatusBadge status={activeStageKind === 'unknown' ? 'unknown' : activeStage?.status} />
              </div>
              {activeStageKind === 'unknown' && activeStageRaw && activeStageRaw !== 'unknown' && (
                <p className="text-sm text-text-3 -mt-3">
                  Recorded status value: <code>{activeStageRaw}</code> (not a status this console knows, so it is shown as unknown)
                </p>
              )}
              {activeStage?.details && <p className="text-sm text-text-3 -mt-3">Stage record: {activeStage.details}</p>}

              {activeKind === 'detection' && (
                <div className="flex flex-col gap-6">
                  <div>
                    <h3 className="text-base font-semibold text-text mb-3">Incident Telemetry</h3>
                    {!incident && <p className="text-sm text-text-3 mb-2">No incident record is stored for this run.</p>}
                    <dl className="grid grid-cols-1 sm:grid-cols-2 gap-y-3 gap-x-6 text-sm border-y border-line py-3">
                      <div>
                        <dt className="text-text-3 font-medium">Fault Identifier</dt>
                        <dd className="text-text font-semibold mt-0.5">
                          <code>{incident?.fault_id || currentRun.fault_id || NR}</code>
                        </dd>
                      </div>
                      <div>
                        <dt className="text-text-3 font-medium">Detection Rule</dt>
                        <dd className="text-text font-semibold mt-0.5">
                          <code>{incident?.rule || NR}</code>
                        </dd>
                      </div>
                      <div>
                        <dt className="text-text-3 font-medium">Failing Endpoint</dt>
                        <dd className="text-text mt-0.5">
                          <code>{incident?.endpoint || NR}</code>
                        </dd>
                      </div>
                      <div>
                        <dt className="text-text-3 font-medium">Consecutive Bad Checks</dt>
                        <dd className="text-text tabular-nums mt-0.5">{incident?.consecutive_bad_checks ?? NR}</dd>
                      </div>
                    </dl>
                  </div>

                  {incident?.evidence && incident.evidence.length > 0 && (
                    <div>
                      <h3 className="text-base font-semibold text-text mb-2">Probe Failure Evidence</h3>
                      <ul className="list-disc list-inside space-y-1.5 text-sm text-danger-ink bg-danger-tint/20 p-4 rounded border border-danger-line/30">
                        {incident.evidence.map((ev, i) => (
                          <li key={i}>
                            <code>{ev}</code>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {incident?.expected && (
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm border-t border-line pt-4">
                      <div>
                        <span className="text-text-3 font-medium block mb-1">Expected Response</span>
                        <div className="p-3 bg-surface-2 rounded text-success-ink text-sm border border-line">
                          <code>{incident.expected}</code>
                        </div>
                      </div>
                      <div>
                        <span className="text-text-3 font-medium block mb-1">Actual Response</span>
                        <div className="p-3 bg-surface-2 rounded text-danger-ink text-sm border border-line">
                          <code>{incident.actual ?? NR}</code>
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              )}

              {activeKind === 'incident_evidence' && (
                <div className="flex flex-col gap-4">
                  <h3 className="text-base font-semibold text-text">Probe Measurement History</h3>
                  {Array.isArray(incident?.failing_check?.probes) ? (
                    <div role="region" tabIndex={0} aria-label="Probe measurements" className="border border-line rounded overflow-x-auto">
                      <table className="w-full min-w-[480px] text-left text-sm border-collapse">
                        <thead className="bg-surface-2 text-text-3 border-b border-line">
                          <tr>
                            <th className="p-3 font-medium">Probe Name</th>
                            <th className="p-3 font-medium">Path</th>
                            <th className="p-3 font-medium">HTTP Code</th>
                            <th className="p-3 font-medium text-right">Latency</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-line text-sm">
                          {incident!.failing_check.probes.map((p: any, i: number) => (
                            <tr key={i} className="hover:bg-surface-2/40">
                              <td className="p-3 font-medium text-text"><code>{p.probe ?? NR}</code></td>
                              <td className="p-3 text-text-2"><code>{p.path ?? NR}</code></td>
                              <td className="p-3 tabular-nums font-semibold">
                                <span className={p.http === 200 ? 'text-success-ink' : 'text-danger-ink'}>{p.http ?? NR}</span>
                              </td>
                              <td className="p-3 text-right tabular-nums text-text-2">{p.ms != null ? `${p.ms} ms` : NR}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : (
                    <div className="p-6 bg-surface rounded border border-line text-sm text-text-3">
                      No multi-probe trace preserved for this incident.
                    </div>
                  )}
                </div>
              )}

              {activeKind === 'diagnosis' && (
                <div className="flex flex-col gap-5 text-sm">
                  <h3 className="text-base font-semibold text-text">Diagnostic Root Cause Analysis</h3>
                  <dl className="grid grid-cols-1 sm:grid-cols-2 gap-y-3 gap-x-6 border-y border-line py-3">
                    <div>
                      <dt className="text-text-3 font-medium">Diagnosis Mode</dt>
                      <dd className="text-text font-semibold mt-0.5">{diagnosis?.provider_mode || currentRun.diag_mode || NR}</dd>
                    </div>
                    <div>
                      <dt className="text-text-3 font-medium">Model</dt>
                      <dd className="text-text font-semibold mt-0.5">
                        {diagnosis?.model || currentRun.model || ((diagnosis?.provider_mode || currentRun.diag_mode) === 'rule' ? 'none (rule-based)' : NR)}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-text-3 font-medium">Diagnosed Target File</dt>
                      <dd className="text-text mt-0.5">
                        <code>{diagnosis?.causes?.[0]?.file || NR}</code>
                      </dd>
                    </div>
                    <div>
                      <dt className="text-text-3 font-medium">Top-1 Localisation</dt>
                      <dd className="text-text font-semibold mt-0.5">
                        {diagnosis?.top1_hit === true ? 'hit' : diagnosis?.top1_hit === false ? 'miss' : NR}
                      </dd>
                    </div>
                  </dl>

                  {diagnosis?.causes?.[0]?.reason && (
                    <div>
                      <span className="text-text-3 font-medium block mb-1">Identified Root Cause</span>
                      <p className="text-text bg-surface p-4 rounded border border-line leading-relaxed">{diagnosis.causes[0].reason}</p>
                    </div>
                  )}
                </div>
              )}

              {activeKind === 'candidate_generation' && (
                <div className="flex flex-col gap-4 text-sm">
                  <h3 className="text-base font-semibold text-text">Candidate Patches</h3>
                  {candidates.length === 0 ? (
                    <p className="text-text-3">No candidate is recorded for this run.</p>
                  ) : (
                    <div role="region" tabIndex={0} aria-label="Candidate patches of this run" className="border border-line rounded overflow-x-auto">
                      <table className="w-full min-w-[480px] text-left text-sm border-collapse">
                        <thead className="bg-surface-2 text-text-3 border-b border-line">
                          <tr>
                            <th className="p-3 font-medium">Candidate</th>
                            <th className="p-3 font-medium">Written By</th>
                            <th className="p-3 font-medium">Diff Size</th>
                            <th className="p-3 font-medium">Decision</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-line text-sm">
                          {candidates.map((c, i) => (
                            <tr
                              key={`${c.candidate_id}-${i}`}
                              className={`transition-colors ${selectedCandIdx === i ? 'bg-selected font-medium' : 'hover:bg-surface-2/60'}`}
                            >
                              <td className="p-3 text-sm text-text">
                                <button type="button" onClick={() => selectCandidate(i)} title={c.candidate_id} className="min-h-9 text-lead-ink underline underline-offset-2">
                                  <code>Candidate #{i + 1}</code>
                                </button>
                              </td>
                              <td className="p-3 text-text-2">
                                {c.cohort === 'llm'
                                  ? `AI model (${c.patch_mode ?? 'mode not recorded'})`
                                  : `Hand-built: ${c.candidate_id.replace(/^F\d+-scripted-/, '').slice(0, 8)}`}
                                {c.offline_oracle_label && (
                                  <span
                                    className="ml-2 text-xs px-1.5 py-0.5 rounded bg-surface-2 text-text-3 border border-line"
                                    title="Post-hoc offline research label (never visible to runtime pipeline)"
                                  >
                                    post-hoc: {c.offline_oracle_label}
                                  </span>
                                )}
                              </td>
                              <td className="p-3 tabular-nums text-text-3">{c.diff_lines != null ? `${c.diff_lines} changed lines` : UNKNOWN}</td>
                              <td className="p-3">
                                <StatusBadge status={c.decision?.decision ?? 'not recorded'} />
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}

              {activeKind === 'validation' && (
                <div className="flex flex-col gap-4 text-sm">
                  <div className="flex items-center justify-between">
                    <h3 className="text-base font-semibold text-text">Execution Evidence: V0–V3 Validation Matrix</h3>
                    <span className="text-text-3 text-sm">{currentCandidate ? `Candidate #${selectedCandIdx + 1}` : 'No candidate'}</span>
                  </div>
                  <p className="text-text-2">
                    All gates execute inside an isolated Docker sandbox with <code>--network none</code>. A timeout or tool error is not a pass.
                  </p>
                  <div role="region" tabIndex={0} aria-label="Validation matrix" className="border border-line rounded overflow-x-auto">
                    <table className="w-full min-w-[560px] text-left text-sm border-collapse">
                      <thead className="bg-surface-2 text-text-3 border-b border-line">
                        <tr>
                          <th className="p-3 font-medium">Gate</th>
                          <th className="p-3 font-medium">Validation Objective</th>
                          <th className="p-3 font-medium">Outcome</th>
                          <th className="p-3 font-medium text-right">Duration</th>
                          <th className="p-3 font-medium">Findings / Log Summary</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-line text-sm">
                        {GATES.map((gate) => {
                          const g = currentCandidate?.gates?.[gate];
                          const status = g?.status ?? 'unknown';
                                            const duration = g ? fmtGateSeconds(status, g.seconds) : '–';
                          const findings = g ? gateFinding(status, g.log_tail, GATE_INFO[gate].pass) : 'No gate record (unknown)';
                          return (
                            <tr key={gate} className="hover:bg-surface-2/40">
                              <td className="p-3 font-bold text-text"><code>{gate}</code></td>
                              <td className="p-3 text-text-2">{GATE_INFO[gate].objective}</td>
                              <td className="p-3">
                                <StatusBadge status={status} />
                              </td>
                              <td className="p-3 text-right tabular-nums text-text-2">{duration}</td>
                              <td className="p-3 text-text-3 text-sm max-w-[340px] truncate" title={findings}>
                                {findings}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {activeKind === 'decision' && (
                <div className="flex flex-col gap-4 text-sm">
                  <h3 className="text-base font-semibold text-text">Deterministic Risk-Tier Decision</h3>
                  <dl className="grid grid-cols-1 sm:grid-cols-2 gap-y-3 gap-x-6 border-y border-line py-3">
                    <div>
                      <dt className="text-text-3 font-medium">Assigned Risk Tier</dt>
                      <dd className="text-text font-bold mt-0.5">{riskTierText}</dd>
                    </div>
                    <div>
                      <dt className="text-text-3 font-medium">Policy Action</dt>
                      <dd className="text-text font-bold mt-0.5">{decisionText}</dd>
                    </div>
                  </dl>
                  <div>
                    <span className="text-text-3 font-medium block mb-2">Decision Engine Reasons</span>
                    <ul className="list-disc list-inside space-y-1 text-text-2 bg-surface p-4 rounded border border-line">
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
                  <h3 className="text-base font-semibold text-text">Governance &amp; Approval Gate</h3>
                  <dl className="grid grid-cols-1 sm:grid-cols-2 gap-y-3 gap-x-6 border-y border-line py-3">
                    <div>
                      <dt className="text-text-3 font-medium">Policy Requirement</dt>
                      <dd className="text-text mt-0.5">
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
                      <dt className="text-text-3 font-medium">Recorded Approval</dt>
                      <dd className="text-text font-semibold mt-0.5">
                        {currentCandidate?.approval_source ?? 'none recorded'}
                        {currentCandidate?.approval_answer ? ` (answer: ${currentCandidate.approval_answer})` : ''}
                      </dd>
                    </div>
                  </dl>
                </div>
              )}

              {activeKind === 'deployment' && (
                <div className="flex flex-col gap-4 text-sm">
                  <h3 className="text-base font-semibold text-text">Deployment Execution</h3>
                  {!dep.deploy && (
                    <p className="text-text-3">
                      No deploy record for this candidate (deployment state: {deployText}).
                      {isObj(currentRun.deploy_artifact) && ' The run has a deploy record of another candidate; select it to see that record.'}
                      {!Array.isArray(currentRun.deployments) &&
                        ' This snapshot keeps only the last deploy record of each run, so an earlier deployment of the same run has no record here.'}
                    </p>
                  )}
                  <dl className="grid grid-cols-1 sm:grid-cols-2 gap-y-3 gap-x-6 border-y border-line py-3">
                    <div>
                      <dt className="text-text-3 font-medium">Target Service</dt>
                      <dd className="text-text font-semibold mt-0.5">order-service</dd>
                    </div>
                    <div>
                      <dt className="text-text-3 font-medium">New Image</dt>
                      <dd className="text-text mt-0.5 break-all">
                        <code>{str(dep.deploy?.new_image) ?? NR}</code>
                      </dd>
                    </div>
                    <div>
                      <dt className="text-text-3 font-medium">Previous Image Preserved</dt>
                      <dd className="text-text mt-0.5 break-all">
                        <code>{str(dep.deploy?.previous_image) ?? NR}</code>
                      </dd>
                    </div>
                    <div>
                      <dt className="text-text-3 font-medium">Build Time</dt>
                      <dd className="text-text tabular-nums mt-0.5">{dep.deploy ? fmtSecs(toNum(dep.deploy.build_s)) : NR}</dd>
                    </div>
                    <div>
                      <dt className="text-text-3 font-medium">Cut-Over</dt>
                      <dd className="text-text mt-0.5">
                        {dep.deploy?.cutover === true ? 'yes' : dep.deploy?.cutover === false ? 'no' : NR}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-text-3 font-medium">Swap to First Answer</dt>
                      <dd className="text-text tabular-nums mt-0.5">{dep.deploy ? fmtSecs(toNum(dep.deploy.swap_to_answer_s)) : NR}</dd>
                    </div>
                  </dl>
                </div>
              )}

              {activeKind === 'recovery' && (
                <div className="flex flex-col gap-4 text-sm">
                  <h3 className="text-base font-semibold text-text">Post-Deployment Health Window</h3>
                  {!dep.deploy ? (
                    <p className="text-text-2">
                      No health window for this candidate: no deploy record (deployment state: {deployText}).
                    </p>
                  ) : (
                    <dl className="grid grid-cols-1 sm:grid-cols-2 gap-y-3 gap-x-6 border-y border-line py-3">
                      <div>
                        <dt className="text-text-3 font-medium">Health Window</dt>
                        <dd className="text-text font-semibold mt-0.5">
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
                        <dt className="text-text-3 font-medium">Window Length</dt>
                        <dd className="text-text tabular-nums mt-0.5">
                          {fmtSecs(toNum(isObj(dep.deploy.health_window) ? dep.deploy.health_window.window_s : null))}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-text-3 font-medium">Recorded Outcome</dt>
                        <dd className="text-text mt-0.5">{str(dep.deploy.outcome) ?? NR}</dd>
                      </div>
                      <div>
                        <dt className="text-text-3 font-medium">Rollback Event</dt>
                        <dd className="text-text mt-0.5">
                          {dep.rollback ? (
                            <span className="text-danger-ink font-semibold">
                              {str(dep.rollback.reason) ?? 'reason not recorded'}; restored {str(dep.rollback.restored_image) ?? NR}
                            </span>
                          ) : (
                            <span className="text-text font-semibold">No rollback recorded</span>
                          )}
                        </dd>
                      </div>
                    </dl>
                  )}
                </div>
              )}

              {activeKind === 'evidence' && (
                <div className="flex flex-col gap-4 text-sm">
                  <h3 className="text-base font-semibold text-text">Audit &amp; Evidence Provenance</h3>
                  <dl className="grid grid-cols-1 sm:grid-cols-2 gap-y-3 gap-x-6 border-y border-line py-3">
                    <div>
                      <dt className="text-text-3 font-medium">Run Artifact Path</dt>
                      <dd className="text-text mt-0.5">
                        <code>runs/{currentRun.run_id}/</code>
                      </dd>
                    </div>
                    <div>
                      <dt className="text-text-3 font-medium">Evidence Record</dt>
                      <dd className="text-text mt-0.5">
                        <code>results/evidence.jsonl</code>
                      </dd>
                    </div>
                    <div>
                      <dt className="text-text-3 font-medium">Git Head of the Run</dt>
                      <dd className="text-text mt-0.5">
                        <code>{str(currentRun.provenance?.git_head) ?? NR}</code>
                      </dd>
                    </div>
                    <div>
                      <dt className="text-text-3 font-medium">Recorded Outcome</dt>
                      <dd className="text-text mt-0.5">
                        {str(currentRun.outcome) ?? NR}
                        {currentRun.outcome_detail ? ` (${currentRun.outcome_detail})` : ''}
                      </dd>
                    </div>
                  </dl>
                </div>
              )}
            </div>

            {/* Candidate diff */}
            <div className="flex min-w-0 flex-col gap-4">
              <div className="flex items-center justify-between pb-3 border-b border-line">
                <div className="flex items-center gap-2">
                  <FileCode size={18} className="text-lead-ink" aria-hidden="true" />
                  <h2 className="text-base font-semibold text-text">Candidate Diff</h2>
                </div>
                <div className="flex items-center gap-1.5" role="group" aria-label="Candidate patch selector">
                  {candidates.map((c, i) => (
                    <button
                      key={`${c.candidate_id}-${i}`}
                      type="button"
                      aria-pressed={selectedCandIdx === i}
                      aria-label={`Candidate #${i + 1}`}
                      onClick={() => selectCandidate(i)}
                      className={`h-9 min-w-9 rounded px-2.5 text-sm transition-colors ${
                        selectedCandIdx === i
                          ? 'bg-selected text-text font-bold border border-line-strong'
                          : 'bg-surface hover:bg-surface-2 text-text-3 border border-line'
                      }`}
                    >
                      #{i + 1}
                    </button>
                  ))}
                </div>
              </div>

              {currentCandidate ? (
                <div className="flex flex-col gap-3">
                  <div className="flex items-center justify-between text-sm text-text-3 gap-2">
                    <span className="truncate min-w-0" title={targetFilePath ?? undefined}>
                      Target: <code className="text-text-2 text-sm">{targetFilePath ? truncateMiddle(targetFilePath, 24) : NR}</code>
                    </span>
                    <span className="tabular-nums flex-shrink-0 whitespace-nowrap">
                      {currentCandidate.diff_lines != null ? `${currentCandidate.diff_lines} changed lines` : `changed lines: ${UNKNOWN}`}
                    </span>
                  </div>
                  {onSelectCandidate && (
                    <button
                      onClick={() => onSelectCandidate({ run_id: currentCandidate.run_id, candidate_id: currentCandidate.candidate_id })}
                      className="self-start min-h-9 px-2.5 rounded border border-line bg-page text-text-2 hover:bg-surface-2 hover:text-text transition-colors flex items-center gap-1.5 text-sm font-medium"
                    >
                      <span>Open in Patch Inspector</span>
                      <ArrowRight size={14} aria-hidden="true" />
                    </button>
                  )}
                  <DiffViewer diffText={currentCandidate.diff_snippet} filePath={targetFilePath} />
                </div>
              ) : (
                <div className="p-8 bg-surface rounded border border-line text-sm text-text-3 text-center">
                  No patch candidate recorded for this run.
                </div>
              )}
            </div>
            </div>
          </div>
          )}
        </div>
      )}
    />
  );
};
