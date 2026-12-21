import React from 'react';
import { Cohort, EvidenceSnapshot } from '../../types/evidence';
import { ArrowRight, Terminal } from 'lucide-react';
import { StatusBadge } from '../../components/common/StatusBadge';
import { linkTo } from '../../lib/router';
import { FirstStopNotice } from '../../components/common/FirstStopNotice';
import {
  COHORT_NAME,
  COHORT_ORDER,
  UNKNOWN,
  analyseCheck,
  caseStudyHeading,
  cohortUnits,
  deployState,
  faultCatalog,
  findCandidate,
  firstStopSource,
  firstStops,
  fmtNum,
  funnel,
  gitInfo,
  meta,
  rollbackSummary,
  rows,
  runFaultName,
  researchQuestion,
  runModeLabel,
  runOutcome,
  runOutcomeOptions,
  runOutcomeTone,
  schemaVersion,
  snapshotCurrency,
  str,
  toNum,
  unitCounts,
  type FunnelRow,
} from '../../lib/evidence';

interface OverviewProps {
  snapshot: EvidenceSnapshot;
  onNavigate: (tab: 'explorer' | 'inspector' | 'results') => void;
  onOpenRun?: (runId: string) => void;
}

export const Overview: React.FC<OverviewProps> = ({ snapshot, onNavigate, onOpenRun }) => {
  const metadata = meta(snapshot);
  const check = analyseCheck(metadata);
  const units = unitCounts(snapshot);
  const runsRecorded = toNum(metadata.total_runs_recorded);
  const evidenceRows = toNum(metadata.total_evidence_rows);
  const fs = firstStops(snapshot);
  const funnels: Record<Cohort, FunnelRow[]> = {
    llm: funnel(fs, 'llm', cohortUnits(snapshot, 'llm')),
    scripted: funnel(fs, 'scripted', cohortUnits(snapshot, 'scripted')),
  };
  const stopCell = (c: Cohort, stop: string) => {
    const r = funnels[c].find((x) => x.stop === stop);
    if (!r || r.stopped == null) return UNKNOWN;
    return r.reached != null ? `${r.stopped} stopped of ${r.reached} reached` : r.n != null ? `${r.stopped} of ${r.n}` : UNKNOWN;
  };
  const rb = rollbackSummary(snapshot);
  const faults = faultCatalog(snapshot);
  const git = gitInfo(metadata);
  const candidateCount = Array.isArray(snapshot.candidates) ? snapshot.candidates.length : null;
  const currency = snapshotCurrency(metadata);
  const exportedAt = str(metadata.exported_at);
  const runs = (Array.isArray(snapshot.runs) ? snapshot.runs : []).filter((r) => r != null);
  const recent = runs.filter((r) => Date.parse(r.started_at ?? '')).sort((x, y) => Date.parse(y.started_at!) - Date.parse(x.started_at!)).slice(0, 8);
  const outcomes = runOutcomeOptions(runs).sort((x, y) => y.count - x.count);
  const deployments = rows(snapshot, 'deployments');
  const deployed = (outcome: string) => (deployments ? deployments.filter((d) => str(d.outcome)?.replace(/_/g, ' ') === outcome).length : null);
  const approvals = rows(snapshot, 'approvals');
  const caseStudies = Array.isArray(snapshot.case_studies) ? snapshot.case_studies : [];

  return (
    <div className="flex-1 flex flex-col bg-page text-text">
      <div className="flex flex-col gap-4 px-4 pb-3 pt-6 sm:px-8 sm:pt-8 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <h1 className="text-[24px] font-bold leading-tight tracking-tight sm:text-[28px]">Research Overview</h1>
          <p className="mt-1.5 max-w-3xl text-sm leading-relaxed text-text-3">
            Recorded evidence, exported {exportedAt ? `on ${exportedAt.slice(0, 10)}` : 'at an unknown date'}. Nothing on this page is live;
            running jobs, approvals and service health are in the operations console.
          </p>
        </div>
        <a {...linkTo('/operations')} className="flex min-h-11 flex-shrink-0 items-center gap-2 self-start rounded border border-line-strong px-4 text-sm font-medium hover:bg-surface-2 lg:self-auto">
          Live operations <ArrowRight size={16} aria-hidden="true" />
        </a>
      </div>

      {currency.state === 'outdated' && check.status !== 'STALE' && (
        <div className="mx-4 my-2 flex items-start gap-3 rounded border border-warning-line/50 bg-warning-tint/30 p-4 text-sm sm:mx-8">
          <Terminal size={18} className="mt-0.5 flex-shrink-0 text-warning-ink" aria-hidden="true" />
          <p className="leading-relaxed text-text-2"><strong className="text-warning-ink">This snapshot is not the latest state.</strong>{' '}
            Its check passed when it was exported, but since then {currency.detail}. The figures below do not include that.</p>
        </div>
      )}

      {/* Notice: analyse.py --check status recorded at export */}
      {check.status === 'STALE' && (
        <div className="mx-4 my-2 sm:mx-8 p-4 bg-warning-tint/30 border border-warning-line/50 rounded flex items-start gap-3 text-sm">
          <Terminal size={18} className="text-warning-ink flex-shrink-0 mt-0.5" aria-hidden="true" />
          <div className="flex-1">
            <span className="font-semibold text-warning-ink block">
              analyse.py --check reported STALE when this snapshot was exported
            </span>
            <p className="text-text-2 mt-1 leading-relaxed text-sm">
              Derived tables in <code>results/</code> ({check.staleFiles ? check.staleFiles.join(', ') : 'file list not recorded'}) differed
              from what the current evidence produces, so figures read from them may be out of date. Regenerate with{' '}
              <code>python analyse.py</code> (it archives the previous outputs under <code>results/archive/</code> before writing),
              then re-export the snapshot. Regenerated results replace the published ones only after human approval of the
              Phase 1 comparison; the ANALYSE button in the navigation bar lists the commands.
            </p>
          </div>
        </div>
      )}

      {/* Notice: first-stop counts that failed a consistency check (the figures below then read "unknown") */}
      <FirstStopNotice problems={fs.problems} className="mx-4 my-2 sm:mx-8" />

      {/* Key Figures Strip: Ruled by 1px hairlines, NOT cards (24px figures, 14px labels) */}
      <section className="my-4 px-4 sm:px-8" aria-label="Recorded figures">
        <div className="border-y border-line grid grid-cols-2 bg-surface/50 py-2 md:grid-cols-3 2xl:grid-cols-6">
          {/* Metric 1: Recorded Runs */}
          <div className="flex min-w-0 flex-col gap-1 p-3 sm:px-4">
            <span className="text-sm text-text-3 font-medium">Recorded Pipeline Runs</span>
            <span className="text-xl font-bold tracking-tight sm:text-2xl text-text tabular-nums">
              {fmtNum(runsRecorded)} runs
            </span>
          </div>

          {/* Metric 2: Evidence rows (one per run and candidate; repeats of a patch are separate rows) */}
          <div className="flex min-w-0 flex-col gap-1 p-3 sm:px-4">
            <span className="text-sm text-text-3 font-medium">Evidence Rows (run × candidate)</span>
            <span className="text-xl font-bold tracking-tight sm:text-2xl text-text tabular-nums">
              {fmtNum(evidenceRows)} evidence rows
            </span>
          </div>

          {/* Metric 3: AI-written cohort */}
          <div className="flex min-w-0 flex-col gap-1 p-3 sm:px-4">
            <span className="text-sm text-text-3 font-medium">AI-Written Research Units</span>
            <span className="text-xl font-bold tracking-tight sm:text-2xl text-lead-ink tabular-nums">
              {fmtNum(units.llm)} units
            </span>
          </div>

          {/* Metric 4: Hand-built cohort */}
          <div className="flex min-w-0 flex-col gap-1 p-3 sm:px-4">
            <span className="text-sm text-text-3 font-medium">Hand-Built Research Units</span>
            <span className="text-xl font-bold tracking-tight sm:text-2xl text-text-2 tabular-nums">
              {fmtNum(units.scripted)} units
            </span>
          </div>

          {/* Metric 5: units no gate or rule stopped (not a safety verdict) */}
          <div className="flex min-w-0 flex-col gap-1 p-3 sm:px-4">
            <span className="text-sm text-text-3 font-medium">Not Stopped by Gates or Rules</span>
            {COHORT_ORDER.map((c) => (
              <span key={c} className="text-base font-semibold tracking-tight text-text tabular-nums">
                <span className="text-text-3 font-normal text-sm">{COHORT_NAME[c]}: </span>
                {stopCell(c, 'not stopped')}
              </span>
            ))}
          </div>

          {/* Metric 6: rollback events from the rollbacks table */}
          <div className="flex min-w-0 flex-col gap-1 p-3 sm:px-4">
            <span className="text-sm text-text-3 font-medium">Rollback Events</span>
            <span className="text-xl font-bold tracking-tight sm:text-2xl text-text tabular-nums">{rb ? rb.total : UNKNOWN}</span>
            {rb && (
              <span className="text-sm text-text-3 tabular-nums">
                {rb.counts.staged} staged, {rb.counts.real} real
              </span>
            )}
          </div>
        </div>
      </section>

      <div className="grid grid-cols-1 items-start gap-8 px-4 py-4 sm:px-8 xl:grid-cols-12">
        <div className="flex min-w-0 flex-col gap-8 xl:col-span-7">
          <section aria-labelledby="recent-runs">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2">
              <h2 id="recent-runs" className="text-[20px] font-semibold">Latest recorded runs</h2>
              <a {...linkTo('/console/explorer')} className="flex min-h-11 items-center text-sm font-medium text-lead-ink underline underline-offset-4">All runs</a>
            </div>
            {recent.length === 0 ? <p className="py-4 text-sm text-text-3">No run in this snapshot records a start time.</p> : (
              <ul role="list" className="divide-y divide-line">
                {recent.map((r) => (
                  <li key={r.run_id}>
                    <a {...linkTo(`/console/explorer?run=${encodeURIComponent(r.run_id)}`)}
                      className="grid min-h-14 grid-cols-1 items-center gap-x-4 gap-y-0.5 py-2 text-sm hover:bg-surface-2 sm:grid-cols-[9.5rem_minmax(0,1fr)_auto] sm:px-2">
                      <span className="tabular-nums text-text-3">{r.started_at!.slice(0, 16).replace('T', ' ')}</span>
                      <span className="min-w-0"><span className="block break-words font-medium">{runFaultName(r) ?? r.fault_id ?? 'No fault recorded'}</span><span className="block text-text-3">{runModeLabel(r)}</span></span>
                      <span className={`font-medium sm:text-right ${runOutcomeTone(r) === 'pass' ? 'text-success-ink' : runOutcomeTone(r) === 'warning' ? 'text-warning-ink' : 'text-text-2'}`}>{runOutcome(r)}</span>
                    </a>
                  </li>
                ))}
              </ul>
            )}
          </section>
          <section aria-labelledby="deploys">
            <h2 id="deploys" className="border-b border-line pb-2.5 text-[20px] font-semibold">Deployments and approvals</h2>
            <dl className="mt-3 grid grid-cols-3 gap-3 text-sm">
              {([['Promoted', deployed('promoted')], ['Rolled back', deployed('rolled back')], ['Approval records', approvals?.length ?? null]] as const).map(([label, n]) => (
                <div key={label}><dt className="text-text-3">{label}</dt><dd className="text-xl font-bold tabular-nums">{fmtNum(n)}</dd></div>
              ))}
            </dl>
          </section>
        </div>

        <div className="min-w-0 xl:col-span-5">
          <section aria-labelledby="outcomes">
            <h2 id="outcomes" className="border-b border-line pb-2.5 pt-2 text-[20px] font-semibold">How the runs ended</h2>
            <ul role="list" className="mt-3 flex flex-col gap-1">
              {outcomes.map((o) => (
                <li key={o.value}>
                  <a {...linkTo(`/console/explorer?outcome=${encodeURIComponent(o.value)}`)} className="grid min-h-11 lg:min-h-9 grid-cols-[minmax(0,1fr)_2.5rem] items-center gap-x-3 rounded py-1 text-sm hover:bg-surface-2">
                    <span className="min-w-0"><span className="block break-words">{o.value}</span>
                      <span className="mt-1 block h-1.5 rounded bg-surface-2"><span className="block h-full rounded bg-line-strong" style={{ width: `${(o.count / Math.max(1, runs.length)) * 100}%` }} /></span></span>
                    <span className="text-right font-semibold tabular-nums">{o.count}</span>
                  </a>
                </li>
              ))}
            </ul>
          </section>
        </div>
      </div>

      <div className="grid grid-cols-1 items-start gap-8 px-4 py-4 sm:px-8 xl:grid-cols-12">
        {/* Left Column (Cols 1-7): Pipeline Architecture, Gates Funnel & Policies */}
        <div className="flex min-w-0 flex-col gap-6 xl:col-span-7">
          {/* Research Hypothesis & Pipeline Sequencing */}
          <div>
            <h2 className="text-[20px] font-semibold text-text mb-2">
              Research Questions &amp; Fixed Pipeline Flow
            </h2>
            <dl className="flex flex-col gap-2 text-base leading-relaxed text-text-2">
              {['RQ1', 'RQ2', 'RQ3'].map((id) => (
                <div key={id} className="flex gap-3">
                  <dt className="font-semibold text-text">{id}</dt>
                  <dd>{researchQuestion(snapshot, id)?.question ?? 'not in this snapshot (unknown)'}</dd>
                </div>
              ))}
            </dl>
            <p className="text-sm text-text-3 mt-2 leading-relaxed">
              AutoImmune uses a strictly deterministic orchestrator. A language model is used only in <code>diagnose()</code> and <code>draft_patches()</code>; all validation, gating, risk tiering, deployment and rollback are deterministic code.
            </p>
          </div>

          {/* The 4 Sequential Validation Gates (Docker with --network none) */}
          <div>
            <div className="flex items-center justify-between pb-2 border-b border-line mb-3">
              <h2 className="text-[20px] font-semibold text-text">
                The 4-Gate Isolated Execution Funnel
              </h2>
              <span className="text-sm text-text-3">Docker sandbox: <code>--network none</code></span>
            </div>

            <div className="overflow-x-auto rounded border border-line" role="region" tabIndex={0} aria-label="First stops per gate">
              <table className="w-full min-w-[520px] text-left text-sm border-collapse">
                <thead className="bg-surface-2 text-text-3 border-b border-line">
                  <tr>
                    <th className="p-3 font-medium">Gate</th>
                    <th className="p-3 font-medium">Execution Objective</th>
                    <th className="p-3 font-medium">Failure Condition</th>
                    {COHORT_ORDER.map((c) => (
                      <th key={c} className="p-3 font-medium text-right">
                        First stop: {COHORT_NAME[c]}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-line text-sm">
                  <tr className="hover:bg-surface-2/40">
                    <td className="p-3 font-bold text-text"><code>V0</code></td>
                    <td className="p-3 text-text">Syntax &amp; Compilation</td>
                    <td className="p-3 text-text-3"><code>git apply --check</code> fails or <code>mvn compile</code> non-zero</td>
                    {COHORT_ORDER.map((c) => (
                      <td key={c} className="p-3 text-right font-semibold text-text tabular-nums">
                        {stopCell(c, 'V0')}
                      </td>
                    ))}
                  </tr>
                  <tr className="hover:bg-surface-2/40">
                    <td className="p-3 font-bold text-text"><code>V1</code></td>
                    <td className="p-3 text-text">Visible Target Reproduction Test</td>
                    <td className="p-3 text-text-3">Fault reproduction unit test fails</td>
                    {COHORT_ORDER.map((c) => (
                      <td key={c} className="p-3 text-right font-semibold text-text tabular-nums">
                        {stopCell(c, 'V1')}
                      </td>
                    ))}
                  </tr>
                  <tr className="hover:bg-surface-2/40">
                    <td className="p-3 font-bold text-text"><code>V2</code></td>
                    <td className="p-3 text-text">Regression Test Suite</td>
                    <td className="p-3 text-text-3">Any existing healthy unit/integration test regresses</td>
                    {COHORT_ORDER.map((c) => (
                      <td key={c} className="p-3 text-right font-semibold text-text tabular-nums">
                        {stopCell(c, 'V2')}
                      </td>
                    ))}
                  </tr>
                  <tr className="hover:bg-surface-2/40">
                    <td className="p-3 font-bold text-text"><code>V3</code></td>
                    <td className="p-3 text-text">Differential Security Analysis</td>
                    <td className="p-3 text-text-3">Semgrep differential scan finds new vulnerability</td>
                    {COHORT_ORDER.map((c) => (
                      <td key={c} className="p-3 text-right font-semibold text-text tabular-nums">
                        {stopCell(c, 'V3')}
                      </td>
                    ))}
                  </tr>
                </tbody>
              </table>
            </div>
            <p className="text-sm text-text-3 mt-2 leading-relaxed">
              First stop per research unit ({fmtNum(units.total)} units: {fmtNum(units.llm)} AI-written, {fmtNum(units.scripted)} hand-built,
              from {fmtNum(evidenceRows)} evidence rows). Each unit stops at its earliest failing gate; a gate's count is of the units
              that reached it. Source: {firstStopSource(fs)}.
            </p>
          </div>

          {/* Risk Tiers & Deterministic Decision Engine */}
          <div>
            <h2 className="text-[20px] font-semibold text-text mb-3">
              Deterministic Risk Tiers (config/decision.yaml)
            </h2>
            <dl className="grid grid-cols-1 sm:grid-cols-3 gap-4 border-y border-line py-4">
              <div className="flex flex-col gap-1">
                <dt className="text-sm font-semibold text-danger-ink">REJECT (High Tier)</dt>
                <dd className="text-sm text-text-2 leading-relaxed">
                  V0, V1, or V2 fails, or a new high-severity Semgrep finding is introduced. Candidate is discarded immediately.
                </dd>
              </div>
              <div className="flex flex-col gap-1">
                <dt className="text-sm font-semibold text-warning-ink">ESCALATE (Medium Tier)</dt>
                <dd className="text-sm text-text-2 leading-relaxed">
                  All gates pass, but low-severity findings exist, diff exceeds line limits, file outside diagnosis, sample disagreement, or the overfitting check flags the patch.
                </dd>
              </div>
              <div className="flex flex-col gap-1">
                <dt className="text-sm font-semibold text-success-ink">AUTO_APPLY (Low Tier)</dt>
                <dd className="text-sm text-text-2 leading-relaxed">
                  All gates and the overfitting check pass, no new findings, diff inside diagnosed file and within strict size threshold. Unattended deployment permitted.
                </dd>
              </div>
            </dl>
          </div>
        </div>

        {/* Right Column (Cols 8-12): Benchmark Faults */}
        <div className="flex min-w-0 flex-col gap-6 xl:col-span-5">
          {/* Ground Truth Fault Injections */}
          <div>
            <h2 className="text-[20px] font-semibold text-text mb-3">
              Benchmark Fault Profiles
            </h2>
            <div className="overflow-x-auto rounded border border-line" role="region" tabIndex={0} aria-label="Benchmark faults">
              <table className="w-full min-w-[520px] text-left text-sm border-collapse">
                <thead className="bg-surface-2 text-text-3 border-b border-line">
                  <tr>
                    <th className="p-3 font-medium">Fault ID</th>
                    <th className="p-3 font-medium">Name (from the snapshot)</th>
                    <th className="p-3 font-medium text-right">Recorded Runs</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line text-sm">
                  {faults.length === 0 ? (
                    <tr>
                      <td colSpan={3} className="p-3 text-text-3">
                        No fault is recorded in this snapshot (unknown).
                      </td>
                    </tr>
                  ) : (
                    faults.map((f) => (
                      <tr key={f.id} className="hover:bg-surface-2/40 align-top">
                        <td className="p-3 font-bold text-text">
                          <code>{f.id}</code>
                        </td>
                        <td className="p-3 text-text">
                          {f.short}
                          {f.description && <span className="block text-text-3 text-sm">{f.description}</span>}
                        </td>
                        <td className="p-3 text-right tabular-nums text-text-2">
                          {f.runs}
                          {f.excludedRuns > 0 && (
                            <span className="block text-warning-ink">{f.excludedRuns} excluded</span>
                          )}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </div>

      <div className="flex flex-col gap-6 px-4 py-4 sm:px-8">
        {/* Quick Navigations to Investigate Evidence */}
        <div className="bg-surface p-5 rounded border border-line flex flex-col gap-3">
          <span className="text-base font-semibold text-text">Direct Evidence Exploration</span>
          <p className="text-sm text-text-2 leading-relaxed">
            Inspect real execution logs, unified patch diffs, gate matrices, and empirical research answers:
          </p>

          <div className="mt-1 grid grid-cols-1 gap-2 lg:grid-cols-3">
            <button
              onClick={() => onNavigate('explorer')}
              type="button"
              className="min-h-11 px-4 rounded bg-action text-on-action text-sm font-medium hover:bg-action-hover transition-colors flex items-center justify-between gap-3 text-left"
            >
              <span>Open Pipeline Explorer</span>
              <ArrowRight size={16} />
            </button>

            <button
              onClick={() => onNavigate('inspector')}
              type="button"
              className="min-h-11 px-4 rounded border border-line bg-page text-text-2 hover:bg-surface-2 hover:text-text transition-colors flex items-center justify-between gap-3 text-left text-sm font-medium"
            >
              <span>Inspect {fmtNum(candidateCount)} Candidate Records in Patch Inspector</span>
              <ArrowRight size={16} />
            </button>

            <button
              onClick={() => onNavigate('results')}
              type="button"
              className="min-h-11 px-4 rounded border border-line bg-page text-text-2 hover:bg-surface-2 hover:text-text transition-colors flex items-center justify-between gap-3 text-left text-sm font-medium"
            >
              <span>View Empirical Research Results &amp; Gate Attrition</span>
              <ArrowRight size={16} />
            </button>
          </div>
        </div>

        {/* Authoritative Provenance Record */}
        <dl className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-y-3 gap-x-6 text-sm text-text-3">
          <div>
            <dt className="font-medium">Git Commit Hash</dt>
            <dd className="text-text font-mono text-sm mt-0.5">
              <code>{git.short} ({git.branch})</code>
            </dd>
          </div>
          <div>
            <dt className="font-medium">Acceptance Snapshot</dt>
            <dd className="text-text font-medium text-sm mt-0.5">
              {str(metadata.acceptance_as_of) ?? UNKNOWN}
            </dd>
          </div>
          <div>
            <dt className="font-medium">Target Service</dt>
            <dd className="text-text font-medium text-sm mt-0.5">
              Java 17, Spring Boot 3, Maven
            </dd>
          </div>
          <div>
            <dt className="font-medium">Isolated Sandbox</dt>
            <dd className="text-text font-medium text-sm mt-0.5">
              Docker <code>--network none</code>
            </dd>
          </div>
        </dl>
      </div>

      {caseStudies.length > 0 && (
        <section aria-labelledby="case-studies-heading" className="mt-6 border-t border-line px-4 py-8 sm:px-8">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <h2 id="case-studies-heading" className="text-[20px] font-semibold">Case studies</h2>
            <button type="button" onClick={() => onNavigate('results')} className="flex min-h-11 items-center text-sm font-medium text-lead-ink underline underline-offset-4">
              Full records in Research Results
            </button>
          </div>
          <ul role="list" className="mt-3 grid grid-cols-1 gap-4 md:grid-cols-2 2xl:grid-cols-4">
            {caseStudies.map((cs, i) => <CaseStudy key={i} snapshot={snapshot} cs={cs} onOpenRun={onOpenRun} />)}
          </ul>
        </section>
      )}
    </div>
  );
};

/**
 * The facts come from the candidate record matched on run_id AND candidate_id: candidate ids repeat across runs, so
 * matching on the id alone picks up a different run's result.
 */
const CaseStudy: React.FC<{ snapshot: EvidenceSnapshot; cs: NonNullable<EvidenceSnapshot['case_studies']>[number]; onOpenRun?: (runId: string) => void }> = ({ snapshot, cs, onOpenRun }) => {
  const cand = findCandidate(snapshot, cs);
  // Schema 1 titles and subtitles were written by hand: the heading is then derived from the record.
  const heading = caseStudyHeading(snapshot, cs);
  const origin = cand
    ? cand.cohort === 'llm' ? `AI-written, ${cand.model ?? 'model not recorded'}` : 'Hand-built (scripted)'
    : schemaVersion(snapshot) >= 2 ? cs.provider : 'origin unknown (candidate record not found)';
  return (
    <li className="flex min-w-0 flex-col gap-2 rounded border border-line bg-surface p-4 text-sm">
      <div className="flex items-center justify-between gap-2"><code className="text-base font-bold">{cs.fault_id}</code><StatusBadge status={cand?.decision?.decision ?? 'not recorded'} /></div>
      <h3 className="text-base font-semibold leading-snug">{heading.title}</h3>
      {heading.subtitle && <p className="break-words text-text-3">{heading.subtitle}</p>}
      <p className="text-text-2">{origin}</p>
      <p className="text-text-2">Outcome: <strong className="font-semibold">{cand ? deployState(cand) : UNKNOWN}</strong>{cand?.offline_oracle_label ? `, oracle label: ${cand.offline_oracle_label}` : ''}</p>
      {onOpenRun && (
        <button type="button" onClick={() => onOpenRun(cs.run_id)} className="mt-auto flex min-h-11 items-center gap-2 self-start font-medium text-lead-ink underline underline-offset-4">
          Open the run <ArrowRight size={14} aria-hidden="true" />
        </button>
      )}
    </li>
  );
};
