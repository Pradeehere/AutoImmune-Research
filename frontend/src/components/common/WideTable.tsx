import React, { useEffect, useRef, useState } from 'react';

/** A table that scrolls sideways inside its own box where it does not fit, and then says so: a table that is cut off
 * between two columns looks complete. The box takes the keyboard focus, so the arrow keys scroll it too. */
export const WideTable: React.FC<{ label: string; children: React.ReactNode; className?: string; framed?: boolean }> = ({
  label, children, className = '', framed = true,
}) => {
  const box = useRef<HTMLDivElement>(null);
  const [wide, setWide] = useState(false);
  const [atEnd, setAtEnd] = useState(false);
  useEffect(() => {
    const element = box.current;
    if (!element) return;
    const look = () => {
      const hidden = element.scrollWidth - element.clientWidth;
      setWide(hidden > 1);
      setAtEnd(element.scrollLeft >= hidden - 1);
    };
    look();
    element.addEventListener('scroll', look, { passive: true });
    const sizes = new ResizeObserver(look);
    sizes.observe(element);
    if (element.firstElementChild) sizes.observe(element.firstElementChild);
    return () => {
      element.removeEventListener('scroll', look);
      sizes.disconnect();
    };
  }, []);
  return (
    <div className={className}>
      <div className="relative">
        <div ref={box} role="region" tabIndex={0} aria-label={label} className={`overflow-x-auto ${framed ? 'rounded-xl border border-line' : ''}`}>{children}</div>
        {wide && !atEnd && <span aria-hidden="true" className="pointer-events-none absolute inset-y-px right-px w-8 bg-gradient-to-l from-surface to-transparent" />}
      </div>
      {wide && <p data-wide-table className={`text-sm text-text-3 print:hidden ${framed ? 'mt-1.5' : 'border-t border-line px-3 py-2'}`}>This table is wider than the screen. Scroll it sideways to see every column.</p>}
    </div>
  );
};
