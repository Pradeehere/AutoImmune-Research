import { useEffect, useRef, useSyncExternalStore } from 'react';

const REDUCED_QUERY = '(prefers-reduced-motion: reduce)';

function subscribe(onChange: () => void): () => void {
  const query = window.matchMedia?.(REDUCED_QUERY);
  query?.addEventListener('change', onChange);
  return () => query?.removeEventListener('change', onChange);
}

/** True while the visitor asks for less motion; follows changes to the setting. False when rendered without a window. */
export function useReducedMotion(): boolean {
  return useSyncExternalStore(subscribe, () => !!window.matchMedia?.(REDUCED_QUERY).matches, () => false);
}

const reducedNow = () => typeof window !== 'undefined' && !!window.matchMedia?.(REDUCED_QUERY).matches;

/**
 * Eases an element in when it scrolls into view. Only what starts below the
 * fold is hidden first, never with reduced motion and never without
 * JavaScript, so nothing on screen at load flashes and nothing is lost.
 */
export function useReveal<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || reducedNow() || typeof IntersectionObserver === 'undefined') return;
    if (el.getBoundingClientRect().top < window.innerHeight) return;
    el.dataset.reveal = 'pending';
    const io = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) return;
        el.dataset.reveal = 'shown';
        io.disconnect();
      },
      { rootMargin: '0px 0px -8% 0px' },
    );
    io.observe(el);
    return () => {
      io.disconnect();
      el.dataset.reveal = 'shown';
    };
  }, []);
  return ref;
}

export interface ScrollProgressOptions {
  /**
   * sticky: 0 when the element's top reaches the top of the viewport, 1 when
   * its bottom reaches the bottom (for a tall section with a sticky inside).
   * through: 0 when its top enters at the bottom, 1 when its bottom leaves at the top.
   */
  mode?: 'sticky' | 'through';
  /** Called with the step 0..steps-1 when it changes (for React state); not every frame. */
  steps?: number;
  onStep?: (step: number) => void;
}

/**
 * Scroll-linked progress without re-rendering: writes `--p` (0..1) on the
 * element as a CSS variable once per frame while it scrolls, so styles can
 * use calc(var(--p) * …). With reduced motion it still updates (it follows
 * the scroll, it does not animate on its own).
 */
export function useScrollProgress<T extends HTMLElement>({ mode = 'sticky', steps, onStep }: ScrollProgressOptions = {}) {
  const ref = useRef<T>(null);
  const step = useRef(onStep);
  step.current = onStep;
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    let raf = 0;
    let lastStep = -1;
    const update = () => {
      raf = 0;
      const r = el.getBoundingClientRect();
      const vh = window.innerHeight || 1;
      const p = mode === 'sticky'
        ? -r.top / Math.max(1, r.height - vh)
        : (vh - r.top) / Math.max(1, r.height + vh);
      const clamped = Math.min(1, Math.max(0, p));
      el.style.setProperty('--p', clamped.toFixed(4));
      if (steps && step.current) {
        const s = Math.min(steps - 1, Math.floor(clamped * steps));
        if (s !== lastStep) {
          lastStep = s;
          step.current(s);
        }
      }
    };
    const schedule = () => {
      if (!raf) raf = requestAnimationFrame(update);
    };
    update();
    window.addEventListener('scroll', schedule, { passive: true });
    window.addEventListener('resize', schedule, { passive: true });
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('scroll', schedule);
      window.removeEventListener('resize', schedule);
    };
  }, [mode, steps]);
  return ref;
}
