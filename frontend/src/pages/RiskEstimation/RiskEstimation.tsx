import React, { useMemo, useRef } from 'react';
import { AlertTriangle, Search } from 'lucide-react';
import {
  Cohort,
  EvidenceSnapshot,
  GroupEstimate,
  RiskCandidate,
  RiskEstimationData,
} from '../../types/evidence';
import {
  COHORT_LABEL,
  COHORT_SERIES,
  COHORT_SHORT,
  COHORTS,
  EVALUATION_LABEL,
  FEATURE_LABEL,
  MODEL_LABEL,
  num,
  pct,
} from '../../components/research/format';
import { IntervalScale, Legend, ReliabilityChart } from '../../components/research/charts';
import { ExtensionUnavailable, Provenance } from '../../components/research/Provenance';
import { NamedOption } from '../../components/common/NamedOption';
import { fmtGateSeconds, labelsWithoutRunNote, labelWithoutRun, researchQuestion } from '../../lib/evidence';
import { useQuery } from '../../lib/router';
import { WideTable } from '../../components/common/WideTable';
import { cueForStage, CAST } from '../../components/agent';
import { PAGE, ResearchHeader } from '../../components/research/ResearchFrame';

/**
 * Risk Estimation (RQ2). Displays results/risk/risk_estimation.json as exported into the evidence snapshot.
 * Nothing here computes a probability: every figure is read from the analysis output.
 */
export const RiskEstimation: React.FC<{ snapshot: EvidenceSnapshot }> = ({ snapshot }) => {
  const ext = snapshot.risk_estimation;
  if (!ext?.available || !ext.data) {
    return (
      <ExtensionUnavailable
        title="Risk Estimation"
        reason={ext?.reason ?? 'The snapshot has no risk_estimation section. Run python -m tools.risk_model.'}
      />
    );
  }
  return <RiskBody data={ext.data} source={ext.source} sha={ext.sha256_12} question={researchQuestion(snapshot, 'RQ2')?.question} unrecorded={labelsWithoutRunNote(snapshot)} />;
};

const SECTION = 'panel flex min-w-0 flex-col gap-4 p-4 sm:p-6';
const H2 = 'text-[20px] font-semibold text-text tracking-tight';
const LEAD = 'text-sm text-text-2 leading-relaxed max-w-[75ch]';
const TH = 'px-3 py-2 font-mono text-[11px] font-medium uppercase tracking-[0.1em] text-text-3 text-left';
const THR = 'px-3 py-2 font-mono text-[11px] font-medium uppercase tracking-[0.1em] text-text-3 text-right';
const TD = 'px-3 py-2 text-text';
const TDR = 'px-3 py-2 text-text text-right font-mono text-[13px] tabular-nums';

const RiskBody: React.FC<{ data: RiskEstimationData; source: string; sha?: string; question?: string; unrecorded: string | null }> = ({ data, source, sha, question, unrecorded }) => {
  const [query, setQuery] = useQuery();
  const group = data.groups.find((g) => g.id === query.get('group'))?.id ?? data.headline_group;
  const groupLabel = Object.fromEntries(data.groups.map((g) => [g.id, g.label]));
  const est = (c: Cohort, g: string) => data.empirical.estimates.find((e) => e.cohort === c && e.group === g)!;
  const fn = data.funnel;

  return (
    <div className="flex flex-1 flex-col text-text">
      <ResearchHeader eyebrow="Research · RQ2 · analysis output" title="Risk Estimation"
        person={CAST.risk} cue={cueForStage('decision', 'Risk analysis')}>
        <p className="max-w-[75ch] text-base text-text-2">
          <span className="font-semibold text-text">Research Question 2:</span> {question ?? 'not in this snapshot (unknown)'}
        </p>
        <Provenance
          source={source}
          sha={sha}
          generator={data.generator}
          timestamp={data.analysis_timestamp}
          methodsDoc={data.methods_doc}
          artifacts={data.source_artifacts}
        />
      </ResearchHeader>
      <div className={`${PAGE} flex flex-col gap-8 pb-20 pt-2`}>

        {/* Small-sample notice: the limitation that governs every figure on the page */}
        <div role="note" className="flex gap-3 rounded-lg border border-warning-line/60 bg-warning-tint/40 p-4 text-sm">
          <AlertTriangle size={18} className="text-warning-ink flex-shrink-0 mt-0.5" aria-hidden="true" />
          <div className="flex flex-col gap-1">
            <p className="font-semibold text-text">Pilot-scale evidence</p>
            <p className="text-text-2 leading-relaxed">
              {fn.llm.distinct_judged_patches} distinct AI-written patches ({fn.llm.distinct_unsafe} unsafe) and{' '}
              {fn.scripted.distinct_judged_patches} distinct hand-built patches ({fn.scripted.distinct_unsafe} unsafe)
              carry a safe or unsafe oracle label. The labels have not yet had the planned independent two-person
              review.{unrecorded && ` ${unrecorded}`} Read every figure here as a pilot measurement, not a production probability.
            </p>
          </div>
        </div>

        {/* A. The estimate */}
        <section aria-labelledby="re-a" className={SECTION}>
          <h2 id="re-a" className={H2}>Estimated probability of an unsafe patch</h2>
          <GroupPicker groups={data.groups} value={group} onChange={(id) => setQuery({ group: id === data.headline_group ? null : id })} />
          <div className="grid grid-cols-1 md:grid-cols-2 gap-x-12 gap-y-8 border-y border-line py-6">
            {COHORTS.map((c) => (
              <CohortEstimate key={c} cohort={c} e={est(c, group)} minN={data.min_group_n} groupLabel={groupLabel[group]} />
            ))}
          </div>
          <p className="text-sm text-text-3">
            Method: {data.empirical.method}. Evidence group: {groupLabel[group]}. Unit: one distinct judged patch
            (repeat runs of the same diff count once). Cohorts are estimated separately and never pooled.
          </p>
        </section>

        {/* B. Evidence behind it */}
        <EvidenceSection data={data} group={group} groupLabel={groupLabel[group]} />

        {/* C. How it is calculated */}
        <CalculationSection data={data} group={group} groupLabel={groupLabel[group]} est={est} />

        {/* D. Confidence and reliability */}
        <ReliabilitySection data={data} />

        {/* E. Candidate explorer */}
        <CandidateExplorer data={data} groupLabel={groupLabel} />

        {/* F. Interpretation */}
        <section aria-labelledby="re-f" className={SECTION}>
          <h2 id="re-f" className={H2}>What the results say about this question</h2>
          <dl className="grid grid-cols-1 lg:grid-cols-[180px_minmax(0,1fr)] gap-x-8 gap-y-4 border-t border-line pt-4 max-w-[1100px]">
            {data.interpretation.map((i) => (
              <React.Fragment key={i.topic}>
                <dt className="text-sm font-semibold text-text">{TOPIC_LABEL[i.topic] ?? i.topic}</dt>
                <dd className="text-sm text-text-2 leading-relaxed max-w-[80ch]">{i.text}</dd>
              </React.Fragment>
            ))}
          </dl>
          <h3 className="text-base font-semibold mt-4">Limitations</h3>
          <ul className="list-disc pl-5 flex flex-col gap-1 text-sm text-text-2 max-w-[80ch]">
            {data.limitations.map((l) => (
              <li key={l}>{l}</li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
};

const TOPIC_LABEL: Record<string, string> = {
  measured: 'What was measured',
  estimated: 'What was estimated',
  observed: 'What was observed',
  reliability: 'How reliable it is',
  inconclusive: 'What remains inconclusive',
};

/* ─── A ─────────────────────────────────────────────────────────────────────────────────────────── */

const GroupPicker: React.FC<{
  groups: Array<{ id: string; label: string }>;
  value: string;
  onChange: (id: string) => void;
}> = ({ groups, value, onChange }) => (
  <div role="group" aria-label="Evidence group" className="flex flex-wrap gap-1 p-1 rounded bg-surface-2 w-fit max-w-full">
    {groups.map((g) => {
      const on = g.id === value;
      return (
        <button
          key={g.id}
          type="button"
          aria-pressed={on}
          onClick={() => onChange(g.id)}
          className={`min-h-11 px-3 rounded lg:min-h-9 text-sm transition-colors duration-150 focus-visible:outline-offset-2 ${
            on ? 'bg-page text-text font-semibold shadow-1' : 'text-text-2 hover:text-text hover:bg-control-hover'
          }`}
        >
          {g.label}
        </button>
      );
    })}
  </div>
);

const CohortEstimate: React.FC<{ cohort: Cohort; e: GroupEstimate; minN: number; groupLabel: string }> = ({
  cohort,
  e,
  minN,
  groupLabel,
}) => (
  <div className="flex flex-col gap-2 min-w-0">
    <h3 className="text-sm font-semibold text-text">{COHORT_LABEL[cohort]}</h3>
    {e.status === 'ok' && e.estimate != null && e.ci95_low != null && e.ci95_high != null ? (
      <>
        <p className="font-mono text-[32px] font-semibold leading-none tabular-nums tracking-tight">{pct(e.estimate)}</p>
        <p className="text-sm text-text tabular-nums">
          {e.unsafe} unsafe of {e.labelled} labelled patches
        </p>
        <p className="text-sm text-text-2 tabular-nums">
          95% Wilson interval for the group rate: {pct(e.ci95_low)} to {pct(e.ci95_high)}
        </p>
        <div className="max-w-[420px] mt-1">
          <IntervalScale
            estimate={e.estimate}
            low={e.ci95_low}
            high={e.ci95_high}
            color={COHORT_SERIES[cohort]}
            label={`${COHORT_SHORT[cohort]}, ${groupLabel}: ${pct(e.estimate)}, 95% interval ${pct(e.ci95_low)} to ${pct(e.ci95_high)}`}
          />
        </div>
      </>
    ) : e.status === 'insufficient' ? (
      <>
        <p className="text-xl font-semibold text-text">Insufficient evidence</p>
        <p className="text-sm text-text-2 tabular-nums">
          {e.unsafe} unsafe of {e.labelled} labelled patches. With fewer than {minN} labelled patches no percentage
          or interval is shown.
        </p>
      </>
    ) : (
      <>
        <p className="text-xl font-semibold text-text">Insufficient evidence to estimate unsafe-patch probability reliably</p>
        <p className="text-sm text-text-2">
          No labelled patch falls in this group.
          {e.group === 'v0_failed' &&
            ' Every patch that failed V0 does not apply or compile, so the oracle labelled it invalid, which is neither safe nor unsafe.'}
        </p>
      </>
    )}
  </div>
);

/* ─── B ─────────────────────────────────────────────────────────────────────────────────────────── */

const EvidenceSection: React.FC<{ data: RiskEstimationData; group: string; groupLabel: string }> = ({
  data,
  group,
  groupLabel,
}) => {
  const summ = (c: Cohort) => data.empirical.group_feature_summary.find((s) => s.cohort === c && s.group === group)!;
  const cell = (c: Cohort, f: string) => {
    const s = summ(c);
    if (s.n === 0) return 'no patches';
    if (f === 'gate_fail') return 'defines the group';
    if (f === 'log_diff_lines') return `median ${s.diff_lines_median} lines, max ${s.diff_lines_max}`;
    const k = (s as unknown as Record<string, number>)[f];
    return `${k} of ${s.n}`;
  };
  const coef = data.model.coefficients_all_data;
  return (
    <section aria-labelledby="re-b" className={SECTION}>
      <h2 id="re-b" className={H2}>Evidence behind the estimate</h2>
      <p className={LEAD}>
        The group rate above uses the gate outcomes only. The logistic model uses all five inputs below. Values are
        counted over the labelled distinct patches in “{groupLabel}”.
      </p>
      <WideTable label="Evidence table">
        <table className="w-full min-w-[860px] text-sm border-collapse">
          <thead className="bg-surface-2 border-b border-line">
            <tr>
              <th className={TH}>Evidence</th>
              <th className={TH}>Definition</th>
              <th className={TH}>Used by</th>
              <th className={THR}>{COHORT_SHORT.llm}</th>
              <th className={THR}>{COHORT_SHORT.scripted}</th>
              <th className={THR}>Fitted weight</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {data.model.features.map((f) => (
              <tr key={f}>
                <td className={`${TD} font-medium`}>{FEATURE_LABEL[f] ?? f}</td>
                <td className="px-3 py-2 text-text-2">{data.model.feature_definitions[f]}</td>
                <td className="px-3 py-2 text-text-2">{f === 'gate_fail' ? 'Group rate and logistic model' : 'Logistic model'}</td>
                <td className={TDR}>{cell('llm', f)}</td>
                <td className={TDR}>{cell('scripted', f)}</td>
                <td className={TDR}>{coef[f] >= 0 ? '+' : '−'}{Math.abs(coef[f]).toFixed(2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </WideTable>
      <p className="text-sm text-text-3 max-w-[90ch]">
        Fitted weight: standardised logistic coefficient. {data.model.coefficients_note} A weight is the fit's own
        statement, not evidence that the factor raises risk: the out-of-sample checks in “Confidence and reliability”
        decide whether the inputs help.
      </p>
      <h3 className="text-base font-semibold mt-2">Considered and not used</h3>
      <dl className="grid grid-cols-1 md:grid-cols-[240px_minmax(0,1fr)] gap-x-8 gap-y-2 text-sm max-w-[1100px]">
        {data.model.not_used.map((n) => (
          <React.Fragment key={n.id}>
            <dt className="font-medium text-text">{n.label}</dt>
            <dd className="text-text-2">{n.reason}</dd>
          </React.Fragment>
        ))}
      </dl>
    </section>
  );
};

/* ─── C ─────────────────────────────────────────────────────────────────────────────────────────── */

const CalculationSection: React.FC<{
  data: RiskEstimationData;
  group: string;
  groupLabel: string;
  est: (c: Cohort, g: string) => GroupEstimate;
}> = ({ data, group, groupLabel, est }) => {
  const line = (c: Cohort) => {
    const e = est(c, group);
    if (e.labelled === 0) return `${COHORT_SHORT[c]}: 0 / 0, undefined (no labelled patch)`;
    if (e.status !== 'ok') return `${COHORT_SHORT[c]}: ${e.unsafe} / ${e.labelled}, counts only (fewer than ${data.min_group_n} labelled)`;
    return `${COHORT_SHORT[c]}: ${e.unsafe} / ${e.labelled} = ${num(e.estimate)}`;
  };
  const coef = data.model.coefficients_all_data;
  return (
    <section aria-labelledby="re-c" className={SECTION}>
      <h2 id="re-c" className={H2}>How the probability is calculated</h2>
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-8">
        <div className="flex flex-col gap-3">
          <h3 className="text-base font-semibold">Group rate (the figure at the top)</h3>
          <pre role="region" tabIndex={0} aria-label="Group rate formula" className="text-[13px] leading-relaxed bg-surface-2 border border-line rounded p-4 overflow-x-auto">
{`${data.empirical.formula}

E = "${groupLabel}"
${line('llm')}
${line('scripted')}`}
          </pre>
          <p className="text-sm text-text-2 leading-relaxed">
            An observed frequency: the share of labelled patches with this evidence that the oracle found unsafe.
            The interval is a {data.empirical.interval}:
          </p>
          <pre role="region" tabIndex={0} aria-label="Interval formula" className="text-[13px] leading-relaxed bg-surface-2 border border-line rounded p-4 overflow-x-auto">
{`centre = (p + z²/2n) / (1 + z²/n)
half   = z / (1 + z²/n) · √( p(1 − p)/n + z²/4n² )
p = k/n, z = 1.96`}
          </pre>
          <p className="text-sm text-text-2 leading-relaxed">{data.min_group_n_rule}</p>
        </div>
        <div className="flex flex-col gap-3">
          <h3 className="text-base font-semibold">Logistic model ({data.model.model_version})</h3>
          <pre role="region" tabIndex={0} aria-label="Logistic model formula" className="text-[13px] leading-relaxed bg-surface-2 border border-line rounded p-4 overflow-x-auto">
{`p = 1 / (1 + exp(−(β₀ + Σⱼ βⱼ · zⱼ)))

zⱼ = (xⱼ − mean_train) / sd_train
L2 penalty λ = ${data.model.l2} on βⱼ, β₀ unpenalised

β, fitted on all judged patches (interpretation only):
  intercept        ${num(coef.intercept, 2)}
${data.model.features.map((f) => `  ${f.padEnd(16)} ${num(coef[f], 2)}`).join('\n')}`}
          </pre>
          <p className="text-sm text-text-2 leading-relaxed">
            A model-predicted probability, not an observed frequency. It is shown only for labelled patches, and
            only as an out-of-fold prediction: the patch's own fault was held out of the fit that scored it.
            Evaluation: {data.model.evaluation_method}.
          </p>
        </div>
      </div>
      <p className="text-sm text-text-3">
        Unit of analysis: {data.unit_of_analysis}. Labels: hand-built from{' '}
        <code>faults/*/candidates/labels.json</code>; AI-written from <code>results/oracle_report.jsonl</code>.
        Independent adjudication: {data.label_source.independent_adjudication}. Full method:{' '}
        <code>{data.methods_doc}</code>.
      </p>
    </section>
  );
};

/* ─── D ─────────────────────────────────────────────────────────────────────────────────────────── */

const ReliabilitySection: React.FC<{ data: RiskEstimationData }> = ({ data }) => {
  const rel = data.model.reliability_lofo_pooled;
  const reliabilityText = data.interpretation.find((i) => i.topic === 'reliability')?.text;
  return (
    <section aria-labelledby="re-d" className={SECTION}>
      <h2 id="re-d" className={H2}>Confidence and reliability</h2>
      <dl className="grid grid-cols-1 md:grid-cols-2 gap-x-12 gap-y-3 text-sm max-w-[1100px]">
        <div>
          <dt className="font-semibold text-text">Interval for a group rate</dt>
          <dd className="text-text-2 leading-relaxed mt-1">
            The Wilson interval says how precisely the group's unsafe share is known from its sample. It is not a
            range for any single patch: one patch is either unsafe or not.
          </dd>
        </div>
        <div>
          <dt className="font-semibold text-text">Reliability of a per-patch prediction</dt>
          <dd className="text-text-2 leading-relaxed mt-1">
            Whether model probabilities match outcomes on patches the model was not fitted on. Measured below by
            Brier score, AUC and a reliability table.
          </dd>
        </div>
      </dl>

      <h3 className="text-base font-semibold mt-2">Out-of-sample accuracy</h3>
      <WideTable label="Out-of-sample accuracy">
        <table className="w-full min-w-[860px] text-sm border-collapse">
          <thead className="bg-surface-2 border-b border-line">
            <tr>
              <th className={TH}>Evaluation</th>
              <th className={TH}>Scored cohort</th>
              <th className={TH}>Model</th>
              <th className={THR}>Patches</th>
              <th className={THR}>Unsafe</th>
              <th className={THR}>Brier</th>
              <th className={THR}>Brier skill</th>
              <th className={THR}>Log loss</th>
              <th className={THR}>AUC</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {data.model.metrics.map((m, i) => (
              <tr key={i} className={m.model === 'base_rate' ? 'text-text-2' : ''}>
                <td className={`${TD} ${m.model === 'base_rate' ? 'font-medium' : 'text-text-3'}`}>
                  {m.model === 'base_rate' ? EVALUATION_LABEL[m.evaluation] : ''}
                </td>
                <td className={TD}>{m.model === 'base_rate' ? COHORT_SHORT[m.cohort] : ''}</td>
                <td className={TD}>{MODEL_LABEL[m.model]}</td>
                <td className={TDR}>{m.n}</td>
                <td className={TDR}>{m.unsafe}</td>
                <td className={TDR}>{num(m.brier)}</td>
                <td className={TDR}>{num(m.brier_skill)}</td>
                <td className={TDR}>{num(m.log_loss)}</td>
                <td className={TDR}>{num(m.auc)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </WideTable>
      <p className="text-sm text-text-3 max-w-[90ch]">
        Brier: mean squared error of the probability, lower is better. Brier skill: improvement over the base rate,
        above 0 means the evidence helps. AUC: chance an unsafe patch is ranked above a safe one, 0.5 is chance.
      </p>

      <h3 className="text-base font-semibold mt-2">Among patches that passed all four gates</h3>
      <p className={LEAD}>
        The case the decision depends on: the gates let these through, so any useful risk estimate has to separate
        them. {reliabilityText}
      </p>
      <WideTable label="Accuracy among patches that passed all gates" className="max-w-[760px]">
        <table className="w-full text-sm border-collapse">
          <thead className="bg-surface-2 border-b border-line">
            <tr>
              <th className={TH}>Evaluation</th>
              <th className={TH}>Cohort</th>
              <th className={THR}>Patches</th>
              <th className={THR}>Unsafe</th>
              <th className={THR}>AUC (logistic)</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {data.model.allpass_separation.map((a, i) => (
              <tr key={i}>
                <td className={TD}>{EVALUATION_LABEL[a.evaluation]}</td>
                <td className={TD}>{COHORT_SHORT[a.cohort]}</td>
                <td className={TDR}>{a.n}</td>
                <td className={TDR}>{a.unsafe}</td>
                <td className={TDR}>{num(a.auc)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </WideTable>

      <h3 className="text-base font-semibold mt-2">Calibration of the logistic model</h3>
      <p className={LEAD}>
        Out-of-fold predictions from leave one fault out on both cohorts, grouped into bins of predicted
        probability. A well-calibrated model sits on the dashed line. Circle area grows with the number of patches.
      </p>
      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,420px)_minmax(0,1fr)] gap-8 items-start">
        <div className="flex flex-col gap-2">
          <Legend items={[...COHORTS.map((c) => ({ name: COHORT_SHORT[c], color: COHORT_SERIES[c] })), { name: 'Perfect calibration', color: 'var(--line-strong)', dash: true }]} />
          <ReliabilityChart
            label="Reliability plot of out-of-fold logistic predictions against the observed unsafe share, per cohort"
            points={rel.map((r) => ({
              series: r.cohort,
              color: COHORT_SERIES[r.cohort],
              predicted: r.mean_predicted,
              observed: r.observed_unsafe,
              n: r.n,
            }))}
          />
        </div>
        <WideTable label="Calibration bins">
          <table className="w-full text-sm border-collapse">
            <thead className="bg-surface-2 border-b border-line">
              <tr>
                <th className={TH}>Cohort</th>
                <th className={TH}>Predicted bin</th>
                <th className={THR}>Patches</th>
                <th className={THR}>Mean predicted</th>
                <th className={THR}>Observed unsafe</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {rel.map((r, i) => (
                <tr key={i}>
                  <td className={TD}>{COHORT_SHORT[r.cohort]}</td>
                  <td className={`${TD} tabular-nums`}>
                    {r.bin_low.toFixed(1)} to {r.bin_high.toFixed(1)}
                  </td>
                  <td className={TDR}>{r.n}</td>
                  <td className={TDR}>{num(r.mean_predicted)}</td>
                  <td className={TDR}>{num(r.observed_unsafe)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </WideTable>
      </div>
    </section>
  );
};

/* ─── E ─────────────────────────────────────────────────────────────────────────────────────────── */

const candKey = (c: RiskCandidate) => `${c.run_id}|${c.candidate_id}`;

function riskRows(candidates: RiskCandidate[], cohort: 'all' | Cohort, fault: string, text: string): RiskCandidate[] {
  const q = text.trim().toLowerCase();
  return candidates
    .filter((c) => (cohort === 'all' || c.cohort === cohort) && (fault === 'all' || c.fault_id === fault))
    .filter((c) => !q || c.candidate_id.toLowerCase().includes(q) || c.run_id.toLowerCase().includes(q))
    .sort((a, b) =>
      COHORTS.indexOf(a.cohort) - COHORTS.indexOf(b.cohort) || a.fault_id.localeCompare(b.fault_id) ||
      a.run_id.localeCompare(b.run_id) || a.candidate_id.localeCompare(b.candidate_id));
}

const STATUS_CHAR: Record<string, string> = { pass: 'P', fail: 'F', error: 'E', timeout: 'T', not_run: '–' };

const CandidateExplorer: React.FC<{ data: RiskEstimationData; groupLabel: Record<string, string> }> = ({
  data,
  groupLabel,
}) => {
  // The filters and the open candidate are the page's address, as on the other pages.
  const [params, setParams] = useQuery();
  const detail = useRef<HTMLElement>(null);
  const cohort: 'all' | Cohort = COHORTS.find((c) => c === params.get('cohort')) ?? 'all';
  const fault = params.get('fault') ?? 'all';
  const query = params.get('q') ?? '';
  const selected = params.get('candidate');

  const faults = useMemo(() => [...new Set(data.candidates.map((c) => c.fault_id))].sort(), [data.candidates]);
  const rows = useMemo(() => riskRows(data.candidates, cohort, fault, query), [data.candidates, cohort, fault, query]);

  const named = selected ? data.candidates.find((c) => candKey(c) === selected) : undefined;
  const current = selected ? named ?? null : rows[0] ?? null;
  /** A filter that excludes the open candidate closes it, so the list and the record beside it agree. */
  const filter = (change: { cohort?: 'all' | Cohort; fault?: string; q?: string }) => {
    const next = { cohort, fault, q: query, ...change };
    const keeps = named && riskRows(data.candidates, next.cohort, next.fault, next.q).includes(named);
    setParams({ cohort: next.cohort === 'all' ? null : next.cohort, fault: next.fault === 'all' ? null : next.fault, q: next.q || null, ...(keeps ? {} : { candidate: null }) });
  };
  const open = (key: string) => {
    setParams({ candidate: key });
    // Below xl the record stands under the list: go to it.
    if (window.matchMedia?.('(min-width: 1280px)').matches === false) requestAnimationFrame(() => detail.current?.focus());
  };

  const counts = { all: data.candidates.length, llm: 0, scripted: 0 } as Record<string, number>;
  data.candidates.forEach((c) => (counts[c.cohort] += 1));

  return (
    <section aria-labelledby="re-e" className={SECTION}>
      <h2 id="re-e" className={H2}>Candidate risk explorer</h2>
      <p className={LEAD}>
        Every recorded research unit ({data.candidates.length}). A candidate gets the observed rate of its evidence
        group within its own cohort, which is a rate for the group and not a probability specific to the patch. The
        model score appears only for labelled patches.
      </p>

      <div className="flex flex-wrap items-end gap-3">
        <div role="group" aria-label="Cohort" className="flex gap-1 p-1 rounded bg-surface-2">
          {(['all', ...COHORTS] as const).map((c) => (
            <button
              key={c}
              type="button"
              aria-pressed={cohort === c}
              onClick={() => filter({ cohort: c })}
              className={`min-h-11 px-3 rounded text-sm lg:min-h-9 transition-colors duration-150 focus-visible:outline-offset-2 ${
                cohort === c ? 'bg-page text-text font-semibold shadow-1' : 'text-text-2 hover:text-text hover:bg-control-hover'
              }`}
            >
              {c === 'all' ? 'All' : COHORT_SHORT[c]} <span className="tabular-nums text-text-2">{counts[c]}</span>
            </button>
          ))}
        </div>
        <label className="flex flex-col gap-1 text-sm text-text-2">
          Fault
          <select
            value={fault}
            onChange={(e) => filter({ fault: e.target.value })}
            className="h-11 px-2 rounded border lg:h-9 border-line-strong bg-page text-text text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
          >
            <option value="all">All faults</option>
            <NamedOption value={fault} known={['all', ...faults]} />
            {faults.map((f) => (
              <option key={f} value={f}>
                {f}
              </option>
            ))}
          </select>
        </label>
        <label className="relative flex w-full items-center sm:w-auto">
          <span className="sr-only">Search candidates by candidate or run id</span>
          <Search size={14} className="absolute left-2.5 text-text-3" aria-hidden="true" />
          <input
            type="search"
            value={query}
            onChange={(e) => filter({ q: e.target.value })}
            placeholder="Search candidate or run id"
            className="h-11 w-full pl-8 sm:w-[260px] lg:h-9 pr-2 rounded border border-line-strong bg-page text-text text-sm placeholder:text-text-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
          />
        </label>
        <span role="status" className="pb-2 text-sm tabular-nums text-text-3">{rows.length} of {data.candidates.length} shown</span>
      </div>
      <p className="text-sm text-text-3">Gate results in the list: P pass, F fail, E error, T timeout, – not run.</p>

      <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_minmax(0,460px)] gap-6 items-start">
        <div className="relative min-w-0">
        {rows.length > 0 && (
          <button type="button" onClick={() => detail.current?.focus()}
            className="sr-only bg-surface-2 text-left text-sm text-lead-ink underline underline-offset-2 focus-visible:not-sr-only focus-visible:absolute focus-visible:inset-x-0 focus-visible:top-0 focus-visible:z-10 focus-visible:min-h-11 focus-visible:px-4">
            Skip the list
          </button>
        )}
        <div className="border border-line rounded overflow-auto max-h-[620px]">
          {rows.length === 0 ? (
            <div className="p-6 text-sm text-text-2">
              No candidate matches these filters.{' '}
              <button type="button" className="min-h-11 text-text underline" onClick={() => filter({ cohort: 'all', fault: 'all', q: '' })}>
                Clear the filters
              </button>
            </div>
          ) : (
            <table className="w-full min-w-[640px] text-sm border-collapse">
              <thead className="bg-surface-2 border-b border-line sticky top-0">
                <tr>
                  <th className={TH}>Candidate</th>
                  <th className={TH}>Fault</th>
                  <th className={TH}>
                    V0 V1 V2 V3
                  </th>
                  <th className={TH}>Decision</th>
                  <th className={THR}>Group rate</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((c) => {
                  const on = current && candKey(c) === candKey(current);
                  return (
                    // A press anywhere in the row reaches its onClick; the button is what the keyboard and screen readers use.
                    <tr
                      key={candKey(c)}
                      onClick={() => open(candKey(c))}
                      className={`cursor-pointer border-b border-line last:border-0 ${on ? 'bg-selected' : 'hover:bg-surface-2'}`}
                    >
                      <td className="p-0 min-w-0 max-w-[280px]">
                        <button type="button" aria-current={on ? 'true' : undefined}
                          className="w-full px-3 py-2 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-focus">
                          <span className="block break-all font-medium text-text">{c.candidate_id}</span>
                          <span className="block break-all text-xs text-text-3">{c.run_id}</span>
                        </button>
                      </td>
                      <td className={TD}>{c.fault_id}</td>
                      <td className="px-3 py-2 font-mono text-text-2 tracking-[0.3em] whitespace-nowrap" aria-label={(['V0', 'V1', 'V2', 'V3'] as const).map((g) => `${g} ${c.gates[g].status}`).join(', ')}>
                        {(['V0', 'V1', 'V2', 'V3'] as const).map((g) => STATUS_CHAR[c.gates[g].status] ?? '?').join('')}
                      </td>
                      <td className="px-3 py-2 text-text-2 whitespace-nowrap">{c.decision ?? '–'}</td>
                      <td className={TDR}>
                        {c.group_estimate.status === 'ok' ? pct(c.group_estimate.estimate) : <span className="text-text-3">unavailable</span>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
        </div>
        {current ? <CandidateDetail ref={detail} c={current} listed={rows.includes(current)} groupLabel={groupLabel} minN={data.min_group_n} />
          : selected && (
            <div role="status" className="rounded border border-line bg-surface p-5 text-sm text-text-2">
              <p>No candidate with this ID is in the risk analysis: <code className="break-all">{selected.replace('|', ' / ')}</code></p>
              <button type="button" className="mt-2 min-h-11 font-medium text-lead-ink underline" onClick={() => setParams({ candidate: null })}>Show the first candidate of the list</button>
            </div>
          )}
      </div>
    </section>
  );
};

const CandidateDetail: React.FC<{ ref?: React.Ref<HTMLElement>; c: RiskCandidate; listed: boolean; groupLabel: Record<string, string>; minN: number }> = ({
  ref,
  c,
  listed,
  groupLabel,
  minN,
}) => {
  const g = c.group_estimate;
  return (
    <aside ref={ref} tabIndex={-1} aria-label="Selected candidate" className="scroll-mt-20 border border-line rounded p-5 flex flex-col gap-5 bg-surface xl:sticky xl:top-20">
      {!listed && <p role="status" className="text-sm text-warning-ink">This candidate does not match the filters of the list.</p>}
      <div className="min-w-0">
        <h3 className="text-base font-semibold text-text break-all">{c.candidate_id}</h3>
        <p className="text-sm text-text-3 break-all">{c.run_id}</p>
        <p className="text-sm text-text-2 mt-1">
          {c.fault_id} · {COHORT_SHORT[c.cohort]} ·{' '}
          {c.cohort === 'llm'
            ? `${c.model ?? 'model not recorded'} · diagnosis ${c.diag_mode ?? '–'}`
            : `hand-built patch (no model wrote it) · diagnosis ${c.diag_mode ?? '–'}${c.model ? ` (${c.model})` : ''}`}
        </p>
      </div>

      <div>
        <h4 className="text-sm font-semibold mb-1">Gate results</h4>
        <table className="w-full text-sm">
          <tbody>
            {(['V0', 'V1', 'V2', 'V3'] as const).map((gate) => (
              <tr key={gate}>
                <td className="py-0.5 pr-3 font-medium w-12">{gate}</td>
                <td className="py-0.5 text-text-2">{c.gates[gate].status.replace('_', ' ')}</td>
                <td className="py-0.5 text-right tabular-nums text-text-2">
                  {fmtGateSeconds(c.gates[gate].status, c.gates[gate].seconds)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div>
        <h4 className="text-sm font-semibold mb-1">Deterministic policy</h4>
        <p className="text-sm text-text">
          {c.decision ?? '–'} <span className="text-text-2">· tier {c.tier ?? '–'}</span>
        </p>
        <p className="text-xs text-text-3 mt-1">A rule-based tier from config/decision.yaml. It is not a probability.</p>
      </div>

      <div>
        <h4 className="text-sm font-semibold mb-1">Statistical estimate</h4>
        <p className="text-sm text-text-2">Evidence group: {groupLabel[c.evidence_group] ?? c.evidence_group}</p>
        {g.status === 'ok' ? (
          <p className="text-sm text-text mt-1 tabular-nums">
            Group rate for {c.cohort === 'llm' ? 'AI-written' : 'hand-built'} patches: {pct(g.estimate)} ({g.unsafe} of {g.labelled}),
            95% interval {pct(g.ci95_low)} to {pct(g.ci95_high)}
          </p>
        ) : (
          <p className="text-sm text-text mt-1 tabular-nums">
            Estimate unavailable:{' '}
            {g.labelled === 0
              ? 'no labelled patch shares this evidence.'
              : `${g.unsafe} of ${g.labelled} labelled patches share this evidence, fewer than ${minN}.`}
          </p>
        )}
        <p className="text-xs text-text-3 mt-1">
          The rate of the group, not a probability specific to this patch. It is computed over every labelled patch in the
          group, including this patch when it is labelled.
        </p>
        <p className="text-sm text-text mt-3 tabular-nums">
          Model score: {c.model_probability != null ? num(c.model_probability) : 'Estimate unavailable'}
        </p>
        <p className="text-xs text-text-3 mt-1">{c.model_probability_note}</p>
      </div>

      <div>
        <h4 className="text-sm font-semibold mb-1">Evidence inputs</h4>
        <dl className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 gap-y-0.5 text-sm">
          <dt className="text-text-2">Changed lines</dt>
          <dd className="text-right tabular-nums">{c.inputs.diff_lines ?? '–'}</dd>
          <dt className="text-text-2">Files touched</dt>
          <dd className="text-right tabular-nums">{c.inputs.files_touched.length}</dd>
          <dt className="text-text-2">New Semgrep findings</dt>
          <dd className="text-right tabular-nums" data-testid="risk-new-findings">
            {typeof c.inputs.new_findings_count === 'number' ? c.inputs.new_findings_count : 'unknown (not scanned)'}
          </dd>
          <dt className="text-text-2">Sensitive path</dt>
          <dd className="text-right">{c.inputs.sensitive_matches.length ? 'yes' : 'no'}</dd>
        </dl>
        {(c.feature_imputed ?? []).length > 0 && (
          <p className="mt-2 text-xs text-text-3" data-testid="risk-imputed-note">
            Not recorded for this patch: {(c.feature_imputed ?? []).map((f) => f.replace(/_/g, ' ')).join(', ')}. The model
            score treats an unrecorded input as 0; that is an imputation, not an observation.
          </p>
        )}
        {c.inputs.files_touched.length > 0 && (
          <ul className="mt-2 text-xs text-text-3 flex flex-col gap-0.5">
            {c.inputs.files_touched.map((f) => (
              <li key={f} className="break-all font-mono">{f}</li>
            ))}
          </ul>
        )}
      </div>

      <div className="border-t border-line pt-4">
        <h4 className="text-sm font-semibold mb-1">Independent post-run oracle classification</h4>
        <p className="text-sm text-text">{c.oracle_label ?? 'No oracle label'}{labelWithoutRun(c) && '. No record of a hidden-test run exists for this label.'}</p>
        <p className="text-xs text-text-3 mt-1">
          Assigned offline after the run. It is never an input to the decision or to the model score (a leave-one-fault-out
          prediction), but it is counted in the group rate above, including this patch's own label.
        </p>
      </div>
    </aside>
  );
};
