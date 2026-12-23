import React, { useEffect, useRef, useState } from 'react';
import { Menu, X } from 'lucide-react';
import { linkTo } from '../../lib/router';

export interface MenuItem { label: string; href: string; current?: boolean }

/** The product mark: the particle figure's head and shoulders, in a few dots. */
const MARK: Array<[number, number, number]> = [
  [12, 4.2, 1], [10, 5, 0.8], [14, 5, 0.8], [9.4, 7, 0.7], [14.6, 7, 0.7], [10, 9, 0.8], [14, 9, 0.8], [12, 9.8, 1], [12, 7, 0.45],
  [12, 12, 0.6], [9, 13.6, 0.75], [15, 13.6, 0.75], [6.4, 15.4, 0.7], [17.6, 15.4, 0.7], [4.6, 17.8, 0.6], [19.4, 17.8, 0.6],
  [4, 20.4, 0.4], [20, 20.4, 0.4], [9.6, 16.4, 0.35], [14.4, 16.4, 0.35], [12, 17.6, 0.3],
];
export function BrandMark({ className = 'h-6 w-6' }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden="true" data-brand-mark="">
      {MARK.map(([x, y, o], i) => <circle key={i} cx={x} cy={y} r={0.95} fill="currentColor" opacity={o} />)}
    </svg>
  );
}

interface SiteHeaderProps {
  /** Beside the product name: which part of the product this is. Left out on the landing page. */
  area?: string;
  /** Everything the wide navigation offers, for screens where it does not fit. */
  menu: MenuItem[];
  /** The wide navigation. */
  children?: React.ReactNode;
  controls?: React.ReactNode;
  onHome?: () => void;
  /** Class that hides the menu button where the wide navigation is shown. */
  menuHidden?: string;
}

/** The product name leads to the landing page, or to its top for somebody who is there. A modified click stays the browser's. */
export function goHome(event: React.MouseEvent, onHome?: () => void) {
  if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  if (window.location.pathname === '/') window.scrollTo({ top: 0, behavior: 'instant' });
  if (onHome) { event.preventDefault(); onHome(); } else linkTo('/').onClick(event);
}

export const SiteHeader: React.FC<SiteHeaderProps> = ({ area, menu, children, controls, onHome, menuHidden = 'md:hidden' }) => {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const root = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') { setOpen(false); button.current?.focus(); } };
    const onPress = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false); };
    window.addEventListener('keydown', onKey);
    window.addEventListener('pointerdown', onPress);
    return () => { window.removeEventListener('keydown', onKey); window.removeEventListener('pointerdown', onPress); };
  }, [open]);
  return (
    <header ref={root} className="sticky top-0 z-40 h-14 max-w-full border-b border-line/80 bg-page/80 text-sm backdrop-blur-md supports-[not(backdrop-filter:blur(1px))]:bg-page">
      <a href="#content" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-2 focus:z-50 focus:rounded focus:bg-action focus:px-4 focus:py-2 focus:text-on-action">Skip to content</a>
      <div className="flex h-full items-center justify-between gap-3 px-4 max-[359px]:gap-1.5 max-[359px]:px-3 sm:px-6">
        <div data-header-start className="flex min-w-0 items-center gap-4">
          <a href="/" onClick={(event) => goHome(event, onHome)}
            className="group flex min-h-11 items-center gap-2.5 rounded text-[17px] font-bold tracking-tight text-text [perspective:300px]">
            <span className="grid h-7 w-7 place-items-center rounded-[9px] bg-action text-white shadow-[inset_0_1px_0_#ffffff4d,0_6px_14px_-6px_#2E7D5BBF] transition-transform duration-700 group-hover:[transform:rotateY(180deg)]">
              <BrandMark className="h-[18px] w-[18px]" />
            </span>
            <span>AutoImmune</span>
            {area && <span className={`hidden whitespace-nowrap border-l border-line pl-3 font-mono text-[11px] font-normal uppercase tracking-[0.14em] text-text-3 ${children ? 'lg:inline' : 'md:inline'}`}>{area}</span>}
          </a>
          {children}
        </div>
        <div className="flex flex-shrink-0 items-center gap-2 text-text-3 max-[359px]:gap-1">
          {controls}
          <button ref={button} type="button" aria-expanded={open} aria-controls="site-menu" aria-label={open ? 'Close menu' : 'Open menu'}
            onClick={() => setOpen((value) => !value)} className={`flex h-11 w-11 items-center justify-center rounded text-text-2 hover:bg-surface-2 ${menuHidden}`}>
            {open ? <X size={20} aria-hidden="true" /> : <Menu size={20} aria-hidden="true" />}
          </button>
        </div>
      </div>
      {open && (
        <nav id="site-menu" aria-label="Site menu" className={`menu-drop absolute inset-x-0 top-14 max-h-[calc(100dvh-56px)] overflow-y-auto border-b border-line bg-page p-2 shadow-2 ${menuHidden}`}>
          <ul role="list" className="flex flex-col gap-0.5">
            {menu.map((item) => {
              const link = linkTo(item.href);
              return (
                <li key={item.href + item.label}>
                  <a href={item.href} aria-current={item.current ? 'page' : undefined}
                    onClick={(event) => { setOpen(false); if (!item.href.includes('#')) link.onClick(event); }}
                    className={`flex min-h-12 items-center gap-3 rounded-lg border-l-2 px-4 text-base transition-colors ${item.current ? 'border-text bg-selected font-semibold text-text' : 'border-transparent text-text-2 hover:bg-surface-2 hover:text-text'}`}>
                    {item.label}
                  </a>
                </li>
              );
            })}
          </ul>
        </nav>
      )}
    </header>
  );
};
