/**
 * The site's depth, mounted once (main.tsx):
 *  - SiteBackdrop: the landing hero's world behind every page (globals.css .site-backdrop): a dome of white light,
 *    soft colour fields that drift, a fine grain.
 *  - DepthEffects: one pointer listener for the whole app. A card (.panel, .panel-quiet, [data-tilt]) under a fine
 *    pointer tilts toward it in 3D with a soft light where the pointer is; the backdrop leans with the pointer; the
 *    site's one person (components/agent/Persona) turns to look at it. Cards below the fold swing up into place the
 *    first time they scroll in (movement only: text is at full contrast from its first frame).
 *
 * Big cards (tables, diffs, anything taller or wider than TILT_MAX) never tilt, nor a card holding an open menu or a
 * focused field, nor one marked data-tilt="off". Nothing moves with reduced motion; touch screens get no tilt.
 */
import { useEffect } from 'react';

const CARDS = '.panel, .panel-quiet, [data-tilt]';
export const TILT_MAX = { width: 760, height: 560, deg: 5 };

export function SiteBackdrop() {
  return (
    <div className="site-backdrop" aria-hidden="true">
      <div className="layer"><i className="f1" /><i className="f2" /><i className="f3" /><i className="f4" /></div>
      <div className="dome" />
      <div className="grain" />
    </div>
  );
}

/** Whether a card may tilt: small enough, not marked off, and not holding an open menu or the focus. */
export function mayTilt(el: HTMLElement, rect: { width: number; height: number }): boolean {
  if (el.dataset.tilt === 'off') return false;
  if (rect.width > TILT_MAX.width || rect.height > TILT_MAX.height) return false;
  return !el.querySelector('[aria-expanded="true"], input:focus, textarea:focus, select:focus');
}

/** The tilt for a pointer at (x, y), each 0..1 across the card: the card leans toward the pointer. */
export function tiltFor(x: number, y: number, deg = TILT_MAX.deg) {
  const clamp = (v: number) => Math.min(1, Math.max(0, v));
  return { rx: (0.5 - clamp(y)) * 2 * deg, ry: (clamp(x) - 0.5) * 2 * deg };
}

export function DepthEffects() {
  useEffect(() => {
    const mq = (q: string) => window.matchMedia?.(q).matches ?? false;
    if (mq('(prefers-reduced-motion: reduce)')) return;
    const fine = mq('(hover: hover) and (pointer: fine)');
    // The lean is written on the backdrop, the only thing that reads it: a custom property on <html> would make the
    // browser restyle the whole page on every pointer move.
    let backdropEl: HTMLElement | null = null;
    const backdrop = () => (backdropEl?.isConnected ? backdropEl : (backdropEl = document.querySelector<HTMLElement>('.site-backdrop')));

    // ── tilt ──
    let current: HTMLElement | null = null;
    let raf = 0;
    let last: PointerEvent | null = null;
    const release = (el: HTMLElement) => {
      el.classList.remove('tilt-on');
      el.classList.add('tilt-off');
      for (const v of ['--rx', '--ry', '--mx', '--my']) el.style.removeProperty(v);
      window.setTimeout(() => { if (current !== el) el.classList.remove('tilt-off'); }, 520);
    };

    // ── the people who look at the pointer (only those on screen) ──
    const seen = new Set<HTMLElement>();
    const personaIo = typeof IntersectionObserver === 'undefined' ? null : new IntersectionObserver((entries) => {
      for (const en of entries) {
        const el = en.target as HTMLElement;
        if (en.isIntersecting) { seen.add(el); el.dataset.seen = '1'; } else { seen.delete(el); delete el.dataset.seen; }
      }
    });

    const frame = () => {
      raf = 0;
      const e = last;
      if (!e) return;
      const w = window.innerWidth || 1;
      const h = window.innerHeight || 1;
      // Every read before any write, so a frame costs one style and layout pass.
      const looks = [...seen].map((p) => {
        const r = p.getBoundingClientRect();
        return [p, Math.max(-1, Math.min(1, (e.clientX - (r.left + r.width / 2)) / (w / 2)))] as const;
      });
      const hit = fine && e.target instanceof Element ? e.target.closest<HTMLElement>(CARDS) : null;
      const rect = hit?.getBoundingClientRect();
      const card = hit && rect && mayTilt(hit, rect) ? hit : null;

      const bd = backdrop();
      bd?.style.setProperty('--px', ((e.clientX / w) * 2 - 1).toFixed(3));
      bd?.style.setProperty('--py', ((e.clientY / h) * 2 - 1).toFixed(3));
      for (const [p, look] of looks) p.style.setProperty('--look', look.toFixed(3));
      if (!fine) return;
      if (card !== current) {
        if (current) release(current);
        current = card;
      }
      if (!card || !rect) return;
      const x = (e.clientX - rect.left) / (rect.width || 1);
      const y = (e.clientY - rect.top) / (rect.height || 1);
      const { rx, ry } = tiltFor(x, y, rect.width < 380 ? TILT_MAX.deg + 2 : TILT_MAX.deg);
      card.classList.remove('tilt-off');
      card.classList.add('tilt-on');
      card.style.setProperty('--rx', `${rx.toFixed(2)}deg`);
      card.style.setProperty('--ry', `${ry.toFixed(2)}deg`);
      card.style.setProperty('--mx', `${(x * 100).toFixed(1)}%`);
      card.style.setProperty('--my', `${(y * 100).toFixed(1)}%`);
    };
    const onMove = (e: PointerEvent) => {
      if (e.pointerType === 'touch') return;
      last = e;
      if (!raf) raf = requestAnimationFrame(frame);
    };
    const onLeave = () => { if (current) release(current); current = null; };
    window.addEventListener('pointermove', onMove, { passive: true });
    document.documentElement.addEventListener('pointerleave', onLeave);

    // ── cards below the fold swing up into place ──
    const enterIo = typeof IntersectionObserver === 'undefined' ? null : new IntersectionObserver((entries) => {
      for (const en of entries) {
        if (!en.isIntersecting) continue;
        const el = en.target as HTMLElement;
        el.dataset.enter = 'in';
        enterIo?.unobserve(el);
        window.setTimeout(() => { if (el.dataset.enter === 'in') delete el.dataset.enter; }, 900);
      }
    }, { rootMargin: '0px 0px -6% 0px' });
    let scanQueued = 0;
    const scan = () => {
      scanQueued = 0;
      const vh = window.innerHeight || 800;
      document.querySelectorAll<HTMLElement>('.panel:not([data-depth]), .panel-quiet:not([data-depth])').forEach((el) => {
        el.dataset.depth = '1';
        if (el.parentElement?.closest('.panel, .panel-quiet')) return; // the outer card carries the inner one
        const r = el.getBoundingClientRect();
        if (r.top > vh * 0.92 && r.height < vh * 1.2 && enterIo) { el.dataset.enter = 'wait'; enterIo.observe(el); }
      });
      document.querySelectorAll<HTMLElement>('.persona:not([data-depth])').forEach((el) => { el.dataset.depth = '1'; personaIo?.observe(el); });
    };
    const queueScan = () => { if (!scanQueued) scanQueued = requestAnimationFrame(scan); };
    scan();
    const mo = new MutationObserver(queueScan);
    mo.observe(document.body, { childList: true, subtree: true });

    return () => {
      window.removeEventListener('pointermove', onMove);
      document.documentElement.removeEventListener('pointerleave', onLeave);
      cancelAnimationFrame(raf);
      cancelAnimationFrame(scanQueued);
      mo.disconnect();
      enterIo?.disconnect();
      personaIo?.disconnect();
      if (current) release(current);
    };
  }, []);
  return null;
}
