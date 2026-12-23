/** Scenes 7 and 8: the rule-based decision with its three paths, then deployment, recovery and the way back. */
import { useRef } from 'react';
import { AgentAnchor, CAST, cueForStage, illustrate } from '../../../components/agent';
import type { CandidateRecord, EvidenceSnapshot } from '../../../types/evidence';
import { deployState, healthWindowText, isObj, str, UNSAFE_LABELS } from '../../../lib/evidence';
import { linkTo } from '../../../lib/router';
import { consolePath } from '../../../lib/routes';
import { Scene, SceneHeading, SourceNote, LEAD, WRAP } from './Scene';
import { useBothHands } from './poses';
import { decisionOf, deployOf, promotedOf, rollbackExample, type Decision, type Story } from './story';

const LANE: Record<Decision, { tier: string; tone: 'success' | 'warning' | 'danger'; when: string; then: string }> = {
  AUTO_APPLY: {
    tier: 'low risk',
    tone: 'success',
    when: 'Every gate and the overfitting check pass, there is no new finding, and the diff stays inside the diagnosed file and within the size limit.',
    then: 'Deploys without review.',
  },
  ESCALATE: {
    tier: 'medium risk',
    tone: 'warning',
    when: 'Every gate passes, but something needs a person: a new low-severity finding, a large diff, a file outside the diagnosed one, a sensitive path, or the overfitting check flags it.',
    then: 'Deploys only if a person approves it.',
  },
  REJECT: {
    tier: 'high risk',
    tone: 'danger',
    when: 'V0, V1 or V2 fails, or the patch brings a new high-severity finding.',
    then: 'Never deployed. The reasons are recorded.',
  },
};

const INK = { success: 'text-success-ink', warning: 'text-warning-ink', danger: 'text-danger-ink' } as const;
const EDGE = { success: 'border-t-success', warning: 'border-t-warning', danger: 'border-t-danger' } as const;
const STROKE = { success: 'stroke-success', warning: 'stroke-warning', danger: 'stroke-danger' } as const;

export function DecisionScene({ story }: { story: Story | null }) {
  const left = useRef<HTMLDivElement>(null);
  const right = useRef<HTMLDivElement>(null);
  const pose = useBothHands(left, right, 0.82);
  const cands = story?.candidates ?? [];
  const cue = story ? cueForStage('decision', 'Fixed rules choose a path') : illustrate('reviewing', 'Fixed rules choose a path');
  const order: Decision[] = ['AUTO_APPLY', 'ESCALATE', 'REJECT'];
  return (
    <Scene id="decision" className="py-20 lg:py-28">
      <div className={`${WRAP} relative flex flex-col gap-6`}>
        <SceneHeading id="decision" title="Fixed rules decide what happens next." className="max-w-3xl">
          <p className={LEAD}>
            This step is ordinary code: a rule-based risk tier, with every reason written down and every threshold read from
            one configuration file. A person is asked whenever the rules are not sure.
          </p>
        </SceneHeading>
        <div className="order-first md:order-none">
          <AgentAnchor person={CAST.decision} cue={cue} fill={0.82} pose={pose} className="relative mx-auto h-[200px] w-full max-w-[300px] sm:h-[240px] lg:h-[280px]" />
        </div>
        <div className="mx-auto flex flex-col items-center gap-1 rounded-lg border border-line-strong bg-surface-2 px-4 py-2 text-center">
          <span className="text-sm font-semibold text-text">Risk decision</span>
          <span className="font-mono text-[11px] text-text-3">fixed rules · config/decision.yaml</span>
        </div>
        <svg aria-hidden viewBox="0 0 600 70" preserveAspectRatio="none" className="hidden h-16 w-full md:block">
          {order.map((d, i) => (
            <path key={d} pathLength={1} vectorEffect="non-scaling-stroke"
              d={`M300 0 C300 40 ${100 + i * 200} 30 ${100 + i * 200} 70`}
              className={`l-path fill-none ${STROKE[LANE[d].tone]}`} strokeWidth={1.5} />
          ))}
        </svg>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          {order.map((d) => {
            const lane = LANE[d];
            const here = cands.filter((c) => decisionOf(c) === d);
            return (
              <div key={d} ref={d === 'AUTO_APPLY' ? left : d === 'REJECT' ? right : undefined} data-lane={d}
                className={`panel flex min-w-0 flex-col gap-3 border-t-2 p-4 sm:p-5 ${EDGE[lane.tone]}`}>
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <h3 className={`font-mono text-[15px] font-semibold ${INK[lane.tone]}`}>{d}</h3>
                  <span className="font-mono text-[11px] uppercase tracking-[0.12em] text-text-3">{lane.tier}</span>
                </div>
                <p className="text-sm leading-relaxed text-text-2">{lane.when}</p>
                {d === 'ESCALATE' && (
                  <div className="flex flex-col gap-1 rounded-lg border border-warning-line bg-warning-tint px-3 py-2.5">
                    <span className="text-sm font-semibold text-warning-ink">Human approval required</span>
                    <span className="text-sm text-text-2">A person approves or rejects the patch. Nothing deploys before that answer.</span>
                  </div>
                )}
                <p className="text-sm font-medium text-text">{lane.then}</p>
                {story && (
                  <ul role="list" className="mt-auto flex flex-col gap-2 border-t border-line pt-3">
                    {here.length === 0 && <li className="text-xs text-text-3">No candidate of this run took this path.</li>}
                    {here.map((c) => <LaneCandidate key={c.candidate_id} c={c} />)}
                  </ul>
                )}
              </div>
            );
          })}
        </div>
        <SourceNote runId={story?.run.run_id} />
      </div>
    </Scene>
  );
}

function LaneCandidate({ c }: { c: CandidateRecord }) {
  const reason = isObj(c.decision) && Array.isArray(c.decision.reasons) ? str(c.decision.reasons[0]) : null;
  return (
    <li className="flex min-w-0 flex-col gap-0.5">
      <code className="break-all text-[13px] font-semibold text-text">{c.candidate_id}</code>
      {reason && <span className="break-words text-xs leading-relaxed text-text-2">{reason}</span>}
      <span className="font-mono text-[11px] text-text-3">recorded outcome: {deployState(c)}</span>
    </li>
  );
}

export function RecoveryScene({ story, snapshot }: { story: Story | null; snapshot: EvidenceSnapshot | null }) {
  const promoted = promotedOf(story);
  const deploy = deployOf(snapshot, promoted);
  const hw = isObj(deploy) && isObj(deploy.health_window) ? deploy.health_window : null;
  const held = hw?.passed === true;
  const label = promoted ? str(promoted.offline_oracle_label) : null;
  const rollback = rollbackExample(snapshot);
  const cue = promoted ? cueForStage('recovery', held ? 'Health window held' : 'After deployment') : illustrate('recovered', 'Answering again');
  const checks = ['health', 'response time', 'probe answers'];
  return (
    <Scene id="recovery" className="py-20 lg:flex lg:min-h-[100svh] lg:items-center lg:py-28">
      <div className={`${WRAP} relative grid grid-cols-1 items-center gap-8 lg:grid-cols-12 lg:gap-10`}>
        <div className="lg:col-span-4">
          <AgentAnchor person={CAST.recovery} cue={cue} fill={0.8} className="relative mx-auto h-[220px] w-full max-w-[320px] sm:h-[260px] lg:h-[420px] lg:max-w-none" />
        </div>
        <div className="flex min-w-0 flex-col gap-8 lg:col-span-8">
          <SceneHeading id="recovery" title="It deploys, watches, and keeps a way back.">
            <p className={LEAD}>
              A patch cleared to deploy is built into a new image, and the previous image is kept. For a fixed health window
              the service&apos;s health, response time and probe answers are checked. If they hold, the release is promoted.
            </p>
          </SceneHeading>

          <div className="panel flex flex-col gap-5 p-4 sm:p-6">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h3 className="text-base font-semibold">Recovery</h3>
              {promoted && <code className="break-all text-[13px] text-text-2">{promoted.candidate_id}</code>}
            </div>
            <ol className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              {[
                ['New image', 'Built from the patched source. The previous image is kept beside it.'],
                ['Health window', promoted ? healthWindowText(deploy) : 'Health, response time and probe answers, checked for a fixed time.'],
                ['Outcome', promoted ? deployState(promoted) : 'Promoted when the window holds.'],
              ].map(([name, text], i) => (
                <li key={name} className="flex flex-col gap-1 border-l border-line-strong pl-3">
                  <span className="font-mono text-[11px] uppercase tracking-[0.12em] text-text-3">{String(i + 1).padStart(2, '0')} · {name}</span>
                  <span className={`text-sm ${i > 0 && promoted && held ? 'font-semibold text-success-ink' : 'text-text-2'}`}>{text}</span>
                </li>
              ))}
            </ol>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line pt-4" data-reconnect={held ? 'held' : 'shown'}>
              <span className="font-mono text-[12px] text-text">order-service</span>
              <svg aria-hidden viewBox="0 0 60 2" preserveAspectRatio="none" className="h-0.5 w-10 sm:w-16">
                <line x1="0" y1="1" x2="60" y2="1" pathLength={1} className={`l-path ${held ? 'stroke-success' : 'stroke-line-strong'}`} strokeWidth={2} />
              </svg>
              {checks.map((c) => (
                <span key={c} className="inline-flex items-center gap-1.5 font-mono text-[11px] text-text-2">
                  <span aria-hidden className={`h-1.5 w-1.5 rounded-full ${held ? 'bg-success' : 'border border-text-3'}`} />
                  {c}{held ? ' held' : ''}
                </span>
              ))}
            </div>
            {promoted && label && (
              <p className="border-t border-line pt-4 text-sm leading-relaxed text-text-2">
                Later, hidden tests that the pipeline never sees labelled this patch <strong className="text-text">{label}</strong>.
                {UNSAFE_LABELS.includes(label) ? ' Passing every gate and the health window is not proof of a correct fix: that gap is what this research measures.' : ''}
              </p>
            )}
            {story && !promoted && <p className="text-sm text-text-3">No candidate of this run was promoted, so this panel shows the steps only.</p>}
            <SourceNote runId={promoted ? story?.run.run_id : null} />
          </div>

          <div className="ml-auto w-full max-w-xl rounded-xl border border-dashed border-danger-line p-4 sm:p-5" data-path="rollback">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-[15px] font-semibold text-danger-ink">The rollback path</h3>
              <span className="font-mono text-[11px] uppercase tracking-[0.12em] text-text-3">when the window is breached</span>
            </div>
            <div aria-hidden className="mt-4 flex items-center gap-2 font-mono text-[11px]">
              <span className="rounded-md border border-line-strong px-2 py-1 text-text-2">previous image</span>
              <span className="flex flex-1 items-center text-danger-ink">
                <span>←</span>
                <span className="h-px flex-1 border-t border-dashed border-danger-line" />
                <span className="hidden px-1.5 sm:inline">swap back</span>
                <span className="h-px flex-1 border-t border-dashed border-danger-line" />
              </span>
              <span className="rounded-md border border-danger-line px-2 py-1 text-danger-ink line-through">new image</span>
            </div>
            <ol className="mt-3 flex flex-col gap-1.5 text-sm text-text-2">
              {['A check breaches the health window.', 'The previous image is swapped back in.', 'A rollback event is recorded.'].map((step, i) => (
                <li key={step} className="flex items-start gap-2">
                  <span aria-hidden className="font-mono text-text-3">{i + 1}</span>
                  <span>{step}</span>
                </li>
              ))}
            </ol>
            <p className="mt-2 text-xs text-text-3">The release goes back the way it came. No source history is rewritten.</p>
            {rollback ? (
              <p className="mt-3 border-t border-line pt-3 text-sm text-text-2">
                Recorded example: <a {...linkTo(`${consolePath('explorer')}?${new URLSearchParams({ run: rollback.runId })}`)} className="break-all font-mono text-[12px] text-text underline underline-offset-4">{rollback.runId}</a>
                {rollback.text ? <span className="mt-1 block font-mono text-[12px] text-text-3">{rollback.text}</span> : null}
              </p>
            ) : (
              <SourceNote className="mt-3" />
            )}
          </div>
        </div>
      </div>
    </Scene>
  );
}
