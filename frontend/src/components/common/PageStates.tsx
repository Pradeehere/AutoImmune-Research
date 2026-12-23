import React, { useEffect, useState } from 'react';
import { AlertCircle, RotateCcw, WifiOff } from 'lucide-react';
import { linkTo } from '../../lib/router';
import { AgentAnchor } from '../agent/AgentAnchor';
import { CAST } from '../agent/Persona';
import { QUIET } from '../agent/agentStates';

const LOST = { ...QUIET, label: 'No page at this address' };

/** Grey blocks in the shape of a page while its code or data loads. */
export const PageLoading: React.FC<{ what?: string }> = ({ what = 'Loading' }) => (
  <div className="mx-auto flex w-full max-w-7xl flex-1 flex-col gap-4 px-4 py-8 sm:px-8" role="status">
    <span className="flex items-center gap-2 font-mono text-[11px] uppercase tracking-[0.14em] text-text-3">
      <span aria-hidden="true" className="h-1.5 w-1.5 animate-pulse rounded-full bg-text-3" />{what}…
    </span>
    <div className="skeleton h-8 w-2/3 max-w-lg rounded-lg" /><div className="skeleton h-24 w-full rounded-xl" /><div className="skeleton h-64 w-full rounded-xl" />
  </div>
);

/** `page`: the error replaces the whole page, so its title is the page's main heading. */
export const LoadError: React.FC<{ title: string; message: string; onRetry?: () => void; page?: boolean; children?: React.ReactNode }> = ({ title, message, onRetry, page, children }) => (
  <div role="alert" className="mx-4 my-8 flex max-w-xl flex-col gap-4 rounded-xl border border-danger-line/50 bg-surface p-5 text-sm sm:mx-8">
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
  <main id="content" tabIndex={-1} className="mx-auto grid min-h-[calc(100dvh-56px)] w-full max-w-5xl items-center gap-8 px-6 py-12 outline-none md:grid-cols-[1fr_minmax(0,360px)]">
   <div className="flex flex-col gap-5">
    <p className="eyebrow">Error 404 · no route</p>
    <h1 className="text-[32px] font-semibold leading-tight tracking-tight">There is no page at this address</h1>
    <p className="break-all text-text-2"><code>{path}</code></p>
    <ul role="list" className="flex flex-col gap-2">
      {([['Project home', '/'], ['Research Console', '/console'], ['Operations Console', '/operations']] as const).map(([label, href]) => (
        <li key={href}><a {...linkTo(href)} className="inline-flex min-h-11 items-center text-text underline decoration-line-strong underline-offset-4 hover:decoration-text">{label}</a></li>
      ))}
    </ul>
   </div>
   <AgentAnchor person={CAST.missing} cue={LOST} className="relative h-[220px] w-full md:h-[360px]" />
  </main>
);
