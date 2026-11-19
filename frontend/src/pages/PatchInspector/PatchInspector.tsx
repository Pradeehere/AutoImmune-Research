import React, { useState, useMemo } from 'react';
import { CandidateRecord, RunRecord } from '../../types/evidence';
import { StatusBadge } from '../../components/common/StatusBadge';
import { DiffViewer } from '../../components/common/DiffViewer';
import { Search, Filter, Check, FileCode, ShieldAlert, Minus, AlertTriangle, ArrowRight } from 'lucide-react';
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
  const list = Array.isArray(candidates) ? candidates : [];
  const runById = useMemo(() => new Map((runs ?? []).map((r) => [r.run_id, r])), [runs]);

  // Filters
  const [faultFilter, setFaultFilter] = useState<string>('ALL');
  const [cohortFilter, setCohortFilter] = useState<string>('ALL');
  const [decisionFilter, setDecisionFilter] = useState<string>('ALL');
  const [searchQuery, setSearchQuery] = useState<string>('');

  // Selected record, keyed by (run_id, candidate_id)
  const [selectedKey, setSelectedKey] = useState<string>(() => {
    if (initialCandidate && list.some((c) => candidateKey(c) === candidateKey(initialCandidate))) {
      return candidateKey(initialCandidate);
    }
    const byId = initialCandidateId ? list.find((c) => c.candidate_id === initialCandidateId) : undefined;
    if (byId) return candidateKey(byId);
    // Open on the first AI-written record; the list order is the snapshot's.
    const first = list.find((c) => c.cohort === 'llm') ?? list[0];
    return first ? candidateKey(first) : '';
  });

  // Filtered candidate list
  const filteredCandidates = useMemo(() => {
    return list.filter((c) => {
      if (faultFilter !== 'ALL' && c.fault_id !== faultFilter) return false;
      if (cohortFilter !== 'ALL' && c.cohort !== cohortFilter) return false;
      if (decisionFilter === 'NONE' && c.decision?.decision) return false;
      if (decisionFilter !== 'ALL' && decisionFilter !== 'NONE' && c.decision?.decision !== decisionFilter) return false;
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase();
        const matchesId = c.candidate_id.toLowerCase().includes(q);
        const matchesRun = c.run_id.toLowerCase().includes(q);
        const matchesOracle = (c.offline_oracle_label || '').toLowerCase().includes(q);
        const matchesFile = (c.files_touched?.[0] || '').toLowerCase().includes(q);
        if (!matchesId && !matchesRun && !matchesOracle && !matchesFile) return false;
      }
      return true;
    });
  }, [list, faultFilter, cohortFilter, decisionFilter, searchQuery]);

  const currentCandidate = useMemo(() => {
    return list.find((c) => candidateKey(c) === selectedKey) || filteredCandidates[0] || list[0];
  }, [list, selectedKey, filteredCandidates]);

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

  return (
    <div className="flex flex-col flex-1 h-[calc(100dvh-56px)] overflow-hidden bg-page text-text">
      {/* Top Filter and Search Toolbar */}
      <div className="px-6 py-2 border-b border-line bg-surface flex flex-wrap items-center justify-between gap-3 text-sm">
        <div className="flex items-center gap-3 flex-wrap">
          <div className="flex items-center gap-1.5 font-medium text-text-2">
            <Filter size={15} strokeWidth={1.75} aria-hidden="true" />
            <span>Filter candidates:</span>
          </div>

          <label className="sr-only" htmlFor="fault-filter-select">Filter by Fault</label>
          <select
            id="fault-filter-select"
            value={faultFilter}
            onChange={(e) => setFaultFilter(e.target.value)}
            className="h-9 bg-page border border-line-strong rounded px-3 py-1 text-sm text-text focus:outline-none focus:ring-2 focus:ring-focus"
          >
            <option value="ALL">All Faults</option>
            {distinctFaults.map((f) => (
              <option key={f} value={f}>{f}</option>
            ))}
          </select>

          <label className="sr-only" htmlFor="cohort-filter-select">Filter by Cohort</label>
          <select
            id="cohort-filter-select"
            value={cohortFilter}
            onChange={(e) => setCohortFilter(e.target.value)}
            className="h-9 bg-page border border-line-strong rounded px-3 py-1 text-sm text-text focus:outline-none focus:ring-2 focus:ring-focus"
          >
            <option value="ALL">All Cohorts (Never pooled)</option>
            <option value="llm">AI-written patches</option>
            <option value="scripted">Hand-built patches</option>
          </select>

          <label className="sr-only" htmlFor="decision-filter-select">Filter by Decision</label>
          <select
            id="decision-filter-select"
            value={decisionFilter}
            onChange={(e) => setDecisionFilter(e.target.value)}
            className="h-9 bg-page border border-line-strong rounded px-3 py-1 text-sm text-text focus:outline-none focus:ring-2 focus:ring-focus"
          >
            <option value="ALL">All Decisions</option>
            <option value="AUTO_APPLY">AUTO_APPLY (Low tier)</option>
            <option value="ESCALATE">ESCALATE (Medium tier)</option>
            <option value="REJECT">REJECT (High tier)</option>
            <option value="NONE">No decision recorded</option>
          </select>

          <div className="relative">
            <Search size={15} className="absolute left-3 top-2.5 text-text-3" aria-hidden="true" />
            <input
              type="text"
              aria-label="Search candidate ID, oracle label, file"
              placeholder="Search candidate ID, oracle, file"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="h-9 bg-page border border-line-strong rounded pl-8 pr-3 text-sm text-text focus:outline-none focus:ring-2 focus:ring-focus w-64"
            />
          </div>

          <span className="text-text-3 tabular-nums text-sm">
            {filteredCandidates.length} of {list.length} candidate records
          </span>
        </div>
      </div>

      {/* Main Master-Detail Layout */}
      <div className="flex flex-1 overflow-hidden">
        {/* Left Aside: Candidate Selector List */}
        <aside className="w-[360px] border-r border-line bg-surface flex flex-col flex-shrink-0 overflow-hidden" aria-label="Candidates list">
          <div className="px-4 py-2.5 border-b border-line bg-surface-2 text-sm font-medium text-text-2 flex items-center justify-between">
            <span>Candidate Records</span>
            <span className="text-text-3 tabular-nums font-normal text-sm">one per run and candidate</span>
          </div>

          <div className="flex-1 overflow-y-auto divide-y divide-line" role="list">
            {filteredCandidates.length === 0 ? (
              <div className="p-6 text-sm text-text-3 text-center">
                No candidate patches match the selected filters.
              </div>
            ) : (
              filteredCandidates.map((c) => {
                const key = candidateKey(c);
                const isSelected = key === candidateKey(currentCandidate);
                const faultDisplay = faultName(runs, c.fault_id);
                const originDisplay = c.cohort === 'llm' ? 'AI-written patch' : 'Hand-built patch';
                const rowExcluded = runById.get(c.run_id)?.is_excluded === true;

                return (
                  <button
                    key={key}
                    role="listitem"
                    onClick={() => setSelectedKey(key)}
                    className={`w-full text-left px-4 py-3 min-h-[52px] text-sm transition-colors flex flex-col justify-center gap-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus focus-visible:ring-inset ${
                      isSelected
                        ? 'bg-selected text-text font-medium'
                        : 'hover:bg-surface-2 text-text-2'
                    }`}
                    aria-selected={isSelected}
                  >
                    {/* Line 1: Fault & Origin in plain words */}
                    <div className="flex items-center justify-between gap-2 w-full">
                      <span className="text-sm font-semibold text-text truncate">
                        {faultDisplay} · {originDisplay}
                      </span>
                      {rowExcluded && <span className="text-xs font-semibold text-warning-ink flex-shrink-0">excluded run</span>}
                    </div>

                    {/* Line 2: Decision · post-hoc oracle · middle-truncated candidate ID */}
                    <div className="flex items-center justify-between text-sm text-text-3 gap-2">
                      <span className="truncate">
                        {c.decision?.decision || 'no decision recorded'}
                        {c.offline_oracle_label ? ` · oracle: ${c.offline_oracle_label}` : ''}
                      </span>
                      <code className="text-sm text-text-3 flex-shrink-0" title={c.candidate_id}>
                        {truncateMiddle(c.candidate_id, 20)}
                      </code>
                    </div>

                    {/* Line 3: the run, since candidate ids repeat across runs */}
                    <code className="text-xs text-text-3 truncate" title={c.run_id}>
                      run {truncateMiddle(c.run_id, 40)}
                    </code>
                  </button>
                );
              })
            )}
          </div>
        </aside>

        {/* Right Main Pane */}
        <main className="flex-1 flex flex-col overflow-y-auto bg-page">
          {/* Candidate Header */}
          <div className="px-8 pt-6 pb-2">
            <h1 className="text-[28px] font-bold text-text tracking-tight leading-tight">
              {faultName(runs, currentCandidate.fault_id)}, {decisionText}
            </h1>
            <div className="flex items-center gap-3 text-sm text-text-3 mt-1.5 flex-wrap">
              <span>Candidate ID: <code className="text-text text-sm">{currentCandidate.candidate_id}</code></span>
              <span>•</span>
              <span>Run ID: <code className="text-text-2 text-sm">{currentCandidate.run_id}</code></span>
              <span>•</span>
              <span>Origin: <strong className="text-text font-medium">{cohortLabel}</strong></span>
              <span>•</span>
              <span>Target File: <code>{targetFile ?? 'not recorded'}</code></span>
              {onSelectRun && (
                <button
                  onClick={() => onSelectRun(currentCandidate.run_id)}
                  className="h-8 px-2.5 rounded border border-line bg-page text-text-2 hover:bg-surface-2 hover:text-text transition-colors flex items-center gap-1.5 text-sm font-medium"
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
          <section className="px-8 my-4" aria-label="Key Candidate Metrics">
            <div className="border-y border-line py-4 bg-surface/50 grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 divide-y md:divide-y-0 md:divide-x divide-line">
              <div className="px-4 py-2 first:pl-0 flex flex-col gap-1">
                <span className="text-sm text-text-3 font-medium">Policy Decision</span>
                <span className={`text-2xl font-bold tracking-tight ${
                  decisionText === 'AUTO_APPLY' ? 'text-success-ink' : decisionText === 'REJECT' ? 'text-danger-ink' : decisionText === 'ESCALATE' ? 'text-warning-ink' : 'text-text-2'
                }`}>
                  {decisionText}
                </span>
              </div>

              <div className="px-4 py-2 flex flex-col gap-1">
                <span className="text-sm text-text-3 font-medium">Assigned Risk Tier</span>
                <span className={`text-2xl font-bold tracking-tight ${
                  riskTier === 'LOW' ? 'text-success-ink' : riskTier === 'HIGH' ? 'text-danger-ink' : riskTier === 'MEDIUM' ? 'text-warning-ink' : 'text-text-2'
                }`}>
                  {riskTier}
                </span>
              </div>

              <div className="px-4 py-2 flex flex-col gap-1">
                <span className="text-sm text-text-3 font-medium">Gates Passed</span>
                <span className="text-2xl font-bold tracking-tight text-text tabular-nums">{gatesPassedCount}</span>
              </div>

              <div className="px-4 py-2 flex flex-col gap-1">
                <span className="text-sm text-text-3 font-medium">First Stop</span>
                <span className="text-base font-bold tracking-tight text-text">{firstStopLabel}</span>
              </div>

              <div className="px-4 py-2 flex flex-col gap-1">
                <span className="text-sm text-text-3 font-medium">Deployment Status</span>
                <span className={`text-2xl font-bold tracking-tight ${
                  deploymentStatus === 'promoted' ? 'text-success-ink' : deploymentStatus === 'rolled back' ? 'text-danger-ink' : 'text-text'
                }`}>
                  {deploymentStatus}
                </span>
              </div>

              <div className="px-4 py-2 last:pr-0 flex flex-col gap-1">
                <span className="text-sm text-text-3 font-medium">Post-Hoc Oracle Label</span>
                <span className="text-2xl font-bold tracking-tight text-text">{oracleLabel}</span>
              </div>
            </div>
          </section>

          {/* Main Inspection Area */}
          <div className="px-8 py-4 grid grid-cols-1 xl:grid-cols-12 gap-8 items-start">
            <div className="xl:col-span-7 flex flex-col gap-6">
              {/* V0-V3 Gate Matrix */}
              <div>
                <div className="flex items-center justify-between pb-3 border-b border-line mb-3">
                  <h2 className="text-[20px] font-semibold text-text">
                    V0–V3 Validation Gate Execution Matrix
                  </h2>
                  <span className="text-sm text-text-3">Docker sandbox: <code>--network none</code></span>
                </div>

                <div className="border border-line rounded overflow-x-auto">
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
                <h3 className="text-base font-semibold text-text mb-2">
                  Semgrep Differential Security Audit
                </h3>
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
                <h3 className="text-base font-semibold text-text mb-2">
                  Decision Engine Deterministic Rules
                </h3>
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
                  <h3 className="text-base font-semibold text-text mb-2">
                    Offline Oracle Evaluation Note
                  </h3>
                  <p className="text-sm text-text-2 bg-surface p-4 rounded border border-line leading-relaxed">
                    {currentCandidate.offline_oracle_note}
                  </p>
                </div>
              )}
            </div>

            {/* Diff */}
            <div className="xl:col-span-5 flex flex-col gap-4">
              <div className="flex items-center justify-between pb-3 border-b border-line">
                <div className="flex items-center gap-2">
                  <FileCode size={18} className="text-lead-ink" aria-hidden="true" />
                  <h3 className="text-base font-semibold text-text">Unified Candidate Diff</h3>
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
        </main>
      </div>
    </div>
  );
};
