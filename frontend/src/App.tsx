import React, { Suspense, startTransition, useCallback, useEffect, useRef, useState } from 'react';
import { TopNav } from './components/layout/TopNav';
import { SiteHeader } from './components/layout/SiteHeader';
import { ErrorBoundary } from './components/common/ErrorBoundary';
import { LoadError, NotFound, OfflineBanner, PageLoading } from './components/common/PageStates';
import type { EvidenceSnapshot } from './types/evidence';
import { candidateKey, featuredCandidate, featuredRunId, type CandidateRef } from './lib/evidence';
import { prefetchSnapshot, takeSnapshot } from './lib/data';
import { focusContent, takesFocus } from './lib/focus';
import { onDemand } from './lib/pages';
import { navigate, useLocation } from './lib/router';
import { consolePath, matchRoute, operationsTitle, type NavTab } from './lib/routes';
import { linkTo } from './lib/router';

// One chunk per route: a visitor downloads the code of the page they open.
const LandingPage = onDemand(() => import('./pages/Landing/LandingPage').then((m) => m.LandingPage));
const Overview = onDemand(() => import('./pages/Overview/Overview').then((m) => m.Overview));
const PipelineExplorer = onDemand(() => import('./pages/PipelineExplorer/PipelineExplorer').then((m) => m.PipelineExplorer));
const PatchInspector = onDemand(() => import('./pages/PatchInspector/PatchInspector').then((m) => m.PatchInspector));
const ResearchResults = onDemand(() => import('./pages/ResearchResults/ResearchResults').then((m) => m.ResearchResults));
const RiskEstimation = onDemand(() => import('./pages/RiskEstimation/RiskEstimation').then((m) => m.RiskEstimation));
const ValidationCost = onDemand(() => import('./pages/ValidationCost/ValidationCost').then((m) => m.ValidationCost));
const Operations = onDemand(() => import('./Operations').then((m) => m.Operations));

/** Start loading what the page at this address needs, code and data side by side. Resolves when the code is here. */
export function preloadPage(path: string): Promise<unknown> {
  const route = matchRoute(path);
  if (route.page === 'landing' || route.page === 'console') prefetchSnapshot();
  if (route.page === 'landing') return LandingPage.preload();
  if (route.page === 'operations') return Operations.preload();
  return route.page === 'console' ? PAGES[route.tab].preload() : Promise.resolve();
}

export type AppRoute = 'landing' | 'console';

const PAGES: Record<NavTab, { preload: () => Promise<unknown> }> = {
  overview: Overview, explorer: PipelineExplorer, inspector: PatchInspector, results: ResearchResults,
  'risk-estimation': RiskEstimation, 'validation-cost': ValidationCost,
};
const TITLES: Record<NavTab, string> = {
  overview: 'Overview', explorer: 'Pipeline Explorer', inspector: 'Patch Inspector', results: 'Research Results',
  'risk-estimation': 'Risk Estimation', 'validation-cost': 'Validation Cost',
};

function useSnapshot(wanted: boolean) {
  const [state, setState] = useState<{ snapshot?: EvidenceSnapshot; error?: string }>({});
  const [attempt, setAttempt] = useState(0);
  const loaded = state.snapshot !== undefined;
  useEffect(() => {
    if (!wanted || loaded) return;
    let current = true;
    setState({});
    takeSnapshot().then(
      // A transition, so that what is already on the page can be painted before the evidence is drawn.
      (snapshot) => { if (current) startTransition(() => setState({ snapshot })); },
      (failure) => { if (current) setState({ error: failure instanceof Error ? failure.message : 'The evidence could not be loaded.' }); });
    return () => { current = false; };
  }, [wanted, loaded, attempt]);
  return { ...state, retry: useCallback(() => setAttempt((n) => n + 1), []) };
}

/** Addresses of the first console version were fragments: /#/console/explorer. */
function useOldAddresses() {
  useEffect(() => {
    const old = /^#\/?(console(?:\/[\w-]+)?)$/i.exec(window.location.hash);
    if (old) navigate(`/${old[1].toLowerCase()}`, { replace: true });
  }, []);
}

export const App: React.FC = () => {
  const { path } = useLocation();
  const route = matchRoute(path);
  const { snapshot, error, retry } = useSnapshot(route.page === 'landing' || route.page === 'console');
  useOldAddresses();

  const title = route.page === 'landing' ? 'AutoImmune' : route.page === 'missing' ? 'Page not found · AutoImmune'
    : route.page === 'operations' ? `${operationsTitle(route.view, route.id)} · Operations · AutoImmune` : `${TITLES[route.tab]} · AutoImmune`;
  const first = useRef(true);
  useEffect(() => {
    document.title = title;
    // A new page starts at its content for keyboard and screen-reader users; the first page keeps the browser's own start.
    if (!first.current) focusContent();
    first.current = false;
  }, [title, path]);

  if (route.page === 'missing') {
    return (
      <>
        <SiteHeader area="Page not found" menuHidden="" menu={[
          { label: 'Project Home', href: '/' }, { label: 'Research Console', href: '/console' }, { label: 'Operations Console', href: '/operations' }]} />
        <NotFound path={path} />
      </>
    );
  }
  return (
    <>
      <OfflineBanner />
      {route.page === 'landing' ? (
        <ErrorBoundary label="The landing page">
          <Suspense fallback={<PageLoading />}>
            <LandingPage snapshot={snapshot ?? null} snapshotError={error} onRetry={retry} onEnterConsole={(to = 'overview') => navigate(consolePath(to))} />
          </Suspense>
        </ErrorBoundary>
      ) : route.page === 'operations' ? (
        <ErrorBoundary label="The operations console" resetKey={path}>
          <Suspense fallback={<PageLoading />}><div className="route-enter flex min-h-[100dvh] flex-col"><Operations /></div></Suspense>
        </ErrorBoundary>
      ) : !snapshot ? (
        <div className="flex min-h-[100dvh] flex-col text-text">
          <TopNav activeTab={route.tab} onTabChange={(to) => navigate(consolePath(to))} onNavigateHome={() => navigate('/')} metadata={null} />
          <main id="content" tabIndex={-1} className="flex flex-1 flex-col outline-none">
            {error ? (
              <LoadError page title="The research evidence could not be loaded" message={error} onRetry={retry}>
                <p className="text-text-3">If this is your own copy, the snapshot is written by <code>python tools/export_ui_data.py</code>.</p>
              </LoadError>
            ) : <PageLoading what="Loading the evidence snapshot" />}
          </main>
        </div>
      ) : (
        <ConsoleShell
          snapshot={snapshot}
          activeTab={route.tab}
          explorerRunId={null}
          inspectorRef={null}
          onNavigate={(to, next = 'overview') => navigate(to === 'landing' ? '/' : consolePath(next))}
          onOpenInExplorer={(runId) => navigate(`${consolePath('explorer')}?${new URLSearchParams({ run: runId })}`)}
          onOpenInInspector={(ref) => navigate(`${consolePath('inspector')}?${new URLSearchParams({ run: ref.run_id, candidate: ref.candidate_id })}`)}
        />
      )}
    </>
  );
};

export interface ConsoleShellProps {
  snapshot: EvidenceSnapshot;
  activeTab: NavTab;
  /** The run the explorer opens when the address names none; null opens the featured run. */
  explorerRunId: string | null;
  /** The record the inspector opens when the address names none; null opens the candidate of the featured run. */
  inspectorRef: CandidateRef | null;
  onNavigate: (route: AppRoute, tab?: NavTab) => void;
  onOpenInExplorer: (runId: string) => void;
  onOpenInInspector: (ref: CandidateRef) => void;
}

/**
 * The console frame: the navigation bar and the active page.
 *
 * It computes nothing from the snapshot in its own render (it has no hooks and only passes the snapshot
 * down). Everything derived from the snapshot is computed by a component below one of its two error
 * boundaries, so a field of an unexpected shape, such as a null entry in `runs`, costs the one page that
 * reads it and never the navigation:
 *   - each page, and the choice of the run the explorer opens first, renders inside the per-page boundary;
 *   - the navigation bar reads the snapshot metadata inside its own boundary, whose fallback is the same
 *     bar without metadata (its status then reads "unknown").
 */
export const ConsoleShell: React.FC<ConsoleShellProps> = ({
  snapshot,
  activeTab,
  explorerRunId,
  inspectorRef,
  onNavigate,
  onOpenInExplorer,
  onOpenInInspector,
}) => {
  const navBar = (metadata: Record<string, unknown> | null) => (
    <TopNav
      activeTab={activeTab}
      onTabChange={(tab) => onNavigate('console', tab)}
      onNavigateHome={() => onNavigate('landing')}
      metadata={metadata}
    />
  );

  return (
    <div className="flex min-h-[100dvh] flex-col overflow-x-clip font-sans text-text">
      <ErrorBoundary label="The navigation bar" fallback={() => navBar(null)}>
        {navBar(snapshot.metadata as Record<string, unknown>)}
      </ErrorBoundary>

      <main id="content" ref={takesFocus} tabIndex={-1} className="flex min-w-0 flex-1 flex-col outline-none">
        <Breadcrumbs here={TITLES[activeTab]} overview={activeTab === 'overview'} />
        {/* One error boundary per page, so a page that cannot render does not blank the others */}
        <ErrorBoundary label="This page" resetKey={activeTab}>
          <Suspense fallback={<PageLoading />}>
           <div key={activeTab} className="route-enter flex min-w-0 flex-1 flex-col">
            {activeTab === 'overview' && <Overview snapshot={snapshot} onNavigate={(tab) => onNavigate('console', tab)} onOpenRun={onOpenInExplorer} />}

            {activeTab === 'explorer' && <ExplorerPage snapshot={snapshot} runId={explorerRunId} onSelectCandidate={onOpenInInspector} />}

            {activeTab === 'inspector' && (
              <InspectorPage key={inspectorRef ? candidateKey(inspectorRef) : 'default'} snapshot={snapshot} record={inspectorRef} onSelectRun={onOpenInExplorer} />
            )}

            {activeTab === 'results' && (
              <ResearchResults snapshot={snapshot} onNavigateToExplorer={onOpenInExplorer} onNavigateToInspector={onOpenInInspector} />
            )}

            {activeTab === 'risk-estimation' && <RiskEstimation snapshot={snapshot} />}

            {activeTab === 'validation-cost' && <ValidationCost snapshot={snapshot} />}
           </div>
          </Suspense>
        </ErrorBoundary>
      </main>
    </div>
  );
};

/** Where this page sits: home, the research console, the page. The page itself is text, not a link to itself. */
const Breadcrumbs: React.FC<{ here: string; overview: boolean }> = ({ here, overview }) => {
  const sep = <span aria-hidden="true" className="text-text-3/60">/</span>;
  const link = 'rounded text-text-3 transition-colors hover:text-text';
  return (
    <nav aria-label="Breadcrumb" className="flex h-8 flex-shrink-0 items-end px-4 sm:px-6">
      <ol className="mx-auto flex w-full max-w-7xl items-center gap-2 font-mono text-[11px] uppercase tracking-[0.14em]">
        <li><a {...linkTo('/')} className={link}>Home</a></li>
        <li className="flex items-center gap-2">{sep}{overview ? <span className="text-text-3">Research</span> : <a {...linkTo(consolePath('overview'))} className={link}>Research</a>}</li>
        <li className="flex items-center gap-2">{sep}<span aria-current="page" className="text-text-2">{here}</span></li>
      </ol>
    </nav>
  );
};

/**
 * The explorer page with the run, and the inspector page with the record, it opens first. Both read the snapshot, so they
 * are chosen here, in components rendered inside the per-page error boundary, and not in the frame.
 */
const ExplorerPage: React.FC<{
  snapshot: EvidenceSnapshot;
  runId: string | null;
  onSelectCandidate: (ref: CandidateRef) => void;
}> = ({ snapshot, runId, onSelectCandidate }) => (
  <PipelineExplorer runs={snapshot.runs} initialRunId={runId ?? featuredRunId(snapshot)} onSelectCandidate={onSelectCandidate} />
);

const InspectorPage: React.FC<{
  snapshot: EvidenceSnapshot;
  record: CandidateRef | null;
  onSelectRun: (runId: string) => void;
}> = ({ snapshot, record, onSelectRun }) => (
  <PatchInspector candidates={snapshot.candidates} runs={snapshot.runs} initialCandidate={record ?? featuredCandidate(snapshot)} onSelectRun={onSelectRun} />
);
