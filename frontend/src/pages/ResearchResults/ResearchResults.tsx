import React from 'react';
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
  labelReviewStatus,
  labelsWithoutRunNote,
  meta,
  policyKofN,
  promotedSwapSeconds,
  researchQuestion,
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
import { PolicyTable } from '../../components/research/PolicyTable';
import { linkTo, useQuery } from '../../lib/router';
import { consolePath } from '../../lib/routes';
import { WideTable } from '../../components/common/WideTable';
import { cueForStage, CAST } from '../../components/agent';
import { PAGE, ResearchHeader } from '../../components/research/ResearchFrame';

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

const LINK = 'font-medium text-lead-ink underline underline-offset-2';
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
  const [query, setQuery] = useQuery();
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
  const unrecorded = labelsWithoutRunNote(snapshot);
  const evidenceRows = toNum(m.total_evidence_rows);

  const caseStudies: CaseStudy[] = Array.isArray(snapshot.case_studies) ? snapshot.case_studies : [];
  const currentCase = caseStudies.find((cs) => cs?.id === query.get('case')) ?? caseStudies[0];
  const currentCand = currentCase ? findCandidate(snapshot, currentCase) : undefined;
  const currentHeading = currentCase ? caseStudyHeading(snapshot, currentCase) : null;
  // Schema 2 case studies are built by the exporter from artifacts; schema 1 ones were written by hand.
  const caseTextIsDerived = schemaVersion(snapshot) >= 2;

  return (
    <div className="flex flex-1 flex-col text-text">
      <ResearchHeader eyebrow="Research · answers from recorded runs" title="Research Results"
        person={CAST.results} cue={cueForStage('evidence', 'Analysis of runs')}>
        <p className="max-w-3xl text-sm leading-relaxed text-text-2">
          {fmtNum(units.total)} research units ({fmtNum(units.llm)} AI-written, {fmtNum(units.scripted)} hand-built; the cohorts are
          never pooled) from {fmtNum(evidenceRows)} recorded evidence rows
        </p>
        <dl className="mt-1 flex flex-wrap gap-x-8 gap-y-3">
          {([['Research units', units.total], ['AI-written', units.llm], ['Hand-built', units.scripted], ['Evidence rows', evidenceRows]] as const).map(([label, n]) => (
            <div key={label} className="flex flex-col">
              <dt className="eyebrow">{label}</dt>
              <dd className="font-mono text-xl font-semibold tabular-nums text-text">{fmtNum(n)}</dd>
            </div>
          ))}
        </dl>
      </ResearchHeader>

      {/* Notice: analyse.py --check status recorded at export */}
      {check.status === 'STALE' && (
        <div className={`${PAGE} my-2`}><div className="flex items-start gap-3 rounded-lg border border-warning-line/50 bg-warning-tint/30 p-4 text-sm">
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
        </div></div>
      )}

      {/* Notice: first-stop counts that failed a consistency check (the figures below then read "unknown") */}
      <div className={PAGE}><FirstStopNotice problems={fs.problems} className="my-2" /></div>

      <div className={`${PAGE} flex flex-col gap-8 py-6`}>
        <section aria-labelledby="policies" className="panel p-4 sm:p-6">
          <SectionHead id="policies" eyebrow="RQ1 · deployment policies" title="Unsafe Patches Deployed Under Each Policy" question={['RQ1', snapshot]} />
          <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-12">
            <div className="min-w-0 xl:col-span-8"><PolicyTable snapshot={snapshot} /></div>
            <dl className="grid grid-cols-1 gap-x-6 gap-y-4 text-sm sm:grid-cols-2 xl:col-span-4 xl:grid-cols-1">
              {COHORT_ORDER.map((c) => (
                <div key={c}>
                  <dt className="font-medium text-text-3">Unsafe escape, policy B3 ({COHORT_NAME[c]})</dt>
                  <dd className="mt-0.5 font-mono text-lg font-semibold tabular-nums text-text">{policyKofN(snapshot, c, 'B3', 'unsafe_escape')}</dd>
                </div>
              ))}
              <div className="sm:col-span-2 xl:col-span-1">
                <dt className="font-medium text-text-3">Oracle label review</dt>
                <dd className="mt-0.5 leading-relaxed text-text">{review ?? 'review status not recorded in this snapshot'}</dd>
              </div>
            </dl>
          </div>
        </section>

        <section aria-labelledby="unsafe" className="panel p-4 sm:p-6">
          <SectionHead id="unsafe" eyebrow="RQ2 · oracle-unsafe units" title="Where Unsafe Patches Were Stopped" question={['RQ2', snapshot]} />
          <p className="mb-4 max-w-4xl text-base leading-relaxed text-text-2">
            Where each unit that the offline oracle labels unsafe was first stopped (analyse.py <code>unsafe_first_stop</code>). The estimate
            of the risk behind these outcomes is on the <a {...linkTo(consolePath('risk-estimation'))} className={LINK}>Risk Estimation page</a>.{unrecorded && ` ${unrecorded}`}
          </p>
          {unsafe && unsafe.length > 0 ? (
            <WideTable label="Units per oracle label" className="max-w-5xl">
              <table className="w-full border-collapse text-left text-sm">
                <thead className="border-b border-line bg-surface-2 font-mono text-[11px] uppercase tracking-[0.1em] text-text-3">
                  <tr>
                    <th className="p-3 font-medium">Oracle label (cohort)</th>
                    <th className="p-3 font-medium">First stops</th>
                    <th className="p-3 text-right font-medium">Stopped</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {unsafe.map((u) => (
                    <tr key={`${u.cohort}-${u.label}`} className="hover:bg-surface-2/40">
                      <td className="p-3 text-text"><strong className="font-semibold">{u.label}</strong> ({COHORT_NAME[u.cohort]}): {u.gateStopped} of {u.total} stopped by V0–V3</td>
                      <td className="p-3 tabular-nums text-text-2">{stopBreakdown(u.byStop)}</td>
                      <td className="p-3 text-right tabular-nums text-text">{u.total > 0 ? `${((u.gateStopped / u.total) * 100).toFixed(1)}%` : UNKNOWN}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </WideTable>
          ) : <p className="text-sm text-text-3">No unsafe_first_stop table in this snapshot (unknown).</p>}
        </section>

        <section aria-labelledby="attrition" className="panel p-4 sm:p-6">
          <SectionHead id="attrition" eyebrow="RQ3 · gate attrition" title="What Each Gate Stopped" question={['RQ3', snapshot]} />
          <p className="mb-4 max-w-4xl text-base leading-relaxed text-text-2">
            Each research unit stops at the first gate or rule that stops it. For a gate, the share is of the units that reached it; for the
            other steps, of all units of the cohort. What the gates cost is on the <a {...linkTo(consolePath('validation-cost'))} className={LINK}>Validation Cost page</a>.
          </p>
          <div className="grid grid-cols-1 items-start gap-6 2xl:grid-cols-2">
        {/* Attrition chart: one bar per cohort and step, direct labels */}
        <div className="flex flex-col gap-3 rounded-lg border border-line p-4 sm:p-5" role="group" aria-label="Gate attrition chart">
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
                      <div className="h-2 flex-1 overflow-hidden rounded-full bg-surface-2">
                        {p != null && (
                          <div className="h-full rounded-full" style={{ width: p > 0 ? `${Math.max(p * 100, 1)}%` : 0, background: COHORT_SERIES[c] }} aria-hidden="true" />
                        )}
                      </div>
                      <span className="w-[190px] flex-shrink-0 text-right text-text-2 tabular-nums sm:w-[240px]">
                        {COHORT_NAME[c]}: {cell(r)}
                      </span>
                    </div>
                  );
                })}
              </div>
            ))}
          </div>
        </div>
        <WideTable label="First stop per research unit">
          <table className="w-full min-w-[640px] text-left text-sm border-collapse" aria-label="Gate attrition table">
            <caption className="sr-only">First stop per research unit, per cohort</caption>
            <thead className="border-b border-line bg-surface-2 font-mono text-[11px] uppercase tracking-[0.1em] text-text-3">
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
        </WideTable>
          </div>
          <p className="mt-2 text-sm text-text-3">Source: {firstStopSource(fs)}; units per cohort from metadata.</p>
        </section>

        <section aria-labelledby="recovery" className="panel p-4 sm:p-6">
          <SectionHead id="recovery" eyebrow="Deploy · recorded timings" title="Recovery Times of Recorded Deployments" />
          <div className="max-w-5xl">
            <p className="mb-4 font-mono text-[15px] text-text-2">{rb ? `${rb.total} rollback events (${rb.counts.staged} staged, ${rb.counts.real} real)` : `Rollback events: ${UNKNOWN}`}</p>
        <WideTable label="Recovery latency">
          <table className="w-full min-w-[480px] text-left text-sm border-collapse">
            <thead className="border-b border-line bg-surface-2 font-mono text-[11px] uppercase tracking-[0.1em] text-text-3">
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
        </WideTable>
            <p className="mt-2 text-sm text-text-3">A value the snapshot does not record reads "not recorded" or "unknown".</p>
          </div>
        </section>

        <section aria-labelledby="cases" className="panel p-4 sm:p-6">
          <SectionHead id="cases" eyebrow="Recorded runs · selected by rule" title="Recorded Case Studies" />
          {query.has('case') && currentCase && currentCase.id !== query.get('case') && (
            <p role="status" className="mb-3 text-sm text-warning-ink">There is no case study <code className="break-all">{query.get('case')}</code> in this snapshot. The first one is shown.</p>
          )}
          <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-12">
            {caseStudies.length > 1 && (
              <ul role="list" aria-label="Case studies" className="flex flex-col gap-2 xl:col-span-4">
                {caseStudies.map((cs, i) => {
                  const cand = findCandidate(snapshot, cs);
                  return (
                    <li key={`${cs.id}-${i}`}>
                      <button type="button" aria-pressed={cs === currentCase} onClick={() => setQuery({ case: cs.id })}
                        className={`flex min-h-11 w-full flex-col items-start gap-0.5 rounded border px-3 py-2 text-left text-sm ${
                          cs === currentCase ? 'border-line-strong bg-selected font-semibold text-text' : 'border-line bg-surface text-text-2 hover:bg-surface-2'}`}>
                        <span>{caseStudyHeading(snapshot, cs).title}</span>
                        <span className="font-normal text-text-3">{cs.fault_id ?? UNKNOWN} · {cand ? COHORT_NAME[cand.cohort as Cohort] ?? UNKNOWN : 'candidate record not found'}</span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
            <div className={`min-w-0 ${caseStudies.length > 1 ? 'xl:col-span-8' : 'xl:col-span-12'}`}>
        {currentCase ? (
          <div className="flex min-w-0 flex-col gap-4 rounded-lg border border-line bg-surface-2/50 p-4 sm:p-5">
            <div>
              <span className="text-sm text-text-3 font-medium block">
                Fault {currentCase.fault_id ?? UNKNOWN} ·{' '}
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
              <code className="mt-1 block break-all font-mono text-[13px] text-text-3">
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
          <div className="panel-quiet p-6 text-sm text-text-3">No case study in this snapshot.</div>
        )}
            </div>
          </div>
        </section>
      </div>
    </div>
  );
};

/** The heading of one block of results, and the research question it bears on in the snapshot's own words. */
const SectionHead: React.FC<{ id: string; title: string; eyebrow?: string; question?: [string, EvidenceSnapshot] }> = ({ id, title, eyebrow, question }) => (
  <div className="mb-5 border-b border-line pb-4">
    {eyebrow && <p className="eyebrow mb-1.5">{eyebrow}</p>}
    <h2 id={id} className="text-[20px] font-semibold tracking-tight text-text">{title}</h2>
    {question && (
      <p className="mt-1 text-base text-text-2">
        <span className="font-semibold text-text">Research Question {question[0].slice(2)}:</span>{' '}
        {researchQuestion(question[1], question[0])?.question ?? 'not in this snapshot (unknown)'}
      </p>
    )}
  </div>
);
