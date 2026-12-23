/**
 * Scene 9, enter the system: what the research console holds, from the snapshot's own metadata, and the way into
 * both consoles. Every number is read from the snapshot (unknown where it is missing); the only controls are the two
 * real ways in.
 */
import { ArrowRight } from 'lucide-react';
import { AgentAnchor, CAST, illustrate } from '../../../components/agent';
import type { EvidenceSnapshot } from '../../../types/evidence';
import { COHORT_NAME, analyseCheck, faultCatalog, fmtNum, meta, str, toNum, unitCounts } from '../../../lib/evidence';
import { linkTo } from '../../../lib/router';
import { Scene, SceneHeading, LEAD, WRAP } from './Scene';
import { EvidencePending, type EnterConsole } from '../research';

const CUE = illustrate('quiet', 'The consoles show the real records');

export function ConsolesScene({ snapshot, snapshotError, onRetry, onEnterConsole }: {
  snapshot: EvidenceSnapshot | null;
  snapshotError?: string;
  onRetry?: () => void;
  onEnterConsole: EnterConsole;
}) {
  return (
    <Scene id="consoles" className="py-20 lg:py-28">
      <div className={`${WRAP} relative flex flex-col gap-10`}>
        <div className="grid grid-cols-1 items-center gap-6 lg:grid-cols-12">
          <SceneHeading id="consoles" title="Enter the system." className="lg:col-span-8">
            <p className={LEAD}>
              Everything above followed one recorded repair. The research console holds every published run, and the
              operations console is the live side.
            </p>
          </SceneHeading>
          <div className="order-first lg:order-none lg:col-span-4">
            <AgentAnchor person={CAST.consoles} cue={CUE} fill={0.82} className="relative mx-auto h-[180px] w-full max-w-[260px] sm:h-[220px] lg:h-[260px]" />
          </div>
        </div>

        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <div className="panel flex flex-col gap-5 p-4 sm:p-6 lg:col-span-7">
            <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line pb-3">
              <h3 className="text-xl font-semibold">Research Console</h3>
              <span className="font-mono text-[11px] uppercase tracking-[0.12em] text-text-3">read-only · no account</span>
            </div>
            <p className="text-base leading-relaxed text-text-2">
              A read-only view of published runs: every incident, diagnosis, patch, gate result and decision. It needs no
              account and nothing else running.
            </p>
            {snapshot ? <ConsolePreview snapshot={snapshot} /> : <EvidencePending error={snapshotError} onRetry={onRetry} />}
            <button type="button" onClick={() => onEnterConsole('overview')}
              className="flex min-h-11 items-center gap-2 self-start rounded-lg bg-action px-4 font-semibold text-on-action hover:bg-action-hover">
              Open the Research Console <ArrowRight size={16} aria-hidden="true" />
            </button>
          </div>
          <div className="panel flex flex-col gap-5 p-4 sm:p-6 lg:col-span-5">
            <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line pb-3">
              <h3 className="text-xl font-semibold">Operations Console</h3>
              <span className="font-mono text-[11px] uppercase tracking-[0.12em] text-text-3">live · sign-in</span>
            </div>
            <p className="text-base leading-relaxed text-text-2">
              The live side: submit a patch, follow its validation, approve or reject a release and watch it deploy. It needs
              the platform services running and an operator token from whoever runs them.
            </p>
            <ul role="list" className="flex flex-col gap-2 border-l border-line-strong pl-4 text-sm text-text-2">
              <li>Validation jobs, gate by gate, as the workers report them</li>
              <li>Releases waiting for a reviewer; the requester cannot approve their own</li>
              <li>Releases as they deploy, and are promoted or rolled back</li>
            </ul>
            <a {...linkTo('/operations')} className="mt-auto flex min-h-11 items-center gap-2 self-start rounded-lg border border-line-strong px-4 font-semibold text-text hover:bg-surface-2">
              Sign in to the Operations Console <ArrowRight size={16} aria-hidden="true" />
            </a>
          </div>
        </div>
      </div>
    </Scene>
  );
}

/** What the published snapshot holds, as numbers from its metadata. Nothing here is a control. */
function ConsolePreview({ snapshot }: { snapshot: EvidenceSnapshot }) {
  const m = meta(snapshot);
  const units = unitCounts(snapshot);
  const faults = faultCatalog(snapshot);
  const exported = str(m.exported_at);
  const check = analyseCheck(m).status;
  const rows: Array<[string, string]> = [
    ['Runs recorded', fmtNum(toNum(m.total_runs_recorded))],
    ['Evidence rows', fmtNum(toNum(m.total_evidence_rows))],
    ['Faults studied', String(faults.length)],
    [`${COHORT_NAME.llm} patches`, fmtNum(units.llm)],
    [`${COHORT_NAME.scripted} patches`, fmtNum(units.scripted)],
    ['analyse.py --check', check],
  ];
  return (
    <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface-2 p-4" data-preview="research-console">
      <p className="font-mono text-[11px] uppercase tracking-[0.12em] text-text-3">
        In the published snapshot{exported ? ` of ${exported.slice(0, 10)}` : ''}
      </p>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3">
        {rows.map(([label, value]) => (
          <div key={label} className="min-w-0">
            <dt className="text-xs text-text-3">{label}</dt>
            <dd className="mt-0.5 break-words font-mono text-lg font-semibold tabular-nums text-text">{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
