/**
 * Arm poses of the figure for the landing scenes: a hand that draws a line to an element, or rings it. Each runs
 * once per frame inside the stage's own loop (no loop of its own), measures one or two elements, and does nothing on
 * narrow screens, where the figure stands above the text and a line would cross it.
 */
import { useCallback, type RefObject } from 'react';
import { placeIn, type AgentPose, type Box } from '../../../components/agent';
import type { Rig } from '../../../components/ui/particle-agent';

type Side = 'r' | 'l';
type Point = { x: number; y: number };

/** Below this width the scenes stack and the figure keeps its arms down. */
export const POSE_MIN_WIDTH = 1024;

const wide = () => typeof window !== 'undefined' && window.innerWidth >= POSE_MIN_WIDTH;

function onScreen(r: DOMRect): boolean {
  return r.width > 0 && r.height > 0 && r.bottom > 0 && r.top < window.innerHeight;
}

function set(rig: Rig, side: Side, values: Record<string, number>) {
  const target = rig as unknown as Record<string, number>;
  for (const [key, value] of Object.entries(values)) target[side + key] = value;
}

/**
 * Raise one hand toward `to`, at most `reach` figure units from its shoulder and never more than 60% of the way,
 * so the arm points and the line (if any) covers the rest.
 */
export function reachToward(rig: Rig, box: Box, fill: number, side: Side, to: Point, reach = 1.35) {
  const { x, y, u } = placeIn(box, fill);
  const sx = side === 'r' ? 1 : -1;
  const shoulder = { x: x + sx * 0.8 * u, y: y + 0.61 * u };
  const dx = to.x - shoulder.x;
  const dy = to.y - shoulder.y;
  const d = Math.hypot(dx, dy) || 1;
  const len = Math.min(d * 0.6, reach * u);
  set(rig, side, { Reach: 1, Hx: shoulder.x + (dx / d) * len, Hy: shoulder.y + (dy / d) * len, Bend: 0.18 });
}

/** A line from the hand to the nearest point of `r`'s edge facing the figure. */
export function lineTo(rig: Rig, box: Box, fill: number, side: Side, r: DOMRect) {
  const cx = box.left + box.width / 2;
  const below = r.top >= box.top + box.height * 0.75;
  const to = below
    ? { x: r.left + r.width / 2, y: r.top }
    : { x: r.left > cx ? r.left : r.right < cx ? r.right : r.left + r.width / 2, y: r.top + r.height / 2 };
  reachToward(rig, box, fill, side, to);
  set(rig, side, { Line: 1, Ex: to.x, Ey: to.y });
}

/** The hand's grains ring `r`, `pad` pixels out. */
export function ringAround(rig: Rig, box: Box, fill: number, side: Side, r: DOMRect, pad = 6) {
  reachToward(rig, box, fill, side, { x: r.left + r.width / 2, y: r.top + r.height / 2 }, 1.1);
  set(rig, side, { Ring: 1, RectL: r.left - pad, RectT: r.top - pad, RectR: r.right + pad, RectB: r.bottom + pad });
}

/** One hand draws a line to the element in `target` (looked up again each frame, so it may change). */
export function usePointAt(target: RefObject<HTMLElement | null>, fill: number, side: Side = 'r'): AgentPose {
  return useCallback<AgentPose>((box, rig) => {
    const el = target.current;
    if (!el || !wide()) return;
    const r = el.getBoundingClientRect();
    if (onScreen(r)) lineTo(rig, box, fill, side, r);
  }, [target, fill, side]);
}

/** One hand rings the element in `target`. */
export function useRing(target: RefObject<HTMLElement | null>, fill: number, side: Side = 'r'): AgentPose {
  return useCallback<AgentPose>((box, rig) => {
    const el = target.current;
    if (!el || !wide()) return;
    const r = el.getBoundingClientRect();
    if (onScreen(r)) ringAround(rig, box, fill, side, r);
  }, [target, fill, side]);
}

/**
 * A slow scan: one hand's line sweeps across the element in `target` and back (time-driven; with reduced motion the
 * stage passes no time, so the line holds still).
 */
export function useScan(target: RefObject<HTMLElement | null>, fill: number, side: Side = 'l'): AgentPose {
  return useCallback<AgentPose>((box, rig, time) => {
    const el = target.current;
    if (!el || !wide()) return;
    const r = el.getBoundingClientRect();
    if (!onScreen(r)) return;
    const t = 0.5 + 0.5 * Math.sin(time * 0.7);
    const to = { x: r.left + r.width * (0.08 + 0.84 * t), y: r.top + r.height * 0.5 };
    reachToward(rig, box, fill, side, to, 1.1);
    set(rig, side, { Line: 1, Ex: to.x, Ey: to.y });
  }, [target, fill, side]);
}

/** Both hands: a line to each of two elements (left hand to `left`, right hand to `right`). */
export function useBothHands(left: RefObject<HTMLElement | null>, right: RefObject<HTMLElement | null>, fill: number): AgentPose {
  return useCallback<AgentPose>((box, rig) => {
    if (!wide()) return;
    const l = left.current?.getBoundingClientRect();
    const r = right.current?.getBoundingClientRect();
    if (l && onScreen(l)) lineTo(rig, box, fill, 'l', l);
    if (r && onScreen(r)) lineTo(rig, box, fill, 'r', r);
  }, [left, right, fill]);
}
