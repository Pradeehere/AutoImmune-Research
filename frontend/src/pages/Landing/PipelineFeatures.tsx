import React from 'react';
import { Hammer, ListChecks, ScanSearch, ShieldCheck, Target } from 'lucide-react';
import InkOrbitFeatures from '../../components/ui/ink-orbit-features';
import { EvidenceSnapshot } from '../../types/evidence';
import { cohortUnits, evidenceRunCount, faultCatalog, firstStops, fmtNum, funnel, meta, toNum } from '../../lib/evidence';

// The component's palette mapped onto the app's theme tokens, so it follows the
// site's light/dark toggle rather than its own prefers-color-scheme check.
// Inline custom properties override both of its built-in themes.
const TOKEN_STYLE = {
  '--ib-page': 'var(--surface-2)',
  '--ib-hatch': 'color-mix(in srgb, var(--text) 6%, transparent)',
  '--ib-paper': 'var(--page)',
  '--ib-card': 'var(--surface)',
  '--ib-raise': 'var(--page)',
  '--ib-ink': 'var(--text)',
  '--ib-soft': 'var(--text-2)',
  '--ib-muted': 'var(--text-3)',
  '--ib-faint': 'var(--text-3)',
  '--ib-line': 'var(--line)',
  '--ib-line-strong': 'color-mix(in srgb, var(--line-strong) 55%, var(--line))',
  '--ib-bracket': 'var(--line-strong)',
  '--ib-inv': 'var(--action)',
  '--ib-inv-ink': 'var(--on-action)',
  '--ib-shadow': 'var(--shadow-2)',
  '--ib-sans': 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif',
  '--ib-mono': 'ui-monospace, "SF Mono", Menlo, Consolas, monospace',
} as React.CSSProperties;

// Lucide icons drawn inside SVG tiles: offset by half their size to centre them.
const gateGlyph = (Icon: typeof Hammer) => (
  <g transform="translate(-7,-7)">
    <Icon size={14} strokeWidth={1.75} />
  </g>
);

const GATES = ['V0', 'V1', 'V2', 'V3'] as const;

/** Units of a cohort still in after each gate, from its recorded first stops; [] when unknown. */
function remainingAfterGates(snapshot: EvidenceSnapshot, cohort: 'llm' | 'scripted'): number[] {
  const rows = funnel(firstStops(snapshot), cohort, cohortUnits(snapshot, cohort));
  const start = rows[0]?.reached;
  if (start == null) return [];
  const out = [start];
  for (const g of GATES) {
    const r = rows.find((x) => x.stop === g);
    if (r?.reached == null || r.stopped == null) return [];
    out.push(r.reached - r.stopped);
  }
  return out;
}

export const PipelineFeatures: React.FC<{ snapshot: EvidenceSnapshot }> = ({ snapshot }) => {
  const m = meta(snapshot);
  const rows = toNum(m.total_evidence_rows);
  const runs = toNum(m.total_runs_recorded);
  const runsWithRows = evidenceRunCount(snapshot);
  const faults = faultCatalog(snapshot);

  // The AI-written cohort is the research subject; the chart follows it, the text names both cohorts.
  const llm = remainingAfterGates(snapshot, 'llm');
  const scripted = remainingAfterGates(snapshot, 'scripted');
  const pointNames = ['start', 'after V0', 'after V1', 'after V2', 'after V3'];
  const last = (v: number[]) => (v.length ? v[v.length - 1] : null);

  return (
    <section aria-label="Pipeline at a glance" className="w-full border-b border-line">
      <InkOrbitFeatures
        brand="AutoImmune"
        mark={<ShieldCheck size={16} strokeWidth={1.75} />}
        tag="Pipeline at a glance"
        title={'Every patch *earns*\nits deploy'}
        style={TOKEN_STYLE}
        flow={{
          nodes: faults.map((f) => ({
            badge: f.id,
            name: `${f.name}${f.excludedRuns > 0 ? ` (${f.excludedRuns} excluded run${f.excludedRuns > 1 ? 's' : ''})` : ''}`,
          })),
          reportCount: rows,
          live: false,
          reportTitle: (n) => (n == null ? 'EVIDENCE ROWS: UNKNOWN' : `${n} EVIDENCE ROWS`),
          ariaLabel: `Incidents from ${faults.length} injected faults flow through AutoImmune into recorded evidence rows`,
        }}
        collaboration={{
          title: 'Detect and diagnose',
          description:
            'Rule-based checks on the running service raise an incident for each injected fault. A model is used only to diagnose it and draft candidate patches.',
        }}
        reports={{
          title: 'One evidence row per run and candidate',
          description:
            `Gate results, the decision and the deploy outcome are recorded for every evaluated candidate: ${fmtNum(rows)} evidence rows. ` +
            `The snapshot holds ${fmtNum(runs)} run directories` +
            (runsWithRows != null ? `, ${runsWithRows} of which contributed rows.` : '; runs that stopped before evaluating a candidate add no rows.'),
        }}
        integrations={{
          title: 'Four gates, in order',
          description:
            'Each candidate stops at its first failing gate. Maven and Semgrep run in Docker with --network none, and a timeout or tool error is not a pass.',
          tools: ['V0 · compile', 'V1 · target test', 'V2 · full suite', 'V3 · Semgrep'],
          glyphs: [gateGlyph(Hammer), gateGlyph(Target), gateGlyph(ListChecks), gateGlyph(ScanSearch)],
          activeText: (t) => 'gate ' + t.toLowerCase(),
          idleText: 'V0 → V3',
        }}
        insights={{
          title: 'Gate attrition (AI-written units)',
          description:
            `Of ${fmtNum(llm[0] ?? null)} AI-written units, how many are still in after each gate: ${fmtNum(last(llm))} pass all four. ` +
            `Hand-built: ${fmtNum(scripted[0] ?? null)} units, ${fmtNum(last(scripted))} pass all four.`,
          values: llm,
          forecastFrom: llm.length,
          pointLabel: (i, v) => `${pointNames[i] ?? ''} · ${v} left`,
        }}
      />
    </section>
  );
};
