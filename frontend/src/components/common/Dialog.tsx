import React, { useEffect, useRef } from 'react';
import { X } from 'lucide-react';

/** A modal on the browser's own <dialog>: it keeps focus inside, closes on Escape and gives focus back on closing. */
export const Dialog: React.FC<{ title: string; onClose: () => void; children: React.ReactNode; wide?: boolean }> = ({
  title, onClose, children, wide = false,
}) => {
  const ref = useRef<HTMLDialogElement>(null);
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    const opener = document.activeElement as HTMLElement | null;
    if (!dialog.open) dialog.showModal();
    return () => {
      dialog.close();
      opener?.focus?.();
    };
  }, []);
  return (
    // A press on the backdrop closes the dialog, as Escape and the button do.
    // eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions
    <dialog
      ref={ref}
      aria-labelledby="dialog-title"
      onCancel={(event) => { event.preventDefault(); close.current(); }}
      onMouseDown={(event) => { if (event.target === event.currentTarget) close.current(); }}
      className={`dialog-in m-auto w-[calc(100%-2rem)] ${wide ? 'max-w-3xl' : 'max-w-lg'} max-h-[calc(100dvh-2rem)] overflow-y-auto rounded-2xl border border-line-strong/60 bg-surface p-0 text-sm text-text shadow-2 backdrop:bg-[var(--overlay)] backdrop:backdrop-blur-sm`}
    >
      <div className="flex flex-col gap-4 p-5 sm:p-6">
        <div className="flex items-center justify-between gap-3 border-b border-line pb-3">
          <h2 id="dialog-title" className="text-base font-semibold tracking-tight">{title}</h2>
          <button type="button" onClick={onClose} aria-label="Close dialog"
            className="flex h-11 w-11 flex-shrink-0 items-center justify-center rounded text-text-3 hover:bg-surface-2 hover:text-text">
            <X size={16} aria-hidden="true" />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
};
