import React, { useMemo } from 'react';
import { CandidateRecord, RunRecord } from '../../types/evidence';
import { StatusBadge } from '../../components/common/StatusBadge';
import { DiffViewer } from '../../components/common/DiffViewer';
import { DetailState, ListRow, MasterDetail } from '../../components/common/MasterDetail';
import { useRunDetail } from '../../lib/data';
import { useQuery } from '../../lib/router';
import { Search, Filter, RotateCcw, Check, FileCode, ShieldAlert, Minus, AlertTriangle, ArrowRight } from 'lucide-react';
import {
  GATES,
  UNKNOWN,
  candidateKey,
  candidateOrigin,
  deployState,
  faultName,
  firstStopText,
  fmtGateSeconds,
  gateFinding,
  gatesPassed,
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

const GATE_INFO: Record<string, { objective: string; pass: string }> = {
  V0: { objective: 'Clean git apply & Maven compile', pass: 'Patch applied and compiled (exit code 0)' },
  V1: { objective: 'Visible Target Reproduction Test', pass: 'Visible target test passed' },
  V2: { objective: 'Full Existing Regression Suite', pass: 'Full existing test suite passed' },
  V3: { objective: 'Semgrep Differential Security Analysis', pass: 'No new Semgrep findings' },
};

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
  const faultFilter = query.get('fault') ?? 'ALL';
  const cohortFilter = query.get('cohort') ?? 'ALL';
  const decisionFilter = query.get('decision') ?? 'ALL';
  const searchQuery = query.get('q') ?? '';
  const sort = query.get('sort') ?? '';

  // A record is (run_id, candidate_id). A link that names only one of the two opens the first record that has it.
  const summaryCandidate = useMemo(() => {
    const wanted = { run_id: query.get('run') ?? initialCandidate?.run_id, candidate_id: query.get('candidate') ?? initialCandidate?.candidate_id ?? initialCandidateId };
    const matches = (c: CandidateRecord) =>
      (!wanted.run_id || c.run_id === wanted.run_id) && (!wanted.candidate_id || c.candidate_id === wanted.candidate_id);
    const requested = wanted.run_id || wanted.candidate_id ? list.find(matches) : undefined;
    // Open on the first AI-written record; the list order is the snapshot's.
    return requested ?? list.find((c) => c.cohort === 'llm') ?? list[0];
  }, [list, query, initialCandidate, initialCandidateId]);
  const detail = useRunDetail(summaryCandidate ? runById.get(summaryCandidate.run_id) : undefined);
  const ready = detail.state === 'ready';
  const selectedKey = summaryCandidate ? candidateKey(summaryCandidate) : '';
  const currentCandidate = (summaryCandidate?.diff_snippet === undefined
    ? detail.run?.candidates?.find((c) => candidateKey(c) === selectedKey) : undefined) ?? summaryCandidate;

  // Filtered candidate list
  const filteredCandidates = useMemo(() => {
    const found = list.filter((c) => {
      if (faultFilter !== 'ALL' && c.fault_id !== faultFilter) return false;
      if (cohortFilter !== 'ALL' && c.cohort !== cohortFilter) return false;
      if (decisionFilter === 'NONE' && c.decision?.decision) return false;
      if (decisionFilter !== 'ALL' && decisionFilter !== 'NONE' && c.decision?.decision !== decisionFilter) return false;
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase();
        const matchesId = c.candidate_id.toLowerCase().includes(q);
        const matchesRun = c.run_id.toLowerCase().includes(q);
        const matchesOracle = (c.offline_oracle_label || '').toLowerCase().includes(q);
        const matchesFile = (c.files_touched ?? []).some((f) => String(f).toLowerCase().includes(q));
        if (!matchesId && !matchesRun && !matchesOracle && !matchesFile) return false;
      }
      return true;
    });
    const startedAt = (c: CandidateRecord) => Date.parse(runById.get(c.run_id)?.started_at ?? '') || 0;
    if (sort === 'newest') found.sort((x, y) => startedAt(y) - startedAt(x));
    if (sort === 'oldest') found.sort((x, y) => startedAt(x) - startedAt(y));
    if (sort === 'size') found.sort((x, y) => (y.diff_lines ?? -1) - (x.diff_lines ?? -1));
    return found;
  }, [list, runById, faultFilter, cohortFilter, decisionFilter, searchQuery, sort]);

  // Distinct faults for dropdown
  const distinctFaults = useMemo(() => {
    const set = new Set<string>();
    list.forEach((c) => {
      if (c.fault_id) set.add(c.fault_id);
    });
    return Array.from(set).sort();
  }, [list]);

  if (!currentCandidate) {
    return (
      <div className="flex-1 px-8 py-12 text-sm text-text-3">
        No candidate records in this snapshot.
      </div>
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

  const toolbar = (
    <div className="flex flex-wrap items-center gap-2 sm:gap-3">
      <div className="hidden items-center gap-1.5 font-medium text-text-2 sm:flex">
        <Filter size={15} strokeWidth={1.75} aria-hidden="true" />
        <span>Filter candidates:</span>
      </div>
      <label className="sr-only" htmlFor="fault-filter-select">Filter by Fault</label>
      <select id="fault-filter-select" value={faultFilter} onChange={(e) => setQuery({ fault: e.target.value === 'ALL' ? null : e.target.value })}
        className="h-11 min-w-0 flex-1 basis-[calc(50%-4px)] rounded border border-line-strong bg-page px-2 text-sm text-text sm:basis-44 sm:px-3 lg:h-9 lg:flex-none lg:basis-auto">
        <option value="ALL">All Faults</option>
        {distinctFaults.map((f) => <option key={f} value={f}>{f}</option>)}
      </select>
      <label className="sr-only" htmlFor="cohort-filter-select">Filter by Cohort</label>
      <select id="cohort-filter-select" value={cohortFilter} onChange={(e) => setQuery({ cohort: e.target.value === 'ALL' ? null : e.target.value })}
        className="h-11 min-w-0 flex-1 basis-full rounded border border-line-strong bg-page px-2 text-sm text-text sm:basis-52 sm:px-3 lg:h-9 lg:flex-none lg:basis-auto">
        <option value="ALL">All Cohorts (Never pooled)</option>
        <option value="llm">AI-written patches</option>
        <option value="scripted">Hand-built patches</option>
      </select>
      <label className="sr-only" htmlFor="decision-filter-select">Filter by Decision</label>
      <select id="decision-filter-select" value={decisionFilter} onChange={(e) => setQuery({ decision: e.target.value === 'ALL' ? null : e.target.value })}
        className="h-11 min-w-0 flex-1 basis-[calc(50%-4px)] rounded border border-line-strong bg-page px-2 text-sm text-text sm:basis-44 sm:px-3 lg:h-9 lg:flex-none lg:basis-auto">
        <option value="ALL">All Decisions</option>
        <option value="AUTO_APPLY">AUTO_APPLY (Low tier)</option>
        <option value="ESCALATE">ESCALATE (Medium tier)</option>
        <option value="REJECT">REJECT (High tier)</option>
        <option value="NONE">No decision recorded</option>
      </select>
      <label className="sr-only" htmlFor="candidate-sort-select">Order of the candidates</label>
      <select id="candidate-sort-select" value={sort} onChange={(e) => setQuery({ sort: e.target.value || null })}
        className="h-11 min-w-0 flex-1 basis-[calc(50%-4px)] rounded border border-line-strong bg-page px-2 text-sm text-text sm:basis-44 sm:px-3 lg:h-9 lg:flex-none lg:basis-auto">
        <option value="">Snapshot order</option>
        <option value="newest">Newest run first</option>
        <option value="oldest">Oldest run first</option>
        <option value="size">Largest diff first</option>
      </select>
      <div className="relative w-full sm:w-64">
        <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-text-3" aria-hidden="true" />
        <input type="search" aria-label="Search candidate ID, oracle label, file" placeholder="Search candidate ID, oracle, file" value={searchQuery}
          onChange={(e) => setQuery({ q: e.target.value || null })}
          className="h-11 w-full rounded border border-line-strong bg-page pl-8 pr-3 text-sm text-text lg:h-9" />
      </div>
      <span className="text-text-3 tabular-nums" role="status">{filteredCandidates.length} of {list.length} candidate records</span>
      {(faultFilter !== 'ALL' || cohortFilter !== 'ALL' || decisionFilter !== 'ALL' || searchQuery || sort) && (
        <button type="button" onClick={() => setQuery({ fault: null, cohort: null, decision: null, q: null, sort: null })}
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
          <ListRow key={key} selected={key === selectedKey}
            onOpen={() => setQuery({ run: c.run_id, candidate: c.candidate_id }, !(c.run_id === query.get('run') && c.candidate_id === query.get('candidate')))}>
            <span className="flex w-full items-center justify-between gap-2">
              <span className="truncate font-semibold text-text">{faultName(runs, c.fault_id)} · {c.cohort === 'llm' ? 'AI-written patch' : 'Hand-built patch'}</span>
              {runById.get(c.run_id)?.is_excluded === true && <span className="flex-shrink-0 text-xs font-semibold text-warning-ink">excluded run</span>}
            </span>
            <span className="flex w-full items-center justify-between gap-2 text-text-3">
              <span className="truncate">{c.decision?.decision || 'no decision recorded'}{c.offline_oracle_label ? ` · oracle: ${c.offline_oracle_label}` : ''}</span>
              <code className="flex-shrink-0" title={c.candidate_id}>{truncateMiddle(c.candidate_id, 20)}</code>
            </span>
            {/* The run, since candidate ids repeat across runs */}
            <code className="truncate text-xs text-text-3" title={c.run_id}>run {truncateMiddle(c.run_id, 40)}</code>
          </ListRow>
        );
      })}
    </ul>
  );

  return (
    <MasterDetail title="Patch Inspector" toolbar={toolbar} listLabel="Candidates list" detailOpen={query.has('candidate') || query.has('run')}
      onBack={() => setQuery({ run: null, candidate: null })} backLabel="All candidates" detailKey={selectedKey} list={rows}
      listHeading={<><span>Candidate Records</span><span className="font-normal text-text-3">one per run and candidate</span></>}
      detail={(
        <div className="flex flex-col">
          {/* Candidate Header */}
          <div className="px-4 pb-2 pt-4 sm:px-8 sm:pt-6">
            <h1 className="text-[22px] font-bold leading-tight tracking-tight text-text sm:text-[28px]">
              {faultName(runs, currentCandidate.fault_id)}, {decisionText}
            </h1>
            <div className="flex items-center gap-3 text-sm text-text-3 mt-1.5 flex-wrap">
              <span>Candidate ID: <code className="break-all text-sm text-text">{currentCandidate.candidate_id}</code></span>
              <span aria-hidden="true" className="hidden sm:inline">•</span>
              <span>Run ID: <code className="break-all text-sm text-text-2">{currentCandidate.run_id}</code></span>
              <span aria-hidden="true" className="hidden sm:inline">•</span>
              <span>Origin: <strong className="text-text font-medium">{cohortLabel}</strong></span>
              <span aria-hidden="true" className="hidden sm:inline">•</span>
              <span>Target File: <code className="break-all">{targetFile ?? 'not recorded'}</code></span>
              {onSelectRun && (
                <button
                  onClick={() => onSelectRun(currentCandidate.run_id)}
                  className="min-h-9 px-2.5 rounded border border-line bg-page text-text-2 hover:bg-surface-2 hover:text-text transition-colors flex items-center gap-1.5 text-sm font-medium"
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
                    V0–V3 Validation Gate Execution Matrix
                  </h2>
                  <span className="text-sm text-text-3">Docker sandbox: <code>--network none</code></span>
                </div>

                <div role="region" tabIndex={0} aria-label="Validation gates of this candidate" className="border border-line rounded overflow-x-auto">
                  <table className="w-full min-w-[640px] text-left text-sm border-collapse">
                    <thead className="bg-surface-2 text-text-3 border-b border-line">
                      <tr>
                        <th className="p-3 font-medium">Gate</th>
                        <th className="p-3 font-medium">Validation Objective</th>
                        <th className="p-3 font-medium">Outcome</th>
                        <th className="p-3 font-medium text-right">Duration</th>
                        <th className="p-3 font-medium">Log Findings / Error Summary</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line text-sm">
                      {GATES.map((gate) => {
                        const g = currentCandidate.gates?.[gate];
                        const status = g?.status ?? 'unknown';
                                        const duration = g ? fmtGateSeconds(status, g.seconds) : '–';
                        const findings = g ? gateFinding(status, g.log_tail, GATE_INFO[gate].pass) : 'No gate record (unknown)';
                        return (
                          <tr key={gate} className="hover:bg-surface-2/40">
                            <td className="p-3 font-bold text-text"><code>{gate}</code></td>
                            <td className="p-3 text-text">{GATE_INFO[gate].objective}</td>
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

              {/* Semgrep V3 */}
              <div>
                <h2 className="mb-2 text-base font-semibold text-text">
                  Semgrep Differential Security Audit
                </h2>
                {v3Status === 'fail' ? (
                  <div className="bg-danger-tint/20 border border-danger-line/40 rounded p-4 text-sm flex flex-col gap-2">
                    <div className="flex items-center gap-2 text-danger-ink font-semibold">
                      <ShieldAlert size={16} />
                      <span>New finding compared with the unpatched code</span>
                    </div>
                    <p className="text-text-2 leading-relaxed">
                      Gate V3 compares Semgrep findings with the unpatched code. Only <strong>NEW</strong> findings fail it.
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
                  <div className="bg-surface border border-line rounded p-4 text-sm text-text-2 flex items-center justify-between">
                    <span>No new findings compared with the unpatched code.</span>
                    <span className="text-success-ink font-semibold flex items-center gap-1">
                      <Check size={14} strokeWidth={2.5} /> Clean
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
                <div className="flex items-center justify-between text-sm text-text-3">
                  <span>File: <code className="text-text-2 text-sm">{targetFile ?? 'not recorded'}</code></span>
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
