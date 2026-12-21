import React from 'react';
import type { EvidenceSnapshot } from '../../types/evidence';
import { COHORT_NAME, COHORT_ORDER, fmtNum, policyKofN, rows, str, unitCounts } from '../../lib/evidence';

/** What each deployment policy B0-B3 would have sent to a person and let through unsafe, per cohort (analyse.py policies). */
export const PolicyTable: React.FC<{ snapshot: EvidenceSnapshot }> = ({ snapshot }) => {
  const described = (p: string) => str((rows(snapshot, 'policies') ?? []).find((r) => r.policy === p)?.description) ?? 'description not recorded';
  return (
    <div className="overflow-hidden rounded border border-line bg-surface">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-surface-2 p-3 text-sm">
        <span className="font-semibold text-text">Deployment policies B0–B3</span>
        <span className="text-text-3">{fmtNum(unitCounts(snapshot).total)} research units; cohorts reported separately (analyse.py policies)</span>
      </div>
      <div className="overflow-x-auto" role="region" aria-label="Policy comparison" tabIndex={0}>
        <table className="w-full min-w-[640px] border-collapse text-left text-sm">
          <thead className="border-b border-line bg-surface-2 text-text-3">
            <tr>
              <th className="p-3 font-medium">Policy</th>
              <th className="p-3 font-medium">Deployment Rule</th>
              <th className="p-3 font-medium">Human Review Rate (HIR)</th>
              <th className="p-3 font-medium">Unsafe Escape Rate</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {['B0', 'B1', 'B2', 'B3'].map((p) => (
              <tr key={p} className={`align-top hover:bg-page ${p === 'B3' ? 'bg-lead-tint/15' : ''}`}>
                <th scope="row" className={`p-3 font-bold ${p === 'B3' ? 'text-lead-ink' : 'text-text'}`}><code>{p}</code></th>
                <td className="p-3 text-text">{described(p)}</td>
                {(['hir_escalated', 'unsafe_escape'] as const).map((metric) => (
                  <td key={metric} className="p-3 tabular-nums text-text">
                    {COHORT_ORDER.map((c) => (
                      <span key={c} className="block">
                        <span className="text-text-3">{COHORT_NAME[c]}: </span>
                        <span className="font-semibold">{policyKofN(snapshot, c, p, metric)}</span>
                      </span>
                    ))}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
