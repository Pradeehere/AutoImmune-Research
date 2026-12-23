import React from 'react';
import { SOURCE_LABEL, type AgentCue, type AgentTone } from './agentStates';
import type { AgentPose } from './stage';
import { Persona, type PersonId } from './Persona';

export const TONE_DOT: Record<AgentTone, string> = {
  neutral: 'bg-text-3',
  info: 'bg-info',
  warning: 'bg-warning',
  danger: 'bg-danger',
  success: 'bg-success',
};

export interface AgentAnchorProps {
  /** What the figure shows here, and where that comes from. */
  cue: AgentCue;
  /** Size and place the anchor: the figure stands in this box. */
  className?: string;
  /** Kept for the call sites of the particle stage; the person draws in every anchor, so it no longer decides. */
  priority?: number;
  /** Which character stands here (Persona.tsx CAST). Default 03, the hero's walker. */
  person?: PersonId;
  /** Share of the box's height the person fills. Default 0.82. */
  fill?: number;
  /** Arms and effects of the particle figure; the person ignores them. */
  pose?: AgentPose;
  /**
   * The caption under the figure: the source ("Live", "Recorded run",
   * "Illustration", "Nothing running") and the label. Default true. Turn it
   * off only where the same words show beside the figure anyway.
   */
  caption?: boolean;
  /** Where the caption sits. */
  captionPlace?: 'below' | 'inside';
  children?: React.ReactNode;
}

/**
 * A place for a slide's character (Persona): it stands in this box and acts out the cue, with the caption below
 * saying where the state comes from. Static markup: the same in static rendering, without JavaScript and with
 * reduced motion (then nothing moves).
 */
export function AgentAnchor({
  cue,
  className = 'relative h-64 w-full',
  fill = 0.82,
  person,
  caption = true,
  captionPlace = 'below',
  children,
}: AgentAnchorProps) {

  const label = (
    <p
      className={`flex flex-wrap items-center justify-center gap-x-2 gap-y-0.5 text-center font-mono text-[11px] uppercase tracking-[0.14em] text-text-3 ${
        captionPlace === 'inside' ? 'absolute inset-x-0 bottom-2' : 'mt-3'
      }`}
      data-agent-source={cue.source}
    >
      <span aria-hidden className={`h-1.5 w-1.5 rounded-full ${TONE_DOT[cue.tone]} ${cue.source === 'live' && cue.tone === 'info' ? 'animate-pulse motion-reduce:animate-none' : ''}`} />
      <span className="whitespace-nowrap">{SOURCE_LABEL[cue.source]}</span>
      {cue.label && cue.label !== SOURCE_LABEL[cue.source] && (
        <>
          <span aria-hidden className="text-text-3/60">·</span>
          <span className="normal-case tracking-normal text-text-2">{cue.label}</span>
        </>
      )}
    </p>
  );

  return (
    <div className="agent-anchor" data-agent-state={cue.state} data-agent-phase={cue.phase}>
      <div className={className} aria-hidden>
        <Persona cue={cue} fill={fill} person={person} />
        {children}
      </div>
      {caption && label}
    </div>
  );
}
