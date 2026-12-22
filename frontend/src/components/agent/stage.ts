/**
 * THE STAGE: one canvas, one engine, one figure for the whole app.
 *
 * Pages never draw the figure themselves. They place anchors (empty boxes in
 * their layout, see AgentAnchor) and the stage stands the figure in the one
 * that matters most on screen, every frame, through the engine's rig. So the
 * figure scrolls with the page, glides from one anchor to the next, and is
 * never torn down and built again when a route changes.
 *
 * Costs nothing until a page places an anchor (the engine's code is loaded
 * then), stops its loop whenever no anchor is on screen or the tab is
 * hidden, and comes back after a lost graphics context.
 */
import type { createFigure as CreateFigure, FigureEngine, PointerState, Rig } from '../ui/particle-agent';
import type { AgentCue } from './agentStates';
import { easeRig, emptyRig, pickAnchor, placeIn, Travel, type Box, type Candidate } from './placement';

/** Arms and effects for an anchor: set fields of `rig` (it starts empty each frame). `box` is the anchor, in viewport pixels. */
export type AgentPose = (box: Box, rig: Rig, time: number) => void;

export interface AnchorSpec {
  el: HTMLElement | null;
  cue: AgentCue;
  /** Higher wins when several anchors show. Default 0. */
  priority: number;
  /** Share of the anchor's height the figure fills. */
  fill: number;
  pose?: AgentPose;
}

/** off: no anchor yet. loading: fetching the engine. webgl: drawing. fallback: no usable WebGL, anchors draw a still picture. */
export type StageMode = 'off' | 'loading' | 'webgl' | 'fallback';

type Create = typeof CreateFigure;

export class Stage {
  private anchors = new Map<number, { readonly current: AnchorSpec }>();
  private visible = new Set<number>();
  private nextId = 1;
  private io: IntersectionObserver | null = null;
  private canvas: HTMLCanvasElement | null = null;
  private engine: FigureEngine | null = null;
  private create: Create | null = null;
  private arrived = false;
  private reduced = false;
  private mode: StageMode = 'off';
  private listeners = new Set<() => void>();
  private rig = { current: emptyRig() as Rig | null };
  private want = emptyRig();
  private blank = emptyRig();
  private pointer = { current: { x: 0, y: 0, on: false } as PointerState };
  private level = { current: 0 };
  private travel = new Travel();
  private time = 0;
  private shown: string | null = null;
  private pending = 0;
  private size = { w: 0, h: 0 };
  private cleanup: Array<() => void> = [];
  private detached = false;

  /* ── for React ─────────────────────────────────────────── */

  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  };
  getMode = (): StageMode => this.mode;

  private setMode(mode: StageMode) {
    if (this.mode === mode) return;
    this.mode = mode;
    this.listeners.forEach((fn) => fn());
  }

  /* ── lifetime ──────────────────────────────────────────── */

  attach(canvas: HTMLCanvasElement, reduced: boolean) {
    this.canvas = canvas;
    this.reduced = reduced;
    this.detached = false;
    if (typeof IntersectionObserver !== 'undefined') {
      this.io = new IntersectionObserver((entries) => this.onIntersect(entries));
      this.anchors.forEach((a) => a.current.el && this.io?.observe(a.current.el));
    }

    const lost = (event: Event) => {
      if (!this.engine) return; // a refused context (software renderer) is lost on purpose; the fallback stays
      event.preventDefault(); // ask for it back
      this.engine.destroy();
      this.engine = null;
      this.setMode('loading');
    };
    const restored = () => this.start(false);
    canvas.addEventListener('webglcontextlost', lost);
    canvas.addEventListener('webglcontextrestored', restored);

    const resize = new ResizeObserver(() => this.measure());
    resize.observe(canvas);

    // The cursor, anywhere on the page: the canvas itself takes no input.
    const move = (event: PointerEvent) => {
      if (event.pointerType === 'touch') return;
      this.pointer.current = { x: event.clientX, y: event.clientY, on: true };
    };
    const leave = (event: PointerEvent) => {
      if (!event.relatedTarget) this.pointer.current = { ...this.pointer.current, on: false };
    };
    const blur = () => (this.pointer.current = { ...this.pointer.current, on: false });
    window.addEventListener('pointermove', move, { passive: true });
    document.addEventListener('pointerout', leave, { passive: true });
    window.addEventListener('blur', blur);

    // Held still (reduced motion), nothing loops: redraw once per scroll or resize frame.
    const nudge = () => this.redrawStill();
    window.addEventListener('scroll', nudge, { passive: true, capture: true });
    window.addEventListener('resize', nudge, { passive: true });

    this.cleanup = [
      () => canvas.removeEventListener('webglcontextlost', lost),
      () => canvas.removeEventListener('webglcontextrestored', restored),
      () => resize.disconnect(),
      () => window.removeEventListener('pointermove', move),
      () => document.removeEventListener('pointerout', leave),
      () => window.removeEventListener('blur', blur),
      () => window.removeEventListener('scroll', nudge, { capture: true }),
      () => window.removeEventListener('resize', nudge),
    ];
    if (this.anchors.size) this.boot();
  }

  detach() {
    this.detached = true;
    this.cleanup.forEach((fn) => fn());
    this.cleanup = [];
    this.io?.disconnect();
    this.io = null;
    cancelAnimationFrame(this.pending);
    this.engine?.destroy();
    this.engine = null;
    this.canvas = null;
  }

  setReduced(reduced: boolean) {
    if (reduced === this.reduced) return;
    this.reduced = reduced;
    if (this.engine) {
      this.engine.destroy();
      this.engine = null;
      this.start(false);
    }
  }

  /* ── anchors ───────────────────────────────────────────── */

  register(spec: { readonly current: AnchorSpec }): () => void {
    const id = this.nextId++;
    this.anchors.set(id, spec);
    const el = spec.current.el;
    if (el) {
      el.dataset.agentAnchor = String(id);
      this.io?.observe(el);
    }
    if (this.mode === 'off' && this.canvas) this.boot();
    return () => {
      if (el) this.io?.unobserve(el);
      this.anchors.delete(id);
      this.visible.delete(id);
      this.afterVisibility();
    };
  }

  /** An anchor's cue or pose changed: needed only when nothing loops. */
  changed() {
    this.redrawStill();
  }

  pulse() {
    this.engine?.pulse();
  }

  ripple(strength = 1) {
    this.engine?.ripple(strength);
  }

  /* ── inside ────────────────────────────────────────────── */

  private boot() {
    this.setMode('loading');
    import('../ui/particle-agent').then(
      (m) => {
        if (this.detached) return;
        this.create = m.createFigure;
        this.start(!this.arrived);
      },
      () => this.setMode('fallback'),
    );
  }

  private start(arrive: boolean) {
    const canvas = this.canvas;
    if (!canvas || !this.create) return;
    let engine: FigureEngine | null = null;
    try {
      engine = this.create(canvas, {
        reduced: this.reduced,
        arrive,
        pointer: this.pointer,
        level: this.level,
        rig: this.rig,
        onFrame: (dt) => this.frame(dt),
        // A full-viewport canvas: past 1.75 the extra pixels cost more than they show.
        maxDpr: 1.75,
      });
    } catch {
      engine = null;
    }
    if (!engine) {
      this.setMode('fallback');
      return;
    }
    this.engine = engine;
    this.arrived = true;
    this.shown = null;
    this.travel.reset();
    this.setMode('webgl');
    this.measure();
    this.frame(0);
    engine.setRunning(this.visible.size > 0);
  }

  private measure() {
    const canvas = this.canvas;
    if (!canvas) return;
    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    this.size = { w, h };
    if (w && h) this.engine?.setFrame(w, h, w / 2, h / 2, 100);
  }

  private onIntersect(entries: IntersectionObserverEntry[]) {
    for (const entry of entries) {
      const id = Number((entry.target as HTMLElement).dataset.agentAnchor);
      if (!this.anchors.has(id)) continue;
      if (entry.isIntersecting) this.visible.add(id);
      else this.visible.delete(id);
    }
    this.afterVisibility();
  }

  private afterVisibility() {
    if (!this.engine) return;
    const any = this.visible.size > 0;
    if (!any) this.travel.reset();
    else this.frame(0);
    this.engine.setRunning(any);
  }

  private redrawStill() {
    if (!this.reduced || !this.engine || this.pending) return;
    this.pending = requestAnimationFrame(() => {
      this.pending = 0;
      if (!this.engine || !this.visible.size) return;
      this.frame(0);
      this.engine.refresh();
    });
  }

  /** Every drawn frame: find the anchor, stand the figure in it, apply its state and pose. */
  private frame(dt: number) {
    const rig = this.rig.current;
    if (!rig) return;
    this.time += dt;
    const candidates: Candidate[] = [];
    this.visible.forEach((id) => {
      const spec = this.anchors.get(id)?.current;
      const el = spec?.el;
      if (!spec || !el) return;
      const r = el.getBoundingClientRect();
      candidates.push({ id, priority: spec.priority, box: { left: r.left, top: r.top, width: r.width, height: r.height } });
    });
    const pick = pickAnchor(candidates, this.size.w || window.innerWidth, this.size.h || window.innerHeight);
    if (!pick) return;
    const spec = this.anchors.get(pick.id)!.current;
    const at = this.travel.step(pick.id, placeIn(pick.box, spec.fill), dt, !this.reduced && dt > 0);
    Object.assign(this.want, this.blank);
    spec.pose?.(pick.box, this.want, this.time);
    easeRig(rig, this.want, this.reduced ? 0 : dt);
    rig.x = at.x;
    rig.y = at.y;
    rig.u = at.u;
    if (spec.cue.state !== this.shown) {
      this.shown = spec.cue.state;
      this.engine?.setState(spec.cue.state);
    }
  }
}
