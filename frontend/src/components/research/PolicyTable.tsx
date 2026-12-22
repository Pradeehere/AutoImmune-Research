import React from 'react';
import type { EvidenceSnapshot } from '../../types/evidence';
import { COHORT_NAME, COHORT_ORDER, fmtNum, policyKofN, rows, str, unitCounts } from '../../lib/evidence';
import { WideTable } from '../common/WideTable';

/** What each deployment policy B0-B3 would have sent to a person and let through unsafe, per cohort (analyse.py policies). */
export const PolicyTable: React.FC<{ snapshot: EvidenceSnapshot }> = ({ snapshot }) => {
  const described = (p: string) => str((rows(snapshot, 'policies') ?? []).find((r) => r.policy === p)?.description) ?? 'description not recorded';
  return (
    <div className="overflow-hidden rounded-lg border border-line bg-surface">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-surface-2 p-3 text-sm">
        <span className="font-mono text-[12px] font-semibold uppercase tracking-[0.1em] text-text">Deployment policies B0–B3</span>
        <span className="text-text-3">{fmtNum(unitCounts(snapshot).total)} research units; cohorts reported separately (analyse.py policies)</span>
      </div>
      <WideTable label="Policy comparison" framed={false}>
        <table className="w-full sm:min-w-[640px] border-collapse text-left text-sm">
          <thead className="border-b border-line bg-surface-2 font-mono text-[11px] uppercase tracking-[0.1em] text-text-3">
            <tr>
              <th className="p-2 font-medium sm:p-3">Policy</th>
              <th className="hidden p-3 font-medium sm:table-cell">Deployment Rule</th>
              <th className="p-2 font-medium sm:p-3">Human Review Rate (HIR)</th>
              <th className="p-2 font-medium sm:p-3">Unsafe Escape Rate</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {['B0', 'B1', 'B2', 'B3'].map((p) => (
              <tr key={p} className={`align-top hover:bg-page ${p === 'B3' ? 'bg-lead-tint/15' : ''}`}>
                <th scope="row" className={`p-2 font-bold sm:p-3 ${p === 'B3' ? 'text-lead-ink' : 'text-text'}`}>
                  <code>{p}</code>
                  <span className="block font-normal text-text-2 sm:hidden">{described(p)}</span>
                </th>
                <td className="hidden p-3 text-text sm:table-cell">{described(p)}</td>
                {(['hir_escalated', 'unsafe_escape'] as const).map((metric) => (
                  <td key={metric} className="p-2 tabular-nums text-text sm:p-3">
                    {COHORT_ORDER.map((c) => (
                      <span key={c} className="block">
                        <span className="text-text-3">{COHORT_NAME[c]}: </span>
                        <span className="font-mono text-[13px] font-semibold">{policyKofN(snapshot, c, p, metric)}</span>
                      </span>
                    ))}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </WideTable>
    </div>
  );
};
