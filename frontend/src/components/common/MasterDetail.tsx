import React, { useEffect, useRef } from 'react';
import { ArrowLeft } from 'lucide-react';

interface MasterDetailProps {
  /** Heads the list where the detail, whose own heading otherwise heads the page, is not on screen. */
  title: string;
  toolbar: React.ReactNode;
  listLabel: string;
  listHeading: React.ReactNode;
  list: React.ReactNode;
  detail: React.ReactNode;
  /** Below the lg breakpoint only one side is shown: the detail when an item was opened, else the list. */
  detailOpen: boolean;
  onBack: () => void;
  backLabel: string;
  /** Changing it scrolls the detail to its top. */
  detailKey: string;
}

/**
 * A list beside its detail. From lg up the page has exactly the height of the window and each side scrolls by itself;
 * below lg the page scrolls normally and the two sides take turns.
 */
export const MasterDetail: React.FC<MasterDetailProps> = ({
  title, toolbar, listLabel, listHeading, list, detail, detailOpen, onBack, backLabel, detailKey,
}) => {
  const pane = useRef<HTMLDivElement>(null);
  const listPane = useRef<HTMLDivElement>(null);
  useEffect(() => { pane.current?.scrollTo?.({ top: 0 }); }, [detailKey]);
  useEffect(() => {                                    // a record opened from a link is visible in the list
    listPane.current?.querySelector('[aria-current="true"]')?.scrollIntoView?.({ block: 'nearest' });
  }, []);
  return (
    <div className="flex flex-col bg-page text-text lg:h-[calc(100dvh-56px)] lg:flex-none lg:overflow-hidden">
      {!detailOpen && <div role="heading" aria-level={1} className="px-4 py-3 text-[22px] font-bold leading-tight tracking-tight sm:px-6 lg:hidden">{title}</div>}
      <div className={`${detailOpen ? 'hidden lg:block' : ''} flex-shrink-0 border-b border-line bg-surface px-4 py-2 text-sm sm:px-6`}>{toolbar}</div>
      <div className="flex min-h-0 flex-1">
        <aside aria-label={listLabel}
          className={`${detailOpen ? 'hidden lg:flex' : 'flex'} min-h-0 w-full flex-shrink-0 flex-col border-line bg-surface lg:w-[340px] lg:border-r`}>
          <div className="flex flex-shrink-0 items-center justify-between gap-2 border-b border-line bg-surface-2 px-4 py-2.5 text-sm font-medium text-text-2">
            {listHeading}
          </div>
          <div ref={listPane} className="relative min-h-0 flex-1 lg:overflow-y-auto">{list}</div>
        </aside>
        <div ref={pane} role="region" aria-label="Details" tabIndex={0} data-pane="detail"
          className={`${detailOpen ? 'block' : 'hidden lg:block'} relative min-h-0 min-w-0 flex-1 bg-page lg:overflow-y-auto`}>
          <button type="button" onClick={onBack}
            className="m-4 mb-0 flex min-h-11 items-center gap-2 rounded border border-line px-3 text-sm font-medium text-text-2 hover:bg-surface-2 lg:hidden">
            <ArrowLeft size={16} aria-hidden="true" /> {backLabel}
          </button>
          {detail}
        </div>
      </div>
    </div>
  );
};

/** One selectable row of the list. */
export const ListRow: React.FC<{ selected: boolean; onOpen: () => void; children: React.ReactNode }> = ({ selected, onOpen, children }) => (
  <li>
    <button type="button" onClick={onOpen} aria-current={selected ? 'true' : undefined}
      className={`flex w-full flex-col justify-center gap-1 px-4 py-3 text-left text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-focus ${
        selected ? 'bg-selected font-medium text-text' : 'text-text-2 hover:bg-surface-2'}`}>
      {children}
    </button>
  </li>
);

export const DetailState: React.FC<{ state: 'loading' | 'error'; error: string; retry: () => void }> = ({ state, error, retry }) =>
  state === 'loading' ? (
    <p role="status" className="px-4 py-8 text-sm text-text-3 sm:px-8">Loading the full record…</p>
  ) : (
    <div role="alert" className="mx-4 my-6 flex flex-col items-start gap-3 rounded border border-danger-line/50 bg-danger-tint/30 p-4 text-sm sm:mx-8">
      <p>The full record could not be loaded. {error}</p>
      <button type="button" onClick={retry} className="min-h-11 rounded bg-action px-4 font-medium text-on-action hover:bg-action-hover">Try again</button>
    </div>
  );
