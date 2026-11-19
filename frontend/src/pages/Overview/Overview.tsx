import React from 'react';
import { Cohort, EvidenceSnapshot } from '../../types/evidence';
import { ArrowRight, Terminal } from 'lucide-react';
import ArcCardCarousel, { ArcCardItem } from '../../components/common/ArcCardCarousel';
import { OverviewPortal } from './OverviewPortal';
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
  schemaVersion,
  str,
  toNum,
  unitCounts,
  type FunnelRow,
} from '../../lib/evidence';

interface OverviewProps {
  snapshot: EvidenceSnapshot;
  onNavigate: (tab: 'explorer' | 'inspector' | 'results') => void;
}

export const Overview: React.FC<OverviewProps> = ({ snapshot, onNavigate }) => {
  const metadata = meta(snapshot);
  const check = analyseCheck(metadata);
  const caseItems = React.useMemo(() => buildCaseItems(snapshot), [snapshot]);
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

  return (
    <div className="flex-1 flex flex-col bg-page text-text">
      <OverviewPortal runs={runsRecorded} evidenceRows={evidenceRows} />

      {/* Top Page Title Header */}
      <div className="px-8 pt-8 pb-3">
        <h1 className="text-[28px] font-bold text-text tracking-tight leading-tight">
          AutoImmune: Validation-Gated Self-Healing Pipeline
        </h1>
        <p className="text-sm text-text-3 mt-1.5 leading-relaxed">
          An Empirical Study of Validation-Gated Deployment Strategies for LLM-Generated Software Patches · Spring Boot <code>order-service</code>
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
      <FirstStopNotice problems={fs.problems} className="mx-8 my-2" />

      {/* Key Figures Strip: Ruled by 1px hairlines, NOT cards (24px figures, 14px labels) */}
      <section className="px-8 my-4" aria-label="Authoritative Dataset Metrics">
        <div className="border-y border-line py-4 bg-surface/50 grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 divide-y md:divide-y-0 md:divide-x divide-line">
          {/* Metric 1: Recorded Runs */}
          <div className="px-4 py-2 first:pl-0 flex flex-col gap-1">
            <span className="text-sm text-text-3 font-medium">Recorded Pipeline Runs</span>
            <span className="text-2xl font-bold tracking-tight text-text tabular-nums">
              {fmtNum(runsRecorded)} runs
            </span>
          </div>

          {/* Metric 2: Evidence rows (one per run and candidate; repeats of a patch are separate rows) */}
          <div className="px-4 py-2 flex flex-col gap-1">
            <span className="text-sm text-text-3 font-medium">Evidence Rows (run × candidate)</span>
            <span className="text-2xl font-bold tracking-tight text-text tabular-nums">
              {fmtNum(evidenceRows)} evidence rows
            </span>
          </div>

          {/* Metric 3: AI-written cohort */}
          <div className="px-4 py-2 flex flex-col gap-1">
            <span className="text-sm text-text-3 font-medium">AI-Written Research Units</span>
            <span className="text-2xl font-bold tracking-tight text-lead-ink tabular-nums">
              {fmtNum(units.llm)} units
            </span>
          </div>

          {/* Metric 4: Hand-built cohort */}
          <div className="px-4 py-2 flex flex-col gap-1">
            <span className="text-sm text-text-3 font-medium">Hand-Built Research Units</span>
            <span className="text-2xl font-bold tracking-tight text-text-2 tabular-nums">
              {fmtNum(units.scripted)} units
            </span>
          </div>

          {/* Metric 5: units no gate or rule stopped (not a safety verdict) */}
          <div className="px-4 py-2 flex flex-col gap-1">
            <span className="text-sm text-text-3 font-medium">Not Stopped by Gates or Rules</span>
            {COHORT_ORDER.map((c) => (
              <span key={c} className="text-base font-semibold tracking-tight text-text tabular-nums">
                <span className="text-text-3 font-normal text-sm">{COHORT_NAME[c]}: </span>
                {stopCell(c, 'not stopped')}
              </span>
            ))}
          </div>

          {/* Metric 6: rollback events from the rollbacks table */}
          <div className="px-4 py-2 last:pr-0 flex flex-col gap-1">
            <span className="text-sm text-text-3 font-medium">Rollback Events</span>
            <span className="text-2xl font-bold tracking-tight text-text tabular-nums">{rb ? rb.total : UNKNOWN}</span>
            {rb && (
              <span className="text-sm text-text-3 tabular-nums">
                {rb.counts.staged} staged, {rb.counts.real} real
              </span>
            )}
          </div>
        </div>
      </section>

      {/* Main Two-Column Research Layout at 1920/1366 */}
      <div className="px-8 py-4 grid grid-cols-1 xl:grid-cols-12 gap-8 items-start">
        {/* Left Column (Cols 1-7): Pipeline Architecture, Gates Funnel & Policies */}
        <div className="xl:col-span-7 flex flex-col gap-6">
          {/* Research Hypothesis & Pipeline Sequencing */}
          <div>
            <h2 className="text-[20px] font-semibold text-text mb-2">
              Research Question &amp; Fixed Pipeline Flow
            </h2>
            <p className="text-base text-text-2 leading-relaxed">
              <strong>Core Research Question:</strong> How much execution evidence lets an AI-generated software patch deploy without human review, and what does each sequential validation gate catch?
            </p>
            <p className="text-sm text-text-3 mt-2 leading-relaxed">
              AutoImmune uses a strictly deterministic orchestrator. Large Language Models are isolated strictly to <code>diagnose()</code> and <code>draft_patches()</code>; all validation, gating, risk tiering, container deployment, and canary rollback operations are deterministic code.
            </p>
          </div>

          {/* The 4 Sequential Validation Gates (Docker with --network none) */}
          <div>
            <div className="flex items-center justify-between pb-2 border-b border-line mb-3">
              <h3 className="text-base font-semibold text-text">
                The 4-Gate Isolated Execution Funnel
              </h3>
              <span className="text-sm text-text-3">Docker sandbox: <code>--network none</code></span>
            </div>

            <div className="border border-line rounded overflow-x-auto">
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
            <h3 className="text-base font-semibold text-text mb-3">
              Deterministic Risk Tiers (config/decision.yaml)
            </h3>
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
                  All gates pass, but low-severity findings exist, diff exceeds line limits, file outside diagnosis, or sample disagreement.
                </dd>
              </div>
              <div className="flex flex-col gap-1">
                <dt className="text-sm font-semibold text-success-ink">AUTO_APPLY (Low Tier)</dt>
                <dd className="text-sm text-text-2 leading-relaxed">
                  All gates pass, zero new findings, diff inside diagnosed file and within strict size threshold. Unattended deployment permitted.
                </dd>
              </div>
            </dl>
          </div>
        </div>

        {/* Right Column (Cols 8-12): Benchmark Faults, Provenance & Direct Navigation */}
        <div className="xl:col-span-5 flex flex-col gap-6">
          {/* Ground Truth Fault Injections */}
          <div>
            <h2 className="text-[20px] font-semibold text-text mb-3">
              Benchmark Fault Profiles
            </h2>
            <div className="border border-line rounded overflow-x-auto">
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
                          {f.name}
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

          {/* Quick Navigations to Investigate Evidence */}
          <div className="bg-surface p-5 rounded border border-line flex flex-col gap-3">
            <span className="text-base font-semibold text-text">Direct Evidence Exploration</span>
            <p className="text-sm text-text-2 leading-relaxed">
              Inspect real execution logs, unified patch diffs, gate matrices, and empirical research answers:
            </p>

            <div className="flex flex-col gap-2 mt-1">
              <button
                onClick={() => onNavigate('explorer')}
                className="h-10 px-4 rounded bg-action text-on-action text-sm font-medium hover:bg-action-hover transition-colors flex items-center justify-between"
              >
                <span>Open Pipeline Explorer</span>
                <ArrowRight size={16} />
              </button>

              <button
                onClick={() => onNavigate('inspector')}
                className="h-10 px-4 rounded border border-line bg-page text-text-2 hover:bg-surface-2 hover:text-text transition-colors flex items-center justify-between text-sm font-medium"
              >
                <span>Inspect {fmtNum(candidateCount)} Candidate Records in Patch Inspector</span>
                <ArrowRight size={16} />
              </button>

              <button
                onClick={() => onNavigate('results')}
                className="h-10 px-4 rounded border border-line bg-page text-text-2 hover:bg-surface-2 hover:text-text transition-colors flex items-center justify-between text-sm font-medium"
              >
                <span>View Empirical Research Results &amp; Gate Attrition</span>
                <ArrowRight size={16} />
              </button>
            </div>
          </div>

          {/* Authoritative Provenance Record */}
          <dl className="grid grid-cols-1 sm:grid-cols-2 gap-y-3 gap-x-6 text-sm border-t border-line pt-4 text-text-3">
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
      </div>

      {/* Case studies: scroll-driven arc carousel */}
      {caseItems.length > 1 && (
        <section aria-labelledby="case-studies-heading" className="mt-10 border-t border-line">
          <div className="px-8 pt-8 pb-2 flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 id="case-studies-heading" className="text-[20px] font-semibold text-text">
                Case Studies
              </h2>
              <p className="text-sm text-text-3 mt-1">
                {caseItems.length} case studies recorded in the snapshot. Scroll to turn the wheel, or click a card.
              </p>
            </div>
            <button
              onClick={() => onNavigate('results')}
              className="h-9 px-3.5 rounded border border-line bg-page text-text-2 hover:bg-surface-2 hover:text-text transition-colors flex items-center gap-2 text-sm font-medium"
            >
              <span>Case-study records in Research Results</span>
              <ArrowRight size={14} aria-hidden="true" />
            </button>
          </div>
          <ArcCardCarousel
            items={caseItems}
            height="calc(100svh - 56px)"
            topOffset={56}
            scrollPerCard={0.5}
            ariaLabel="Case studies"
          />
        </section>
      )}
    </div>
  );
};

const DECISION_STYLE: Record<string, string> = {
  AUTO_APPLY: 'bg-success-tint text-success-ink',
  ESCALATE: 'bg-warning-tint text-warning-ink',
  REJECT: 'bg-danger-tint text-danger-ink',
};

/**
 * One carousel card per case study. Card facts come from the candidate record
 * matched on run_id AND candidate_id: candidate ids repeat across runs, so
 * matching on the id alone picks up a different run's result.
 */
function buildCaseItems(snapshot: EvidenceSnapshot): ArcCardItem[] {
  const list = Array.isArray(snapshot.case_studies) ? snapshot.case_studies : [];
  return list.map((cs) => {
    const cand = findCandidate(snapshot, cs);
    const decision = cand?.decision?.decision;
    const outcome = cand ? deployState(cand) : UNKNOWN;
    const oracle = cand?.offline_oracle_label;
    // Schema 1 titles and subtitles were written by hand: the heading is then derived from the record.
    const heading = caseStudyHeading(snapshot, cs);
    const origin = cand
      ? cand.cohort === 'llm'
        ? `AI-written · ${cand.model ?? 'model not recorded'}`
        : 'Hand-built (scripted)'
      : schemaVersion(snapshot) >= 2
      ? cs.provider
      : 'origin unknown (candidate record not found)';
    return {
      title: heading.title,
      meta: heading.subtitle ?? undefined,
      face: (
        // Neighbouring cards overlap the lower part of each card, so the
        // facts sit in the top two-thirds.
        <div className="h-full w-full p-3 sm:p-4 flex flex-col gap-2 text-left">
          <div className="flex items-start justify-between gap-2">
            <span className="font-mono text-xl sm:text-2xl font-bold text-text leading-none">{cs.fault_id}</span>
            {decision && (
              <span
                className={`text-[10px] sm:text-[11px] font-semibold px-1.5 py-0.5 rounded ${
                  DECISION_STYLE[decision] ?? 'bg-surface-2 text-text-2'
                }`}
              >
                {decision}
              </span>
            )}
          </div>
          <span className="text-[10px] sm:text-xs font-mono text-text-3 truncate">{origin}</span>
          <div className="flex items-baseline gap-2 min-w-0">
            <span className="text-xs sm:text-sm font-semibold text-text capitalize">{outcome}</span>
            {oracle && <span className="text-[10px] sm:text-xs text-text-3">· oracle: {oracle}</span>}
          </div>
        </div>
      ),
    };
  });
}
