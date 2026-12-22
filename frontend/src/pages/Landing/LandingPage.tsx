/**
 * The landing page: one continuous scroll through a single repair of order-service, in nine scenes (scenes/), with
 * the one particle figure of the app travelling from scene to scene. Each scene places an anchor (components/agent);
 * the stage stands the figure in whichever is nearest the middle of the window and glides it across. The page
 * itself draws no canvas.
 *
 * The story is a real recorded run where the snapshot has one (scenes/story.ts picks it); its incident, diagnosis and
 * diffs come from the run's detail file, loaded when the visitor scrolls toward the story. Until then, and when there
 * is no snapshot, the scenes show illustrations that say they are illustrations. After the story: the research
 * itself, as before (what is measured, the evidence, how a repair happens, the results and the team).
 */
import React from 'react';
import { House, Workflow, ClipboardCheck, LayoutDashboard, Users } from 'lucide-react';
import type { EvidenceSnapshot, RunRecord } from '../../types/evidence';
import { SiteHeader } from '../../components/layout/SiteHeader';
import { AppLiquidNav, AppNavItem } from '../../components/layout/AppLiquidNav';
import { linkTo } from '../../lib/router';
import { takesFocus } from '../../lib/focus';
import { useRunDetail } from '../../lib/data';
import { isObj } from '../../lib/evidence';
import { EvidencePending, HowItWorks, Measures, RecordedResults, SECTION, RH2, Team, type EnterConsole } from './research';
import { pickStory } from './scenes/story';
import { HeroScene } from './scenes/Hero';
import { FailureScene, ObservationScene } from './scenes/Service';
import { DiagnosisScene, PatchesScene } from './scenes/Repair';
import { ValidationScene } from './scenes/Validation';
import { DecisionScene, RecoveryScene } from './scenes/Outcome';
import { ConsolesScene } from './scenes/Consoles';
import { LANDING_CSS } from './scenes/landingCss';

export { LANDING_SCENES } from './scenes/sceneList';

const LANDING_NAV: Array<AppNavItem & { sectionId: string | null }> = [
  { label: 'Introduction', icon: House, sectionId: null, href: '/' },
  { label: 'How It Works', icon: Workflow, sectionId: 'observation', href: '#observation' },
  { label: 'Results', icon: ClipboardCheck, sectionId: 'results', href: '#results' },
  { label: 'Consoles', icon: LayoutDashboard, sectionId: 'consoles', href: '#consoles' },
  { label: 'Project Team', icon: Users, sectionId: 'team', href: '#team' },
];

interface LandingPageProps {
  /** null while the recorded evidence is loading or could not be loaded; the introduction does not wait for it. */
  snapshot: EvidenceSnapshot | null;
  snapshotError?: string;
  onRetry?: () => void;
  onEnterConsole: EnterConsole;
}

/**
 * The full record of the story's run, once the visitor comes near the story. Before that (and in static rendering)
 * null, so the first render shows only what the summary snapshot holds, whether the snapshot is whole or split.
 */
function useStoryDetail(run: RunRecord | undefined, near: React.RefObject<HTMLElement | null>): { detail: RunRecord | null; failed: boolean } {
  const [armed, setArmed] = React.useState(false);
  React.useEffect(() => {
    if (!run || armed) return;
    const el = near.current;
    if (!el || typeof IntersectionObserver === 'undefined') {
      setArmed(true);
      return;
    }
    const io = new IntersectionObserver(([entry]) => {
      if (entry?.isIntersecting) {
        setArmed(true);
        io.disconnect();
      }
    }, { rootMargin: '75% 0px 75% 0px' });
    io.observe(el);
    return () => io.disconnect();
  }, [run, armed, near]);
  const loaded = useRunDetail(armed ? run : undefined);
  const full = armed && loaded.state === 'ready' && loaded.run && isObj(loaded.run) ? loaded.run : null;
  return { detail: full, failed: armed && loaded.state === 'error' };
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

  const story = React.useMemo(() => pickStory(snapshot), [snapshot]);
  const storyStart = React.useRef<HTMLDivElement>(null);
  const { detail, failed } = useStoryDetail(story?.run, storyStart);
  const runs = React.useMemo(() => (snapshot && Array.isArray(snapshot.runs) ? snapshot.runs : []), [snapshot]);

  return (
    <div className="flex min-h-[100dvh] flex-col font-sans text-text">
      <style>{LANDING_CSS}</style>
      <SiteHeader area="Research Prototype" menu={[
        ...LANDING_NAV.filter((item) => item.sectionId).map(({ label, href }) => ({ label, href })),
        { label: 'Research Console', href: '/console' }, { label: 'Operations Console', href: '/operations' }]}>
        <div className="hidden md:block">
          <AppLiquidNav items={LANDING_NAV} active={activeNav} onSelect={goToSection} labelsFrom={1024} />
        </div>
      </SiteHeader>

      <main id="content" ref={takesFocus} tabIndex={-1} className="flex flex-1 flex-col outline-none">
        <HeroScene onEnterConsole={onEnterConsole} />
        <div ref={storyStart} className="flex flex-col">
          <ObservationScene />
          <FailureScene story={story} detail={detail} snapshotRuns={runs} />
          <DiagnosisScene story={story} detail={detail} failed={failed} />
          <PatchesScene story={story} detail={detail} failed={failed} />
          <ValidationScene story={story} />
          <DecisionScene story={story} />
          <RecoveryScene story={story} snapshot={snapshot} />
        </div>
        <ConsolesScene snapshot={snapshot} snapshotError={snapshotError} onRetry={onRetry} onEnterConsole={onEnterConsole} />

        <Measures snapshot={snapshot} snapshotError={snapshotError} onRetry={onRetry} />
        <HowItWorks />
        {snapshot ? <RecordedResults snapshot={snapshot} onEnterConsole={onEnterConsole} /> : (
          <section id="results" aria-labelledby="results-title" className={SECTION}>
            <h2 id="results-title" className={`${RH2} mb-6`}>What has been demonstrated</h2>
            <EvidencePending error={snapshotError} onRetry={onRetry} />
          </section>
        )}
        <Team />
      </main>

      <footer className="border-t border-line px-4 py-8 text-sm text-text-3 sm:px-6 lg:px-12">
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
