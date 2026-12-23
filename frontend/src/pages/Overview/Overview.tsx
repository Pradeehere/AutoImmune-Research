import React from 'react';
import { Cohort, EvidenceSnapshot } from '../../types/evidence';
import { ArrowRight, ArrowUpRight, Terminal } from 'lucide-react';
import { StatusBadge } from '../../components/common/StatusBadge';
import { linkTo } from '../../lib/router';
import { consolePath } from '../../lib/routes';
import { FirstStopNotice } from '../../components/common/FirstStopNotice';
import { AgentAnchor, CAST, cueForStage } from '../../components/agent';
import { ACTOR_LABEL, PIPELINE_STAGES, type StageActor } from '../../lib/stages';
import { PAGE, RecordedChip } from '../../components/research/ResearchFrame';
import {
  COHORT_NAME,
  COHORT_ORDER,
  GATES,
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
import { WideTable } from '../../components/common/WideTable';

interface OverviewProps {
  snapshot: EvidenceSnapshot;
  onNavigate: (tab: 'explorer' | 'inspector' | 'results') => void;
  onOpenRun?: (runId: string) => void;
}

/** The three decisions of the fixed rules, with the state each stands for. Counts come from the candidate records. */
const DECISIONS = [
  { value: 'AUTO_APPLY', tone: 'success', tier: 'Low tier', means: 'may deploy without review' },
  { value: 'ESCALATE', tone: 'warning', tier: 'Medium tier', means: 'waits for a person' },
  { value: 'REJECT', tone: 'danger', tier: 'High tier', means: 'never deployed' },
] as const;
const INK = { success: 'text-success-ink', warning: 'text-warning-ink', danger: 'text-danger-ink' } as const;

const GATE_SHORT: Record<string, string> = { V0: 'apply + compile', V1: 'targeted test', V2: 'regression suite', V3: 'security' };
const ACTOR_MARK: Record<StageActor, string> = { rules: 'border-line', model: 'border-dashed border-line-strong', person: 'border-line-strong' };

const SECTION_H2 = 'text-[20px] font-semibold tracking-tight text-text';
const TH = 'p-3 font-mono text-[11px] font-medium uppercase tracking-[0.12em] text-text-3';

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
  const candidateRecords = Array.isArray(snapshot.candidates) ? snapshot.candidates.filter((c) => c != null) : null;
  const candidateCount = candidateRecords ? candidateRecords.length : null;
  /** Decisions per cohort: the cohorts are never pooled. */
  const decided = (c: Cohort, decision: string) =>
    candidateRecords ? candidateRecords.filter((x) => x.cohort === c && x.decision?.decision === decision).length : null;
  const currency = snapshotCurrency(metadata);
  const exportedAt = str(metadata.exported_at);
  const runs = (Array.isArray(snapshot.runs) ? snapshot.runs : []).filter((r) => r != null);
  const recent = runs.filter((r) => Date.parse(r.started_at ?? '')).sort((x, y) => Date.parse(y.started_at!) - Date.parse(x.started_at!)).slice(0, 8);
  const outcomes = runOutcomeOptions(runs).sort((x, y) => y.count - x.count);
  const deployments = rows(snapshot, 'deployments');
  const deployed = (outcome: string) => (deployments ? deployments.filter((d) => str(d.outcome)?.replace(/_/g, ' ') === outcome).length : null);
  const approvals = rows(snapshot, 'approvals');
  const caseStudies = Array.isArray(snapshot.case_studies) ? snapshot.case_studies : [];
  const cue = cueForStage('evidence', `${fmtNum(runsRecorded)} runs on record`);
  /** The three questions the record answers, in the snapshot's own words, each opening the page that answers it. */
  const questions: Array<{ id: string; page: string; go: (() => void) | string }> = [
    { id: 'RQ1', page: 'Research Results', go: () => onNavigate('results') },
    { id: 'RQ2', page: 'Risk Estimation', go: consolePath('risk-estimation') },
    { id: 'RQ3', page: 'Validation Cost', go: consolePath('validation-cost') },
  ];

  const tiles: Array<{ eyebrow: string; title: string; body: string; figure: string; go: (() => void) | string; primary?: boolean }> = [
    { eyebrow: '01 · Runs', title: 'Open Pipeline Explorer', body: 'Every recorded run as a timeline of its ten stages, with the candidates it drafted.', figure: `${fmtNum(runs.length)} runs`, go: () => onNavigate('explorer'), primary: true },
    { eyebrow: '02 · Patches', title: `Inspect ${fmtNum(candidateCount)} Candidate Records in Patch Inspector`, body: 'Diffs, gate logs, security findings and the decision of each candidate.', figure: `${fmtNum(candidateCount)} records`, go: () => onNavigate('inspector') },
    { eyebrow: '03 · Answers', title: 'View Empirical Research Results & Gate Attrition', body: 'What each gate stopped and what each deployment policy would have let through.', figure: `${fmtNum(units.total)} units`, go: () => onNavigate('results') },
    { eyebrow: '04 · Risk', title: 'Risk Estimation', body: 'How likely a patch with given evidence is unsafe, with intervals and calibration.', figure: 'RQ2', go: consolePath('risk-estimation') },
    { eyebrow: '05 · Cost', title: 'Validation Cost', body: 'What each gate costs in time against the unsafe patches it stops.', figure: 'RQ3', go: consolePath('validation-cost') },
  ];

  return (
    <div className="flex flex-1 flex-col text-text">
      {/* ── Header band: the recorded numbers beside the figure ─────────────────────────── */}
      <div className="relative isolate">
        <div aria-hidden="true" className="grid-lines pointer-events-none absolute inset-0 -z-10 opacity-60" />
        <div className={`${PAGE} pb-6 pt-6 sm:pt-8`}>
          <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_260px]">
            <div className="flex min-w-0 flex-col gap-3">
              <h1 className="text-[26px] font-semibold leading-tight tracking-tight sm:text-[32px]">Research Overview</h1>
              <RecordedChip />
              {/* The label, the "not live" chip and this line were taken off the page on 23 December 2026; the line stays for
                  screen readers, so the recorded numbers never pass for live ones. The figure's caption still reads
                  "Recorded run". */}
              <p className="sr-only" data-source="recorded">
                Recorded evidence, exported {exportedAt ? `on ${exportedAt.slice(0, 10)}` : 'at an unknown date'}. Nothing on this page is live;
                running jobs, approvals and service health are in the operations console.
              </p>
              <p className="max-w-3xl text-[15px] leading-relaxed text-text-2">
                One Spring Boot service, broken on purpose{faults.length ? ` in ${fmtNum(faults.length)} ways (${faults.map((f) => f.id).join(', ')})` : ''},
                and repaired by a fixed pipeline: AI-written and hand-built patches run the same four sandbox gates before fixed
                rules decide whether they deploy. The record answers three questions:
              </p>
              <ol className="mt-1 grid max-w-4xl grid-cols-1 gap-3 sm:grid-cols-3" aria-label="Research questions">
                {questions.map((q) => {
                  const inner = (
                    <>
                      <span className="eyebrow">{q.id}</span>
                      <span className="text-[14px] font-medium leading-snug text-text">{researchQuestion(snapshot, q.id)?.question ?? 'not in this snapshot (unknown)'}</span>
                      <span className="mt-auto flex items-center gap-1.5 pt-1 text-[13px] text-lead-ink">{q.page} {typeof q.go === 'string' ? <ArrowUpRight size={14} aria-hidden="true" /> : <ArrowRight size={14} aria-hidden="true" />}</span>
                    </>
                  );
                  const box = 'panel flex h-full min-h-11 w-full flex-col gap-1.5 p-3.5 text-left hover:border-line-strong';
                  return (
                    <li key={q.id} className="min-w-0">
                      {typeof q.go === 'string'
                        ? <a {...linkTo(q.go)} className={box}>{inner}</a>
                        : <button type="button" onClick={q.go} className={box}>{inner}</button>}
                    </li>
                  );
                })}
              </ol>
              <a {...linkTo('/operations')} className="mt-1 flex min-h-11 items-center gap-2 self-start rounded-md border border-line-strong px-4 text-sm font-medium hover:bg-surface-2">
                Live operations <ArrowRight size={16} aria-hidden="true" />
              </a>
            </div>
            <div>
              <AgentAnchor person={CAST.overview} cue={cue} className="relative h-[170px] w-full sm:h-[220px]" />
            </div>
          </div>

          {/* Key figures: ruled cells in one panel */}
          <section className="panel mt-6 overflow-hidden" aria-label="Recorded figures">
            <div className="grid grid-cols-2 gap-px bg-line md:grid-cols-3 2xl:grid-cols-6">
              <Figure label="Recorded Pipeline Runs">{fmtNum(runsRecorded)} runs</Figure>
              <Figure label="Evidence Rows (run × candidate)">{fmtNum(evidenceRows)} evidence rows</Figure>
              <Figure label="AI-Written Research Units">{fmtNum(units.llm)} units</Figure>
              <Figure label="Hand-Built Research Units">{fmtNum(units.scripted)} units</Figure>
              <div className="flex min-w-0 flex-col gap-1.5 bg-surface p-4">
                <span className="text-[13px] font-medium text-text-3">Not Stopped by Gates or Rules</span>
                {COHORT_ORDER.map((c) => (
                  <span key={c} className="font-mono text-[15px] font-semibold tabular-nums tracking-tight text-text">
                    <span className="font-sans text-sm font-normal text-text-3">{COHORT_NAME[c]}: </span>
                    {stopCell(c, 'not stopped')}
                  </span>
                ))}
              </div>
              <div className="flex min-w-0 flex-col gap-1.5 bg-surface p-4">
                <span className="text-[13px] font-medium text-text-3">Rollback Events</span>
                <span className="font-mono text-xl font-semibold tabular-nums tracking-tight text-text sm:text-2xl">{rb ? rb.total : UNKNOWN}</span>
                {rb && (
                  <span className="font-mono text-[13px] tabular-nums text-text-3">
                    {rb.counts.staged} staged, {rb.counts.real} real
                  </span>
                )}
              </div>
            </div>
          </section>

          <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-2">
            {/* Decisions of the fixed rules, per cohort */}
            <section className="panel p-4 sm:p-5" aria-labelledby="decisions-heading">
              <p className="eyebrow">Decisions · per candidate record</p>
              <h2 id="decisions-heading" className="mt-1 text-base font-semibold">What the fixed rules decided</h2>
              <dl className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
                {DECISIONS.map((d) => (
                  <div key={d.value} className="flex min-w-0 flex-col gap-2 rounded-lg border border-line p-3">
                    <dt className="flex flex-col gap-1">
                      <span className="chip self-start" data-tone={d.tone}>{d.value}</span>
                      <span className="text-[13px] text-text-3">{d.tier}: {d.means}</span>
                    </dt>
                    {COHORT_ORDER.map((c) => (
                      <dd key={c} className="flex items-baseline justify-between gap-2 text-sm">
                        <span className="text-text-3">{COHORT_NAME[c]}</span>
                        <span className={`font-mono text-lg font-semibold tabular-nums ${INK[d.tone]}`}>{fmtNum(decided(c, d.value))}</span>
                      </dd>
                    ))}
                  </div>
                ))}
              </dl>
              <p className="mt-3 text-[13px] text-text-3">
                Counted over the {fmtNum(candidateCount)} candidate records of the snapshot (one per run and candidate); a record without a decision is in none of the three.
              </p>
            </section>

            {/* What each gate caught first, per cohort */}
            <section className="panel p-4 sm:p-5" aria-labelledby="catches-heading">
              <p className="eyebrow">Gates · first stops per research unit</p>
              <h2 id="catches-heading" className="mt-1 text-base font-semibold">What each gate caught first</h2>
              <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
                {GATES.map((gate) => (
                  <div key={gate} className="flex min-w-0 flex-col gap-2 rounded-lg border border-line p-3">
                    <dt>
                      <code className="font-mono text-[15px] font-bold">{gate}</code>
                      <span className="block font-mono text-[11px] uppercase tracking-[0.08em] text-text-3">{GATE_SHORT[gate]}</span>
                    </dt>
                    {COHORT_ORDER.map((c) => {
                      const r = funnels[c].find((x) => x.stop === gate);
                      return (
                        <dd key={c} className="flex items-baseline justify-between gap-2 text-sm">
                          <span className="text-text-3">{COHORT_NAME[c]}</span>
                          <span className="font-mono text-lg font-semibold tabular-nums">{r?.stopped == null ? UNKNOWN : r.stopped}</span>
                        </dd>
                      );
                    })}
                  </div>
                ))}
              </dl>
              <p className="mt-3 text-[13px] text-text-3">Units stopped first at each gate; the funnel below gives how many reached it.</p>
            </section>
          </div>
        </div>
      </div>

      {currency.state === 'outdated' && check.status !== 'STALE' && (
        <div className={`${PAGE} mb-2`}>
          <div className="flex items-start gap-3 rounded-lg border border-warning-line/50 bg-warning-tint/30 p-4 text-sm">
            <Terminal size={18} className="mt-0.5 flex-shrink-0 text-warning-ink" aria-hidden="true" />
            <p className="leading-relaxed text-text-2"><strong className="text-warning-ink">This snapshot is not the latest state.</strong>{' '}
              Its check passed when it was exported, but since then {currency.detail}. The figures below do not include that.</p>
          </div>
        </div>
      )}

      {/* Notice: analyse.py --check status recorded at export */}
      {check.status === 'STALE' && (
        <div className={`${PAGE} mb-2`}>
          <div className="flex items-start gap-3 rounded-lg border border-warning-line/50 bg-warning-tint/30 p-4 text-sm">
            <Terminal size={18} className="mt-0.5 flex-shrink-0 text-warning-ink" aria-hidden="true" />
            <div className="flex-1">
              <span className="block font-semibold text-warning-ink">
                analyse.py --check reported STALE when this snapshot was exported
              </span>
              <p className="mt-1 text-sm leading-relaxed text-text-2">
                Derived tables in <code>results/</code> ({check.staleFiles ? check.staleFiles.join(', ') : 'file list not recorded'}) differed
                from what the current evidence produces, so figures read from them may be out of date. Regenerate with{' '}
                <code>python analyse.py</code> (it archives the previous outputs under <code>results/archive/</code> before writing),
                then re-export the snapshot. Regenerated results replace the published ones only after human approval of the
                Phase 1 comparison; the ANALYSE button in the navigation bar lists the commands.
              </p>
            </div>
          </div>
        </div>
      )}

      {/* Notice: first-stop counts that failed a consistency check (the figures below then read "unknown") */}
      <div className={PAGE}><FirstStopNotice problems={fs.problems} className="my-2" /></div>

      <div className={`${PAGE} flex flex-col gap-10 py-6`}>
        {/* ── The pipeline as a rail of its ten stages ─────────────────────────────── */}
        <section aria-labelledby="stages-heading">
          <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
            <div>
              <p className="eyebrow">Pipeline · ten stages, fixed order</p>
              <h2 id="stages-heading" className={`mt-1 ${SECTION_H2}`}>How every run proceeds</h2>
            </div>
            <ul className="flex flex-wrap gap-2" aria-label="Who acts in a stage">
              {(Object.keys(ACTOR_LABEL) as StageActor[]).map((a) => (
                <li key={a} className={`chip ${ACTOR_MARK[a]}`}>{ACTOR_LABEL[a]}</li>
              ))}
            </ul>
          </div>
          <ol className="grid grid-cols-1 gap-px overflow-hidden rounded-xl border border-line bg-line sm:grid-cols-2 lg:grid-cols-5" aria-label="Pipeline stages, in order">
            {PIPELINE_STAGES.map((stage, i) => (
              <li key={stage.id} className="relative flex min-w-0 flex-col gap-2 bg-surface p-4">
                <span className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[11px] tabular-nums tracking-[0.12em] text-text-3">{String(i + 1).padStart(2, '0')}</span>
                  <span className={`chip ${ACTOR_MARK[stage.actor]}`}>{ACTOR_LABEL[stage.actor]}</span>
                </span>
                <span className="text-sm font-semibold leading-snug text-text">{stage.name}</span>
                <span className="text-[13px] leading-relaxed text-text-3">{stage.what}</span>
              </li>
            ))}
          </ol>
        </section>

        {/* ── Ways into the evidence ───────────────────────────────────────────────── */}
        <section aria-labelledby="explore-heading">
          <p className="eyebrow">Direct Evidence Exploration</p>
          <h2 id="explore-heading" className={`mt-1 ${SECTION_H2}`}>Open the record</h2>
          <p className="mt-1 text-sm leading-relaxed text-text-2">
            Inspect real execution logs, unified patch diffs, gate matrices, and empirical research answers:
          </p>
          <ul className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
            {tiles.map((t) => {
              const inner = (
                <>
                  <span className="flex items-center justify-between gap-2">
                    <span className="eyebrow">{t.eyebrow}</span>
                    {typeof t.go === 'string' ? <ArrowUpRight size={16} aria-hidden="true" className="text-text-3" /> : <ArrowRight size={16} aria-hidden="true" className="text-text-3" />}
                  </span>
                  <span className="text-[15px] font-semibold leading-snug text-text">{t.title}</span>
                  <span className="text-[13px] leading-relaxed text-text-3">{t.body}</span>
                  <span className="mt-auto pt-2 font-mono text-[13px] tabular-nums text-text-2">{t.figure}</span>
                </>
              );
              const box = `panel flex h-full min-h-11 w-full flex-col gap-2 p-4 text-left transition-colors hover:border-line-strong hover:bg-surface-2 ${t.primary ? 'border-line-strong' : ''}`;
              return (
                <li key={t.eyebrow}>
                  {typeof t.go === 'string'
                    ? <a {...linkTo(t.go)} className={box}>{inner}</a>
                    : <button type="button" onClick={t.go} className={box}>{inner}</button>}
                </li>
              );
            })}
          </ul>
        </section>

        <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-12">
          <section aria-labelledby="recent-runs" className="panel min-w-0 p-4 sm:p-5 xl:col-span-7">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
              <div>
                <p className="eyebrow">Runs · newest first</p>
                <h2 id="recent-runs" className={`mt-1 ${SECTION_H2}`}>Latest recorded runs</h2>
              </div>
              <a {...linkTo('/console/explorer')} className="flex min-h-11 items-center text-sm font-medium text-lead-ink underline underline-offset-4">All runs</a>
            </div>
            {recent.length === 0 ? <p className="py-4 text-sm text-text-3">No run in this snapshot records a start time.</p> : (
              <ul role="list" className="divide-y divide-line">
                {recent.map((r) => {
                  const tone = runOutcomeTone(r);
                  return (
                    <li key={r.run_id}>
                      <a {...linkTo(`/console/explorer?run=${encodeURIComponent(r.run_id)}`)}
                        className="grid min-h-14 grid-cols-1 items-center gap-x-4 gap-y-0.5 rounded-md py-2 text-sm hover:bg-surface-2 sm:grid-cols-[10.5rem_minmax(0,1fr)_minmax(0,13rem)] sm:px-2">
                        <span className="font-mono text-[13px] tabular-nums text-text-3">{r.started_at!.slice(0, 16).replace('T', ' ')} UTC</span>
                        <span className="min-w-0"><span className="block break-words font-medium">{runFaultName(r) ?? r.fault_id ?? 'No fault recorded'}</span><span className="block text-text-3">{runModeLabel(r)}</span></span>
                        <span className={`font-medium sm:text-right ${tone === 'pass' ? 'text-success-ink' : tone === 'warning' ? 'text-warning-ink' : 'text-text-2'}`}>{runOutcome(r)}</span>
                      </a>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          <div className="flex min-w-0 flex-col gap-6 xl:col-span-5">
            <section aria-labelledby="outcomes" className="panel p-4 sm:p-5">
              <p className="eyebrow">Runs · by recorded outcome</p>
              <h2 id="outcomes" className={`mt-1 border-b border-line pb-3 ${SECTION_H2}`}>How the runs ended</h2>
              <ul role="list" className="mt-3 flex flex-col gap-1">
                {outcomes.map((o) => (
                  <li key={o.value}>
                    <a {...linkTo(`/console/explorer?outcome=${encodeURIComponent(o.value)}`)} className="grid min-h-11 grid-cols-[minmax(0,1fr)_2.5rem] items-center gap-x-3 rounded-md px-1 py-1 text-sm hover:bg-surface-2 lg:min-h-9">
                      <span className="min-w-0"><span className="block break-words">{o.value}</span>
                        <span className="mt-1 block h-1 rounded-full bg-surface-2"><span className="block h-full rounded-full bg-series-2" style={{ width: `${(o.count / Math.max(1, runs.length)) * 100}%` }} /></span></span>
                      <span className="text-right font-mono font-semibold tabular-nums">{o.count}</span>
                    </a>
                  </li>
                ))}
              </ul>
            </section>
            <section aria-labelledby="deploys" className="panel p-4 sm:p-5">
              <p className="eyebrow">Deploy · recorded events</p>
              <h2 id="deploys" className={`mt-1 border-b border-line pb-3 ${SECTION_H2}`}>Deployments and approvals</h2>
              <dl className="mt-3 grid grid-cols-3 gap-3 text-sm">
                {([['Promoted', deployed('promoted')], ['Rolled back', deployed('rolled back')], ['Approval records', approvals?.length ?? null]] as const).map(([label, n]) => (
                  <div key={label}><dt className="text-text-3">{label}</dt><dd className="font-mono text-xl font-semibold tabular-nums">{fmtNum(n)}</dd></div>
                ))}
              </dl>
            </section>
          </div>
        </div>

        <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-12">
          {/* Left: research questions, the gate funnel and the decision tiers */}
          <div className="flex min-w-0 flex-col gap-6 xl:col-span-7">
            <section className="panel p-4 sm:p-5" aria-labelledby="questions-heading">
              <p className="eyebrow">Research · three questions</p>
              <h2 id="questions-heading" className={`mb-3 mt-1 ${SECTION_H2}`}>
                Research Questions &amp; Fixed Pipeline Flow
              </h2>
              <dl className="flex flex-col gap-2 text-base leading-relaxed text-text-2">
                {['RQ1', 'RQ2', 'RQ3'].map((id) => (
                  <div key={id} className="flex gap-3">
                    <dt className="font-mono text-sm font-semibold leading-7 text-text">{id}</dt>
                    <dd>{researchQuestion(snapshot, id)?.question ?? 'not in this snapshot (unknown)'}</dd>
                  </div>
                ))}
              </dl>
              <p className="mt-3 text-sm leading-relaxed text-text-3">
                AutoImmune uses a strictly deterministic orchestrator. A language model is used only in <code>diagnose()</code> and <code>draft_patches()</code>; all validation, gating, risk tiering, deployment and rollback are deterministic code.
              </p>
            </section>

            {/* The 4 Sequential Validation Gates (Docker with --network none) */}
            <section className="panel p-4 sm:p-5" aria-labelledby="funnel-heading">
              <div className="mb-3 flex flex-wrap items-end justify-between gap-2 border-b border-line pb-3">
                <div>
                  <p className="eyebrow">Gates · V0–V3</p>
                  <h2 id="funnel-heading" className={`mt-1 ${SECTION_H2}`}>The 4-Gate Isolated Execution Funnel</h2>
                </div>
                <span className="text-sm text-text-3">Docker sandbox: <code>--network none</code></span>
              </div>

              <WideTable label="First stops per gate">
                <table className="w-full min-w-[520px] border-collapse text-left text-sm">
                  <thead className="border-b border-line bg-surface-2">
                    <tr>
                      <th className={TH}>Gate</th>
                      <th className={TH}>Execution Objective</th>
                      <th className={TH}>Failure Condition</th>
                      {COHORT_ORDER.map((c) => (
                        <th key={c} className={`${TH} text-right`}>
                          First stop: {COHORT_NAME[c]}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line text-sm">
                    {([
                      ['V0', 'Syntax & Compilation', <><code>git apply --check</code> fails or <code>mvn compile</code> non-zero</>],
                      ['V1', 'Visible Target Reproduction Test', 'Fault reproduction unit test fails'],
                      ['V2', 'Regression Test Suite', 'Any existing healthy unit/integration test regresses'],
                      ['V3', 'Differential Security Analysis', 'Semgrep differential scan finds new vulnerability'],
                    ] as const).map(([gate, objective, condition]) => (
                      <tr key={gate} className="hover:bg-surface-2/40">
                        <td className="p-3 font-bold text-text"><code>{gate}</code></td>
                        <td className="p-3 text-text">{objective}</td>
                        <td className="p-3 text-text-3">{condition}</td>
                        {COHORT_ORDER.map((c) => (
                          <td key={c} className="p-3 text-right font-mono text-[13px] font-semibold tabular-nums text-text">
                            {stopCell(c, gate)}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </WideTable>
              <p className="mt-2 text-sm leading-relaxed text-text-3">
                First stop per research unit ({fmtNum(units.total)} units: {fmtNum(units.llm)} AI-written, {fmtNum(units.scripted)} hand-built,
                from {fmtNum(evidenceRows)} evidence rows). Each unit stops at its earliest failing gate; a gate's count is of the units
                that reached it. Source: {firstStopSource(fs)}.
              </p>
            </section>

            {/* Risk Tiers & Deterministic Decision Engine */}
            <section className="panel p-4 sm:p-5" aria-labelledby="tiers-heading">
              <p className="eyebrow">Decision · config/decision.yaml</p>
              <h2 id="tiers-heading" className={`mb-3 mt-1 ${SECTION_H2}`}>
                Deterministic Risk Tiers (config/decision.yaml)
              </h2>
              <dl className="grid grid-cols-1 gap-4 border-t border-line pt-4 sm:grid-cols-3">
                <div className="flex flex-col gap-1">
                  <dt className="text-sm font-semibold text-danger-ink">REJECT (High Tier)</dt>
                  <dd className="text-sm leading-relaxed text-text-2">
                    V0, V1, or V2 fails, or a new high-severity Semgrep finding is introduced. Candidate is discarded immediately.
                  </dd>
                </div>
                <div className="flex flex-col gap-1">
                  <dt className="text-sm font-semibold text-warning-ink">ESCALATE (Medium Tier)</dt>
                  <dd className="text-sm leading-relaxed text-text-2">
                    All gates pass, but low-severity findings exist, diff exceeds line limits, file outside diagnosis, sample disagreement, or the overfitting check flags the patch.
                  </dd>
                </div>
                <div className="flex flex-col gap-1">
                  <dt className="text-sm font-semibold text-success-ink">AUTO_APPLY (Low Tier)</dt>
                  <dd className="text-sm leading-relaxed text-text-2">
                    All gates and the overfitting check pass, no new findings, diff inside diagnosed file and within strict size threshold. Unattended deployment permitted.
                  </dd>
                </div>
              </dl>
            </section>
          </div>

          {/* Right: benchmark faults */}
          <section className="panel min-w-0 p-4 sm:p-5 xl:col-span-5" aria-labelledby="faults-heading">
            <p className="eyebrow">Faults · injected</p>
            <h2 id="faults-heading" className={`mb-3 mt-1 ${SECTION_H2}`}>
              Benchmark Fault Profiles
            </h2>
            <WideTable label="Benchmark faults">
              <table className="w-full min-w-[400px] border-collapse text-left text-sm">
                <thead className="border-b border-line bg-surface-2">
                  <tr>
                    <th className={TH}>Fault ID</th>
                    <th className={TH}>Name (from the snapshot)</th>
                    <th className={`${TH} text-right`}>Recorded Runs</th>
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
                      <tr key={f.id} className="align-top hover:bg-surface-2/40">
                        <td className="p-3 font-bold text-text">
                          <code>{f.id}</code>
                        </td>
                        <td className="p-3 text-text">
                          {f.short}
                          {f.description && <span className="block text-sm text-text-3">{f.description}</span>}
                        </td>
                        <td className="p-3 text-right font-mono tabular-nums text-text-2">
                          {f.runs}
                          {f.excludedRuns > 0 && (
                            <span className="block font-sans text-warning-ink">{f.excludedRuns} excluded</span>
                          )}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </WideTable>
          </section>
        </div>

        {/* Authoritative Provenance Record */}
        <dl className="panel-quiet grid grid-cols-1 gap-x-6 gap-y-3 p-4 text-sm text-text-3 sm:grid-cols-2 sm:p-5 xl:grid-cols-4">
          <div>
            <dt className="eyebrow">Git Commit Hash</dt>
            <dd className="mt-1 font-mono text-sm text-text">
              <code>{git.short} ({git.branch})</code>
            </dd>
          </div>
          <div>
            <dt className="eyebrow">Acceptance Snapshot</dt>
            <dd className="mt-1 font-mono text-sm text-text">
              {str(metadata.acceptance_as_of) ?? UNKNOWN}
            </dd>
          </div>
          <div>
            <dt className="eyebrow">Target Service</dt>
            <dd className="mt-1 text-sm font-medium text-text">
              Java 17, Spring Boot 3, Maven
            </dd>
          </div>
          <div>
            <dt className="eyebrow">Isolated Sandbox</dt>
            <dd className="mt-1 text-sm font-medium text-text">
              Docker <code>--network none</code>
            </dd>
          </div>
        </dl>
      </div>

      {caseStudies.length > 0 && (
        <section aria-labelledby="case-studies-heading" className="mt-4 border-t border-line py-8">
          <div className={PAGE}>
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div>
                <p className="eyebrow">Recorded runs · selected by rule</p>
                <h2 id="case-studies-heading" className={`mt-1 ${SECTION_H2}`}>Case studies</h2>
              </div>
              <button type="button" onClick={() => onNavigate('results')} className="flex min-h-11 items-center text-sm font-medium text-lead-ink underline underline-offset-4">
                Full records in Research Results
              </button>
            </div>
            <ul role="list" className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2 2xl:grid-cols-4">
              {caseStudies.map((cs, i) => <CaseStudy key={i} snapshot={snapshot} cs={cs} onOpenRun={onOpenRun} />)}
            </ul>
          </div>
        </section>
      )}
    </div>
  );
};

const Figure: React.FC<{ label: string; children: React.ReactNode }> = ({ label, children }) => (
  <div className="flex min-w-0 flex-col gap-1.5 bg-surface p-4">
    <span className="text-[13px] font-medium text-text-3">{label}</span>
    <span className="font-mono text-xl font-semibold tabular-nums tracking-tight text-text sm:text-2xl">{children}</span>
  </div>
);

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
    <li className="panel flex min-w-0 flex-col gap-2 p-4 text-sm">
      <div className="flex items-center justify-between gap-2"><code className="font-mono text-base font-bold">{cs.fault_id}</code><StatusBadge status={cand?.decision?.decision ?? 'not recorded'} /></div>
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
