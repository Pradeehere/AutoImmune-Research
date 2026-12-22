import React, { useEffect, useState } from 'react';
import { AlertCircle, RotateCcw, WifiOff } from 'lucide-react';
import { linkTo } from '../../lib/router';

/** Grey blocks in the shape of a page while its code or data loads. */
export const PageLoading: React.FC<{ what?: string }> = ({ what = 'Loading' }) => (
  <div className="flex w-full flex-1 flex-col gap-4 px-4 py-8 sm:px-8" role="status">
    <span className="text-sm text-text-3">{what}…</span>
    <div className="h-8 w-2/3 max-w-lg rounded bg-surface-2" /><div className="h-24 w-full rounded bg-surface-2" /><div className="h-64 w-full rounded bg-surface-2" />
  </div>
);

/** `page`: the error replaces the whole page, so its title is the page's main heading. */
export const LoadError: React.FC<{ title: string; message: string; onRetry?: () => void; page?: boolean; children?: React.ReactNode }> = ({ title, message, onRetry, page, children }) => (
  <div role="alert" className="mx-4 my-8 flex max-w-xl flex-col gap-4 rounded border border-danger-line/50 bg-surface p-5 text-sm sm:mx-8">
    {React.createElement(page ? 'h1' : 'h2', { className: 'flex items-center gap-2 text-base font-semibold text-danger-ink' }, <AlertCircle size={18} aria-hidden="true" />, ' ', title)}
    <p className="break-words leading-relaxed text-text-2">{message}</p>
    {children}
    {onRetry && (
      <button type="button" onClick={onRetry} className="flex min-h-11 items-center gap-2 self-start rounded bg-action px-4 font-medium text-on-action hover:bg-action-hover">
        <RotateCcw size={14} aria-hidden="true" /> Try again
      </button>
    )}
  </div>
);

/** Shown while the browser reports no network. What is on the page stays, and may be old. */
export const OfflineBanner: React.FC = () => {
  const [offline, setOffline] = useState(() => typeof navigator !== 'undefined' && navigator.onLine === false);
  useEffect(() => {
    const update = () => setOffline(!navigator.onLine);
    window.addEventListener('online', update);
    window.addEventListener('offline', update);
    return () => { window.removeEventListener('online', update); window.removeEventListener('offline', update); };
  }, []);
  if (!offline) return null;
  return (
    <p role="status" className="flex items-center justify-center gap-2 bg-warning-tint px-4 py-2 text-sm font-medium text-warning-ink">
      <WifiOff size={16} aria-hidden="true" /> You are offline. What is shown may be out of date.
    </p>
  );
};

export const NotFound: React.FC<{ path: string }> = ({ path }) => (
  <main id="content" tabIndex={-1} className="mx-auto flex min-h-[calc(100dvh-56px)] w-full max-w-2xl flex-col justify-center gap-5 px-6 py-12 outline-none">
    <p className="text-sm font-semibold text-lead-ink">404</p>
    <h1 className="text-[28px] font-bold leading-tight">There is no page at this address</h1>
    <p className="break-all text-text-2"><code>{path}</code></p>
    <ul role="list" className="flex flex-col gap-2">
      {([['Project home', '/'], ['Research Console', '/console'], ['Operations Console', '/operations']] as const).map(([label, href]) => (
        <li key={href}><a {...linkTo(href)} className="inline-flex min-h-11 items-center text-lead-ink underline underline-offset-4">{label}</a></li>
      ))}
    </ul>
  </main>
);
