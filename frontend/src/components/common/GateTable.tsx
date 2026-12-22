import React from 'react';
import type { CandidateRecord } from '../../types/evidence';
import { GATES, fmtGateSeconds, gateFinding, semgrepPass } from '../../lib/evidence';
import { StatusBadge } from './StatusBadge';
import { WideTable } from './WideTable';

const GATE_INFO: Record<string, { short: string; objective: string; pass: string }> = {
  V0: { short: 'apply + compile', objective: 'Patch applies and Maven compiles', pass: 'Patch applied and compiled' },
  V1: { short: 'targeted test', objective: 'Visible target test for the fault', pass: 'Visible target test passed' },
  V2: { short: 'regression suite', objective: 'Full existing test suite', pass: 'All existing tests passed' },
  V3: { short: 'security', objective: 'Semgrep, compared with the unpatched code', pass: '' },                      // see semgrepPass
};

/** The edge of a gate's row: its recorded state, never a pass that was not recorded. The badge beside it says it in words. */
const EDGE: Record<string, string> = {
  pass: 'shadow-[inset_2px_0_0_var(--success)]',
  fail: 'shadow-[inset_2px_0_0_var(--danger)]',
  error: 'shadow-[inset_2px_0_0_var(--danger)]',
  timeout: 'shadow-[inset_2px_0_0_var(--warning)]',
};

/** The four gates of one candidate. What a gate found has a line of its own, so nothing is cut off; the recorded log opens below it. */
export const GateTable: React.FC<{ candidate: CandidateRecord | undefined; label: string }> = ({ candidate, label }) => (
  <WideTable label={label}>
    <table className="w-full border-collapse text-left text-sm">
      <thead className="border-b border-line bg-surface-2">
        <tr className="font-mono text-[11px] uppercase tracking-[0.12em] text-text-3">
          <th className="p-3 font-medium">Gate</th>
          <th className="px-0 py-3 font-medium sm:px-3">Checks</th>
          <th className="p-3 font-medium">Outcome</th>
          <th className="py-3 pr-3 text-right font-medium">Duration</th>
        </tr>
      </thead>
      {GATES.map((gate) => {
        const g = candidate?.gates?.[gate];
        const status = g?.status ?? 'unknown';
        const log = g?.log_tail?.trim() ?? '';
        const finding = g ? gateFinding(status, log, gate === 'V3' ? semgrepPass(log).text : GATE_INFO[gate].pass) : 'No gate record (unknown)';
        // Only the exact recorded value "pass" gets the pass edge (same rule as StatusBadge).
        const edge = g && typeof status === 'string' ? EDGE[status] ?? '' : '';
        return (
          <tbody key={gate} data-gate={gate} className="border-b border-line align-top last:border-b-0">
            <tr>
              <th scope="row" className={`px-3 pt-3 text-text ${edge}`}>
                <code className="font-mono text-[15px] font-bold">{gate}</code>
                <span className="mt-0.5 block font-mono text-[11px] font-normal uppercase sm:whitespace-nowrap tracking-[0.08em] text-text-3">{GATE_INFO[gate].short}</span>
              </th>
              <td className="pt-3 text-text-2 sm:px-3">{GATE_INFO[gate].objective}</td>
              <td className="px-3 pt-2"><StatusBadge status={status} /></td>
              <td className="whitespace-nowrap pr-3 pt-3 text-right font-mono text-[13px] tabular-nums text-text-2">{g ? fmtGateSeconds(status, g.seconds) : '–'}</td>
            </tr>
            <tr>
              <td className={edge} />
              <td colSpan={3} className="break-words pb-3 pr-3 pt-1 text-text [overflow-wrap:anywhere] sm:pl-3">
                {finding}
                {log && log !== finding && (
                  <details className="mt-1">
                    <summary className="inline-flex min-h-11 cursor-pointer items-center font-mono text-[12px] text-text-2 underline underline-offset-2 hover:text-text lg:min-h-0">Recorded log of {gate}</summary>
                    <pre role="region" tabIndex={0} aria-label={`Recorded log of ${gate}`}
                      className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap rounded-md border border-line bg-page p-3 font-mono text-xs leading-relaxed text-text-2">{log}</pre>
                  </details>
                )}
              </td>
            </tr>
          </tbody>
        );
      })}
    </table>
  </WideTable>
);
