import React, { useMemo } from 'react';
import { CandidateRecord, RunRecord } from '../../types/evidence';
import { DiffViewer } from '../../components/common/DiffViewer';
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
  const decisionText = currentCandidate.decision?.decision || 'No decision recorded';
  const oracleLabel = currentCandidate.offline_oracle_label || 'no label recorded';
  const cohortLabel = candidateOrigin(currentCandidate);
  const gatesPassedCount = gatesPassed(currentCandidate);
  const firstStopLabel = firstStopText(currentCandidate);
  const deploymentStatus = deployState(currentCandidate);
  const diffLines = currentCandidate.diff_lines;
  const v3 = currentCandidate.gates?.V3;
  const v3Status = v3?.status ?? 'unknown';
  const v3Pass = semgrepPass(v3?.log_tail);

  return (
    <MasterDetail {...frame}
      detail={(
        <div className="flex flex-col">
          {!filteredCandidates.includes(summaryCandidate) && <OutsideFilters what="candidate" onClear={() => setQuery(NO_FILTERS)} />}
          {/* Candidate Header */}
          <div className="px-4 pb-2 pt-4 sm:px-8 sm:pt-6">
            <h1 className="text-[22px] font-bold leading-tight tracking-tight text-text sm:text-[28px]">
              {faultName(runs, currentCandidate.fault_id)}, {decisionText}
            </h1>
            <div className="mt-1.5 flex flex-wrap items-center gap-x-6 gap-y-2 text-sm text-text-3">
              <span>Candidate ID: <code className="break-all text-sm text-text">{currentCandidate.candidate_id}</code></span>
              <span>Run ID: <code className="break-all text-sm text-text-2">{currentCandidate.run_id}</code></span>
              <span>Origin: <strong className="text-text font-medium">{cohortLabel}</strong></span>
              <span>Target File: <code className="break-all">{targetFile ?? 'not recorded'}</code></span>
              {onSelectRun && (
                <button
                  onClick={() => onSelectRun(currentCandidate.run_id)}
                  className="min-h-11 lg:min-h-9 px-2.5 rounded border border-line bg-page text-text-2 hover:bg-surface-2 hover:text-text transition-colors flex items-center gap-1.5 text-sm font-medium"
                >
                  <span>Open run in Pipeline Explorer</span>
                  <ArrowRight size={14} aria-hidden="true" />
                </button>
              )}
            </div>
            {excluded && (
              <div className="mt-3 p-3 bg-warning-tint/30 border border-warning-line/50 rounded flex items-start gap-2 text-sm">
                <AlertTriangle size={16} className="text-warning-ink flex-shrink-0 mt-0.5" aria-hidden="true" />
                <span className="text-text-2">
                  <strong className="text-warning-ink">Excluded run:</strong> this record's run is excluded from the analysis.{' '}
                  {currentRun?.exclusion_reason ?? 'No reason recorded.'}
                </span>
              </div>
            )}
          </div>

          {/* Key Figures Strip */}
          <section className="my-4 px-4 sm:px-8" aria-label="Key Candidate Metrics">
            <div className="border-y border-line grid grid-cols-2 bg-surface/50 py-2 sm:py-4 md:grid-cols-3 2xl:grid-cols-6">
              <div className="flex min-w-0 flex-col gap-1 p-3 sm:px-4 sm:py-2">
                <span className="text-sm text-text-3 font-medium">Policy Decision</span>
                <span className={`break-words text-lg font-bold tracking-tight sm:text-xl ${
                  decisionText === 'AUTO_APPLY' ? 'text-success-ink' : decisionText === 'REJECT' ? 'text-danger-ink' : decisionText === 'ESCALATE' ? 'text-warning-ink' : 'text-text-2'
                }`}>
                  {decisionText}
                </span>
              </div>

              <div className="flex min-w-0 flex-col gap-1 p-3 sm:px-4 sm:py-2">
                <span className="text-sm text-text-3 font-medium">Assigned Risk Tier</span>
                <span className={`break-words text-lg font-bold tracking-tight sm:text-xl ${
                  riskTier === 'LOW' ? 'text-success-ink' : riskTier === 'HIGH' ? 'text-danger-ink' : riskTier === 'MEDIUM' ? 'text-warning-ink' : 'text-text-2'
                }`}>
                  {riskTier}
                </span>
              </div>

              <div className="flex min-w-0 flex-col gap-1 p-3 sm:px-4 sm:py-2">
                <span className="text-sm text-text-3 font-medium">Gates Passed</span>
                <span className="break-words text-lg font-bold tracking-tight sm:text-xl text-text tabular-nums">{gatesPassedCount}</span>
              </div>

              <div className="flex min-w-0 flex-col gap-1 p-3 sm:px-4 sm:py-2">
                <span className="text-sm text-text-3 font-medium">First Stop</span>
                <span className="text-base font-bold tracking-tight text-text">{firstStopLabel}</span>
              </div>

              <div className="flex min-w-0 flex-col gap-1 p-3 sm:px-4 sm:py-2">
                <span className="text-sm text-text-3 font-medium">Deployment Status</span>
                <span className={`break-words text-lg font-bold tracking-tight sm:text-xl ${
                  deploymentStatus === 'promoted' ? 'text-success-ink' : deploymentStatus === 'rolled back' ? 'text-danger-ink' : 'text-text'
                }`}>
                  {deploymentStatus}
                </span>
              </div>

              <div className="flex min-w-0 flex-col gap-1 p-3 sm:px-4 sm:py-2">
                <span className="text-sm text-text-3 font-medium">Post-Hoc Oracle Label</span>
                <span className="break-words text-lg font-bold tracking-tight sm:text-xl text-text">{oracleLabel}</span>
              </div>
            </div>
          </section>

          {/* Main Inspection Area */}
          {!ready && detail.state !== 'ready' && currentCandidate.diff_snippet === undefined ? <DetailState state={detail.state} error={detail.error} retry={detail.retry} /> : (
          <div className="flex flex-col gap-10 px-4 py-4 sm:px-8">
            <div className="flex min-w-0 flex-col gap-6">
              {/* V0-V3 Gate Matrix */}
              <div>
                <div className="flex items-center justify-between pb-3 border-b border-line mb-3">
                  <h2 className="text-[20px] font-semibold text-text">
                    Validation Gates V0–V3
                  </h2>
                  <span className="text-sm text-text-3">Docker sandbox: <code>--network none</code></span>
                </div>

                <GateTable candidate={currentCandidate} label="Validation gates of this candidate" />
              </div>

              {/* Semgrep V3 */}
              <div>
                <h2 className="mb-2 text-base font-semibold text-text">
                  Semgrep Differential Security Audit
                </h2>
                {v3Status === 'fail' ? (
                  <div className="bg-danger-tint/20 border border-danger-line/40 rounded p-4 text-sm flex flex-col gap-2">
                    <div className="flex items-center gap-2 text-danger-ink font-semibold">
                      <ShieldAlert size={16} />
                      <span>New high-severity finding compared with the unpatched code</span>
                    </div>
                    <p className="text-text-2 leading-relaxed">
                      Gate V3 compares Semgrep findings with the unpatched code. Only <strong>NEW</strong> high-severity findings fail it.
                    </p>
                    <div className="bg-surface p-3 rounded border border-line text-sm text-danger-ink">
                      <code>{v3?.log_tail?.trim() || 'no log tail recorded'}</code>
                    </div>
                  </div>
                ) : v3Status === 'not_run' ? (
                  <div className="bg-surface border border-line rounded p-4 text-sm text-text-3 flex items-center justify-between">
                    <span>Semgrep differential scan was not executed because a prior gate stopped the candidate.</span>
                    <span className="text-text-3 font-medium flex items-center gap-1">
                      <Minus size={14} /> Not Executed
                    </span>
                  </div>
                ) : v3Status === 'pass' ? (
                  <div className="bg-surface border border-line rounded p-4 text-sm text-text-2 flex items-center justify-between gap-3">
                    <span className="min-w-0 [overflow-wrap:anywhere]">Compared with the unpatched code: {v3Pass.text}.</span>
                    <span className="text-success-ink font-semibold flex items-center gap-1">
                      <Check size={14} strokeWidth={2.5} /> {v3Pass.clean ? 'Clean' : 'Passed'}
                    </span>
                  </div>
                ) : (
                  <div className="bg-warning-tint/20 border border-warning-line/40 rounded p-4 text-sm text-text-2">
                    Semgrep did not complete (status {v3Status}). A tool error, a timeout or a missing record is not a pass.
                  </div>
                )}
              </div>

              {/* Decision reasons */}
              <div>
                <h2 className="mb-2 text-base font-semibold text-text">
                  Decision Engine Deterministic Rules
                </h2>
                <ul className="list-disc list-inside space-y-1.5 text-sm text-text-2 bg-surface p-4 rounded border border-line">
                  {currentCandidate.decision?.reasons && currentCandidate.decision.reasons.length > 0 ? (
                    currentCandidate.decision.reasons.map((r, i) => <li key={i}>{r}</li>)
                  ) : (
                    <li className="list-none text-text-3">No decision reasons recorded.</li>
                  )}
                </ul>
              </div>

              {/* Offline Oracle Note */}
              {currentCandidate.offline_oracle_note && (
                <div>
                  <h2 className="mb-2 text-base font-semibold text-text">
                    Offline Oracle Evaluation Note
                  </h2>
                  <p className="text-sm text-text-2 bg-surface p-4 rounded border border-line leading-relaxed">
                    {currentCandidate.offline_oracle_note}
                    {labelWithoutRun(currentCandidate) && <span className="mt-2 block font-medium text-text">No record of a hidden-test run exists for this label.</span>}
                  </p>
                </div>
              )}
            </div>

            {/* Diff */}
            <div className="flex min-w-0 flex-col gap-4">
              <div className="flex items-center justify-between pb-3 border-b border-line">
                <div className="flex items-center gap-2">
                  <FileCode size={18} className="text-lead-ink" aria-hidden="true" />
                  <h2 className="text-base font-semibold text-text">Candidate Diff</h2>
                </div>
                <span className="text-sm text-text-3 tabular-nums">
                  {diffLines == null ? `changed lines: ${UNKNOWN}` : `${diffLines} changed lines`}
                </span>
              </div>

              <div className="flex flex-col gap-3">
                <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-sm text-text-3">
                  <span className="min-w-0">File: <code className="break-all text-text-2 text-sm">{targetFile ?? 'not recorded'}</code></span>
                  <span>Cohort: <strong className="text-text-2 font-medium">{currentCandidate.cohort === 'llm' ? 'AI-written' : 'Hand-built'}</strong></span>
                </div>

                <DiffViewer diffText={currentCandidate.diff_snippet} filePath={targetFile} />
              </div>
            </div>
          </div>
          )}
        </div>
      )}
    />
  );
};
