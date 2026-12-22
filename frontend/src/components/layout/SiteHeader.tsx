import React, { useEffect, useRef, useState } from 'react';
import { Menu, X } from 'lucide-react';
import { ThemeToggle } from '../common/ThemeToggle';
import { linkTo } from '../../lib/router';

export interface MenuItem { label: string; href: string; current?: boolean }

interface SiteHeaderProps {
  /** Beside the product name: which part of the product this is. */
  area: string;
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
    <header ref={root} className="sticky top-0 z-40 h-14 max-w-full border-b border-line bg-page text-sm">
      <a href="#content" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-2 focus:z-50 focus:rounded focus:bg-action focus:px-4 focus:py-2 focus:text-on-action">Skip to content</a>
      <div className="flex h-full items-center justify-between gap-3 px-4 max-[359px]:gap-1.5 max-[359px]:px-3 sm:px-6">
        <div data-header-start className="flex min-w-0 items-center gap-4">
          <a href="/" onClick={(event) => goHome(event, onHome)}
            className="flex min-h-11 items-center gap-3 rounded text-base font-semibold tracking-tight text-text hover:text-lead-ink">
            AutoImmune
            <span className={`hidden whitespace-nowrap border-l border-line pl-3 text-sm font-normal text-text-3 sm:inline ${children ? 'md:hidden lg:inline' : ''}`}>{area}</span>
          </a>
          {children}
        </div>
        <div className="flex flex-shrink-0 items-center gap-2 text-text-3 max-[359px]:gap-1">
          {controls}
          <ThemeToggle />
          <button ref={button} type="button" aria-expanded={open} aria-controls="site-menu" aria-label={open ? 'Close menu' : 'Open menu'}
            onClick={() => setOpen((value) => !value)} className={`flex h-11 w-11 items-center justify-center rounded text-text-2 hover:bg-surface-2 ${menuHidden}`}>
            {open ? <X size={20} aria-hidden="true" /> : <Menu size={20} aria-hidden="true" />}
          </button>
        </div>
      </div>
      {open && (
        <nav id="site-menu" aria-label="Site menu" className={`absolute inset-x-0 top-14 max-h-[calc(100dvh-56px)] overflow-y-auto border-b border-line bg-page p-2 shadow-2 ${menuHidden}`}>
          <ul role="list">
            {menu.map((item) => {
              const link = linkTo(item.href);
              return (
                <li key={item.href + item.label}>
                  <a href={item.href} aria-current={item.current ? 'page' : undefined}
                    onClick={(event) => { setOpen(false); if (!item.href.includes('#')) link.onClick(event); }}
                    className={`flex min-h-12 items-center rounded px-4 text-base ${item.current ? 'bg-selected font-semibold text-text' : 'text-text-2 hover:bg-surface-2'}`}>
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
