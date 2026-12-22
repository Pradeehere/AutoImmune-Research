import React, { useEffect, useRef } from 'react';
import { SOURCE_LABEL, type AgentCue, type AgentTone } from './agentStates';
import type { AgentPose, AnchorSpec } from './stage';
import { useStage, useStageMode } from './AgentStage';
import { AgentFallback } from './AgentFallback';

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
  /** Higher wins when several anchors show at once. */
  priority?: number;
  /** Share of the box's height the figure fills. Default 0.82. */
  fill?: number;
  /** Arms and effects, set every frame. */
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
 * A place for the figure. It holds empty space in the layout; the one stage
 * canvas draws the figure into it. Where WebGL is not available it shows a
 * still picture of the figure instead, so the layout reads the same.
 */
export function AgentAnchor({
  cue,
  className = 'relative h-64 w-full',
  priority = 0,
  fill = 0.82,
  pose,
  caption = true,
  captionPlace = 'below',
  children,
}: AgentAnchorProps) {
  const stage = useStage();
  const mode = useStageMode();
  const box = useRef<HTMLDivElement>(null);
  const spec = useRef<AnchorSpec>({ el: null, cue, priority, fill, pose });
  spec.current.cue = cue;
  spec.current.priority = priority;
  spec.current.fill = fill;
  spec.current.pose = pose;

  useEffect(() => {
    if (!stage || !box.current) return;
    spec.current.el = box.current;
    return stage.register(spec);
  }, [stage]);

  useEffect(() => {
    stage?.changed();
  }, [stage, cue.state, priority, fill, pose]);

  const label = (
    <p
      className={`flex items-center justify-center gap-2 font-mono text-[11px] uppercase tracking-[0.14em] text-text-3 ${
        captionPlace === 'inside' ? 'absolute inset-x-0 bottom-2' : 'mt-3'
      }`}
      data-agent-source={cue.source}
    >
      <span aria-hidden className={`h-1.5 w-1.5 rounded-full ${TONE_DOT[cue.tone]} ${cue.source === 'live' && cue.tone === 'info' ? 'animate-pulse motion-reduce:animate-none' : ''}`} />
      <span>{SOURCE_LABEL[cue.source]}</span>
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
      <div ref={box} className={className} aria-hidden>
        {mode === 'fallback' && <AgentFallback tone={cue.tone} state={cue.state} />}
        {children}
      </div>
      {caption && label}
    </div>
  );
}
