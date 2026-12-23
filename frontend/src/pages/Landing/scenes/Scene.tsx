import React from 'react';
import { useReveal, useScrollProgress } from '../../../lib/motion';
import { LANDING_SCENES, sceneNumber } from './sceneList';

/** The page's width and side margins, as every other page has them. */
export const WRAP = 'mx-auto w-full max-w-7xl px-4 sm:px-6 lg:px-12';
export const H2 = 'text-[28px] font-semibold leading-[1.1] tracking-tight text-text sm:text-[36px] lg:text-[44px]';
export const LEAD = 'text-base leading-relaxed text-text-2 sm:text-lg';

/**
 * One scene of the story: a section that writes its scroll progress into `--p` (no re-render) for the parallax
 * and the drawing in landing.css, with a faint measuring grid behind it that drifts with the scroll. It has no
 * background of its own, so the figure behind the page shows through.
 */
export function Scene({
  id, children, className = '', mode = 'through', steps, onStep, labelledBy,
}: {
  id: string;
  children: React.ReactNode;
  className?: string;
  mode?: 'through' | 'sticky';
  steps?: number;
  onStep?: (step: number) => void;
  labelledBy?: string;
}) {
  const ref = useScrollProgress<HTMLElement>({ mode, steps, onStep });
  const scene = LANDING_SCENES.find((s) => s.id === id);
  return (
    <section
      ref={ref}
      id={id}
      data-scene={id}
      data-phase={scene?.phase}
      aria-labelledby={labelledBy ?? `${id}-title`}
      className={`relative scroll-mt-14 ${className}`}
    >
      <div aria-hidden className="pointer-events-none absolute inset-0 overflow-hidden">
        <div className="l-par absolute -inset-y-24 inset-x-0 grid-lines opacity-60" />
      </div>
      {children}
    </section>
  );
}

/** The label, heading and lead text of a scene; they ease in when they scroll into view. */
export function SceneHeading({ id, title, children, className = '' }: { id: string; title: string; children?: React.ReactNode; className?: string }) {
  const ref = useReveal<HTMLDivElement>();
  const scene = LANDING_SCENES.find((s) => s.id === id);
  return (
    <div ref={ref} className={`flex flex-col gap-4 ${className}`}>
      <p className="eyebrow flex items-center gap-3">
        <span className="tabular-nums text-text-2">{sceneNumber(id)}</span>
        <span aria-hidden className="h-px w-8 bg-line-strong" />
        <span>{scene?.title}</span>
      </p>
      <h2 id={`${id}-title`} className={H2}>{title}</h2>
      {children}
    </div>
  );
}

/**
 * Where a panel's content comes from, in words: a recorded run (with its id), or an illustration. Real results and
 * illustrations never look alike: an illustration is dashed and says so.
 */
export function SourceNote({ runId, loading, className = '' }: { runId?: string | null; loading?: boolean; className?: string }) {
  if (runId) {
    return (
      <p className={`flex min-w-0 flex-wrap items-center gap-x-2 font-mono text-[11px] uppercase tracking-[0.12em] text-text-3 ${className}`} data-source="recorded">
        <span aria-hidden className="h-1.5 w-1.5 flex-shrink-0 rounded-full bg-text-2" />
        <span>Recorded run</span>
        <code className="min-w-0 break-all normal-case tracking-normal text-text-2">{runId}</code>
      </p>
    );
  }
  // Not shown on the page (taken off on 23 December 2026), but still in it for screen readers: an example table
  // must never pass for a recorded run. The figure's caption beside it still reads "Illustration".
  return (
    <p className={`sr-only ${className}`} data-source="illustration">
      {loading ? 'Illustration while the recorded evidence loads' : 'Illustration, not a recorded run'}
    </p>
  );
}

/** A thin rule with a label, used to join parts of a composition. */
export function Connector({ label, tone = 'neutral', vertical = false }: { label?: string; tone?: 'neutral' | 'danger' | 'success' | 'warning'; vertical?: boolean }) {
  const line = { neutral: 'bg-line-strong', danger: 'bg-danger-line', success: 'bg-success-line', warning: 'bg-warning-line' }[tone];
  return (
    <div aria-hidden className={`flex items-center gap-2 ${vertical ? 'flex-col py-1' : ''}`}>
      <span className={`${vertical ? 'h-6 w-px' : 'h-px flex-1'} ${line}`} />
      {label && <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-text-3">{label}</span>}
    </div>
  );
}
