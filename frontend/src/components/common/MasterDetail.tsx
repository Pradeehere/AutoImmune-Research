import React, { useEffect, useRef } from 'react';
import { ArrowLeft, Info } from 'lucide-react';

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
  /** The row key of the open item. Changing it scrolls the detail to its top and the list to that row. */
  detailKey: string;
}

const sideBySide = () => window.matchMedia?.('(min-width: 1024px)').matches ?? true;

/**
 * A list beside its detail. From lg up the page has exactly the height of the window and each side scrolls by itself;
 * below lg the page scrolls normally and the two sides take turns.
 */
export const MasterDetail: React.FC<MasterDetailProps> = ({
  title, toolbar, listLabel, listHeading, list, detail, detailOpen, onBack, backLabel, detailKey,
}) => {
  const pane = useRef<HTMLDivElement>(null);
  const listPane = useRef<HTMLDivElement>(null);
  const wasOpen = useRef(detailOpen);
  const lastOpened = useRef(detailKey);
  useEffect(() => {
    pane.current?.scrollTo?.({ top: 0 });
    // The open record is visible in the list. Only the list scrolls, and only where it has a scroll area of its own:
    // scrolling the row into view would move the whole page on a phone.
    const list = listPane.current;
    const row = list?.querySelector<HTMLElement>('[aria-current="true"]');
    if (!list || !row || !sideBySide()) return;
    if (row.offsetTop < list.scrollTop || row.offsetTop + row.offsetHeight > list.scrollTop + list.clientHeight) {
      list.scrollTop = row.offsetTop - (list.clientHeight - row.offsetHeight) / 2;
    }
  }, [detailKey]);
  useEffect(() => {
    // Below lg the pressed row or Back button has just been hidden, so the focus moves to what replaced it.
    if (wasOpen.current !== detailOpen && !sideBySide()) {
      const target = detailOpen
        ? pane.current?.querySelector<HTMLElement>('h1')
        : [...(listPane.current?.querySelectorAll<HTMLElement>('[data-row]') ?? [])].find((row) => row.dataset.row === lastOpened.current);
      if (detailOpen) {
        window.scrollTo({ top: 0, behavior: 'instant' });              // here the page scrolls, and the list may have been far down
        target?.setAttribute('tabindex', '-1');
      }
      target?.focus({ preventScroll: detailOpen });
    }
    wasOpen.current = detailOpen;
    if (detailOpen) lastOpened.current = detailKey;
  }, [detailOpen, detailKey]);
  return (
    <div className="flex flex-col text-text lg:h-[calc(100dvh-88px)] lg:flex-none lg:overflow-hidden">
      {!detailOpen && <div role="heading" aria-level={1} className="px-4 py-3 font-display text-[25px] font-medium leading-tight tracking-[-0.02em] sm:px-6 lg:hidden">{title}</div>}
      <div className={`${detailOpen ? 'hidden lg:block' : ''} flex-shrink-0 border-b border-line bg-surface px-4 py-2 text-sm sm:px-6`}>{toolbar}</div>
      <div className="flex min-h-0 flex-1">
        <aside aria-label={listLabel}
          className={`${detailOpen ? 'hidden lg:flex' : 'flex'} min-h-0 w-full flex-shrink-0 flex-col border-line bg-surface lg:w-[340px] lg:border-r`}>
          <div className="relative flex flex-shrink-0 items-center justify-between gap-2 border-b border-line bg-surface-2 px-4 py-2.5 text-sm font-medium text-text-2">
            {listHeading}
            <button type="button" onClick={() => pane.current?.focus()}
              className="sr-only hidden bg-surface-2 text-left text-lead-ink underline underline-offset-2 focus-visible:not-sr-only focus-visible:absolute focus-visible:inset-0 focus-visible:px-4 lg:block">
              Skip the list
            </button>
          </div>
          <div ref={listPane} className="relative min-h-0 flex-1 lg:overflow-y-auto">{list}</div>
        </aside>
        <div ref={pane} role="region" aria-label="Details" tabIndex={0} data-pane="detail"
          className={`${detailOpen ? 'block' : 'hidden lg:block'} relative min-h-0 min-w-0 flex-1 lg:overflow-y-auto`}>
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
export const ListRow: React.FC<{ rowKey: string; selected: boolean; onOpen: () => void; children: React.ReactNode }> = ({ rowKey, selected, onOpen, children }) => (
  <li>
    <button type="button" data-row={rowKey} onClick={onOpen} aria-current={selected ? 'true' : undefined}
      className={`flex w-full flex-col justify-center gap-1 px-4 py-3 text-left text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-focus ${
        selected ? 'bg-selected font-medium text-text' : 'text-text-2 hover:bg-surface-2'}`}>
      {children}
    </button>
  </li>
);

/** Takes the place of a record: a link names one that does not exist, or the filters leave none. */
export const DetailMessage: React.FC<{ heading: string; children: React.ReactNode; action: string; onAction: () => void }> = ({ heading, children, action, onAction }) => (
  <div className="flex max-w-2xl flex-col items-start gap-4 px-4 py-8 sm:px-8">
    <h1 className="text-[22px] font-bold leading-tight tracking-tight text-text sm:text-[28px]">{heading}</h1>
    <div className="text-sm leading-relaxed text-text-2">{children}</div>
    <button type="button" onClick={onAction} className="min-h-11 rounded-lg border border-line-strong bg-surface px-4 text-sm font-medium text-text hover:bg-surface-2">{action}</button>
  </div>
);

/** Above a record that a link names while the filters of the same link exclude it. */
export const OutsideFilters: React.FC<{ what: string; onClear: () => void }> = ({ what, onClear }) => (
  <div role="status" className="mx-4 mt-4 flex flex-wrap items-center gap-x-3 gap-y-1 rounded border border-line bg-surface px-3 py-2 text-sm text-text-2 sm:mx-8">
    <Info size={16} strokeWidth={1.75} className="flex-shrink-0 text-text-3" aria-hidden="true" />
    <span>This {what} does not match the filters of the list.</span>
    <button type="button" onClick={onClear} className="min-h-11 font-medium text-lead-ink underline underline-offset-2 lg:min-h-0">Clear filters</button>
  </div>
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
