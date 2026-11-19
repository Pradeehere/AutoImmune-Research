import React, { useState, useEffect, useCallback } from 'react';
import { TopNav, NavTab } from './components/layout/TopNav';
import { PipelineExplorer } from './pages/PipelineExplorer/PipelineExplorer';
import { Overview } from './pages/Overview/Overview';
import { PatchInspector } from './pages/PatchInspector/PatchInspector';
import { ResearchResults } from './pages/ResearchResults/ResearchResults';
import { LandingPage } from './pages/Landing/LandingPage';
import { RiskEstimation } from './pages/RiskEstimation/RiskEstimation';
import { ValidationCost } from './pages/ValidationCost/ValidationCost';
import { EvidenceSnapshot } from './types/evidence';
import { AlertCircle, RotateCcw } from 'lucide-react';
import { ErrorBoundary } from './components/common/ErrorBoundary';
import { candidateKey, featuredRunId, snapshotProblems, type CandidateRef } from './lib/evidence';

export type AppRoute = 'landing' | 'console';

function getInitialRouteState(): { route: AppRoute; tab: NavTab } {
  if (typeof window === 'undefined') {
    return { route: 'landing', tab: 'overview' };
  }
  const path = window.location.pathname.toLowerCase();
  const hash = window.location.hash.toLowerCase();

  // If path or hash explicitly indicates console or console sub-views
  if (path.startsWith('/console') || hash.startsWith('#/console') || hash.startsWith('#console')) {
    let tab: NavTab = 'overview';
    if (path.includes('risk-estimation') || hash.includes('risk-estimation')) {
      tab = 'risk-estimation';
    } else if (path.includes('validation-cost') || hash.includes('validation-cost')) {
      tab = 'validation-cost';
    } else if (path.includes('explorer') || path.includes('pipeline') || hash.includes('explorer') || hash.includes('pipeline')) {
      tab = 'explorer';
    } else if (path.includes('inspector') || path.includes('patches') || hash.includes('inspector') || hash.includes('patches')) {
      tab = 'inspector';
    } else if (path.includes('results') || path.includes('research') || hash.includes('results') || hash.includes('research')) {
      tab = 'results';
    }
    return { route: 'console', tab };
  }

  // Default entry route is always the research landing page
  return { route: 'landing', tab: 'overview' };
}

export const App: React.FC = () => {
  const [initial] = useState(getInitialRouteState);
  const [appRoute, setAppRoute] = useState<AppRoute>(initial.route);
  const [activeTab, setActiveTab] = useState<NavTab>(initial.tab);
  const [snapshot, setSnapshot] = useState<EvidenceSnapshot | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  // Cross-page links: the run the explorer opens and the record the inspector opens.
  const [explorerRunId, setExplorerRunId] = useState<string | null>(null);
  const [inspectorRef, setInspectorRef] = useState<CandidateRef | null>(null);

  // Synchronize route changes to browser history
  const navigateTo = useCallback((route: AppRoute, tab: NavTab = 'overview') => {
    setAppRoute(route);
    setActiveTab(tab);

    const targetPath = route === 'landing' ? '/' : (tab === 'overview' ? '/console' : `/console/${tab}`);
    if (window.location.pathname !== targetPath) {
      window.history.pushState({ route, tab }, '', targetPath);
    }
    // Scroll to top on route change
    window.scrollTo({ top: 0, behavior: 'instant' });
  }, []);

  // Listen for browser Back/Forward (popstate)
  useEffect(() => {
    const handlePopState = (e: PopStateEvent) => {
      if (e.state && e.state.route) {
        setAppRoute(e.state.route);
        setActiveTab(e.state.tab || 'overview');
      } else {
        const state = getInitialRouteState();
        setAppRoute(state.route);
        setActiveTab(state.tab);
      }
    };
    window.addEventListener('popstate', handlePopState);
    return () => window.removeEventListener('popstate', handlePopState);
  }, []);

  const loadData = async () => {
    setIsLoading(true);
    setError(null);
    try {
      const resp = await fetch('/data/evidence_snapshot.json');
      if (!resp.ok) {
        throw new Error(`HTTP ${resp.status}: Failed to load evidence snapshot`);
      }
      const data: unknown = await resp.json();
      const problems = snapshotProblems(data);
      if (problems.length > 0) {
        throw new Error(`The evidence snapshot has the wrong shape: ${problems.join('; ')}.`);
      }
      setSnapshot(data as EvidenceSnapshot);
    } catch (err: any) {
      setError(err instanceof SyntaxError ? `The evidence snapshot is not valid JSON: ${err.message}` : err?.message || 'Failed to load research evidence');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  if (isLoading) {
    return (
      <div className="min-h-[100dvh] bg-page flex flex-col items-center justify-center p-6 text-sm text-text-2">
        <div className="flex flex-col items-center gap-3">
          <div className="w-8 h-8 border-2 border-line-strong border-t-text rounded-full animate-spin" />
          <span className="font-mono text-sm">Loading authoritative research evidence snapshot...</span>
        </div>
      </div>
    );
  }

  if (error || !snapshot) {
    return (
      <div className="min-h-[100dvh] bg-page flex flex-col items-center justify-center p-6 text-sm">
        <div className="max-w-md p-6 bg-surface border border-danger-line/40 rounded flex flex-col gap-4">
          <div className="flex items-center gap-2 text-danger-ink font-semibold text-base">
            <AlertCircle size={18} />
            <span>Evidence Loading Error</span>
          </div>
          <p className="text-text-2 leading-relaxed text-sm">
            {error || 'No research evidence data found at /data/evidence_snapshot.json.'}
          </p>
          <div className="text-sm text-text-3 font-mono bg-surface-2 p-2.5 rounded">
            Run: python tools/export_ui_data.py
          </div>
          <button
            onClick={loadData}
            className="self-start h-9 px-4 bg-action text-on-action rounded text-sm font-medium hover:bg-action-hover transition-colors flex items-center gap-2"
          >
            <RotateCcw size={14} />
            <span>Retry</span>
          </button>
        </div>
      </div>
    );
  }

  const openInExplorer = (runId: string) => {
    setExplorerRunId(runId);
    navigateTo('console', 'explorer');
  };
  const openInInspector = (ref: CandidateRef) => {
    setInspectorRef(ref);
    navigateTo('console', 'inspector');
  };

  // 1. Landing Page Entry Route
  if (appRoute === 'landing') {
    return (
      <ErrorBoundary label="The landing page">
        <LandingPage
          snapshot={snapshot}
          onEnterConsole={(tab = 'overview') => navigateTo('console', tab)}
        />
      </ErrorBoundary>
    );
  }

  // 2. Research console
  return (
    <ConsoleShell
      snapshot={snapshot}
      activeTab={activeTab}
      explorerRunId={explorerRunId}
      inspectorRef={inspectorRef}
      onNavigate={navigateTo}
      onOpenInExplorer={openInExplorer}
      onOpenInInspector={openInInspector}
    />
  );
};

export interface ConsoleShellProps {
  snapshot: EvidenceSnapshot;
  activeTab: NavTab;
  /** The run a cross-page link asked the explorer to open; null opens the featured run. */
  explorerRunId: string | null;
  /** The record a cross-page link asked the inspector to open. */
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
    <div className="min-h-[100dvh] flex flex-col bg-page text-text font-sans selection:bg-lead-tint selection:text-text overflow-x-clip">
      <ErrorBoundary label="The navigation bar" fallback={() => navBar(null)}>
        {navBar(snapshot.metadata as Record<string, unknown>)}
      </ErrorBoundary>

      {/* overflow-clip, not hidden/auto: those would break the sticky case-study carousel on Overview */}
      <main className="flex-1 flex flex-col overflow-clip">
        {/* One error boundary per page, so a page that cannot render does not blank the others */}
        <ErrorBoundary label="This page" resetKey={activeTab}>
          {activeTab === 'overview' && <Overview snapshot={snapshot} onNavigate={(tab) => onNavigate('console', tab)} />}

          {activeTab === 'explorer' && <ExplorerPage snapshot={snapshot} runId={explorerRunId} onSelectCandidate={onOpenInInspector} />}

          {activeTab === 'inspector' && (
            <PatchInspector
              key={inspectorRef ? candidateKey(inspectorRef) : 'default'}
              candidates={snapshot.candidates}
              runs={snapshot.runs}
              initialCandidate={inspectorRef}
              onSelectRun={onOpenInExplorer}
            />
          )}

          {activeTab === 'results' && (
            <ResearchResults snapshot={snapshot} onNavigateToExplorer={onOpenInExplorer} onNavigateToInspector={onOpenInInspector} />
          )}

          {activeTab === 'risk-estimation' && <RiskEstimation snapshot={snapshot} />}

          {activeTab === 'validation-cost' && <ValidationCost snapshot={snapshot} />}
        </ErrorBoundary>
      </main>
    </div>
  );
};

/**
 * The explorer page with the run it opens first. `featuredRunId` reads the runs of the snapshot, so it
 * is called here, in a component rendered inside the per-page error boundary, and not in the frame.
 */
const ExplorerPage: React.FC<{
  snapshot: EvidenceSnapshot;
  runId: string | null;
  onSelectCandidate: (ref: CandidateRef) => void;
}> = ({ snapshot, runId, onSelectCandidate }) => (
  <PipelineExplorer runs={snapshot.runs} initialRunId={runId ?? featuredRunId(snapshot)} onSelectCandidate={onSelectCandidate} />
);
