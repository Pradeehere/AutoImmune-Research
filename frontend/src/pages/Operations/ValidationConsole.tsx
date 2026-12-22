// The validation console of a job page: the baseline and the four gates exactly as the server reported them
// (model.ts validationSteps). A gate is green only once the server recorded its pass; one that runs is cyan.
import React from 'react';
import { DOT, Time, type Tone } from './parts';
import type { Step, StepState } from './model';

const LOOK: Record<StepState, { word: string; tone?: Tone; card: string }> = {
  pending: { word: 'waiting', card: 'border-line' },
  active: { word: 'running', tone: 'info', card: 'border-info-line' },
  done: { word: 'passed', tone: 'success', card: 'border-success-line' },
  failed: { word: 'failed', tone: 'danger', card: 'border-danger-line' },
  skipped: { word: 'skipped', card: 'border-line border-dashed' },
};

/** The steps around the gates (queued, picked up, result recorded) are not checks: none of them is ever green. */
const PROCESS: Record<StepState, { word: string; tone?: Tone }> = {
  pending: { word: 'pending' }, active: { word: 'now' }, done: { word: 'done' }, failed: { word: 'failed', tone: 'danger' }, skipped: { word: 'not run' },
};

/** What each gate checks (its definition, not a result), for the card under its code. */
const CHECKS: Record<string, string> = {
  V0: 'The patch applies and the project compiles',
  V1: 'The registered target test passes',
  V2: 'The full existing test suite passes',
  V3: 'Semgrep findings that are new compared with the unpatched source',
};

/** "V2 Full test suite" -> V2 and "Full test suite"; the baseline step has no code. */
export function gateParts(step: Step, index: number): { code: string; title: string } {
  const named = /^(V\d)\s+(.+)$/.exec(step.name);
  if (named) return { code: named[1], title: named[2] };
  return { code: index === 0 ? 'Baseline' : '', title: step.name };
}

const StateWord: React.FC<{ state: StepState; process?: boolean }> = ({ state, process = false }) => {
  const { word, tone } = (process ? PROCESS : LOOK)[state];
  return (
    <span className="chip" data-tone={tone}>
      <span aria-hidden="true" className={`h-1.5 w-1.5 rounded-full ${DOT[tone ?? 'neutral']} ${tone === 'info' ? 'animate-pulse motion-reduce:animate-none' : ''}`} />
      {word}
    </span>
  );
};

const When: React.FC<{ step: Step }> = ({ step }) => (
  step.note || step.at ? (
    <p className="break-words text-[13px] leading-snug text-text-3">{step.note}{step.note && step.at ? ', ' : ''}{step.at && <Time at={step.at} />}</p>
  ) : null
);

/**
 * steps: validationSteps(job), unchanged. The first two say how the job reached a worker, the last whether its result was
 * recorded; the ones between are the baseline and the gates V0 to V3.
 */
export const ValidationConsole: React.FC<{ steps: Step[] }> = ({ steps }) => {
  const before = steps.slice(0, 2);
  const gates = steps.slice(2, -1);
  const result = steps[steps.length - 1];
  return (
    <div data-validation-console="" className="flex flex-col gap-3">
      <ol aria-label="How the job reached a worker" className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:gap-x-6">
        {before.map((step) => (
          <li key={step.name} data-step={step.state} className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 text-sm">
            <span className="font-medium">{step.name}</span><StateWord process state={step.state} /><When step={step} />
          </li>
        ))}
      </ol>
      <ol aria-label="Validation gates" className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
        {gates.map((step, i) => {
          const { code, title } = gateParts(step, i);
          return (
            <li key={step.name} data-step={step.state} data-gate-step={code}
              className={`relative flex min-w-0 flex-col gap-2 overflow-hidden rounded-xl border bg-surface/90 p-4 ${LOOK[step.state].card}`}>
              {/* Decorative: a line sweeps a gate only while the server says it runs. */}
              {step.state === 'active' && <span aria-hidden="true" className="scan-line" style={{ '--scan-distance': '150px' } as React.CSSProperties} />}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <code className="text-[12px] font-semibold tracking-wide text-text-2">{code}</code>
                <StateWord state={step.state} />
              </div>
              <p className="text-sm font-medium leading-snug text-text">{title}</p>
              {CHECKS[code] && <p className="text-[13px] leading-snug text-text-3">{CHECKS[code]}</p>}
              <When step={step} />
            </li>
          );
        })}
      </ol>
      {result && (
        <p data-step={result.state} className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 text-sm">
          <span className="font-medium">{result.name}</span><StateWord process state={result.state} /><When step={result} />
        </p>
      )}
    </div>
  );
};
