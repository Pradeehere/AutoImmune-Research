import React, { createContext, useContext, useEffect, useLayoutEffect, useRef, useSyncExternalStore } from 'react';
import { createPortal } from 'react-dom';
import { useReducedMotion } from '../../lib/motion';
import { Stage, type StageMode } from './stage';

const StageContext = createContext<Stage | null>(null);

/** The stage, for anchors. Null outside a provider (tests, static rendering): anchors then hold their space and show their caption. */
export const useStage = () => useContext(StageContext);

const noMode = () => () => {};
/** off, loading, webgl or fallback; "off" outside a provider. */
export function useStageMode(): StageMode {
  const stage = useStage();
  return useSyncExternalStore(stage ? stage.subscribe : noMode, stage ? stage.getMode : () => 'off', () => 'off');
}

const useIsoLayoutEffect = typeof window === 'undefined' ? useEffect : useLayoutEffect;

/**
 * Wrap the app once. Renders the single canvas straight into <body>, behind
 * everything (a negative stacking order), never taking a click, a touch or
 * a scroll.
 */
export function AgentProvider({ children }: { children: React.ReactNode }) {
  const stage = useRef<Stage | null>(null);
  if (!stage.current) stage.current = new Stage();
  const canvas = useRef<HTMLCanvasElement>(null);
  const reduced = useReducedMotion();

  useIsoLayoutEffect(() => {
    const el = canvas.current;
    const s = stage.current;
    if (!el || !s) return;
    s.attach(el, window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false);
    return () => s.detach();
  }, []);

  useEffect(() => {
    stage.current?.setReduced(reduced);
  }, [reduced]);

  return (
    <StageContext.Provider value={stage.current}>
      {children}
      {typeof document !== 'undefined' &&
        createPortal(
          <canvas
            ref={canvas}
            aria-hidden
            data-agent-stage=""
            className="pointer-events-none fixed inset-0 -z-10 block h-full w-full"
          />,
          document.body,
        )}
    </StageContext.Provider>
  );
}
