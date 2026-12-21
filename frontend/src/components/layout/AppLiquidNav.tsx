import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import type { LucideIcon } from 'lucide-react';
import LiquidNavbar, { LiquidNavItem } from '../ui/liquid-glass-navbar';
import { useResolvedTheme } from '../common/ThemeToggle';

export interface AppNavItem {
  label: string;
  icon: LucideIcon;
  /** The address of the item, so that it can be opened in a new tab or copied. */
  href: string;
}

function useMinWidth(px: number): boolean {
  const query = `(min-width: ${px}px)`;
  const [match, setMatch] = useState(() => typeof window !== 'undefined' && window.matchMedia(query).matches);
  useEffect(() => {
    const mq = window.matchMedia(query);
    const on = () => setMatch(mq.matches);
    on();
    mq.addEventListener('change', on);
    return () => mq.removeEventListener('change', on);
  }, [query]);
  return match;
}

/** Whether the labels fit beside the rest of the header. A fixed width can't tell: the letters are wider on a computer
 * without the usual system fonts. Where they turn out not to fit, that width and every smaller one get the icons. */
function useLabelsFit(shown: boolean, inside: React.RefObject<HTMLElement | null>): boolean {
  const [tooNarrow, setTooNarrow] = useState(0);
  const [width, setWidth] = useState(() => (typeof window === 'undefined' ? 0 : window.innerWidth));
  useEffect(() => {
    const on = () => setWidth(window.innerWidth);
    window.addEventListener('resize', on);
    return () => window.removeEventListener('resize', on);
  }, []);
  const fits = width > tooNarrow;
  useLayoutEffect(() => {
    const row = inside.current?.closest<HTMLElement>('[data-header-start]');
    if (shown && fits && row && row.scrollWidth > row.clientWidth + 1) setTooNarrow(width);
  }, [shown, fits, width, inside]);
  return shown && fits;
}

/**
 * The liquid-glass navbar fitted to this app: text labels where there is room, lucide icons (with the
 * label kept as the accessible name) where there is not, water tone following the site theme. Sizing and
 * colours are overridden in globals.css under `.nimbus-nav.app-liquid`.
 */
export const AppLiquidNav: React.FC<{
  items: AppNavItem[];
  active: number;
  onSelect: (index: number) => void;
  /** viewport width from which text labels are shown if they fit; below it the bar shows icons only */
  labelsFrom: number;
  className?: string;
}> = ({ items, active, onSelect, labelsFrom, className }) => {
  const tone = useResolvedTheme();
  const wrap = useRef<HTMLSpanElement>(null);
  const wide = useLabelsFit(useMinWidth(labelsFrom), wrap);
  const navItems: LiquidNavItem[] = useMemo(
    () =>
      items.map((it) => ({
        label: it.label,
        href: it.href,
        icon: wide ? undefined : <it.icon size={18} strokeWidth={1.8} aria-hidden="true" />,
        fx: wide ? 'none' : 'pop',
      })),
    [items, wide],
  );
  // Icon-only items already carry the label as aria-label; add it as a tooltip for pointer users too.
  useEffect(() => {
    wrap.current?.querySelectorAll<HTMLElement>('.nimbus-item').forEach((el, i) => {
      if (wide) el.removeAttribute('title');
      else el.title = items[i]?.label ?? '';
    });
  }, [wide, items]);
  return (
    <span ref={wrap} className="contents">
      <LiquidNavbar
        className={['app-liquid', className].filter(Boolean).join(' ')}
        items={navItems}
        active={Math.max(0, active)}
        onChange={(i) => onSelect(i)}
        tone={tone}
        compact={!wide}
      />
    </span>
  );
};
