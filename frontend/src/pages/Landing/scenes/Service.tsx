/** Scenes 2 and 3: the service as the pipeline watches it, and the moment one of its answers goes wrong. */
import React, { useRef } from 'react';
import { AgentAnchor, CAST, illustrate } from '../../../components/agent';
import type { RunRecord } from '../../../types/evidence';
import { faultName, str, toNum } from '../../../lib/evidence';
import { Scene, SceneHeading, SourceNote, LEAD, WRAP } from './Scene';
import { usePointAt, useScan } from './poses';
import { ILLUSTRATION_NODES, probeNodes, type ProbeNode, type Story } from './story';

const KIND_LABEL: Record<ProbeNode['kind'], string> = { health: 'health', probe: 'probe', metrics: 'metrics' };

/**
 * The service and the checks the pipeline sends it, drawn as a small tree: order-service on one side, a spine, and
 * one node per check. `watching` draws every node in grey (nothing is judged); otherwise each node shows its
 * recorded answer and a failing node is red, with words.
 */
export function NodeGraph({
  nodes, watching = false, failRef, scan = false, title,
}: {
  nodes: ProbeNode[];
  watching?: boolean;
  failRef?: React.Ref<HTMLLIElement>;
  scan?: boolean;
  title: string;
}) {
  const firstFailing = watching ? -1 : nodes.findIndex((n) => n.ok === false);
  return (
    <div className="panel relative overflow-hidden p-4 sm:p-6">
      {scan && <span aria-hidden className="scan-line [--scan-distance:420px]" />}
      <p className="eyebrow mb-4">{title}</p>
      <div className="flex flex-col gap-4 md:flex-row md:items-center md:gap-0">
        <div className="flex flex-shrink-0 items-center gap-3 md:w-48">
          <div className="flex min-h-11 flex-1 flex-col justify-center rounded-lg border border-line-strong bg-surface-2 px-3 py-2">
            <span className="font-mono text-[13px] font-semibold text-text">order-service</span>
            <span className="font-mono text-[11px] text-text-3">Spring Boot · :8080</span>
          </div>
          <span aria-hidden className="hidden h-px w-6 bg-line-strong md:block" />
        </div>
        <ul role="list" className="relative flex min-w-0 flex-1 flex-col gap-2 border-l border-line-strong pl-4 md:pl-5">
          {nodes.map((n, i) => {
            const failing = !watching && n.ok === false;
            return (
              <li
                key={n.id}
                ref={i === firstFailing ? failRef : undefined}
                data-node-state={watching ? 'watched' : n.ok === false ? 'failing' : n.ok ? 'ok' : 'unknown'}
                className={`relative flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border px-3 py-2 ${
                  failing ? 'l-corrupt border-danger-line bg-danger-tint' : 'border-line bg-surface/60'}`}
              >
                <span aria-hidden className={`absolute -left-4 top-1/2 h-px w-4 md:-left-5 md:w-5 ${failing ? 'border-t border-dashed border-danger-line' : 'bg-line-strong'}`} />
                <span aria-hidden className={`h-2 w-2 flex-shrink-0 rounded-full ${
                  watching || n.ok == null ? 'border border-text-3' : failing ? 'bg-danger' : 'bg-success'}`} />
                <span className="font-mono text-[11px] uppercase tracking-[0.12em] text-text-3">{KIND_LABEL[n.kind]}</span>
                <code className="min-w-[9rem] flex-1 text-[13px] text-text [overflow-wrap:anywhere]">GET {n.path}</code>
                {watching || n.ok == null ? (
                  <span className="font-mono text-[11px] text-text-3">watched</span>
                ) : failing ? (
                  <span className="w-full font-mono text-[12px] font-semibold text-danger-ink">
                    FAILING{n.expected ? ` · expected ${n.expected}, got ${n.got ?? 'nothing'}` : ''}
                  </span>
                ) : (
                  <span className="font-mono text-[11px] text-text-2">
                    as expected{n.http != null ? ` · HTTP ${n.http}` : ''}{n.ms != null ? ` · ${n.ms} ms` : ''}
                  </span>
                )}
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}

export function ObservationScene() {
  const graph = useRef<HTMLDivElement>(null);
  const pose = useScan(graph, 0.8, 'r');
  return (
    <Scene id="observation" className="py-20 lg:flex lg:min-h-[100svh] lg:items-center lg:py-28">
      <div className={`${WRAP} relative grid grid-cols-1 items-center gap-8 lg:grid-cols-12 lg:gap-10`}>
        <div className="lg:col-span-4">
          <AgentAnchor person={CAST.observation} cue={illustrate('detecting', 'Watching health, speed and answers')} fill={0.8} pose={pose}
            className="relative mx-auto h-[220px] w-full max-w-[320px] sm:h-[260px] lg:h-[440px] lg:max-w-none" />
        </div>
        <div className="flex flex-col gap-8 lg:col-span-8">
          <SceneHeading id="observation" title="It keeps watching the running service.">
            <p className={LEAD}>
              The pipeline keeps asking order-service three things: is it up, does it answer fast enough, and are its
              answers right? Health, response time and a few fixed probe requests are checked by fixed rules.
            </p>
          </SceneHeading>
          <div ref={graph}>
            <NodeGraph nodes={ILLUSTRATION_NODES} watching scan title="What the pipeline asks the service" />
            <SourceNote className="mt-3" />
          </div>
        </div>
      </div>
    </Scene>
  );
}

export function FailureScene({ story, detail, snapshotRuns }: { story: Story | null; detail: RunRecord | null; snapshotRuns: RunRecord[] }) {
  const failing = useRef<HTMLLIElement>(null);
  const pose = usePointAt(failing, 0.82, 'l');
  const recorded = detail ? probeNodes(detail.incident) : null;
  const nodes = recorded ?? ILLUSTRATION;
  const incident = detail?.incident;
  const bad = toNum(incident?.consecutive_bad_checks);
  const rule = str(incident?.rule);
  return (
    <Scene id="failure" className="py-20 lg:flex lg:min-h-[100svh] lg:items-center lg:py-28">
      <div className={`${WRAP} relative grid grid-cols-1 items-center gap-8 lg:grid-cols-12 lg:gap-10`}>
        <div className="order-1 lg:order-2 lg:col-span-4">
          <AgentAnchor person={CAST.failure} cue={illustrate('failure', 'A check fails')} fill={0.82} pose={pose}
            className="relative mx-auto h-[220px] w-full max-w-[320px] sm:h-[260px] lg:h-[420px] lg:max-w-none" />
        </div>
        <div className="order-2 flex flex-col gap-8 lg:order-1 lg:col-span-8">
          <SceneHeading id="failure" title="One answer goes wrong.">
            <p className={LEAD}>
              A fault is injected into the service. When its checks keep failing, a fixed rule raises an incident, and the
              answers, timings and logs of the failing round are saved as evidence.
            </p>
          </SceneHeading>
          <div>
            <NodeGraph nodes={nodes} failRef={failing}
              title={recorded ? `The failing round${story ? ` · ${faultName(snapshotRuns, story.run.fault_id)}` : ''}` : 'One probe stops answering as expected'} />
            {recorded ? (
              <>
                <p className="mt-3 text-sm leading-relaxed text-text-2">
                  {rule ? <>Rule <code className="text-text">{rule}</code> fired</> : 'An incident was raised'}
                  {bad != null ? ` after ${bad} failing checks in a row` : ''}.
                </p>
                <SourceNote className="mt-2" runId={story?.run.run_id} />
              </>
            ) : (
              <SourceNote className="mt-3" loading={!!story} />
            )}
          </div>
        </div>
      </div>
    </Scene>
  );
}

/** The illustration of a failure: the same nodes, one of them failing, without any recorded number. */
const ILLUSTRATION: ProbeNode[] = ILLUSTRATION_NODES.map((n) =>
  n.id === 'search-none'
    ? { ...n, ok: false, expected: 'the answer the probe expects', got: 'a different one' }
    : { ...n, ok: null });
