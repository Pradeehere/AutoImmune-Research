import React from 'react';
import type { CandidateRecord } from '../../types/evidence';
import { GATES, fmtGateSeconds, gateFinding, semgrepPass } from '../../lib/evidence';
import { StatusBadge } from './StatusBadge';
import { WideTable } from './WideTable';

const GATE_INFO: Record<string, { objective: string; pass: string }> = {
  V0: { objective: 'Patch applies and Maven compiles', pass: 'Patch applied and compiled' },
  V1: { objective: 'Visible target test for the fault', pass: 'Visible target test passed' },
  V2: { objective: 'Full existing test suite', pass: 'All existing tests passed' },
  V3: { objective: 'Semgrep, compared with the unpatched code', pass: '' },                      // see semgrepPass
};

/** The four gates of one candidate. What a gate found has a line of its own, so nothing is cut off; the recorded log opens below it. */
export const GateTable: React.FC<{ candidate: CandidateRecord | undefined; label: string }> = ({ candidate, label }) => (
  <WideTable label={label}>
    <table className="w-full border-collapse text-left text-sm">
      <thead className="border-b border-line bg-surface-2 text-text-3">
        <tr>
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
        return (
          <tbody key={gate} data-gate={gate} className="border-b border-line align-top last:border-b-0">
            <tr>
              <th scope="row" className="px-3 pt-3 font-bold text-text"><code>{gate}</code></th>
              <td className="pt-3 text-text-2 sm:px-3">{GATE_INFO[gate].objective}</td>
              <td className="px-3 pt-2"><StatusBadge status={status} /></td>
              <td className="whitespace-nowrap pr-3 pt-3 text-right tabular-nums text-text-2">{g ? fmtGateSeconds(status, g.seconds) : '–'}</td>
            </tr>
            <tr>
              <td />
              <td colSpan={3} className="break-words pb-3 pr-3 pt-1 text-text [overflow-wrap:anywhere] sm:pl-3">
                {finding}
                {log && log !== finding && (
                  <details className="mt-1">
                    <summary className="inline-flex min-h-11 cursor-pointer items-center text-lead-ink underline underline-offset-2 lg:min-h-0">Recorded log of {gate}</summary>
                    <pre role="region" tabIndex={0} aria-label={`Recorded log of ${gate}`}
                      className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap rounded border border-line bg-surface p-3 text-xs leading-relaxed text-text-2">{log}</pre>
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
