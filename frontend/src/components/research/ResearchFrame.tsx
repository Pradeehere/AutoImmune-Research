import React from 'react';
import { AgentAnchor, type AgentCue, type PersonId } from '../agent';

/**
 * The frame of the research pages: recorded evidence, never live activity. Every page says so in its header,
 * and the figure beside it carries a recorded cue (its caption reads "Recorded run").
 */

/** The width and side padding every research page shares, aligned with the breadcrumb above it. */
export const PAGE = 'mx-auto w-full max-w-7xl px-4 sm:px-6';

/**
 * Says that what follows is a historical record. Not shown on any page since 23 December 2026 (the chip was taken
 * off), but still in each page for screen readers, so recorded numbers never pass for live ones; the figure's
 * caption on each page still reads "Recorded run".
 */
export const RecordedChip: React.FC<{ children?: React.ReactNode }> = ({ children = 'Recorded evidence · not live' }) => (
  <span className="sr-only" data-recorded="">{children}</span>
);

/**
 * The header band of a research page: eyebrow, the one h1, what the page shows, and a compact place for the
 * figure on wide screens. Nothing in the band has an opaque background, so the figure behind the page shows.
 */
export const ResearchHeader: React.FC<{
  eyebrow: string;
  title: string;
  /** Under the title: what the page shows and where it comes from. */
  children?: React.ReactNode;
  /** The recorded cue of the figure; without one the band has no figure. */
  cue?: AgentCue;
  /** Which character stands beside the title (components/agent/Persona.tsx CAST). */
  person?: PersonId;
  /** Below the text, full width (figures, notices). */
  below?: React.ReactNode;
  chip?: React.ReactNode;
}> = ({ eyebrow, title, children, cue, person, below, chip }) => (
  <div className="relative isolate">
    <div aria-hidden="true" className="grid-lines pointer-events-none absolute inset-0 -z-10 opacity-60" />
    <div className={`${PAGE} pb-6 pt-6 sm:pt-8`}>
      <div className={`grid items-center gap-6 ${cue ? 'lg:grid-cols-[minmax(0,1fr)_260px]' : ''}`}>
        <div className="flex min-w-0 flex-col gap-3">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <span className="eyebrow">{eyebrow}</span>
            {chip ?? <RecordedChip />}
          </div>
          <h1 className="text-[26px] font-semibold leading-tight tracking-tight text-text sm:text-[32px]">{title}</h1>
          {children}
        </div>
        {cue && (
          <div className="hidden lg:block">
            <AgentAnchor person={person} cue={cue} className="relative h-[200px] w-full" />
          </div>
        )}
      </div>
      {below}
    </div>
  </div>
);

/** A panel section of a research page with a technical label above its heading. */
export const PanelHead: React.FC<{ id: string; eyebrow?: string; title: React.ReactNode; children?: React.ReactNode; aside?: React.ReactNode }> = ({
  id, eyebrow, title, children, aside,
}) => (
  <div className="mb-5 flex flex-wrap items-end justify-between gap-x-6 gap-y-3 border-b border-line pb-4">
    <div className="min-w-0 max-w-4xl">
      {eyebrow && <p className="eyebrow mb-1.5">{eyebrow}</p>}
      <h2 id={id} className="text-[20px] font-semibold tracking-tight text-text">{title}</h2>
      {children}
    </div>
    {aside}
  </div>
);

const TONE_INK = { success: 'text-success-ink', danger: 'text-danger-ink', warning: 'text-warning-ink', info: 'text-info-ink' } as const;

/** One measured figure: a small label and a mono value. */
export const Metric: React.FC<{ label: React.ReactNode; children: React.ReactNode; tone?: 'success' | 'danger' | 'warning' | 'info'; className?: string }> = ({
  label, children, tone, className = '',
}) => (
  <div className={`flex min-w-0 flex-col gap-1.5 ${className}`}>
    <span className="text-[13px] font-medium text-text-3">{label}</span>
    <span className={`break-words font-mono text-lg font-semibold tabular-nums tracking-tight sm:text-xl ${tone ? TONE_INK[tone] : 'text-text'}`}>{children}</span>
  </div>
);
