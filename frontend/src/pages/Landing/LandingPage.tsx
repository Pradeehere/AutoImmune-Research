import React from 'react';
import { EvidenceSnapshot } from '../../types/evidence';
import { SiteHeader } from '../../components/layout/SiteHeader';
import { linkTo } from '../../lib/router';
import { ACTOR_LABEL, GATES_EXPLAINED, PIPELINE_STAGES } from '../../lib/stages';
import { AppLiquidNav, AppNavItem } from '../../components/layout/AppLiquidNav';
import { House, Workflow, ClipboardCheck, LayoutDashboard, Users } from 'lucide-react';
import { Cohort } from '../../types/evidence';
import { FirstStopNotice } from '../../components/common/FirstStopNotice';
import {
  COHORT_NAME,
  COHORT_ORDER,
  RUN_MODE_LABEL,
  UNKNOWN,
  analyseCheck,
  candidateDeploy,
  candidateOrigin,
  caseStudyHeading,
  cohortUnits,
  deployState,
  faultName,
  featuredRunId,
  firstStops,
  faultCatalog,
  fmtNum,
  funnel,
  fmtGateTiming,
  gateTiming,
  gatesPassed,
  healthWindowText,
  labelReviewStatus,
  meta,
  policyKofN,
  rows,
  runMode,
  runOutcome,
  runOutcomeTone,
  schemaVersion,
  silentEscapeCase,
  str,
  toNum,
  unitCounts,
  unsafeByLabel,
  type FunnelRow,
  type OutcomeTone,
} from '../../lib/evidence';
import {
  ArrowRight,
  Terminal,
  AlertTriangle,
  CheckCircle2,
  Minus,
  Activity,
} from 'lucide-react';

const LANDING_NAV: Array<AppNavItem & { sectionId: string | null }> = [
  { label: 'Introduction', icon: House, sectionId: null },
  { label: 'How It Works', icon: Workflow, sectionId: 'how-it-works' },
  { label: 'Results', icon: ClipboardCheck, sectionId: 'results' },
  { label: 'Consoles', icon: LayoutDashboard, sectionId: 'consoles' },
  { label: 'Project Team', icon: Users, sectionId: 'team' },
];

const TEAM = [
  { name: 'Agni MN', usn: '23ETIS411005' },
  { name: 'Pradeep S', usn: '23ETIS411035' },
  { name: 'Nehal S', usn: '23ETIS411046' },
];
const STACK = [
  ['Orchestrator', 'Python 3.12', 'A fixed sequence of steps, no agent loops'],
  ['Repaired service', 'Java 17, Spring Boot 3', 'order-service with its Maven test suite'],
  ['Isolation and scanning', 'Docker and Semgrep', 'No network in the sandbox; only new findings count'],
  ['Consoles', 'React, TypeScript, Vite', 'FastAPI and PostgreSQL behind the operations console'],
] as const;

const SECTION = 'mx-auto w-full max-w-7xl border-b border-line px-4 py-12 sm:px-6 lg:px-12 lg:py-16';
const H2 = 'text-[24px] font-bold leading-tight tracking-tight text-text sm:text-[30px]';

/**
 * Icon and colours of the featured-run badge per outcome tone: the pass icon only for a recorded
 * promotion, a warning for a rejection, rollback or error, and a neutral dash for anything else.
 */
const OUTCOME_BADGE: Record<OutcomeTone, { Icon: typeof CheckCircle2; classes: string }> = {
  pass: { Icon: CheckCircle2, classes: 'bg-success-tint text-success-ink' },
  warning: { Icon: AlertTriangle, classes: 'bg-warning-tint text-warning-ink' },
  neutral: { Icon: Minus, classes: 'bg-surface-2 text-text' },
};

interface LandingPageProps {
  /** null while the recorded evidence is loading or could not be loaded; the introduction does not wait for it. */
  snapshot: EvidenceSnapshot | null;
  snapshotError?: string;
  onRetry?: () => void;
  onEnterConsole: (initialTab?: 'overview' | 'explorer' | 'inspector' | 'results') => void;
}

export const LandingPage: React.FC<LandingPageProps> = ({ snapshot, snapshotError, onRetry, onEnterConsole }) => {
  // The active item follows the section in view; during a click's own scroll the spy is paused.
  const [activeNav, setActiveNav] = React.useState(0);
  const spyPausedUntil = React.useRef(0);
  React.useEffect(() => {
    let raf = 0;
    const spy = () => {
      raf = 0;
      if (Date.now() < spyPausedUntil.current) return;
      let current = 0;
      LANDING_NAV.forEach((item, i) => {
        const el = item.sectionId ? document.getElementById(item.sectionId) : null;
        if (el && el.getBoundingClientRect().top <= 120) current = i;
      });
      setActiveNav(current);
    };
    const onScroll = () => { if (!raf) raf = requestAnimationFrame(spy); };
    window.addEventListener('scroll', onScroll, { passive: true });
    spy();
    return () => { window.removeEventListener('scroll', onScroll); cancelAnimationFrame(raf); };
  }, []);
  const goToSection = (i: number) => {
    setActiveNav(i);
    spyPausedUntil.current = Date.now() + 1000;
    const id = LANDING_NAV[i].sectionId;
    const behavior = window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth';
    if (!id) window.scrollTo({ top: 0, behavior });
    else document.getElementById(id)?.scrollIntoView({ behavior });
  };

  return (
    <div className="flex min-h-[100dvh] flex-col bg-page font-sans text-text">
      <SiteHeader area="Research Prototype" menu={[
        ...LANDING_NAV.filter((item) => item.sectionId).map((item) => ({ label: item.label, href: `#${item.sectionId}` })),
        { label: 'Research Console', href: '/console' }, { label: 'Operations Console', href: '/operations' }]}>
        <div className="hidden md:block">
          <AppLiquidNav items={LANDING_NAV} active={activeNav} onSelect={goToSection} labelsFrom={1024} />
        </div>
      </SiteHeader>

      <main id="content" tabIndex={-1} className="flex flex-1 flex-col outline-none">
        <section className={SECTION}>
          <div className="grid grid-cols-1 items-start gap-10 lg:grid-cols-12 lg:gap-12">
            <div className="flex flex-col gap-6 lg:col-span-7">
              <h1 className="text-[30px] font-bold leading-[1.15] tracking-tight sm:text-[40px]">
                A service that repairs its own faults, and tests every fix before it goes live
              </h1>
              <p className="text-base leading-relaxed text-text-2 sm:text-lg">
                AutoImmune watches a Spring Boot service. When something breaks, it finds the likely cause, drafts candidate
                patches, and runs each one through four checks. A patch that passes can deploy, an uncertain one waits for a
                person, and a bad deployment is rolled back to the previous image.
              </p>
              <p className="text-base leading-relaxed text-text-2">
                AI-written patches can pass every visible test and still be wrong. This project measures how much
                evidence is enough to let one deploy without a person looking at it.
              </p>
              <div className="flex flex-wrap items-center gap-3 pt-1">
                <button type="button" onClick={() => onEnterConsole('overview')}
                  className="flex min-h-12 items-center gap-2.5 rounded bg-action px-5 text-base font-semibold text-on-action hover:bg-action-hover">
                  Explore the recorded evidence <ArrowRight size={18} aria-hidden="true" />
                </button>
                <a {...linkTo('/operations')} className="flex min-h-12 items-center gap-2 rounded border border-line-strong px-5 text-base font-medium hover:bg-surface-2">
                  Open the operations console
                </a>
              </div>
              <p className="border-t border-line pt-4 text-sm leading-relaxed text-text-3">
                Final-year engineering research project: <cite className="not-italic text-text-2">AutoImmune: An Empirical Study of
                Validation-Gated Deployment Strategies for LLM-Generated Software Patches</cite>
              </p>
            </div>
            <div className="lg:col-span-5">
              {snapshot ? <EvidenceCard snapshot={snapshot} onEnterConsole={onEnterConsole} />
                : <EvidencePending error={snapshotError} onRetry={onRetry} tall />}
            </div>
          </div>
        </section>

        <section id="how-it-works" className={`${SECTION} scroll-mt-14`}>
          <h2 className={H2}>How a repair happens</h2>
          <p className="mt-3 max-w-3xl text-base leading-relaxed text-text-2">
            Every run follows the same {PIPELINE_STAGES.length} stages. An AI model may only rank the suspect files and draft the
            patches. In replay, rule and scripted runs those two steps use saved answers, a fixed rule or prepared patches, and
            every record says which. Everything else is ordinary code with fixed rules.
          </p>
          <ol className="mt-8 grid grid-cols-1 border-t border-line md:grid-cols-2 md:gap-x-10">
            {PIPELINE_STAGES.map((stage, i) => (
              <li key={stage.id} className="flex gap-4 border-b border-line py-4">
                <span className="w-6 flex-shrink-0 text-right text-base font-bold tabular-nums text-text-3" aria-hidden="true">{i + 1}</span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                    <h3 className="text-base font-semibold">{stage.name}</h3>
                    <span className={`text-sm font-medium ${stage.actor === 'model' ? 'text-lead-ink' : stage.actor === 'person' ? 'text-support-ink' : 'text-text-3'}`}>{ACTOR_LABEL[stage.actor]}</span>
                  </div>
                  <p className="mt-0.5 text-sm leading-relaxed text-text-2">{stage.what}</p>
                </div>
              </li>
            ))}
          </ol>

          <h3 className="mt-12 text-xl font-semibold">What the four gates stop</h3>
          <p className="mt-2 max-w-3xl text-base leading-relaxed text-text-2">
            They run in this order inside Docker with <code>--network none</code>. A patch stops at the first gate it fails, and a
            timeout or a tool error never counts as a pass.
          </p>
          <div className="mt-5 overflow-x-auto rounded border border-line" role="region" aria-label="The four validation gates" tabIndex={0}>
            <table className="w-full min-w-[620px] border-collapse text-left text-sm">
              <thead className="border-b border-line bg-surface-2 text-text-3">
                <tr><th scope="col" className="p-3 font-medium">Gate</th><th scope="col" className="p-3 font-medium">A pass means the patch</th><th scope="col" className="p-3 font-medium">Stops</th><th scope="col" className="p-3 font-medium">Check</th></tr>
              </thead>
              <tbody className="divide-y divide-line">
                {GATES_EXPLAINED.map((g) => (
                  <tr key={g.gate}><th scope="row" className="p-3 font-bold"><code>{g.gate}</code></th><td className="p-3 font-medium">{g.name}</td><td className="p-3 text-text-2">{g.stops}</td><td className="p-3 text-text-2">{g.how}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-4 max-w-3xl text-sm leading-relaxed text-text-3">
            A separate check looks for patches that only special-case the tested input. It can send a patch to a person, but it
            is not a gate and never rejects one.
          </p>
        </section>

        {snapshot ? <RecordedResults snapshot={snapshot} onEnterConsole={onEnterConsole} /> : (
          <section id="results" className={`${SECTION} scroll-mt-14`}>
            <h2 className={`${H2} mb-6`}>What has been demonstrated</h2>
            <EvidencePending error={snapshotError} onRetry={onRetry} />
          </section>
        )}

        <section id="consoles" className={`${SECTION} scroll-mt-14`}>
          <h2 className={H2}>Two consoles</h2>
          <div className="mt-6 grid grid-cols-1 gap-10 md:grid-cols-2">
            <div className="flex flex-col items-start gap-3 border-t-2 border-lead pt-4">
              <h3 className="text-xl font-semibold">Research Console</h3>
              <p className="text-base leading-relaxed text-text-2">
                A read-only view of published runs: every incident, diagnosis, patch, gate result and decision. It needs no
                account and nothing else running.
              </p>
              <button type="button" onClick={() => onEnterConsole('overview')} className="flex min-h-11 items-center gap-2 font-semibold text-lead-ink underline underline-offset-4">
                Open the Research Console <ArrowRight size={16} aria-hidden="true" />
              </button>
            </div>
            <div className="flex flex-col items-start gap-3 border-t-2 border-support pt-4">
              <h3 className="text-xl font-semibold">Operations Console</h3>
              <p className="text-base leading-relaxed text-text-2">
                The live side: submit a patch, follow its validation, approve or reject a release and watch it deploy. It needs
                the platform services running and an operator token from whoever runs them.
              </p>
              <a {...linkTo('/operations')} className="flex min-h-11 items-center gap-2 font-semibold text-lead-ink underline underline-offset-4">
                Sign in to the Operations Console <ArrowRight size={16} aria-hidden="true" />
              </a>
            </div>
          </div>
        </section>

        <section id="team" className="mx-auto w-full max-w-7xl scroll-mt-14 px-4 py-12 sm:px-6 lg:px-12 lg:py-16">
          <h2 className={H2}>Project team</h2>
          <p className="mt-3 text-base text-text-2">Department of Computer Science &amp; Engineering, final-year research project.</p>
          <ul role="list" className="mt-6 grid grid-cols-1 border-y border-line sm:grid-cols-3">
            {TEAM.map((member) => (
              <li key={member.usn} className="flex flex-col gap-1 border-line py-4 [&:not(:first-child)]:border-t sm:[&:not(:first-child)]:border-l sm:[&:not(:first-child)]:border-t-0 sm:[&:not(:first-child)]:pl-6">
                <span className="text-lg font-semibold">{member.name}</span>
                <span className="text-sm text-text-3">Researcher &amp; Candidate Engineer</span>
                <span className="text-sm text-text-3">USN: <code className="text-text">{member.usn}</code></span>
              </li>
            ))}
          </ul>
          <h3 className="mt-10 text-xl font-semibold">Built with</h3>
          <dl className="mt-4 grid grid-cols-1 gap-6 text-sm sm:grid-cols-2 lg:grid-cols-4">
            {STACK.map(([part, tech, note]) => (
              <div key={part}><dt className="font-medium text-text-3">{part}</dt><dd className="mt-1"><span className="block font-semibold">{tech}</span><span className="mt-1 block text-text-3">{note}</span></dd></div>
            ))}
          </dl>
        </section>
      </main>

      <footer className="border-t border-line bg-surface px-4 py-8 text-sm text-text-3 sm:px-6 lg:px-12">
        <div className="mx-auto flex max-w-7xl flex-col items-start justify-between gap-4 sm:flex-row sm:items-center">
          <span>AutoImmune is a research prototype, not a production service.</span>
          <nav aria-label="Footer" className="flex flex-wrap gap-x-6">
            <button type="button" onClick={() => onEnterConsole('results')} className="min-h-11 hover:text-text">Research results</button>
            <a {...linkTo('/operations')} className="flex min-h-11 items-center hover:text-text">Operations console</a>
            <button type="button" onClick={() => goToSection(0)} className="min-h-11 hover:text-text">Back to top</button>
          </nav>
        </div>
      </footer>
    </div>
  );
};

const EvidencePending: React.FC<{ error?: string; onRetry?: () => void; tall?: boolean }> = ({ error, onRetry, tall }) => (
  <div role="status" className={`flex flex-col items-start justify-center gap-3 rounded-lg border border-line bg-surface p-5 text-sm text-text-2 ${tall ? 'min-h-[320px] lg:min-h-[460px]' : 'min-h-[160px]'}`}>
    {error ? (
      <>
        <p className="font-semibold text-danger-ink">The recorded evidence could not be loaded.</p>
        <p className="break-words">{error}</p>
        {onRetry && <button type="button" onClick={onRetry} className="min-h-11 rounded bg-action px-4 font-medium text-on-action hover:bg-action-hover">Try again</button>}
      </>
    ) : <p className="text-text-3">Loading the recorded evidence…</p>}
  </div>
);

type DataProps = { snapshot: EvidenceSnapshot; onEnterConsole: LandingPageProps['onEnterConsole'] };

const EvidenceCard: React.FC<DataProps> = ({ snapshot, onEnterConsole }) => {
  const metadata = meta(snapshot);
  const isAnalyseStale = analyseCheck(metadata).status === 'STALE';
  const fs = firstStops(snapshot);
  const funnels: Record<Cohort, FunnelRow[]> = {
    llm: funnel(fs, 'llm', cohortUnits(snapshot, 'llm')),
    scripted: funnel(fs, 'scripted', cohortUnits(snapshot, 'scripted')),
  };
  const featuredId = featuredRunId(snapshot);
  const featured = (Array.isArray(snapshot.runs) ? snapshot.runs : []).find((r) => r?.run_id === featuredId) ?? null;
  const featuredDeploy = (Array.isArray(featured?.candidates) ? featured!.candidates : []).find((c) => deployState(c) === 'promoted');
  const featuredTone: OutcomeTone = featured ? runOutcomeTone(featured) : 'neutral';
  const FeaturedIcon = OUTCOME_BADGE[featuredTone].Icon;
  const exportedAt = str(metadata.exported_at);
  return (
    <div className="flex flex-col gap-4">
      <div className="border border-line rounded-lg bg-surface p-4 sm:p-5 flex flex-col gap-4">
        <div className="flex items-center justify-between pb-3 border-b border-line">
          <div className="flex items-center gap-2">
            <Activity size={16} className="text-lead-ink" aria-hidden="true" />
            <span className="font-semibold text-text text-sm">From the recorded evidence</span>
          </div>
          <span className="text-sm px-2.5 py-0.5 rounded bg-surface-2 text-text-2 border border-line">
            Snapshot {exportedAt ? exportedAt.slice(0, 10) : 'export date unknown'}
          </span>
        </div>

        <div className="flex flex-col gap-3 text-sm">
          <div className="bg-page p-3.5 rounded border border-line flex flex-col gap-1.5">
            {featured ? (
              <>
                <div className="flex items-center justify-between text-sm text-text-3 gap-2">
                  <span>Featured run · {RUN_MODE_LABEL[runMode(featured)]}</span>
                  <code className="text-sm truncate">{faultName(snapshot.runs, featured.fault_id)}</code>
                </div>
                <code className="text-sm text-text font-semibold truncate">{featured.run_id}</code>
                <div className="flex items-center gap-2 mt-1 flex-wrap">
                  <span
                    data-outcome-tone={featuredTone}
                    className={`inline-flex items-center gap-1 text-sm px-2 py-0.5 rounded font-semibold ${OUTCOME_BADGE[featuredTone].classes}`}
                  >
                    <FeaturedIcon size={14} strokeWidth={1.75} aria-hidden="true" /> {runOutcome(featured)}
                  </span>
                  <span className="text-sm text-text-3">
                    {featuredDeploy ? healthWindowText(candidateDeploy(snapshot, featuredDeploy)) : 'no promoted deployment recorded'}
                  </span>
                </div>
              </>
            ) : (
              <span className="text-sm text-text-3">No run is recorded in this snapshot.</span>
            )}
          </div>

          {/* First stops per cohort for V0-V3 */}
          <div className="flex flex-col gap-2 pt-1">
            <span className="text-sm font-semibold text-text-3">
              Validation Gate Attrition (first stop per research unit, per cohort)
            </span>
            <FirstStopNotice problems={fs.problems} />
            <div className="space-y-2 text-sm">
              {(['V0', 'V1', 'V2', 'V3'] as const).map((g) => (
                <div key={g} className="flex flex-col gap-1">
                  <span className="text-text font-medium">{g}</span>
                  {COHORT_ORDER.map((c) => {
                    const r = funnels[c].find((x) => x.stop === g);
                    const known = r && r.stopped != null && r.reached != null;
                    const p = known && r!.reached! > 0 ? (r!.stopped! / r!.reached!) * 100 : null;
                    return (
                      <div key={c} className="flex items-center gap-2">
                        <div className="flex-1 bg-surface-2 h-2 rounded overflow-hidden">
                          {p != null && p > 0 && <div className="bg-danger-ink h-full rounded" style={{ width: `${Math.max(p, 1)}%` }} />}
                        </div>
                        <span className="w-[190px] flex-shrink-0 text-right sm:w-[230px] text-text-2 tabular-nums">
                          {COHORT_NAME[c]}: {known ? `${r!.stopped} stopped of ${r!.reached} reached` : UNKNOWN}
                        </span>
                      </div>
                    );
                  })}
                </div>
              ))}
            </div>
          </div>

          <button
            onClick={() => onEnterConsole('explorer')}
            className="w-full mt-2 min-h-11 px-3 rounded border border-line bg-page hover:bg-surface-2 text-text text-sm font-medium transition-colors flex items-center justify-center gap-1.5"
          >
            <span>Inspect this run in the Pipeline Explorer</span>
            <ArrowRight size={14} aria-hidden="true" />
          </button>
        </div>
      </div>

      {isAnalyseStale && (
        <div className="p-3 bg-warning-tint/30 border border-warning-line/50 rounded flex items-start gap-2.5 text-sm text-text-2">
          <Terminal size={14} className="text-warning-ink flex-shrink-0 mt-0.5" aria-hidden="true" />
          <span>
            <strong>analyse.py --check reported STALE</strong> when this snapshot was exported: the derived tables differed from
            what the current evidence produces, so figures read from them may be out of date.
          </span>
        </div>
      )}
    </div>
  );
};

/** What the published runs show. Every figure is read from the snapshot; cohorts are never pooled. */
const RecordedResults: React.FC<DataProps> = ({ snapshot, onEnterConsole }) => {
  const metadata = meta(snapshot);
  const units = unitCounts(snapshot);
  const runsRecorded = toNum(metadata.total_runs_recorded);
  const escape = silentEscapeCase(snapshot);
  const escapeHeading = escape ? caseStudyHeading(snapshot, escape.cs) : null;
  const escapeDeploy = escape ? candidateDeploy(snapshot, escape.cand) : null;
  const review = labelReviewStatus(snapshot);
  const unsafe = unsafeByLabel(snapshot);
  const policyRows = rows(snapshot, 'policies') ?? [];
  const policyDesc = (p: string) => str(policyRows.find((r) => r.policy === p)?.description) ?? 'description not recorded';
  const evidenceRows = toNum(metadata.total_evidence_rows);
  const faults = faultCatalog(snapshot);
  return (
    <section id="results" className={`${SECTION} scroll-mt-14`}>
      <h2 className={H2}>What has been demonstrated</h2>
      <p className="mt-3 max-w-3xl text-base leading-relaxed text-text-2">
        A pilot study on one service with injected faults. Results for AI-written and hand-built patches are always reported
        separately, and the sample is small.
      </p>
      <dl className="my-8 grid grid-cols-2 gap-4 border-y border-line py-4 text-sm sm:grid-cols-4">
        {([['Recorded runs', fmtNum(runsRecorded)], ['Evidence rows', evidenceRows == null ? 'EVIDENCE ROWS: UNKNOWN' : fmtNum(evidenceRows)],
          ['AI-written patches studied', fmtNum(units.llm)], ['Hand-built patches studied', fmtNum(units.scripted)]] as const).map(([label, value]) => (
          <div key={label}><dt className="font-medium text-text-3">{label}</dt><dd className="mt-0.5 text-xl font-bold tabular-nums">{value}</dd></div>
        ))}
      </dl>
      <h3 className="mb-3 text-xl font-semibold">Faults studied</h3>
      <ul role="list" className="mb-12 grid grid-cols-1 gap-x-10 text-sm sm:grid-cols-2 lg:grid-cols-3">
        {faults.map((f) => (
          <li key={f.id} className="flex items-baseline gap-3 border-b border-line py-2.5">
            <code className="font-bold">{f.id}</code>
            <span className="min-w-0 flex-1">{f.name}</span>
            <span className="flex-shrink-0 tabular-nums text-text-3">{f.runs} {f.runs === 1 ? 'run' : 'runs'}{f.excludedRuns > 0 ? ` (${f.excludedRuns} excluded run${f.excludedRuns > 1 ? 's' : ''})` : ''}</span>
          </li>
        ))}
      </ul>
      {/* Three Research Questions Grid */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6 mb-12">
        <div className="border-t-2 border-line-strong pt-4 flex flex-col gap-3">
          <span className="text-sm font-bold text-lead-ink">Research Question 1</span>
          <h3 className="text-lg font-bold text-text leading-snug">
            Gate Catch Effectiveness
          </h3>
          <p className="text-sm text-text-2 leading-relaxed">
            What classes of defects are caught by successive validation gates (syntax, reproduction, regression, static security), and what execution time does each gate introduce?
          </p>
          <div className="mt-auto pt-3 border-t border-line text-sm text-text-3">
            Recorded: median V0 execution time, {COHORT_ORDER.map((c) => `${COHORT_NAME[c]} ${fmtGateTiming(gateTiming(snapshot, c, 'V0'))}`).join(' · ')} (validation cost analysis).
          </div>
        </div>

        <div className="border-t-2 border-line-strong pt-4 flex flex-col gap-3">
          <span className="text-sm font-bold text-lead-ink">Research Question 2</span>
          <h3 className="text-lg font-bold text-text leading-snug">
            Unattended Deployment Safety
          </h3>
          <p className="text-sm text-text-2 leading-relaxed">
            How effectively can recorded execution evidence and post-deployment health windows identify unsafe repairs before production damage occurs?
          </p>
          <div className="mt-auto pt-3 border-t border-line text-sm text-text-3">
            Recorded:{' '}
            {unsafe && unsafe.length > 0
              ? unsafe.map((u) => `${u.label} (${COHORT_NAME[u.cohort]}): ${u.gateStopped} of ${u.total} stopped by V0–V3`).join('; ')
              : 'unsafe first-stop table not in this snapshot (unknown)'}
            .
          </div>
        </div>

        <div className="border-t-2 border-line-strong pt-4 flex flex-col gap-3">
          <span className="text-sm font-bold text-lead-ink">Research Question 3</span>
          <h3 className="text-lg font-bold text-text leading-snug">
            Human Review Trade-off
          </h3>
          <p className="text-sm text-text-2 leading-relaxed">
            Under what conditions can validation evidence support autonomous auto-application, reducing human review burden without compromising safety?
          </p>
          <div className="mt-auto pt-3 border-t border-line text-sm text-text-3">
            Recorded under policy B3: auto-applied{' '}
            {COHORT_ORDER.map((c) => `${COHORT_NAME[c]} ${policyKofN(snapshot, c, 'B3', 'auto_applied')}`).join(' · ')}; escalated to a
            person {COHORT_ORDER.map((c) => `${COHORT_NAME[c]} ${policyKofN(snapshot, c, 'B3', 'hir_escalated')}`).join(' · ')}.
          </div>
        </div>
      </div>

      {/* Policy Comparison Table (B0 - B3) */}
      <div className="border border-line rounded-lg overflow-hidden bg-surface mb-8">
        <div className="p-4 bg-surface-2 border-b border-line flex flex-wrap items-center justify-between gap-2 text-sm">
          <span className="font-semibold text-text">Policy Gating Strategy Comparison (B0–B3)</span>
          <span className="text-text-3 text-sm">
            {fmtNum(units.total)} research units; cohorts reported separately (analyse.py policies)
          </span>
        </div>

        <div className="overflow-x-auto" role="region" aria-label="Policy comparison" tabIndex={0}>
          <table className="w-full min-w-[640px] text-left text-sm border-collapse">
            <thead className="bg-surface-2 text-text-3 border-b border-line text-sm">
              <tr>
                <th className="p-3 font-medium">Policy</th>
                <th className="p-3 font-medium">Deployment Rule</th>
                <th className="p-3 font-medium">Human Review Rate (HIR)</th>
                <th className="p-3 font-medium">Unsafe Escape Rate</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line text-sm">
              {(['B0', 'B1', 'B2', 'B3'] as const).map((p) => (
                <tr key={p} className={`hover:bg-page transition-colors align-top ${p === 'B3' ? 'bg-lead-tint/15' : ''}`}>
                  <td className={`p-3 font-bold ${p === 'B3' ? 'text-lead-ink' : 'text-text'}`}>
                    <code>{p}</code>
                  </td>
                  <td className="p-3 text-text">{policyDesc(p)}</td>
                  {(['hir_escalated', 'unsafe_escape'] as const).map((metric) => (
                    <td key={metric} className="p-3 tabular-nums text-text">
                      {COHORT_ORDER.map((c) => (
                        <span key={c} className="block">
                          <span className="text-text-3">{COHORT_NAME[c]}: </span>
                          <span className="font-semibold">{policyKofN(snapshot, c, p, metric)}</span>
                        </span>
                      ))}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="flex justify-start">
        <button
          onClick={() => onEnterConsole('results')}
          className="min-h-11 px-4 rounded border border-line bg-surface hover:bg-surface-2 text-text text-sm font-medium transition-colors flex items-center gap-2"
        >
          <span>View Detailed Statistical Results &amp; Charts</span>
          <ArrowRight size={15} aria-hidden="true" />
        </button>
      </div>
      <div className="mt-12 grid grid-cols-1 items-start gap-8 lg:grid-cols-2">
        <div className="flex flex-col gap-4">
          <h3 className="text-xl font-semibold">Passing every gate is not proof of a correct fix</h3>
          <p className="text-base leading-relaxed text-text-2">
            A patch can satisfy all visible tests by special-casing their inputs. Each recorded patch was therefore also run
            against hidden tests that the pipeline never sees.{escape ? ' This one passed every gate and was still wrong.' : ''}
          </p>
        </div>
        {/* Case study selected from the snapshot: every gate passed, AUTO_APPLY, unsafe oracle label */}
        <div className="flex flex-col gap-4">
          <div className="p-4 sm:p-6 rounded-lg border border-line bg-surface flex flex-col gap-4">
            <div className="flex flex-wrap items-center justify-between pb-3 border-b border-line gap-2">
              <div className="flex items-center gap-2">
                <AlertTriangle size={16} className="text-warning-ink" aria-hidden="true" />
                <span className="font-semibold text-text text-sm">Recorded Case: All Gates Passed, Oracle Label Unsafe</span>
              </div>
              {escape && (
                <span className="text-sm px-2.5 py-0.5 rounded bg-warning-tint text-warning-ink font-semibold">Policy B3 Escape</span>
              )}
            </div>

            {escape ? (
              <>
                <div className="flex flex-col gap-2 text-sm">
                  <div className="flex items-center justify-between text-sm text-text-3 gap-2 flex-wrap">
                    <span>Incident: {faultName(snapshot.runs, escape.cand.fault_id)}</span>
                    <code className="break-all">{escape.cand.candidate_id}</code>
                  </div>
                  <h3 className="text-base font-bold text-text">{escapeHeading?.title}</h3>
                  <p className="text-text-2 font-medium">{candidateOrigin(escape.cand)}</p>
                  <code className="text-sm text-text-3 break-all">run {escape.cand.run_id}</code>
                  {schemaVersion(snapshot) >= 2 && str(escape.cs.what_happened) && (
                    <p className="text-text-2 leading-relaxed text-sm">{str(escape.cs.what_happened)}</p>
                  )}
                </div>

                <dl className="grid grid-cols-2 gap-3 p-3.5 bg-page rounded border border-line text-sm">
                  <div>
                    <dt className="text-text-3 text-sm font-medium">Runtime Decision</dt>
                    <dd className="font-semibold text-text text-sm mt-0.5">
                      {escape.cand.decision?.decision ?? 'not recorded'} ({deployState(escape.cand)})
                    </dd>
                  </div>
                  <div>
                    <dt className="text-text-3 text-sm font-medium">Docker Gates V0–V3</dt>
                    <dd className="font-semibold text-text text-sm mt-0.5">{gatesPassed(escape.cand)} passed</dd>
                  </div>
                  <div>
                    <dt className="text-text-3 text-sm font-medium">Health Window</dt>
                    <dd className="font-semibold text-text text-sm mt-0.5">{healthWindowText(escapeDeploy)}</dd>
                  </div>
                  <div>
                    <dt className="text-text-3 text-sm font-medium">Offline Oracle Label</dt>
                    <dd className="font-semibold text-danger-ink text-sm mt-0.5">{escape.cand.offline_oracle_label}</dd>
                  </div>
                </dl>
              </>
            ) : (
              <p className="text-sm text-text-3">
                No case study in this snapshot passed every gate, was auto-applied and carries an unsafe oracle label.
              </p>
            )}

            <p className="text-sm text-text-3 leading-relaxed">
              * Labels come from the offline oracle (<code>tools/oracle.py</code>: hidden tests and probes that the runtime
              pipeline never sees). Independent review of the labels: {review ?? 'status not recorded in this snapshot'}.
            </p>
          </div>
        </div>
      </div>
    </section>
  );
};
