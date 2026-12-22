/**
 * The landing page's own motion, as one small style sheet rendered with the page. Everything here is driven by the
 * scroll (the --p each scene writes, lib/motion useScrollProgress) or plays once when content scrolls into view
 * (useReveal). Nothing loops, and with reduced motion none of it applies: the page is then still and fully drawn.
 * Long sticky scenes need a window tall enough to hold them; below that they simply scroll.
 */
export const LANDING_CSS = `
.l-gate-col { transition: background-color .35s ease, border-color .35s ease; }
.l-corrupt {
  background-image: repeating-linear-gradient(0deg, transparent 0 3px, color-mix(in srgb, var(--danger) 9%, transparent) 3px 4px);
}
@media (prefers-reduced-motion: no-preference) {
  .l-par { transform: translate3d(0, calc((var(--p, 0.5) - 0.5) * -96px), 0); will-change: transform; }
  .l-path { stroke-dasharray: 1; stroke-dashoffset: calc(1 - min(1, var(--p, 1) * 3)); }
  [data-reveal="shown"] .l-stream > * { animation: l-stream .5s cubic-bezier(.2,.7,.2,1) both; animation-delay: calc(var(--i, 0) * 55ms + 120ms); }
  [data-scene="failure"] .l-corrupt { animation: l-glitch .36s steps(2, end) 3; }
}
@media (min-width: 1024px) and (min-height: 640px) and (prefers-reduced-motion: no-preference) {
  .l-hero { height: 165svh; }
  .l-hero-stick { position: sticky; top: 3.5rem; height: calc(100svh - 3.5rem); }
  .l-hero-figure { transform: translate3d(calc(var(--p, 0) * 7%), calc(var(--p, 0) * 9%), 0) scale(calc(1 - var(--p, 0) * 0.34)); transform-origin: 70% 50%; }
  .l-hero-text { opacity: calc(1 - var(--p, 0) * 0.7); transform: translate3d(0, calc(var(--p, 0) * -56px), 0); }
  .l-hero-hint { opacity: calc(1 - var(--p, 0) * 4); }
}
@media (min-width: 1024px) and (min-height: 760px) and (prefers-reduced-motion: no-preference) {
  .l-tall { height: 290svh; }
  .l-sticky { position: sticky; top: 3.5rem; height: calc(100svh - 3.5rem); }
}
@keyframes l-stream { from { opacity: 0; transform: translateX(-8px); } to { opacity: 1; transform: none; } }
@keyframes l-glitch { 0% { transform: translateX(0); } 50% { transform: translateX(-3px); } 100% { transform: translateX(2px); } }
`;
