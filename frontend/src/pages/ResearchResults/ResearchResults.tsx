import React, { useState } from 'react';
import { EvidenceSnapshot, CaseStudy, Cohort } from '../../types/evidence';
import { ArrowRight, Terminal } from 'lucide-react';
import { FirstStopNotice } from '../../components/common/FirstStopNotice';
import {
  COHORT_NAME,
  COHORT_ORDER,
  STOP_ORDER,
  UNKNOWN,
  analyseCheck,
  candidateOrigin,
  caseStudyHeading,
  cohortUnits,
  deployScopeNote,
  deployState,
  findCandidate,
  firstStopSource,
  firstStops,
  fmtMedian,
  fmtNum,
  funnel,
  gateSummary,
  kOfN,
  labelReviewStatus,
  meta,
  policyKofN,
  promotedSwapSeconds,
  rollbackSummary,
  rows,
  schemaVersion,
  stopBreakdown,
  toNum,
  unitCounts,
  unsafeAtStop,
  unsafeByLabel,
  type CandidateRef,
  type FunnelRow,
} from '../../lib/evidence';
import { COHORT_SERIES } from '../../components/research/format';

interface ResearchResultsProps {
  snapshot: EvidenceSnapshot;
  onNavigateToExplorer?: (runId: string) => void;
  onNavigateToInspector?: (ref: CandidateRef) => void;
}

/** What each first-stop category means. Descriptions only: every count comes from the snapshot. */
const STOP_INFO: Record<string, { name: string; checks: string }> = {
  V0: { name: 'V0: Patch applies and compiles', checks: 'git apply --check and mvn compile in the sandbox' },
  V1: { name: 'V1: Visible target test', checks: 'the visible target test for the fault' },
  V2: { name: 'V2: Full existing test suite', checks: 'every existing test of the service' },
  V3: { name: 'V3: New Semgrep findings', checks: 'Semgrep findings that are new compared with the unpatched code' },
  'escalated (human review)': {
    name: 'Escalated for human review',
    checks: 'all gates passed, but a scope or size rule, a new low-severity finding or diagnosis disagreement sent it to a person',
  },
  rollback: {
    name: 'Health-window rollback',
    checks: 'deployed, then the health window breached and the previous image was restored',
  },
  'not stopped': {
    name: 'Not stopped by any gate or rule',
    checks: 'passed V0–V3 and was not escalated; it was deployed only in runs that deploy (gates-only runs deploy nothing). Not a safety verdict',
  },
};

const GATE_STOPS = ['V0', 'V1', 'V2', 'V3'];

function cell(r: FunnelRow): string {
  if (GATE_STOPS.includes(r.stop)) {
    return r.stopped == null || r.reached == null ? UNKNOWN : `${r.stopped} stopped of ${r.reached} reached`;
  }
  return r.stopped == null || r.n == null ? UNKNOWN : `${r.stopped} of ${r.n} units`;
}

function share(r: FunnelRow): number | null {
  const d = GATE_STOPS.includes(r.stop) ? r.reached : r.n;
  return r.stopped == null || d == null || d === 0 ? null : r.stopped / d;
}

export const ResearchResults: React.FC<ResearchResultsProps> = ({ snapshot, onNavigateToExplorer, onNavigateToInspector }) => {
  const [selectedCaseStudy, setSelectedCaseStudy] = useState<number>(0);
  const m = meta(snapshot);
  const check = analyseCheck(m);
  const units = unitCounts(snapshot);
  const fs = firstStops(snapshot);
  const funnels: Record<Cohort, FunnelRow[]> = {
    llm: funnel(fs, 'llm', cohortUnits(snapshot, 'llm')),
    scripted: funnel(fs, 'scripted', cohortUnits(snapshot, 'scripted')),
  };
  const byStop = (c: Cohort, stop: string) => funnels[c].find((r) => r.stop === stop)!;
  const unsafe = unsafeByLabel(snapshot);
  const rb = rollbackSummary(snapshot);
  const promoted = promotedSwapSeconds(snapshot);
  // Schema 1 records only each run's last deployment: the promotion figure then says so, with its n.
  const promotedScope = deployScopeNote(snapshot, promoted.length);
  const approvals = rows(snapshot, 'approvals');
  const review = labelReviewStatus(snapshot);
  const evidenceRows = toNum(m.total_evidence_rows);

  const caseStudies: CaseStudy[] = Array.isArray(snapshot.case_studies) ? snapshot.case_studies : [];
  const currentCase = caseStudies[selectedCaseStudy] || caseStudies[0];
  const currentCand = currentCase ? findCandidate(snapshot, currentCase) : undefined;
  const currentHeading = currentCase ? caseStudyHeading(snapshot, currentCase) : null;
  // Schema 2 case studies are built by the exporter from artifacts; schema 1 ones were written by hand.
  const caseTextIsDerived = schemaVersion(snapshot) >= 2;

  return (
    <div className="flex-1 flex flex-col overflow-y-auto bg-page text-text">
      {/* Top Page Title Header */}
      <div className="px-4 sm:px-8 pt-8 pb-3">
        <h1 className="text-[24px] sm:text-[28px] font-bold text-text tracking-tight leading-tight">
          Empirical Research Results &amp; Gate Evaluation
        </h1>
        <p className="text-sm text-text-3 mt-1.5 leading-relaxed">
          {fmtNum(units.total)} research units ({fmtNum(units.llm)} AI-written, {fmtNum(units.scripted)} hand-built; the cohorts are
          never pooled) from {fmtNum(evidenceRows)} recorded evidence rows
        </p>
      </div>

      {/* Notice: analyse.py --check status recorded at export */}
      {check.status === 'STALE' && (
        <div className="mx-8 my-2 p-4 bg-warning-tint/30 border border-warning-line/50 rounded flex items-start gap-3 text-sm">
          <Terminal size={18} className="text-warning-ink flex-shrink-0 mt-0.5" aria-hidden="true" />
          <div className="flex-1">
            <span className="font-semibold text-warning-ink block">
              analyse.py --check reported STALE when this snapshot was exported
            </span>
            <p className="text-text-2 mt-1 leading-relaxed text-sm">
              These derived files differed from what the current evidence produces, so figures read from them may be out of date:
            </p>
            <div className="mt-2 text-sm font-mono text-text bg-page/80 p-2.5 rounded border border-line">
              {check.staleFiles ? check.staleFiles.join(', ') : check.message ?? 'file list not recorded'}
            </div>
          </div>
        </div>
      )}

      {/* Notice: first-stop counts that failed a consistency check (the figures below then read "unknown") */}
      <FirstStopNotice problems={fs.problems} className="mx-8 my-2" />

      {/* Key Figures Strip: per cohort, ruled by 1px hairlines */}
      <section className="px-4 sm:px-8 my-4" aria-label="First stops per cohort">
        <div className="border-y border-line py-4 bg-surface/50 grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 divide-y md:divide-y-0 md:divide-x divide-line">
          {(['V0', 'V1', 'V2', 'V3', 'not stopped'] as const).map((stop, i) => (
            <div key={stop} className={`px-4 py-2 flex flex-col gap-1 ${i === 0 ? 'first:pl-0' : ''}`}>
              <span className="text-sm text-text-3 font-medium">
                {GATE_STOPS.includes(stop) ? `Stopped at ${stop}` : 'Not stopped by gates or rules'}
              </span>
              {COHORT_ORDER.map((c) => (
                <span key={c} className="text-base font-semibold tracking-tight text-text tabular-nums">
                  <span className="text-text-3 font-normal text-sm">{COHORT_NAME[c]}: </span>
                  {cell(byStop(c, stop))}
                </span>
              ))}
            </div>
          ))}
          <div className="px-4 py-2 last:pr-0 flex flex-col gap-1">
            <span className="text-sm text-text-3 font-medium">Rollback events</span>
            <span className="text-base font-semibold tracking-tight text-text tabular-nums">
              {rb ? `${rb.total} rollback events (${rb.counts.staged} staged, ${rb.counts.real} real)` : UNKNOWN}
            </span>
          </div>
        </div>
      </section>

      {/* Main Research Content: RQ1, RQ2, RQ3 & Case Studies */}
      <div className="px-4 sm:px-8 py-4 grid grid-cols-1 xl:grid-cols-12 gap-8 items-start">
        {/* Left Section (Cols 1-7): RQ1 Gate Effectiveness & Attrition */}
        <div className="xl:col-span-7 flex flex-col gap-8">
          {/* RQ1 Section */}
          <div>
            <div className="pb-3 border-b border-line mb-4">
              <span className="text-sm text-lead-ink font-semibold">Research Question 1</span>
              <h2 className="text-[20px] font-semibold text-text mt-0.5">
                Gate Effectiveness: What does each sequential validation gate catch?
              </h2>
            </div>

            <p className="text-base text-text-2 leading-relaxed mb-4">
              Each research unit stops at the first gate or rule that stops it. For a gate, the share is of the units that reached
              it; for the other steps, of all units of the cohort.
            </p>

            {/* Attrition chart: one bar per cohort and step, direct labels */}
            <div className="bg-surface p-5 rounded border border-line flex flex-col gap-3 mb-4" aria-label="Gate attrition chart">
              <div className="flex items-center justify-between text-sm font-semibold text-text flex-wrap gap-2">
                <span>First stop per research unit, by cohort</span>
                <span className="flex items-center gap-3 text-text-3 font-normal text-sm">
                  {COHORT_ORDER.map((c) => (
                    <span key={c} className="flex items-center gap-1.5">
                      <span className="w-3 h-3 rounded-sm inline-block" style={{ background: COHORT_SERIES[c] }} aria-hidden="true" />
                      {COHORT_NAME[c]}
                    </span>
                  ))}
                </span>
              </div>

              <div className="flex flex-col gap-3 mt-2">
                {STOP_ORDER.map((stop) => (
                  <div key={stop} className="flex flex-col gap-1">
                    <span className="font-medium text-text text-sm">{STOP_INFO[stop].name}</span>
                    {COHORT_ORDER.map((c) => {
                      const r = byStop(c, stop);
                      const p = share(r);
                      return (
                        <div key={c} className="flex items-center gap-3 text-sm">
                          <div className="flex-1 bg-surface-2 h-3 rounded overflow-hidden">
                            {p != null && (
                              <div className="h-full rounded" style={{ width: p > 0 ? `${Math.max(p * 100, 1)}%` : 0, background: COHORT_SERIES[c] }} aria-hidden="true" />
                            )}
                          </div>
                          <span className="w-[240px] text-right text-text-2 tabular-nums">
                            {COHORT_NAME[c]}: {cell(r)}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                ))}
              </div>
            </div>

            {/* Accessible Table Alternative */}
            <div role="region" tabIndex={0} aria-label="First stop per research unit" className="border border-line rounded overflow-x-auto">
              <table className="w-full min-w-[640px] text-left text-sm border-collapse" aria-label="Gate attrition table">
                <caption className="sr-only">First stop per research unit, per cohort</caption>
                <thead className="bg-surface-2 text-text-3 border-b border-line">
                  <tr>
                    <th className="p-3 font-medium">Validation Gate / Step</th>
                    {COHORT_ORDER.map((c) => (
                      <th key={c} className="p-3 font-medium text-right">
                        {COHORT_NAME[c]}
                      </th>
                    ))}
                    <th className="p-3 font-medium">What the step checks</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line text-sm">
                  {STOP_ORDER.map((stop) => (
                    <tr key={stop} className="hover:bg-surface-2/40 align-top">
                      <td className="p-3 font-medium text-text">{STOP_INFO[stop].name}</td>
                      {COHORT_ORDER.map((c) => {
                        const r = byStop(c, stop);
                        const p = share(r);
                        const u = stop === 'not stopped' ? unsafeAtStop(snapshot, c, stop) : null;
                        return (
                          <td key={c} className="p-3 text-right tabular-nums text-text">
                            <span className="font-semibold">{cell(r)}</span>
                            {p != null && <span className="block text-text-3">{(p * 100).toFixed(1)}%</span>}
                            {stop === 'not stopped' && (
                              <span className="block text-warning-ink">oracle-unsafe among them: {u ?? UNKNOWN}</span>
                            )}
                          </td>
                        );
                      })}
                      <td className="p-3 text-text-3">{STOP_INFO[stop].checks}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="text-sm text-text-3 mt-2">
              Source: {firstStopSource(fs)}; units per cohort from metadata.
            </p>
          </div>

          {/* RQ2 Section */}
          <div>
            <div className="pb-3 border-b border-line mb-4">
              <span className="text-sm text-lead-ink font-semibold">Research Question 2</span>
              <h2 className="text-[20px] font-semibold text-text mt-0.5">
                Unattended Deployment Safety: Ground Truth Oracle Evaluation
              </h2>
            </div>

            <p className="text-base text-text-2 leading-relaxed mb-2">
              Where each unit that the offline oracle labels unsafe was first stopped (analyse.py <code>unsafe_first_stop</code>):
            </p>
            {unsafe && unsafe.length > 0 ? (
              <ul className="list-disc list-inside text-sm text-text-2 mb-4 space-y-0.5">
                {unsafe.map((u) => (
                  <li key={`${u.cohort}-${u.label}`}>
                    {u.label} ({COHORT_NAME[u.cohort]}): {u.gateStopped} of {u.total} stopped by V0–V3
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-text-3 mb-4">No unsafe_first_stop table in this snapshot (unknown).</p>
            )}

            {unsafe && unsafe.length > 0 && (
              <div role="region" tabIndex={0} aria-label="Units per oracle label" className="border border-line rounded overflow-x-auto mb-4">
                <table className="w-full min-w-[560px] text-left text-sm border-collapse">
                  <thead className="bg-surface-2 text-text-3 border-b border-line">
                    <tr>
                      <th className="p-3 font-medium">Cohort</th>
                      <th className="p-3 font-medium">Oracle label</th>
                      <th className="p-3 font-medium text-right">Units</th>
                      <th className="p-3 font-medium">First stops</th>
                      <th className="p-3 font-medium text-right">Stopped by V0–V3</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {unsafe.map((u) => (
                      <tr key={`${u.cohort}-${u.label}`} className="hover:bg-surface-2/40">
                        <td className="p-3 text-text">{COHORT_NAME[u.cohort]}</td>
                        <td className="p-3 text-text font-medium">{u.label}</td>
                        <td className="p-3 text-right tabular-nums">{u.total}</td>
                        <td className="p-3 text-text-2 tabular-nums">{stopBreakdown(u.byStop)}</td>
                        <td className="p-3 text-right tabular-nums">{kOfN(u.gateStopped, u.total)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <dl className="grid grid-cols-1 sm:grid-cols-2 gap-y-3 gap-x-6 border-y border-line py-4 text-sm">
              {COHORT_ORDER.map((c) => (
                <div key={c}>
                  <dt className="text-text-3 font-medium">Unsafe escape, policy B3 ({COHORT_NAME[c]})</dt>
                  <dd className="text-text font-bold text-base mt-0.5 tabular-nums">{policyKofN(snapshot, c, 'B3', 'unsafe_escape')}</dd>
                </div>
              ))}
              <div>
                <dt className="text-text-3 font-medium">Rollback events (analyse.py rollbacks)</dt>
                <dd className="text-text font-bold text-base mt-0.5 tabular-nums">
                  {rb ? `${rb.total} rollback events (${rb.counts.staged} staged, ${rb.counts.real} real)` : UNKNOWN}
                </dd>
              </div>
              <div>
                <dt className="text-text-3 font-medium">Oracle label review</dt>
                <dd className="text-text mt-0.5">{review ?? 'review status not recorded in this snapshot'}</dd>
              </div>
            </dl>
          </div>
        </div>

        {/* Right Section (Cols 8-12): Case Studies & RQ3 Latency Breakdown */}
        <div className="xl:col-span-5 flex flex-col gap-8">
          {/* Case Studies */}
          <div>
            <div className="flex items-center justify-between pb-3 border-b border-line mb-4">
              <div>
                <span className="text-sm text-lead-ink font-semibold">Empirical Evidence</span>
                <h2 className="text-[20px] font-semibold text-text mt-0.5">Recorded Case Studies</h2>
              </div>
              <div className="flex items-center gap-1.5" role="tablist" aria-label="Case study selector">
                {caseStudies.map((cs, i) => (
                  <button
                    key={`${cs.id}-${i}`}
                    role="tab"
                    aria-selected={selectedCaseStudy === i}
                    onClick={() => setSelectedCaseStudy(i)}
                    className={`h-8 px-2.5 rounded text-sm transition-colors ${
                      selectedCaseStudy === i
                        ? 'bg-selected text-text font-bold border border-line-strong'
                        : 'bg-surface hover:bg-surface-2 text-text-3 border border-line'
                    }`}
                  >
                    #{i + 1}
                  </button>
                ))}
              </div>
            </div>

            {currentCase ? (
              <div className="flex flex-col gap-4 bg-surface p-5 rounded border border-line">
                <div>
                  <span className="text-sm text-text-3 font-medium block">
                    Case Study #{selectedCaseStudy + 1} · Fault {currentCase.fault_id ?? UNKNOWN} ·{' '}
                    {currentCand
                      ? candidateOrigin(currentCand)
                      : caseTextIsDerived
                      ? currentCase.provider ?? UNKNOWN
                      : 'origin unknown (candidate record not found)'}
                  </span>
                  <h3 className="text-base font-bold text-text mt-1 leading-snug">{currentHeading?.title}</h3>
                  {/* A derived heading's subtitle (fault and run ids) would repeat the lines around it. */}
                  {currentHeading?.subtitle && !currentHeading.derived && (
                    <span className="text-sm text-lead-ink font-medium block mt-0.5">{currentHeading.subtitle}</span>
                  )}
                  <code className="text-sm text-text-3 block mt-1 break-all">
                    {currentCase.run_id} / {currentCase.candidate_id}
                  </code>
                </div>

                {currentCase.selection_rule && (
                  <p className="text-sm text-text-3 border-t border-line pt-3">
                    <span className="font-semibold text-text-2">Selection rule: </span>
                    {currentCase.selection_rule}
                  </p>
                )}

                {!caseTextIsDerived ? (
                  <p className="text-sm text-text-3 border-t border-line pt-3">
                    The title, subtitle and narrative of this snapshot's case study were written by hand, so they are not shown.
                    The heading above (candidate, decision, deployment state) and the facts below are read from the candidate
                    record.
                  </p>
                ) : currentCase.what_happened ? (
                  <div className="text-sm text-text-2 leading-relaxed border-t border-line pt-3">
                    <span className="font-semibold text-text block mb-1">Recorded sequence:</span>
                    <p>{currentCase.what_happened}</p>
                  </div>
                ) : null}

                <dl className="grid grid-cols-1 sm:grid-cols-2 gap-y-2 gap-x-4 text-sm border-t border-line pt-3">
                  <div>
                    <dt className="text-text-3 font-medium">Gate Outcome</dt>
                    <dd className="text-text font-medium mt-0.5">{currentCand ? gateSummary(currentCand) : 'candidate record not found (unknown)'}</dd>
                  </div>
                  <div>
                    <dt className="text-text-3 font-medium">Policy Decision</dt>
                    <dd className="text-text font-medium mt-0.5">
                      {currentCand?.decision?.decision
                        ? `${currentCand.decision.decision} (tier ${currentCand.decision.tier ?? UNKNOWN})`
                        : 'No decision recorded'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-text-3 font-medium">Deployment</dt>
                    <dd className="text-text font-medium mt-0.5">{currentCand ? deployState(currentCand) : UNKNOWN}</dd>
                  </div>
                  <div>
                    <dt className="text-text-3 font-medium">Offline Oracle Label</dt>
                    <dd className="text-text font-semibold mt-0.5">{currentCand?.offline_oracle_label || 'no label recorded'}</dd>
                  </div>
                </dl>

                {currentCase.sources && Object.keys(currentCase.sources).length > 0 && (
                  <details className="text-sm text-text-3">
                    <summary className="cursor-pointer">Artifacts behind these fields</summary>
                    <ul className="mt-1 pl-4 flex flex-col gap-0.5">
                      {Object.entries(currentCase.sources).map(([k, v]) => (
                        <li key={k} className="break-all">
                          {k}: <code>{v}</code>
                        </li>
                      ))}
                    </ul>
                  </details>
                )}

                <div className="flex flex-wrap gap-2 border-t border-line pt-3">
                  {onNavigateToExplorer && (
                    <button
                      onClick={() => onNavigateToExplorer(currentCase.run_id)}
                      className="min-h-11 px-3 rounded lg:min-h-9 border border-line bg-page text-text-2 hover:bg-surface-2 hover:text-text transition-colors flex items-center gap-1.5 text-sm font-medium"
                    >
                      <span>Open run in Pipeline Explorer</span>
                      <ArrowRight size={14} aria-hidden="true" />
                    </button>
                  )}
                  {onNavigateToInspector && (
                    <button
                      onClick={() => onNavigateToInspector({ run_id: currentCase.run_id, candidate_id: currentCase.candidate_id })}
                      className="min-h-11 px-3 rounded lg:min-h-9 border border-line bg-page text-text-2 hover:bg-surface-2 hover:text-text transition-colors flex items-center gap-1.5 text-sm font-medium"
                    >
                      <span>Open candidate in Patch Inspector</span>
                      <ArrowRight size={14} aria-hidden="true" />
                    </button>
                  )}
                </div>
              </div>
            ) : (
              <div className="p-6 bg-surface rounded border border-line text-sm text-text-3">No case study in this snapshot.</div>
            )}
          </div>

          {/* RQ3 Section: recovery and promotion timings recorded by the deploy step */}
          <div>
            <div className="pb-3 border-b border-line mb-4">
              <span className="text-sm text-lead-ink font-semibold">Research Question 3</span>
              <h2 className="text-[20px] font-semibold text-text mt-0.5">Recovery Latency: Promotion vs Health-Window Rollback</h2>
            </div>

            <div role="region" tabIndex={0} aria-label="Recovery latency" className="border border-line rounded overflow-x-auto">
              <table className="w-full min-w-[480px] text-left text-sm border-collapse">
                <thead className="bg-surface-2 text-text-3 border-b border-line">
                  <tr>
                    <th className="p-3 font-medium">Pipeline Action</th>
                    <th className="p-3 font-medium text-right">Recorded Time</th>
                    <th className="p-3 font-medium">Measured As</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line text-sm">
                  <tr className="hover:bg-surface-2/40">
                    <td className="p-3 font-medium text-text">Promotion (cut-over)</td>
                    <td className="p-3 text-right tabular-nums font-semibold text-text">
                      {fmtMedian(promoted)}
                      {promotedScope && <span className="block font-normal text-warning-ink">{promotedScope}</span>}
                    </td>
                    <td className="p-3 text-text-3">
                      deploy.json swap_to_answer_s of promoted deployments
                      {promotedScope &&
                        '. This snapshot keeps one deploy record per run (its last deployment), so earlier promoted deployments of a run that deployed several candidates are not counted'}
                    </td>
                  </tr>
                  <tr className="hover:bg-surface-2/40">
                    <td className="p-3 font-medium text-text">Rollback, staged demonstrations</td>
                    <td className="p-3 text-right tabular-nums font-semibold text-text">{rb ? fmtMedian(rb.staged) : UNKNOWN}</td>
                    <td className="p-3 text-text-3">rollbacks.recovery_s (breach to healthy), kind staged</td>
                  </tr>
                  <tr className="hover:bg-surface-2/40">
                    <td className="p-3 font-medium text-text">Rollback, real</td>
                    <td className="p-3 text-right tabular-nums font-semibold text-text">{rb ? fmtMedian(rb.real) : UNKNOWN}</td>
                    <td className="p-3 text-text-3">rollbacks.recovery_s (breach to healthy), kind real</td>
                  </tr>
                  <tr className="hover:bg-surface-2/40">
                    <td className="p-3 font-medium text-text">Human review (ESCALATE)</td>
                    <td className="p-3 text-right tabular-nums text-text-2">not timed</td>
                    <td className="p-3 text-text-3">
                      no review duration is recorded; {approvals ? `${approvals.length} approval records` : 'approval records unknown'}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p className="text-sm text-text-3 mt-2">
              Gate execution time per cohort is on the Validation Cost page. A value the snapshot does not record reads
              "not recorded" or "unknown".
            </p>
          </div>
        </div>
      </div>
    </div>
  );
};
