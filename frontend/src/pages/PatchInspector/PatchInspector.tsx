import React, { useMemo } from 'react';
import { CandidateRecord, RunRecord } from '../../types/evidence';
import { DiffViewer } from '../../components/common/DiffViewer';
import { StatusBadge } from '../../components/common/StatusBadge';
import { AgentAnchor, CAST, cueForStage } from '../../components/agent';
import { RecordedChip } from '../../components/research/ResearchFrame';
import { GateTable } from '../../components/common/GateTable';
import { DetailMessage, DetailState, ListRow, MasterDetail, OutsideFilters } from '../../components/common/MasterDetail';
import { NamedOption } from '../../components/common/NamedOption';
import { useRunDetail } from '../../lib/data';
import { useQuery } from '../../lib/router';
import { Search, Filter, RotateCcw, Check, FileCode, ShieldAlert, Minus, AlertTriangle, ArrowRight } from 'lucide-react';
import {
  UNKNOWN,
  candidateKey,
  candidateOrigin,
  deployState,
  faultName,
  filterCandidates,
  firstStopText,
  gatesPassed,
  labelWithoutRun,
  semgrepPass,
  type CandidateRef,
} from '../../lib/evidence';

interface PatchInspectorProps {
  candidates: CandidateRecord[];
  /** Used for fault names and the excluded-run flag. */
  runs?: RunRecord[];
  /** The record to open: candidate ids repeat across runs, so a record is (run_id, candidate_id). */
  initialCandidate?: CandidateRef | null;
  /** Legacy: open the first record with this candidate id. */
  initialCandidateId?: string;
  onSelectRun?: (runId: string) => void;
}

// Truncate ID in middle so prefix and distinguishing suffix remain visible
function truncateMiddle(str: string, maxLen: number = 24): string {
  if (!str || str.length <= maxLen) return str;
  const charsToShow = maxLen - 3;
  const frontChars = Math.ceil(charsToShow / 2);
  const backChars = Math.floor(charsToShow / 2);
  return str.slice(0, frontChars) + '...' + str.slice(str.length - backChars);
}

const readFilters = (query: URLSearchParams) => ({
  fault: query.get('fault') ?? 'ALL', cohort: query.get('cohort') ?? 'ALL', decision: query.get('decision') ?? 'ALL', q: query.get('q') ?? '', sort: query.get('sort') ?? '',
});
const NO_FILTERS = { fault: null, cohort: null, decision: null, q: null, sort: null };
/** The key of a list row; candidate ids repeat across runs. */
const rowKey = (c: CandidateRef) => `${c.run_id}/${c.candidate_id}`;

export const PatchInspector: React.FC<PatchInspectorProps> = ({
  candidates,
  runs,
  initialCandidate,
  initialCandidateId,
  onSelectRun,
}) => {
  const list = useMemo(() => (Array.isArray(candidates) ? candidates : []), [candidates]);
  const runById = useMemo(() => new Map((runs ?? []).map((r) => [r.run_id, r])), [runs]);

  // Filters, order and selection are the page's address: a link or a reload shows the same view.
  const [query, setQuery] = useQuery();
  const { fault: faultFilter, cohort: cohortFilter, decision: decisionFilter, q: searchQuery, sort } = readFilters(query);
  const filteredCandidates = useMemo(() => filterCandidates(list, runById, readFilters(query)), [list, runById, query]);

  // A record is (run_id, candidate_id). A link that names only one of the two opens the first record that has it.
  const matching = (run: string | null | undefined, candidate: string | null | undefined) => (c: CandidateRecord) =>
    Boolean(run || candidate) && (!run || c.run_id === run) && (!candidate || c.candidate_id === candidate);
  const named = { run: query.get('run'), candidate: query.get('candidate') };
  const isNamed = Boolean(named.run || named.candidate);
  // Without a name the page opens the given candidate, else the first AI-written one of the list, else its first.
  const summaryCandidate = isNamed
    ? list.find(matching(named.run, named.candidate))
    : filteredCandidates.find(matching(initialCandidate?.run_id, initialCandidate?.candidate_id ?? initialCandidateId))
      ?? filteredCandidates.find((c) => c.cohort === 'llm') ?? filteredCandidates[0];
  /** A filter that excludes the open record closes it, so the list and the record beside it agree. */
  const changeFilters = (change: Record<string, string | null>) => {
    const next = new URLSearchParams(query);
    for (const [key, value] of Object.entries(change)) if (value) next.set(key, value); else next.delete(key);
    const keepsRecord = isNamed && filterCandidates(list, runById, readFilters(next)).includes(summaryCandidate as CandidateRecord);
    setQuery(keepsRecord ? change : { ...change, run: null, candidate: null });
  };
  const detail = useRunDetail(summaryCandidate ? runById.get(summaryCandidate.run_id) : undefined);
  const ready = detail.state === 'ready';
  const selectedKey = summaryCandidate ? candidateKey(summaryCandidate) : '';
  const currentCandidate = (summaryCandidate?.diff_snippet === undefined
    ? detail.run?.candidates?.find((c) => candidateKey(c) === selectedKey) : undefined) ?? summaryCandidate;

  // Distinct faults for dropdown
  const distinctFaults = useMemo(() => {
    const set = new Set<string>();
    list.forEach((c) => {
      if (c.fault_id) set.add(c.fault_id);
    });
    return Array.from(set).sort();
  }, [list]);

  if (list.length === 0) {
    return <div className="flex-1 px-8 py-12 text-sm text-text-3">No candidate records in this snapshot.</div>;
  }

  const toolbar = (
    <div className="flex flex-wrap items-center gap-2 sm:gap-3">
      <div className="hidden items-center gap-1.5 font-medium text-text-2 sm:flex">
        <Filter size={15} strokeWidth={1.75} aria-hidden="true" />
        <span>Filter candidates:</span>
      </div>
      <label className="sr-only" htmlFor="fault-filter-select">Filter by Fault</label>
      <select id="fault-filter-select" value={faultFilter} onChange={(e) => changeFilters({ fault: e.target.value === 'ALL' ? null : e.target.value })}
        className="h-11 min-w-0 flex-1 basis-[calc(50%-4px)] rounded border border-line-strong bg-page px-2 text-sm text-text sm:basis-44 sm:px-3 lg:h-9 lg:flex-none lg:basis-auto">
        <option value="ALL">All Faults</option>
        <NamedOption value={faultFilter} known={['ALL', ...distinctFaults]} />
        {distinctFaults.map((f) => <option key={f} value={f}>{f}</option>)}
      </select>
      <label className="sr-only" htmlFor="cohort-filter-select">Filter by Cohort</label>
      <select id="cohort-filter-select" value={cohortFilter} onChange={(e) => changeFilters({ cohort: e.target.value === 'ALL' ? null : e.target.value })}
        className="h-11 min-w-0 flex-1 basis-full rounded border border-line-strong bg-page px-2 text-sm text-text sm:basis-52 sm:px-3 lg:h-9 lg:flex-none lg:basis-auto">
        <option value="ALL">All Cohorts (Never pooled)</option>
        <NamedOption value={cohortFilter} known={['ALL', 'llm', 'scripted']} />
        <option value="llm">AI-written patches</option>
        <option value="scripted">Hand-built patches</option>
      </select>
      <label className="sr-only" htmlFor="decision-filter-select">Filter by Decision</label>
      <select id="decision-filter-select" value={decisionFilter} onChange={(e) => changeFilters({ decision: e.target.value === 'ALL' ? null : e.target.value })}
        className="h-11 min-w-0 flex-1 basis-[calc(50%-4px)] rounded border border-line-strong bg-page px-2 text-sm text-text sm:basis-44 sm:px-3 lg:h-9 lg:flex-none lg:basis-auto">
        <option value="ALL">All Decisions</option>
        <NamedOption value={decisionFilter} known={['ALL', 'AUTO_APPLY', 'ESCALATE', 'REJECT', 'NONE']} />
        <option value="AUTO_APPLY">AUTO_APPLY (Low tier)</option>
        <option value="ESCALATE">ESCALATE (Medium tier)</option>
        <option value="REJECT">REJECT (High tier)</option>
        <option value="NONE">No decision recorded</option>
      </select>
      <label className="sr-only" htmlFor="candidate-sort-select">Order of the candidates</label>
      <select id="candidate-sort-select" value={sort === 'newest' ? '' : sort} onChange={(e) => changeFilters({ sort: e.target.value || null })}
        className="h-11 min-w-0 flex-1 basis-[calc(50%-4px)] rounded border border-line-strong bg-page px-2 text-sm text-text sm:basis-44 sm:px-3 lg:h-9 lg:flex-none lg:basis-auto">
        <option value="">Newest first</option>
        <option value="oldest">Oldest first</option>
        <option value="size">Largest diff</option>
        <option value="snapshot">Snapshot order</option>
      </select>
      <div className="relative w-full sm:w-64">
        <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-text-3" aria-hidden="true" />
        <input type="search" aria-label="Search candidate ID, oracle label, file" placeholder="Search candidate ID, oracle, file" value={searchQuery}
          onChange={(e) => changeFilters({ q: e.target.value || null })}
          className="h-11 w-full rounded border border-line-strong bg-page pl-8 pr-3 text-sm text-text lg:h-9" />
      </div>
      <span className="text-text-3 tabular-nums" role="status">{filteredCandidates.length} of {list.length} candidate records</span>
      {(faultFilter !== 'ALL' || cohortFilter !== 'ALL' || decisionFilter !== 'ALL' || searchQuery || sort) && (
        <button type="button" onClick={() => setQuery(NO_FILTERS)}
          className="flex h-11 items-center gap-1.5 rounded border border-line bg-page px-3 text-text-2 hover:bg-surface-2 hover:text-text lg:h-9">
          <RotateCcw size={14} strokeWidth={1.75} aria-hidden="true" /> Clear filters
        </button>
      )}
    </div>
  );

  const rows = filteredCandidates.length === 0 ? (
    <p className="p-6 text-center text-sm text-text-3">No candidate patches match the selected filters.</p>
  ) : (
    <ul role="list" className="divide-y divide-line">
      {filteredCandidates.map((c) => {
        const key = candidateKey(c);
        return (
          <ListRow key={key} rowKey={rowKey(c)} selected={key === selectedKey}
            onOpen={() => setQuery({ run: c.run_id, candidate: c.candidate_id }, !(c.run_id === query.get('run') && c.candidate_id === query.get('candidate')))}>
            <span className="flex w-full items-center justify-between gap-2">
              <span className="min-w-0 break-words font-semibold text-text">{faultName(runs, c.fault_id)} · {c.cohort === 'llm' ? 'AI-written patch' : 'Hand-built patch'}</span>
              {runById.get(c.run_id)?.is_excluded === true && <span className="flex-shrink-0 text-xs font-semibold text-warning-ink">excluded run</span>}
            </span>
            <span className="flex w-full flex-wrap items-center justify-between gap-x-2 text-text-3">
              <span>{c.decision?.decision || 'no decision recorded'}{c.offline_oracle_label ? ` · oracle: ${c.offline_oracle_label}` : ''}</span>
              <code className="flex-shrink-0" title={c.candidate_id}>{truncateMiddle(c.candidate_id, 20)}</code>
            </span>
            {/* The run, since candidate ids repeat across runs */}
            <code className="truncate text-xs text-text-3" title={c.run_id}>run {truncateMiddle(c.run_id, 40)}</code>
          </ListRow>
        );
      })}
    </ul>
  );

  const frame = {
    title: 'Patch Inspector', toolbar, list: rows, listLabel: 'Candidates list', detailOpen: isNamed, backLabel: 'All candidates',
    detailKey: summaryCandidate ? rowKey(summaryCandidate) : '', onBack: () => setQuery({ run: null, candidate: null }),
    listHeading: <><span>Candidate Records</span><span className="font-normal text-text-3">one per run and candidate</span></>,
  };
  if (!currentCandidate || !summaryCandidate) {
    return (
      <MasterDetail {...frame} detail={isNamed ? (
        <DetailMessage heading="Candidate Not Found" action="Show all candidates" onAction={() => setQuery({ ...NO_FILTERS, run: null, candidate: null })}>
          <p>The snapshot has no such candidate record:</p>
          {named.candidate && <p>Candidate <code className="break-all">{named.candidate}</code></p>}
          {named.run && <p>Run <code className="break-all">{named.run}</code>{runById.has(named.run) ? (named.candidate ? '' : ', which recorded no candidate') : ', which is not in the snapshot'}</p>}
        </DetailMessage>
      ) : (
        <DetailMessage heading="No Matching Candidate" action="Clear filters" onAction={() => setQuery(NO_FILTERS)}>
          None of the {list.length} candidate records matches the selected filters.
        </DetailMessage>
      )} />
    );
  }

  const currentRun = runById.get(currentCandidate.run_id);
  const excluded = currentRun?.is_excluded === true;
  const targetFile = currentCandidate.files_touched?.[0] ?? null;
  const riskTier = currentCandidate.decision?.tier ? String(currentCandidate.decision.tier).toUpperCase() : 'NOT RECORDED';
  const decisionValue = currentCandidate.decision?.decision || null;
  const decisionText = decisionValue || 'No decision recorded';
  const oracleLabel = currentCandidate.offline_oracle_label || 'no label recorded';
  const cohortLabel = candidateOrigin(currentCandidate);
  const gatesPassedCount = gatesPassed(currentCandidate);
  const firstStopLabel = firstStopText(currentCandidate);
  const deploymentStatus = deployState(currentCandidate);
  const diffLines = currentCandidate.diff_lines;
  const v3 = currentCandidate.gates?.V3;
  const v3Status = v3?.status ?? 'unknown';
  const v3Pass = semgrepPass(v3?.log_tail);
  const files = Array.isArray(currentCandidate.files_touched) ? currentCandidate.files_touched : [];
  // The figure reads the record: the decision once one is recorded, the evidence before that. Both recorded, never live.
  const figure = decisionValue
    ? cueForStage('decision', `Decision: ${decisionText}`)
    : cueForStage('evidence', 'Reading the patch');

  return (
    <MasterDetail {...frame}
      detail={(
        <div className="flex flex-col">
          {!filteredCandidates.includes(summaryCandidate) && <OutsideFilters what="candidate" onClear={() => setQuery(NO_FILTERS)} />}
          {/* Candidate Header */}
          <div className="relative isolate px-4 pb-2 pt-4 sm:px-8 sm:pt-6">
            <div aria-hidden="true" className="grid-lines pointer-events-none absolute inset-0 -z-10 opacity-50" />
            <div className="flex items-start gap-6">
              <div className="min-w-0 flex-1">
                <div className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-2">
                  <span className="eyebrow">Recorded candidate · patch review</span>
                  <RecordedChip>Historical · not live</RecordedChip>
                </div>
                <h1 className="text-[22px] font-semibold leading-tight tracking-tight text-text sm:text-[28px]">
                  {faultName(runs, currentCandidate.fault_id)}, {decisionText}
                </h1>
                <div className="mt-2 flex flex-wrap items-center gap-x-6 gap-y-2 text-sm text-text-3">
                  <span>Candidate ID: <code className="break-all font-mono text-[13px] text-text">{currentCandidate.candidate_id}</code></span>
                  <span>Run ID: <code className="break-all font-mono text-[13px] text-text-2">{currentCandidate.run_id}</code></span>
                  <span>Origin: <strong className="font-medium text-text">{cohortLabel}</strong></span>
                  <span>Target File: <code className="break-all font-mono text-[13px]">{targetFile ?? 'not recorded'}</code></span>
                  {onSelectRun && (
                    <button
                      onClick={() => onSelectRun(currentCandidate.run_id)}
                      className="flex min-h-11 items-center gap-1.5 rounded-md border border-line-strong px-3 text-sm font-medium text-text-2 transition-colors hover:bg-surface-2 hover:text-text lg:min-h-9"
                    >
                      <span>Open run in Pipeline Explorer</span>
                      <ArrowRight size={14} aria-hidden="true" />
                    </button>
                  )}
                </div>
                {excluded && (
                  <div className="mt-3 flex items-start gap-2 rounded-lg border border-warning-line/50 bg-warning-tint/30 p-3 text-sm">
                    <AlertTriangle size={16} className="mt-0.5 flex-shrink-0 text-warning-ink" aria-hidden="true" />
                    <span className="text-text-2">
                      <strong className="text-warning-ink">Excluded run:</strong> this record's run is excluded from the analysis.{' '}
                      {currentRun?.exclusion_reason ?? 'No reason recorded.'}
                    </span>
                  </div>
                )}
              </div>
              <div className="hidden w-[260px] flex-shrink-0 sm:block">
                <AgentAnchor person={CAST.inspector} cue={figure} className="relative h-[160px] w-full" />
              </div>
            </div>
          </div>

          {/* Key Figures Strip */}
          <section className="my-4 px-4 sm:px-8" aria-label="Key Candidate Metrics">
            <div className="panel overflow-hidden">
              <div className="grid grid-cols-2 gap-px bg-line md:grid-cols-3 2xl:grid-cols-6">
                <Cell label="Policy Decision" tone={decisionText === 'AUTO_APPLY' ? 'success' : decisionText === 'REJECT' ? 'danger' : decisionText === 'ESCALATE' ? 'warning' : 'muted'}>{decisionText}</Cell>
                <Cell label="Assigned Risk Tier" tone={riskTier === 'LOW' ? 'success' : riskTier === 'HIGH' ? 'danger' : riskTier === 'MEDIUM' ? 'warning' : 'muted'}>{riskTier}</Cell>
                <Cell label="Gates Passed">{gatesPassedCount}</Cell>
                <Cell label="First Stop" small>{firstStopLabel}</Cell>
                <Cell label="Deployment Status" tone={deploymentStatus === 'promoted' ? 'success' : deploymentStatus === 'rolled back' ? 'danger' : undefined}>{deploymentStatus}</Cell>
                <Cell label="Post-Hoc Oracle Label">{oracleLabel}</Cell>
              </div>
            </div>
          </section>

          {/* Main Inspection Area */}
          {!ready && detail.state !== 'ready' && currentCandidate.diff_snippet === undefined ? <DetailState state={detail.state} error={detail.error} retry={detail.retry} /> : (
          <div className="flex flex-col gap-8 px-4 py-4 sm:px-8">
            <div className="grid min-w-0 grid-cols-1 items-start gap-6 2xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
              {/* V0-V3 Gate Matrix */}
              <section className="panel min-w-0 p-4 sm:p-5" aria-labelledby="gates-heading">
                <div className="mb-3 flex flex-wrap items-end justify-between gap-2 border-b border-line pb-3">
                  <div>
                    <p className="eyebrow">Gate evidence · executed in the sandbox</p>
                    <h2 id="gates-heading" className="mt-1 text-[20px] font-semibold tracking-tight text-text">
                      Validation Gates V0–V3
                    </h2>
                  </div>
                  <span className="text-sm text-text-3">Docker sandbox: <code>--network none</code></span>
                </div>

                <GateTable candidate={currentCandidate} label="Validation gates of this candidate" />
              </section>

              <div className="flex min-w-0 flex-col gap-6">
                {/* Decision, tier, reasons and approval */}
                <section className="panel p-4 sm:p-5" aria-labelledby="decision-heading">
                  <p className="eyebrow">Decision · fixed rules</p>
                  <h2 id="decision-heading" className="mb-3 mt-1 text-base font-semibold text-text">
                    Decision Engine Deterministic Rules
                  </h2>
                  <div className="mb-3 flex flex-wrap items-center gap-2">
                    <StatusBadge status={decisionValue ?? 'not recorded'} />
                    <span className="chip" data-tone={riskTier === 'LOW' ? 'success' : riskTier === 'HIGH' ? 'danger' : riskTier === 'MEDIUM' ? 'warning' : undefined}>Tier {riskTier}</span>
                  </div>
                  <ul className="list-inside list-disc space-y-1.5 rounded-lg border border-line bg-surface-2 p-4 text-sm text-text-2">
                    {currentCandidate.decision?.reasons && currentCandidate.decision.reasons.length > 0 ? (
                      currentCandidate.decision.reasons.map((r, i) => <li key={i}>{r}</li>)
                    ) : (
                      <li className="list-none text-text-3">No decision reasons recorded.</li>
                    )}
                  </ul>
                  <dl className="mt-4 grid grid-cols-1 gap-x-6 gap-y-3 border-t border-line pt-3 text-sm sm:grid-cols-2">
                    <div>
                      <dt className="text-[13px] font-medium text-text-3">Approval</dt>
                      <dd className="mt-0.5 text-text">
                        {decisionValue === 'ESCALATE'
                          ? 'Required: an escalated patch deploys only after a person approves it'
                          : decisionValue === 'AUTO_APPLY'
                          ? 'Not required (AUTO_APPLY)'
                          : decisionValue === 'REJECT'
                          ? 'Not applicable: a REJECT is never deployed'
                          : 'Unknown: no decision recorded'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[13px] font-medium text-text-3">Recorded approval</dt>
                      <dd className="mt-0.5 font-mono text-[13px] text-text">
                        {currentCandidate.approval_source ?? 'none recorded'}
                        {currentCandidate.approval_answer ? ` (answer: ${currentCandidate.approval_answer})` : ''}
                      </dd>
                    </div>
                  </dl>
                </section>

                {/* Semgrep V3 */}
                <section className="panel p-4 sm:p-5" aria-labelledby="security-heading">
                  <p className="eyebrow">V3 · security findings</p>
                  <h2 id="security-heading" className="mb-3 mt-1 text-base font-semibold text-text">
                    Semgrep Differential Security Audit
                  </h2>
                  {v3Status === 'fail' ? (
                    <div className="flex flex-col gap-2 rounded-lg border border-danger-line/50 bg-danger-tint/30 p-4 text-sm">
                      <div className="flex items-center gap-2 font-semibold text-danger-ink">
                        <ShieldAlert size={16} aria-hidden="true" />
                        <span>New high-severity finding compared with the unpatched code</span>
                      </div>
                      <p className="leading-relaxed text-text-2">
                        Gate V3 compares Semgrep findings with the unpatched code. Only <strong>NEW</strong> high-severity findings fail it.
                      </p>
                      <div className="rounded-md border border-line bg-page p-3 font-mono text-[13px] text-danger-ink [overflow-wrap:anywhere]">
                        <code>{v3?.log_tail?.trim() || 'no log tail recorded'}</code>
                      </div>
                    </div>
                  ) : v3Status === 'not_run' ? (
                    <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-surface-2 p-4 text-sm text-text-3">
                      <span>Semgrep differential scan was not executed because a prior gate stopped the candidate.</span>
                      <span className="flex items-center gap-1 font-medium text-text-3">
                        <Minus size={14} aria-hidden="true" /> Not Executed
                      </span>
                    </div>
                  ) : v3Status === 'pass' ? (
                    <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-surface-2 p-4 text-sm text-text-2">
                      <span className="min-w-0 [overflow-wrap:anywhere]">Compared with the unpatched code: {v3Pass.text}.</span>
                      <span className="flex items-center gap-1 font-semibold text-success-ink">
                        <Check size={14} strokeWidth={2.5} aria-hidden="true" /> {v3Pass.clean ? 'Clean' : 'Passed'}
                      </span>
                    </div>
                  ) : (
                    <div className="rounded-lg border border-warning-line/50 bg-warning-tint/30 p-4 text-sm text-text-2">
                      Semgrep did not complete (status {v3Status}). A tool error, a timeout or a missing record is not a pass.
                    </div>
                  )}
                </section>

                {/* Offline Oracle Note */}
                {currentCandidate.offline_oracle_note && (
                  <section className="panel-quiet p-4 sm:p-5" aria-labelledby="oracle-heading">
                    <p className="eyebrow">Post-hoc · never seen by the pipeline</p>
                    <h2 id="oracle-heading" className="mb-2 mt-1 text-base font-semibold text-text">
                      Offline Oracle Evaluation Note
                    </h2>
                    <p className="text-sm leading-relaxed text-text-2">
                      {currentCandidate.offline_oracle_note}
                      {labelWithoutRun(currentCandidate) && <span className="mt-2 block font-medium text-text">No record of a hidden-test run exists for this label.</span>}
                    </p>
                  </section>
                )}
              </div>
            </div>

            {/* Diff */}
            <section className="flex min-w-0 flex-col gap-4" aria-labelledby="diff-heading">
              <div className="flex flex-wrap items-end justify-between gap-2 border-b border-line pb-3">
                <div>
                  <p className="eyebrow">Patch · as recorded</p>
                  <div className="mt-1 flex items-center gap-2">
                    <FileCode size={18} className="text-text-3" aria-hidden="true" />
                    <h2 id="diff-heading" className="text-[20px] font-semibold tracking-tight text-text">Candidate Diff</h2>
                  </div>
                </div>
                <span className="font-mono text-[12px] tabular-nums text-text-3">
                  {diffLines == null ? `changed lines: ${UNKNOWN}` : `${diffLines} changed lines`}
                </span>
              </div>

              <div className="flex flex-col gap-3">
                <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-sm text-text-3">
                  <span className="min-w-0">File: <code className="break-all font-mono text-[13px] text-text-2">{targetFile ?? 'not recorded'}</code>
                    {files.length > 1 && <span className="ml-2 font-mono text-[12px]">(+{files.length - 1} more {files.length === 2 ? 'file' : 'files'} touched)</span>}
                  </span>
                  <span>Cohort: <strong className="font-medium text-text-2">{currentCandidate.cohort === 'llm' ? 'AI-written' : 'Hand-built'}</strong></span>
                </div>

                <DiffViewer diffText={currentCandidate.diff_snippet} filePath={targetFile} />
              </div>
            </section>
          </div>
          )}
        </div>
      )}
    />
  );
};

const Cell: React.FC<{ label: string; children: React.ReactNode; tone?: 'success' | 'danger' | 'warning' | 'muted'; small?: boolean }> = ({ label, children, tone, small }) => (
  <div className="flex min-w-0 flex-col gap-1.5 bg-surface p-3 sm:px-4">
    <span className="text-[13px] font-medium text-text-3">{label}</span>
    <span className={`break-words font-mono font-semibold tracking-tight ${small ? 'text-sm' : 'text-base sm:text-lg'} ${
      tone === 'danger' ? 'text-danger-ink' : tone === 'warning' ? 'text-warning-ink' : tone === 'success' ? 'text-success-ink' : tone === 'muted' ? 'text-text-2' : 'text-text'}`}>
      {children}
    </span>
  </div>
);
