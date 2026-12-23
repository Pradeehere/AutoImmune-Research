/**
 * Scene 6: the validation chamber. A tall section whose inside stays in place while the visitor scrolls through
 * it; each quarter of the scroll brings the next gate into focus, and the figure rings that gate's column. All four
 * gates and every recorded result are on screen at every step: the focus only points, it never hides anything.
 */
import { useCallback, useRef, useState } from 'react';
import { AgentAnchor, CAST, cueForStage, illustrate, type AgentPose } from '../../../components/agent';
import { GATES_EXPLAINED } from '../../../lib/stages';
import { Scene, SceneHeading, SourceNote, LEAD, WRAP } from './Scene';
import { POSE_MIN_WIDTH, ringAround } from './poses';
import { gateCell, type CellTone, type Story } from './story';

const TONE: Record<CellTone, string> = {
  success: 'border-success-line text-success-ink',
  danger: 'border-danger-line bg-danger-tint text-danger-ink',
  neutral: 'border-line text-text-3',
};

export function ValidationScene({ story }: { story: Story | null }) {
  const [focus, setFocus] = useState(0);
  const focusRef = useRef(0);
  const grid = useRef<HTMLDivElement>(null);
  const onStep = useCallback((step: number) => {
    focusRef.current = step;
    setFocus(step);
  }, []);
  // Ring the column of the gate in focus; the column is looked up each frame, so the pose itself never changes.
  const pose = useCallback<AgentPose>((box, rig) => {
    if (window.innerWidth < POSE_MIN_WIDTH) return;
    const i = focusRef.current;
    const head = grid.current?.querySelector<HTMLElement>(`[data-gate-col="${i}"]`)?.getBoundingClientRect();
    const cells = grid.current?.querySelectorAll<HTMLElement>(`[data-gate="${GATES_EXPLAINED[i].gate}"]`);
    const foot = cells && cells.length > 0 ? cells[cells.length - 1].getBoundingClientRect() : head;
    if (!head || !foot || head.height <= 0 || foot.bottom < 0 || head.top > window.innerHeight) return;
    const left = Math.min(head.left, foot.left);
    ringAround(rig, box, 0.8, 'l', new DOMRect(left, head.top, Math.max(head.right, foot.right) - left, foot.bottom - head.top), 4);
  }, []);
  const cands = story?.candidates ?? [];
  const gate = GATES_EXPLAINED[focus];
  const cue = story ? cueForStage('validation', `${gate.gate} · ${gate.name.toLowerCase()}`) : illustrate('validating', `${gate.gate} · ${gate.name.toLowerCase()}`);
  const rows = cands.length > 0 ? cands : null;
  return (
    <Scene id="validation" mode="sticky" steps={GATES_EXPLAINED.length} onStep={onStep} className="l-tall">
      <div className="l-sticky flex flex-col justify-center py-20 lg:py-10">
        <div className={`${WRAP} relative grid grid-cols-1 items-center gap-8 lg:grid-cols-12 lg:gap-10`}>
          <div className="flex min-w-0 flex-col gap-6 lg:col-span-9">
            <SceneHeading id="validation" title="Every candidate runs the same four gates.">
              <p className={LEAD}>
                Inside Docker, without network. A candidate stops at the first gate it fails, and a timeout or a tool error is
                never a pass.
              </p>
            </SceneHeading>

            <div ref={grid} className="relative">
              <div className="hidden grid-cols-[minmax(0,1.1fr)_repeat(4,minmax(0,1fr))] gap-2 lg:grid" aria-hidden>
                <span />
                {GATES_EXPLAINED.map((g, i) => (
                  <span key={g.gate} data-gate-col={i}
                    className={`l-gate-col relative flex flex-col gap-0.5 rounded-lg border px-2.5 py-2 ${i === focus ? 'border-line-strong bg-selected' : 'border-transparent'}`}>
                    <span className="font-mono text-[13px] font-semibold text-text">{g.gate}</span>
                    <span className="text-[12px] leading-snug text-text-2">{g.name}</span>
                    <span className="font-mono text-[10.5px] leading-snug text-text-3">{g.how}</span>
                  </span>
                ))}
              </div>
              <ol className="mt-2 flex flex-col gap-3 lg:gap-2">
                {(rows ?? [null, null, null]).map((c, row) => (
                  <li key={c ? c.candidate_id : row}
                    className="panel grid grid-cols-1 gap-2 p-3 sm:grid-cols-2 lg:grid-cols-[minmax(0,1.1fr)_repeat(4,minmax(0,1fr))] lg:items-center">
                    <code className="break-all text-[13px] font-semibold text-text sm:col-span-2 lg:col-span-1">{c ? c.candidate_id : `Candidate ${'ABC'[row]}`}</code>
                    {GATES_EXPLAINED.map((g, i) => {
                      const cell = c ? gateCell(c, g.gate) : null;
                      return (
                        <div key={g.gate} data-gate={g.gate} data-status={cell?.status ?? 'illustration'}
                          className={`flex min-w-0 items-center justify-between gap-2 rounded-md border px-2.5 py-1.5 lg:flex-col lg:items-start lg:gap-0 ${
                            cell ? TONE[cell.tone] : 'border-dashed border-line text-text-3'} ${i === focus ? 'lg:ring-1 lg:ring-line-strong' : ''}`}>
                          <span className="font-mono text-[11px] text-text-3 lg:sr-only">{g.gate} · {g.name}</span>
                          <span className="font-mono text-[12px] font-semibold">{cell ? cell.word : 'no result shown'}</span>
                          {cell && cell.time !== '–' && <span className="font-mono text-[11px] text-text-3">{cell.time}</span>}
                        </div>
                      );
                    })}
                  </li>
                ))}
              </ol>
              <SourceNote className="mt-3" runId={story?.run.run_id} />
            </div>
          </div>

          <div className="order-first flex flex-col gap-4 lg:order-none lg:col-span-3">
            <AgentAnchor person={CAST.validation} cue={cue} fill={0.8} pose={pose}
              className="relative mx-auto h-[200px] w-full max-w-[300px] sm:h-[240px] lg:h-[300px] lg:max-w-none" />
            <div className="hidden flex-col gap-1 border-l border-line-strong pl-4 lg:flex">
              <p className="eyebrow">In focus · {gate.gate}</p>
              <p className="text-sm font-medium text-text">{gate.name}</p>
              <p className="text-sm text-text-2">Stops: {gate.stops.toLowerCase()}.</p>
            </div>
          </div>
        </div>
      </div>
    </Scene>
  );
}
