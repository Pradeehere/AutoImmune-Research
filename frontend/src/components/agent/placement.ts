/**
 * Where the one figure stands. Pure functions, so they are tested without a
 * browser: which anchor it belongs to, where in that anchor it goes, and how
 * it travels from one anchor to the next.
 */
import type { Rig } from '../ui/particle-agent';

export interface Box {
  left: number;
  top: number;
  width: number;
  height: number;
}

/** How many shape units of height an anchor's slot holds (the bust is about 2.1). */
export const UNITS_PER_SLOT = 2.25;
/** The bust is about this many units wide at the shoulders, with a margin. */
const UNITS_WIDE = 2.6;

/** The figure's centre and scale inside an anchor: centred, filling `fill` of its height, never wider than it. */
export function placeIn(box: Box, fill = 0.82): { x: number; y: number; u: number } {
  const byHeight = (box.height * fill) / UNITS_PER_SLOT;
  const byWidth = (box.width * 0.96) / UNITS_WIDE;
  return { x: box.left + box.width / 2, y: box.top + box.height / 2, u: Math.max(1, Math.min(byHeight, byWidth)) };
}

export interface Candidate {
  id: number;
  box: Box;
  priority: number;
}

/**
 * The anchor the figure belongs to: of those on screen, the one with the
 * highest priority, then the one whose centre is nearest the middle of the
 * viewport. Null when none shows at all.
 */
export function pickAnchor(candidates: readonly Candidate[], viewportWidth: number, viewportHeight: number): Candidate | null {
  let best: Candidate | null = null;
  let bestScore = Infinity;
  for (const c of candidates) {
    const { left, top, width, height } = c.box;
    if (width <= 0 || height <= 0) continue;
    if (top + height <= 0 || top >= viewportHeight || left + width <= 0 || left >= viewportWidth) continue;
    const dy = Math.abs(top + height / 2 - viewportHeight / 2) / Math.max(1, viewportHeight);
    const score = -c.priority * 10 + dy;
    if (score < bestScore) {
      bestScore = score;
      best = c;
    }
  }
  return best;
}

/**
 * TRAVEL. Within one anchor the figure tracks it exactly (it scrolls with
 * the page, no lag). When it moves to another, it keeps where it was as an
 * offset that decays, so it glides across rather than jumping.
 */
export class Travel {
  private dx = 0;
  private dy = 0;
  /** Scale as a ratio of the target's. */
  private ds = 1;
  private current: number | null = null;
  private last = { x: 0, y: 0, u: 0 };

  /** `glide` false (reduced motion): arrive at once. */
  step(id: number, target: { x: number; y: number; u: number }, dt: number, glide = true): { x: number; y: number; u: number } {
    if (this.current !== id) {
      if (this.current !== null && glide && this.last.u > 0) {
        this.dx = this.last.x - target.x;
        this.dy = this.last.y - target.y;
        this.ds = this.last.u / target.u;
      } else {
        this.dx = 0;
        this.dy = 0;
        this.ds = 1;
      }
      this.current = id;
    }
    // About 0.7 s to cover most of the way, easing out.
    const k = glide ? Math.exp(-dt * 4.5) : 0;
    this.dx *= k;
    this.dy *= k;
    this.ds = 1 + (this.ds - 1) * k;
    if (Math.abs(this.dx) < 0.25) this.dx = 0;
    if (Math.abs(this.dy) < 0.25) this.dy = 0;
    if (Math.abs(this.ds - 1) < 0.002) this.ds = 1;
    this.last = { x: target.x + this.dx, y: target.y + this.dy, u: target.u * this.ds };
    return this.last;
  }

  /** Still travelling between anchors. */
  get moving(): boolean {
    return this.dx !== 0 || this.dy !== 0 || this.ds !== 1;
  }

  reset(): void {
    this.current = null;
    this.dx = 0;
    this.dy = 0;
    this.ds = 1;
  }
}

/** A rig with the figure nowhere and every arm and effect off. */
export function emptyRig(): Rig {
  return {
    x: 0, y: 0, u: 100, yaw: 0, pitch: 0, roll: 0,
    occL: 0, occT: 0, occR: 0, occB: 0, occOn: 0, occInset: 0,
    hug: 0, hugL: 0, hugT: 0, hugR: 0, hugB: 0, hugScan: 0, hugScanY: 0, hugFlow: 0, hugRad: 14,
    rReach: 0, rHx: 0, rHy: 0, rBend: 0, rEx: 0, rEy: 0, rLine: 0, rRing: 0,
    rRectL: 0, rRectT: 0, rRectR: 0, rRectB: 0, rDust: 0, rWarm: 0, rOcclude: 0,
    lReach: 0, lHx: 0, lHy: 0, lBend: 0, lEx: 0, lEy: 0, lLine: 0, lRing: 0,
    lRectL: 0, lRectT: 0, lRectR: 0, lRectB: 0, lDust: 0, lWarm: 0, lOcclude: 0,
  };
}

/**
 * Rig fields that are weights (0..1, or an angle) and so are eased toward
 * what an anchor asks for; positions are copied as they are, so a hand stays
 * on what it points at while the page scrolls.
 */
export const EASED: ReadonlyArray<keyof Rig> = [
  'yaw', 'pitch', 'roll', 'occOn', 'hug', 'hugScan', 'hugFlow',
  'rReach', 'rBend', 'rLine', 'rRing', 'rDust', 'rWarm', 'rOcclude',
  'lReach', 'lBend', 'lLine', 'lRing', 'lDust', 'lWarm', 'lOcclude',
];

/** Move `rig` toward `want`: weights eased by `dt` (all at once when dt is 0 or less), the rest copied. */
export function easeRig(rig: Rig, want: Rig, dt: number): void {
  const k = dt <= 0 ? 1 : Math.min(1, dt * 6);
  const eased = new Set<keyof Rig>(EASED);
  for (const key of Object.keys(want) as Array<keyof Rig>) {
    if (key === 'x' || key === 'y' || key === 'u') continue;
    rig[key] = eased.has(key) ? rig[key] + (want[key] - rig[key]) * k : want[key];
  }
}
