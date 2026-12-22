import React, { useEffect, useRef, useState } from 'react';
import { ArrowLeft, Ban, Check, Circle, CircleDot, Clock, Minus, X, type LucideIcon } from 'lucide-react';
import { Dialog } from '../../components/common/Dialog';
import { LoadError } from '../../components/common/PageStates';
import { linkTo } from '../../lib/router';
import { ApiError, type Resource } from './client';
import { HeaderFigure } from './live';
import { eventLink, eventText, words, type GateRecord, type PlatformEvent, type Step, type StepState } from './model';

export const field = 'min-h-11 w-full rounded-lg border border-line-strong bg-page px-3 text-sm text-text placeholder:text-text-3';
export const button = 'inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border border-line-strong bg-page px-4 text-sm font-medium text-text transition-colors hover:bg-surface-2 disabled:opacity-50';
export const primary = 'inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-action px-4 text-sm font-medium text-on-action transition-colors hover:bg-action-hover disabled:opacity-50';
export const danger = 'inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border border-danger-line bg-page px-4 text-sm font-medium text-danger-ink transition-colors hover:bg-danger-tint disabled:opacity-50';
export const link = 'text-lead-ink underline decoration-line-strong underline-offset-4 transition-colors hover:text-text hover:decoration-text';
/** The small mono label above a value or a control. */
export const smallLabel = 'font-mono text-[11px] uppercase tracking-[0.14em] text-text-3';

export type Tone = 'success' | 'danger' | 'warning' | 'info';
/** Colour is kept for state: green validated or promoted, red failed, rejected or rolled back, amber waiting for a
 * person or at risk, cyan running now. Everything else, queued work included, is grey. The words always say it too. */
export const STATE_TONE: Record<string, Tone> = {
  passed: 'success', pass: 'success', promoted: 'success', AUTO_APPLY: 'success',
  failed: 'danger', fail: 'danger', error: 'danger', timeout: 'danger', dead: 'danger', rolled_back: 'danger', unverified: 'danger',
  rejected: 'danger', REJECT: 'danger',
  awaiting_approval: 'warning', not_validated: 'warning', ESCALATE: 'warning', running: 'info',
};
export const DOT: Record<Tone | 'neutral', string> = {
  success: 'bg-success', danger: 'bg-danger', warning: 'bg-warning', info: 'bg-info', neutral: 'bg-text-3',
};
export const Tag: React.FC<{ state: string; children?: React.ReactNode }> = ({ state, children }) => {
  const tone = STATE_TONE[state];
  return (
    <span data-state={state} data-tone={tone} className="chip text-[12px]">
      <span aria-hidden="true" className={`h-1.5 w-1.5 flex-shrink-0 rounded-full ${DOT[tone ?? 'neutral']}`} />
      {children ?? words(state)}
    </span>
  );
};

const TIME = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'medium' });
export const Time: React.FC<{ at: string | null | undefined }> = ({ at }) => {
  const when = at ? new Date(at) : null;
  return when && !Number.isNaN(when.getTime())
    ? <time dateTime={at!} className="tabular-nums">{TIME.format(when)}</time> : <span>not recorded</span>;
};

/**
 * The head of every page: where it is, its one h1 with the state beside it, and the compact figure showing the live state
 * (of this record on a job or release page, else of the workspace) with its caption.
 */
export const PageHead: React.FC<{
  title: string; children?: React.ReactNode; back?: { label: string; href: string }; eyebrow?: string; intro?: React.ReactNode;
}> = ({ title, children, back, eyebrow = 'Operations', intro }) => (
  <div data-page-head="" className="mb-8 flex flex-col gap-5 border-b border-line pb-6 md:flex-row md:items-end md:justify-between md:gap-8">
    <div className="min-w-0 flex-1">
      {back && (
        <a {...linkTo(back.href)} className="-ml-1 mb-1 inline-flex min-h-11 items-center gap-1.5 rounded px-1 font-mono text-[12px] text-text-2 transition-colors hover:text-text">
          <ArrowLeft size={14} aria-hidden="true" />{back.label}
        </a>
      )}
      <p className="eyebrow mb-2">{eyebrow}</p>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <h1 className="min-w-0 break-words text-[26px] font-semibold leading-tight tracking-tight sm:text-[30px]">{title}</h1>
        {children}
      </div>
      {intro}
    </div>
    <HeaderFigure />
  </div>
);
export const Section: React.FC<{ title: string; children: React.ReactNode; aside?: React.ReactNode }> = ({ title, children, aside }) => (
  <section aria-label={title} className="min-w-0">
    <div className="mb-3 flex min-h-9 flex-wrap items-center justify-between gap-2">
      <h2 className="text-[17px] font-semibold tracking-tight">{title}</h2>{aside}
    </div>
    {children}
  </section>
);

/** Loading, failure and success of one request. Data already on the page stays while it is refreshed or a refresh fails. */
export function Loaded<T>({ from, page, children }: { from: Resource<T>; page?: boolean; children: (data: T) => React.ReactNode }) {
  const { data, error, reload } = from;
  if (data === undefined) {
    if (!error) {
      return (
        <div role="status" className="flex flex-col gap-2.5 py-1">
          <span className={smallLabel}>Loading…</span>
          <div className="skeleton h-12 rounded-lg" /><div className="skeleton h-12 rounded-lg" /><div className="skeleton h-12 w-2/3 rounded-lg" />
        </div>
      );
    }
    if (error.status === 403) return <LoadError page={page} title="You may not see this" message={`Your role does not allow it: ${error.message}.`} />;
    if (error.status === 404 || error.status === 422) return <LoadError page={page} title="Not found" message="It does not exist, or it belongs to another workspace." />;
    return <LoadError page={page} title="This could not be loaded" message={error.message} onRetry={reload} />;
  }
  return (
    <>
      {error && (
        <p role="alert" className="mb-4 rounded-lg border border-warning-line bg-warning-tint px-4 py-2 text-sm">
          Showing the last known state. {error.message}{' '}<button type="button" className={`min-h-9 ${link}`} onClick={reload}>Try again</button>
        </p>
      )}
      {children(data)}
    </>
  );
}
export const Empty: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <p className="rounded-xl border border-dashed border-line-strong/70 px-4 py-8 text-center text-sm leading-relaxed text-text-2">{children}</p>
);

const STEP: Record<StepState, { Icon: LucideIcon; className: string; ring: string; word: string }> = {
  done: { Icon: Check, className: 'text-success-ink', ring: 'border-success-line', word: 'completed' },
  active: { Icon: CircleDot, className: 'text-info-ink', ring: 'border-info-line', word: 'in progress' },
  pending: { Icon: Circle, className: 'text-text-3', ring: 'border-line', word: 'pending' },
  failed: { Icon: X, className: 'text-danger-ink', ring: 'border-danger-line', word: 'failed' },
  skipped: { Icon: Minus, className: 'text-text-3', ring: 'border-line', word: 'not run' },
};
/** Colour of the step in progress: cyan while work runs, amber while it waits for a person, grey while it waits for a worker. */
const ACTIVE_LOOK: Record<'info' | 'warning' | 'neutral', { className: string; ring: string }> = {
  info: { className: STEP.active.className, ring: STEP.active.ring },
  warning: { className: 'text-warning-ink', ring: 'border-warning-line' },
  neutral: { className: 'text-text-2', ring: 'border-line-strong' },
};
export const Steps: React.FC<{ steps: Step[]; label: string; activeTone?: 'info' | 'warning' | 'neutral' }> = ({ steps, label, activeTone = 'info' }) => (
  <ol aria-label={label} className="panel flex flex-col p-4">
    {steps.map((step, i) => {
      const { Icon, word } = STEP[step.state];
      const { className, ring } = step.state === 'active' ? ACTIVE_LOOK[activeTone] : STEP[step.state];
      return (
        <li key={step.name} data-step={step.state} className="relative flex gap-3 pb-4 last:pb-0">
          {i < steps.length - 1 && <span aria-hidden="true" className="absolute bottom-0 left-[13px] top-8 w-px bg-line-strong/50" />}
          <span className={`flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-full border ${ring} ${className}`}><Icon size={15} strokeWidth={2.25} aria-hidden="true" /></span>
          <span className="min-w-0 pt-0.5 text-sm leading-6">
            <span className={`block font-medium ${step.state === 'pending' || step.state === 'skipped' ? 'text-text-3' : 'text-text'}`}>
              {step.name} <span className={`font-mono text-[12px] font-normal ${step.state === 'pending' || step.state === 'skipped' ? 'text-text-3' : className}`}>{word}</span>
            </span>
            {(step.note || step.at) && (
              <span className="block break-words text-[13px] text-text-3">{step.note}{step.note && step.at ? ', ' : ''}{step.at && <Time at={step.at} />}</span>
            )}
          </span>
        </li>
      );
    })}
  </ol>
);

const SEVERITY: Record<PlatformEvent['severity'], { Icon: LucideIcon; className: string }> = {
  info: { Icon: Circle, className: 'text-text-3' }, success: { Icon: Check, className: 'text-success-ink' },
  warning: { Icon: Clock, className: 'text-warning-ink' }, error: { Icon: Ban, className: 'text-danger-ink' },
};
export const EventList: React.FC<{ events: PlatformEvent[]; label: string; details?: boolean }> = ({ events, label, details = false }) => (
  events.length === 0 ? <Empty>No event is recorded.</Empty> : <ol aria-label={label} className="panel divide-y divide-line px-4">
    {events.map((event) => {
      const { Icon, className } = SEVERITY[event.severity] ?? SEVERITY.info;
      const to = eventLink(event);
      const text = eventText(event);
      return (
        <li key={event.sequence} data-sequence={event.sequence} className="flex items-start gap-3 py-3 text-sm">
          <Icon size={15} className={`mt-[3px] flex-shrink-0 ${className}`} aria-hidden="true" />
          <span className="flex min-w-0 flex-1 flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5">
            <span className="min-w-0 break-words">
              {to ? <a {...linkTo(to)} className={link}>{text}</a> : text}<span className="sr-only">, {event.severity}</span>{' '}
              <code className="text-[12px] text-text-3">{event.kind}</code>
              {details && event.body && Object.keys(event.body).length > 0 && (
                <span className="mt-1 block break-all font-mono text-[12px] text-text-3">
                  {Object.entries(event.body).map(([key, value]) => `${key}: ${typeof value === 'string' ? value : JSON.stringify(value)}`).join(', ')}
                </span>
              )}
            </span>
            <span className="font-mono text-[12px] text-text-3"><Time at={event.recorded_at} /></span>
          </span>
        </li>
      );
    })}
  </ol>
);

const GATE_NAME: Record<string, string> = {
  baseline: 'Before the patch', V0: 'V0 Compiles', V1: 'V1 Target test', V2: 'V2 Full test suite', V3: 'V3 Security scan',
};
function gateFacts(gate: GateRecord): string {
  const { tests, seconds, new_findings: findings } = gate;
  return [tests && `${tests.tests} ${tests.tests === 1 ? 'test' : 'tests'}, ${tests.failures} failed, ${tests.errors} errors, ${tests.skipped} skipped`,
    seconds != null && `${seconds.toFixed(1)} s`, findings && `${findings.length} new ${findings.length === 1 ? 'finding' : 'findings'}`].filter(Boolean).join('; ');
}
/** Every gate of a validation with its measurements. A gate that did not run is never shown as a pass. */
export const GateTable: React.FC<{ gates?: Record<string, GateRecord>; baseline?: GateRecord }> = ({ gates, baseline }) => {
  const rows: Array<[string, GateRecord]> = ['V0', 'V1', 'V2', 'V3'].map((name) => [name, gates?.[name] ?? { status: 'not_run' }]);
  if (baseline) rows.unshift(['baseline', baseline]);
  return (
    <div className="panel divide-y divide-line text-sm">
      {rows.map(([name, gate]) => (
        <div key={name} data-gate={name} className="flex flex-col gap-1.5 px-4 py-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="flex items-baseline gap-2.5">
              <code className="w-9 flex-shrink-0 text-[12px] text-text-3">{name === 'baseline' ? 'base' : name}</code>
              <span className="font-medium">{GATE_NAME[name]}</span>
            </span>
            {name !== 'baseline' ? <Tag state={gate.status} />
              : <Tag state={gate.status === 'fail' ? 'passed' : 'not_validated'}>{gate.status === 'fail' ? 'Fault reproduced' : `Test ended: ${words(gate.status).toLowerCase()}`}</Tag>}
          </div>
          {gateFacts(gate) && <span className="font-mono text-[12px] text-text-3">{gateFacts(gate)}</span>}
          {gate.error && <span className="break-words text-danger-ink">{gate.error}</span>}
          {gate.new_findings && gate.new_findings.length > 0 && (
            <ul className="list-disc pl-5 text-text-2">
              {gate.new_findings.map((f, i) => <li key={i} className="break-words">{[f.severity, f.check_id ?? f.rule, f.path, f.message].filter(Boolean).map(String).join(' · ')}</li>)}
            </ul>
          )}
          {gate.log_tail && (
            <details>
              <summary className="min-h-9 cursor-pointer py-1.5 text-text-2 hover:text-text">End of the log</summary>
              <pre role="region" tabIndex={0} aria-label={`End of the log, ${GATE_NAME[name]}`} className="max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-lg border border-line bg-page p-3 text-xs text-text-2">{gate.log_tail}</pre>
            </details>
          )}
        </div>
      ))}
    </div>
  );
};

/** Runs one change at a time, with the server's own words on failure. */
export function useAction() {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<ApiError>();
  async function run<T>(work: () => Promise<T>): Promise<T | undefined> {
    setPending(true);
    setError(undefined);
    try {
      return await work();
    } catch (failure) {
      setError(failure instanceof ApiError ? failure : new ApiError(0, 'The request failed.'));
      return undefined;
    } finally {
      setPending(false);
    }
  }
  return { pending, error, run, clear: () => setError(undefined) };
}
export const ActionError: React.FC<{ error?: ApiError }> = ({ error }) => {
  if (!error) return null;
  const several = error.problems.length > 1;
  return (
    <div role="alert" className="rounded-lg border border-danger-line bg-danger-tint px-4 py-3 text-sm">
      <p className="break-words font-medium text-danger-ink">{several ? 'This was refused:' : error.message}</p>
      {several && <ul className="mt-1 list-disc pl-5">{error.problems.map((p) => <li key={p} className="break-words">{p}</li>)}</ul>}
      {error.requestId && error.status >= 500 && <p className="mt-1 text-text-3">Request {error.requestId}</p>}
    </div>
  );
};

interface ConfirmProps {
  title: string; confirm: string; tone?: 'primary' | 'danger'; pending: boolean; error?: ApiError; onConfirm: () => void; onClose: () => void; children: React.ReactNode;
}
export const Confirm: React.FC<ConfirmProps> = ({ title, confirm, tone = 'primary', pending, error, onConfirm, onClose, children }) => (
  <Dialog title={title} onClose={onClose}>
    <div className="flex flex-col gap-3 leading-relaxed text-text-2">{children}</div>
    <ActionError error={error} />
    <div className="flex flex-wrap justify-end gap-2">
      <button type="button" className={button} onClick={onClose} disabled={pending}>Cancel</button>
      <button type="button" className={tone === 'danger' ? danger : primary} onClick={onConfirm} disabled={pending}>{pending ? 'Sending' : confirm}</button>
    </div>
  </Dialog>
);

/** What becomes of a request whose dialog was closed while it was on its way. */
export const AfterClose: React.FC<{ pending: boolean; error?: ApiError }> = ({ pending, error }) => (
  pending ? <p role="status" className="text-sm text-text-2">Sending…</p> : <ActionError error={error} />
);

/** What a confirmation asks about. Escape closes it even while its request is on its way; `late` then shows the outcome on the page. */
export function useConfirm<T>({ pending, error, clear }: Pick<ReturnType<typeof useAction>, 'pending' | 'error' | 'clear'>) {
  const [asking, setAsking] = useState<T>();
  const open = useRef(false);
  open.current = asking !== undefined;
  useEffect(() => () => { open.current = false; }, []);
  return {
    asking,
    update: setAsking,
    ask: (about: T) => { if (!pending) { clear(); setAsking(about); } },
    close: () => { if (!pending) clear(); setAsking(undefined); },
    /** Whether the person still waits in the dialog. Only then may its success open another page. */
    isOpen: () => open.current,
    late: asking === undefined && (pending || error) ? <AfterClose pending={pending} error={error} /> : null,
  };
}

export const Facts: React.FC<{ facts: Array<[string, React.ReactNode]> }> = ({ facts }) => (
  <dl className="grid grid-cols-1 gap-x-8 gap-y-4 text-sm sm:grid-cols-2">
    {facts.map(([name, value]) => <div key={name} className="min-w-0"><dt className={smallLabel}>{name}</dt><dd className="mt-1 break-words text-text">{value}</dd></div>)}
  </dl>
);
export const Saved: React.FC<{ children?: React.ReactNode }> = ({ children }) => (
  <p role="status" className={children ? 'mb-6 flex items-center gap-2 rounded-lg border border-success-line bg-success-tint px-4 py-2.5 text-sm font-medium text-text' : 'sr-only'}>{children}</p>
);
