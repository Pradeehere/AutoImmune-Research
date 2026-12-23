/** Scenes 4 and 5: the two steps where a model may be used. Diagnosis, then the candidate patches. */
import React, { useRef } from 'react';
import { AgentAnchor, CAST, cueForStage, illustrate } from '../../../components/agent';
import type { CandidateRecord, RunRecord } from '../../../types/evidence';
import { arr, candidateOrigin, isObj, str, toNum } from '../../../lib/evidence';
import { parseDiff } from '../../../lib/diff';
import { ACTOR_LABEL } from '../../../lib/stages';
import { useReveal } from '../../../lib/motion';
import { Scene, SceneHeading, SourceNote, LEAD, WRAP } from './Scene';
import { usePointAt, useRing } from './poses';
import { detailCandidate, fileName, stackExcerpt, type Story } from './story';

/** How the recorded run diagnosed, in words, from its diag_mode. */
function diagnosedBy(run: RunRecord): { by: 'rules' | 'model' | null; text: string } {
  const mode = str(run.diag_mode);
  const model = str(run.model);
  if (mode === 'rule') return { by: 'rules', text: 'This run diagnosed with the fixed rule: no model was used.' };
  if (mode === 'live') return { by: 'model', text: `This run called a model for its diagnosis${model ? ` (${model})` : ''}.` };
  if (mode === 'replay') return { by: 'model', text: `This run replayed a model's saved diagnosis${model ? ` (${model})` : ''}; no model was called.` };
  return { by: null, text: 'This run does not record how it diagnosed.' };
}

export function DiagnosisScene({ story, detail, failed = false }: { story: Story | null; detail: RunRecord | null; failed?: boolean }) {
  const evidence = useRef<HTMLDivElement>(null);
  const pose = useRing(evidence, 0.8, 'r');
  const run = story?.run ?? null;
  const how = run ? diagnosedBy(run) : null;
  const incident = detail && isObj(detail.incident) ? detail.incident : null;
  const causes = detail && isObj(detail.diagnosis) ? (arr<Record<string, unknown>>(detail.diagnosis.causes) ?? []).filter(isObj).slice(0, 2) : [];
  const stack = stackExcerpt(str(incident?.stack_trace));
  const lines = (arr<string>(incident?.evidence) ?? []).filter((l) => typeof l === 'string').slice(0, 2);
  const cue = run ? cueForStage('diagnosis', how?.by === 'rules' ? 'Fixed rule ranks the suspect file' : 'Suspect files ranked') : illustrate('diagnosing', 'Ranking suspect files');
  return (
    <Scene id="diagnosis" className="py-20 lg:py-28">
      <div className={`${WRAP} relative grid grid-cols-1 gap-8 lg:grid-cols-12 lg:gap-10`}>
        <div className="lg:col-span-3 lg:pt-24">
          <AgentAnchor person={CAST.diagnosis} cue={cue} fill={0.8} pose={pose}
            className="relative mx-auto h-[200px] w-full max-w-[300px] sm:h-[240px] lg:h-[360px] lg:max-w-none" />
        </div>
        <div className="flex flex-col gap-8 lg:col-span-9">
          <SceneHeading id="diagnosis" title="It works out where the cause is.">
            <p className={LEAD}>
              The saved evidence goes to diagnosis, which ranks the source files most likely to hold the fault. This is one of
              only two steps where a model may be used; every other step is fixed rules.
            </p>
          </SceneHeading>

          <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
            <div ref={evidence} className="panel flex min-w-0 flex-col gap-4 p-4 sm:p-5">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h3 className="text-base font-semibold">Incident evidence</h3>
                <span className="font-mono text-[11px] uppercase tracking-[0.12em] text-text-3">{ACTOR_LABEL.rules}</span>
              </div>
              {incident ? (
                <>
                  <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1.5 font-mono text-[12px]">
                    <dt className="text-text-3">request</dt><dd className="break-all text-text">GET {str(incident.endpoint) ?? 'not recorded'}</dd>
                    <dt className="text-text-3">expected</dt><dd className="break-all text-text">{incident.expected == null ? 'not recorded' : String(incident.expected)}</dd>
                    <dt className="text-text-3">response</dt>
                    <dd className="break-all font-semibold text-danger-ink">
                      {toNum(incident.status) != null ? `HTTP ${toNum(incident.status)} ` : ''}{clip(incident.actual == null ? null : String(incident.actual), 120) ?? ''}
                    </dd>
                  </dl>
                  {lines.length > 0 && (
                    <div className="flex flex-col gap-1">
                      <p className="eyebrow">Log lines</p>
                      <pre className="whitespace-pre-wrap break-all rounded-md border border-line bg-surface-2 p-2.5 font-mono text-[11.5px] leading-relaxed text-text-2">{lines.map((l) => clip(l, 220)).join('\n')}</pre>
                    </div>
                  )}
                  <div className="flex flex-col gap-1">
                    <p className="eyebrow">Stack trace</p>
                    {stack.length > 0 ? (
                      <pre className="whitespace-pre-wrap break-all rounded-md border border-line bg-surface-2 p-2.5 font-mono text-[11.5px] leading-relaxed text-text-2">{stack.join('\n')}</pre>
                    ) : (
                      <p className="text-sm text-text-3">None recorded for this incident.</p>
                    )}
                  </div>
                  <SourceNote runId={run?.run_id} />
                </>
              ) : (
                <>
                  <div aria-hidden className="flex flex-col gap-2">
                    {[88, 64, 92, 48, 76].map((w, i) => <span key={i} className="h-2.5 rounded bg-surface-2" style={{ width: `${w}%` }} />)}
                  </div>
                  <p className="text-sm text-text-3">
                    {run ? (failed ? 'The incident record of this run could not be loaded.' : 'The incident record of this run loads as you scroll.') : 'Request, response, log lines and stack trace of the failing check.'}
                  </p>
                  <SourceNote loading={!!run && !failed} />
                </>
              )}
            </div>

            <div className="flex min-w-0 flex-col gap-4">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-1 2xl:grid-cols-2">
                <ModeCard used={how?.by === 'rules'} title="Rule-based diagnosis" actor={ACTOR_LABEL.rules}>
                  Takes the top frame of the service&apos;s own code in the stack trace. Without a stack trace it uses the file
                  named in the fault definition, and the record says so.
                </ModeCard>
                <ModeCard used={how?.by === 'model'} title="Model-assisted diagnosis" actor={ACTOR_LABEL.model}>
                  A language model ranks the likely files from the same evidence. In a replayed run its saved answer is reused and
                  no model is called.
                </ModeCard>
              </div>
              <div className="panel-quiet flex flex-col gap-3 p-4 sm:p-5">
                <p className="text-sm font-medium text-text">{how?.text ?? 'Each run records which of the two it used.'}</p>
                {causes.length > 0 && (
                  <ol className="flex flex-col gap-2">
                    {causes.map((c, i) => (
                      <li key={i} className="flex min-w-0 gap-3 text-sm">
                        <span className="font-mono text-text-3">#{toNum(c.rank) ?? i + 1}</span>
                        <span className="min-w-0">
                          <code className="break-all text-text">{fileName(str(c.file) ?? 'file not recorded')}{toNum(c.line) != null ? `:${toNum(c.line)}` : ''}</code>
                          {str(c.reason) && <span className="mt-0.5 block text-text-2">{clip(str(c.reason), 180)}</span>}
                        </span>
                      </li>
                    ))}
                  </ol>
                )}
                {causes.length > 0 && <p className="text-xs text-text-3">The ranked answer, as the run recorded it.</p>}
              </div>
            </div>
          </div>
        </div>
      </div>
    </Scene>
  );
}

function ModeCard({ used, title, actor, children }: { used: boolean; title: string; actor: string; children: React.ReactNode }) {
  return (
    <div className={`flex flex-col gap-2 rounded-xl border p-4 ${used ? 'border-line-strong bg-selected' : 'border-line bg-surface/60'}`} data-used={used || undefined}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-[15px] font-semibold">{title}</h3>
        {used && <span className="chip">used by this run</span>}
      </div>
      <p className="font-mono text-[11px] uppercase tracking-[0.12em] text-text-3">{actor}</p>
      <p className="text-sm leading-relaxed text-text-2">{children}</p>
    </div>
  );
}

const clip = (s: string | null, n: number) => (s == null ? null : s.length > n ? `${s.slice(0, n - 1)}…` : s);

/** How the patches of the run were written, in words. */
function draftedBy(run: RunRecord): string {
  const mode = str(run.patch_mode);
  const model = str(run.model);
  if (mode === 'live') return `Drafted by a model during this run${model ? ` (${model})` : ''}.`;
  if (mode === 'replay') return `A model's saved drafts, replayed${model ? ` (${model})` : ''}; no model was called during this run.`;
  if (mode === 'scripted') return 'Prepared patches, not written by a model.';
  return 'How these patches were written is not recorded.';
}

export function PatchesScene({ story, detail, failed = false }: { story: Story | null; detail: RunRecord | null; failed?: boolean }) {
  // The figure stands above the last of the three panels; its left hand draws a line to the middle one (a line to
  // the last would run through the caption under the figure).
  const middle = useRef<HTMLElement>(null);
  const pose = usePointAt(middle, 0.84, 'l');
  const panels = useReveal<HTMLDivElement>();
  const cands = story?.candidates ?? [];
  const run = story?.run ?? null;
  const cue = run ? cueForStage('candidate_generation', `${cands.length} candidate${cands.length === 1 ? '' : 's'} drafted`) : illustrate('drafting', 'Drafting candidate patches');
  const slots: Array<CandidateRecord | null> = cands.length > 0 ? cands : [null, null, null];
  return (
    <Scene id="patches" className="py-20 lg:py-28">
      <div className={`${WRAP} relative flex flex-col gap-8`}>
        <div className="grid grid-cols-1 items-end gap-6 lg:grid-cols-12">
          <SceneHeading id="patches" title="It drafts candidate repairs." className="lg:col-span-7">
            <p className={LEAD}>
              Patch drafting is the other step where a model may be used. Several candidates are drafted for the diagnosed
              file, and none of them is trusted yet.
            </p>
            {run && <p className="text-sm text-text-2">{draftedBy(run)}</p>}
          </SceneHeading>
          <div className="order-first lg:order-none lg:col-span-5">
            <AgentAnchor person={CAST.patches} cue={cue} fill={0.84} pose={pose} className="relative mx-auto h-[200px] w-full max-w-[300px] sm:h-[240px] lg:h-[300px]" />
          </div>
        </div>
        <div ref={panels} className="grid grid-cols-1 gap-4 md:grid-cols-3">
          {slots.map((c, i) => (
            <CandidatePanel key={c ? c.candidate_id : i} index={i} cand={c} full={c ? detailCandidate(detail, c) : null} failed={failed}
              panelRef={i === 1 ? middle : undefined} />
          ))}
        </div>
        <SourceNote runId={run?.run_id} />
      </div>
    </Scene>
  );
}

const LETTERS = ['A', 'B', 'C'];

function CandidatePanel({ index, cand, full, failed, panelRef }: {
  index: number;
  failed: boolean;
  cand: CandidateRecord | null;
  full: CandidateRecord | null;
  panelRef?: React.Ref<HTMLElement>;
}) {
  const diff = full ? str(full.diff_snippet) : null;
  const lines = diff ? parseDiff(diff).flatMap((f) => f.hunks.flatMap((h) => h.lines)).filter((l) => l.kind !== 'context' || l.text.trim()).slice(0, 14) : [];
  const files = cand ? (arr<string>(cand.files_touched) ?? []).filter((f) => typeof f === 'string') : [];
  return (
    <article ref={panelRef} className="panel flex min-w-0 flex-col overflow-hidden" aria-label={cand ? `Candidate ${cand.candidate_id}` : `Illustrated candidate ${LETTERS[index]}`}>
      <header className="flex flex-col gap-1 border-b border-line px-4 py-3">
        <div className="flex items-center justify-between gap-2">
          <code className="min-w-0 break-all text-[13px] font-semibold text-text">{cand ? cand.candidate_id : `Candidate ${LETTERS[index]}`}</code>
          {cand && toNum(cand.diff_lines) != null && <span className="font-mono text-[11px] text-text-3">{toNum(cand.diff_lines)} diff lines</span>}
        </div>
        {cand && <p className="text-xs text-text-3">{candidateOrigin(cand)}</p>}
        {files.length > 0 && <p className="break-all font-mono text-[11px] text-text-2">{files.map(fileName).join(', ')}</p>}
      </header>
      <div className="relative min-h-[180px] flex-1 px-4 py-3">
        {lines.length > 0 ? (
          <pre className="l-stream overflow-hidden font-mono text-[11.5px] leading-[1.6]">
            {lines.map((l, i) => (
              <span key={i} style={{ '--i': i } as React.CSSProperties} title={l.text}
                className={`block overflow-hidden text-ellipsis whitespace-pre ${l.kind === 'add' ? 'text-success-ink' : l.kind === 'del' ? 'text-danger-ink' : 'text-text-3'}`}>
                {l.kind === 'add' ? '+ ' : l.kind === 'del' ? '- ' : '  '}{l.text}
              </span>
            ))}
          </pre>
        ) : (
          <div className="flex flex-col gap-2">
            <div aria-hidden className="l-stream flex flex-col gap-2">
              {[70, 52, 84, 40, 66, 58].map((w, i) => (
                <span key={i} style={{ '--i': i, width: `${w}%` } as React.CSSProperties} className="block h-2.5 rounded bg-surface-2" />
              ))}
            </div>
            <p className="mt-2 text-xs text-text-3">
              {cand ? (full ? 'No diff is recorded for this candidate.' : failed ? 'The recorded diff could not be loaded.' : 'The recorded diff loads as you scroll.') : 'A candidate patch: a few changed lines in the diagnosed file.'}
            </p>
          </div>
        )}
      </div>
    </article>
  );
}
