import React, { useEffect, useRef, useState } from 'react';
import { Ban, Check, Circle, CircleDot, Clock, Minus, X, type LucideIcon } from 'lucide-react';
import { Dialog } from '../../components/common/Dialog';
import { LoadError } from '../../components/common/PageStates';
import { linkTo } from '../../lib/router';
import { ApiError, type Resource } from './client';
import { eventLink, eventText, words, type GateRecord, type PlatformEvent, type Step, type StepState } from './model';

export const field = 'min-h-11 w-full rounded border border-line-strong bg-page px-3 text-sm';
export const button = 'inline-flex min-h-11 items-center justify-center gap-2 rounded border border-line-strong bg-page px-4 text-sm font-medium hover:bg-surface-2 disabled:opacity-50';
export const primary = 'inline-flex min-h-11 items-center justify-center gap-2 rounded bg-action px-4 text-sm font-medium text-on-action hover:bg-action-hover disabled:opacity-50';
export const danger = 'inline-flex min-h-11 items-center justify-center gap-2 rounded border border-danger-line px-4 text-sm font-medium text-danger-ink hover:bg-danger-tint disabled:opacity-50';
export const link = 'text-lead-ink underline underline-offset-4 hover:text-text';

const TONE = {
  good: 'border-success-line/50 bg-success-tint text-success-ink',
  bad: 'border-danger-line/50 bg-danger-tint text-danger-ink',
  wait: 'border-warning-line/50 bg-warning-tint text-warning-ink',
  live: 'border-info-line/50 bg-info-tint text-info-ink',
  quiet: 'border-line bg-surface-2 text-text-2',
} as const;
const STATE_TONE: Record<string, keyof typeof TONE> = {
  passed: 'good', pass: 'good', promoted: 'good', AUTO_APPLY: 'good',
  failed: 'bad', fail: 'bad', error: 'bad', timeout: 'bad', dead: 'bad', rolled_back: 'bad', unverified: 'bad', REJECT: 'bad',
  awaiting_approval: 'wait', not_validated: 'wait', ESCALATE: 'wait', queued: 'live', running: 'live',
};
export const Tag: React.FC<{ state: string; children?: React.ReactNode }> = ({ state, children }) => (
  <span data-state={state} className={`inline-flex items-center whitespace-nowrap rounded border px-2 py-0.5 text-sm font-medium ${TONE[STATE_TONE[state] ?? 'quiet']}`}>
    {children ?? words(state)}
  </span>
);

const TIME = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'medium' });
export const Time: React.FC<{ at: string | null | undefined }> = ({ at }) => {
  const when = at ? new Date(at) : null;
  return when && !Number.isNaN(when.getTime())
    ? <time dateTime={at!} className="tabular-nums">{TIME.format(when)}</time> : <span>not recorded</span>;
};

export const PageHead: React.FC<{ title: string; children?: React.ReactNode; back?: { label: string; href: string } }> = ({ title, children, back }) => (
  <div className="mb-6">
    {back && <a {...linkTo(back.href)} className={`mb-1 inline-flex min-h-11 items-center text-sm ${link}`}>{back.label}</a>}
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-[24px] font-bold leading-tight tracking-tight sm:text-[28px]">{title}</h1>
      {children}
    </div>
  </div>
);
export const Section: React.FC<{ title: string; children: React.ReactNode; aside?: React.ReactNode }> = ({ title, children, aside }) => (
  <section aria-label={title} className="min-w-0">
    <div className="mb-3 flex flex-wrap items-center justify-between gap-2"><h2 className="text-lg font-semibold">{title}</h2>{aside}</div>
    {children}
  </section>
);

/** Loading, failure and success of one request. Data already on the page stays while it is refreshed or a refresh fails. */
export function Loaded<T>({ from, page, children }: { from: Resource<T>; page?: boolean; children: (data: T) => React.ReactNode }) {
  const { data, error, reload } = from;
  if (data === undefined) {
    if (!error) {
      return (
        <div role="status" className="flex flex-col gap-3 py-2">
          <span className="text-sm text-text-3">Loading…</span>
          <div className="h-12 rounded bg-surface-2" /><div className="h-12 rounded bg-surface-2" />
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
        <p role="alert" className="mb-4 rounded border border-warning-line/50 bg-warning-tint/40 px-4 py-2 text-sm">
          Showing the last known state. {error.message}{' '}<button type="button" className={`min-h-9 ${link}`} onClick={reload}>Try again</button>
        </p>
      )}
      {children(data)}
    </>
  );
}
export const Empty: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <p className="rounded border border-dashed border-line-strong px-4 py-8 text-center text-sm text-text-2">{children}</p>
);

const STEP: Record<StepState, { Icon: LucideIcon; className: string; word: string }> = {
  done: { Icon: Check, className: 'text-success-ink', word: 'completed' },
  active: { Icon: CircleDot, className: 'text-info-ink', word: 'in progress' },
  pending: { Icon: Circle, className: 'text-text-3', word: 'pending' },
  failed: { Icon: X, className: 'text-danger-ink', word: 'failed' },
  skipped: { Icon: Minus, className: 'text-text-3', word: 'not run' },
};
export const Steps: React.FC<{ steps: Step[]; label: string }> = ({ steps, label }) => (
  <ol aria-label={label} className="flex flex-col">
    {steps.map((step, i) => {
      const { Icon, className, word } = STEP[step.state];
      return (
        <li key={step.name} data-step={step.state} className="relative flex gap-3 pb-4 last:pb-0">
          {i < steps.length - 1 && <span aria-hidden="true" className="absolute bottom-0 left-[11px] top-7 w-px bg-line-strong/60" />}
          <span className={`flex h-6 w-6 flex-shrink-0 items-center justify-center ${className}`}><Icon size={18} strokeWidth={2.25} aria-hidden="true" /></span>
          <span className="min-w-0 text-sm leading-6">
            <span className={`block font-medium ${step.state === 'pending' || step.state === 'skipped' ? 'text-text-3' : 'text-text'}`}>
              {step.name} <span className="font-normal text-text-3">{word}</span>
            </span>
            {(step.note || step.at) && (
              <span className="block break-words text-text-3">{step.note}{step.note && step.at ? ', ' : ''}{step.at && <Time at={step.at} />}</span>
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
  events.length === 0 ? <Empty>No event is recorded.</Empty> : <ol aria-label={label} className="divide-y divide-line border-y border-line">
    {events.map((event) => {
      const { Icon, className } = SEVERITY[event.severity] ?? SEVERITY.info;
      const to = eventLink(event);
      const text = eventText(event);
      return (
        <li key={event.sequence} data-sequence={event.sequence} className="flex items-start gap-3 py-2.5 text-sm">
          <Icon size={16} className={`mt-0.5 flex-shrink-0 ${className}`} aria-hidden="true" />
          <span className="flex min-w-0 flex-1 flex-wrap items-baseline justify-between gap-x-4">
            <span className="min-w-0 break-words">
              {to ? <a {...linkTo(to)} className={link}>{text}</a> : text}<span className="sr-only">, {event.severity}</span>{' '}
              <code className="text-xs text-text-3">{event.kind}</code>
              {details && event.body && Object.keys(event.body).length > 0 && (
                <span className="mt-0.5 block break-all text-text-3">
                  {Object.entries(event.body).map(([key, value]) => `${key}: ${typeof value === 'string' ? value : JSON.stringify(value)}`).join(', ')}
                </span>
              )}
            </span>
            <span className="text-text-3"><Time at={event.recorded_at} /></span>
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
    <div className="divide-y divide-line rounded border border-line text-sm">
      {rows.map(([name, gate]) => (
        <div key={name} data-gate={name} className="flex flex-col gap-1.5 p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-medium">{GATE_NAME[name]}</span>
            {name !== 'baseline' ? <Tag state={gate.status} />
              : <Tag state={gate.status === 'fail' ? 'passed' : 'not_validated'}>{gate.status === 'fail' ? 'Fault reproduced' : `Test ended: ${words(gate.status).toLowerCase()}`}</Tag>}
          </div>
          {gateFacts(gate) && <span className="text-text-3">{gateFacts(gate)}</span>}
          {gate.error && <span className="break-words text-danger-ink">{gate.error}</span>}
          {gate.new_findings && gate.new_findings.length > 0 && (
            <ul className="list-disc pl-5 text-text-2">
              {gate.new_findings.map((f, i) => <li key={i} className="break-words">{[f.severity, f.check_id ?? f.rule, f.path, f.message].filter(Boolean).map(String).join(' · ')}</li>)}
            </ul>
          )}
          {gate.log_tail && (
            <details>
              <summary className="min-h-9 cursor-pointer py-1.5 text-text-2">End of the log</summary>
              <pre role="region" tabIndex={0} aria-label={`End of the log, ${GATE_NAME[name]}`} className="max-h-72 overflow-auto whitespace-pre-wrap break-words rounded bg-surface-2 p-3 text-xs">{gate.log_tail}</pre>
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
    <div role="alert" className="rounded border border-danger-line/50 bg-danger-tint/40 px-4 py-3 text-sm">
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
  <dl className="grid grid-cols-1 gap-x-8 gap-y-3 text-sm sm:grid-cols-2">
    {facts.map(([name, value]) => <div key={name} className="min-w-0"><dt className="text-text-3">{name}</dt><dd className="break-words font-medium">{value}</dd></div>)}
  </dl>
);
export const Saved: React.FC<{ children?: React.ReactNode }> = ({ children }) => (
  <p role="status" className={children ? 'mb-4 rounded border border-success-line/50 bg-success-tint/50 px-4 py-2 text-sm font-medium' : 'sr-only'}>{children}</p>
);
