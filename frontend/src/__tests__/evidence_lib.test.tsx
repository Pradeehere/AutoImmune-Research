// Unit tests for src/lib/evidence.ts, plus a smoke test that renders every page from the published
// snapshot and from partial copies of it (missing sections must read "unknown", never crash).
import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { text, publishedSnapshot } from './render';
import { makeSnapshot, without, RUN, FIRST_STOPS } from './fixtures';
import {
  analyseCheck,
  candidateDeploy,
  candidateKey,
  candidateOrigin,
  deployState,
  faultCatalog,
  featuredRunId,
  firstStopText,
  firstStops,
  fmtGateSeconds,
  fmtGateTiming,
  gateTiming,
  fmtMedian,
  funnel,
  gateFinding,
  gatesPassed,
  kOfN,
  median,
  runMode,
  runOutcomeOptions,
  snapshotProblems,
  toNum,
} from '../lib/evidence';
import { App } from '../App';
import { Overview } from '../pages/Overview/Overview';
import { LandingPage } from '../pages/Landing/LandingPage';
import { ResearchResults } from '../pages/ResearchResults/ResearchResults';
import { PatchInspector } from '../pages/PatchInspector/PatchInspector';
import { PipelineExplorer } from '../pages/PipelineExplorer/PipelineExplorer';
import { RiskEstimation } from '../pages/RiskEstimation/RiskEstimation';
import { ValidationCost } from '../pages/ValidationCost/ValidationCost';
import { TopNav } from '../components/layout/TopNav';
import type { CandidateRecord, EvidenceSnapshot } from '../types/evidence';

const noop = () => {};

describe('formatting never turns a missing value into a number', () => {
  it('toNum, kOfN, median', () => {
    assert.equal(toNum(''), null);
    assert.equal(toNum(null), null);
    assert.equal(toNum('4.0'), 4);
    assert.equal(kOfN(null, 10), 'unknown');
    assert.equal(kOfN(3, null), 'unknown');
    assert.equal(kOfN(0, 0), '0 of 0');
    assert.equal(kOfN(2, 3), '2 of 3 (66.7%)');
    assert.equal(median([]), null);
    assert.equal(median([4, 6, 5.1]), 5.1);
    assert.equal(fmtMedian([]), 'not recorded (n = 0)');
  });

  it('a timeout or tool error is never described as a pass', () => {
    assert.match(gateFinding('timeout', '', 'passed'), /not a pass/);
    assert.match(gateFinding('error', null, 'passed'), /not a pass/);
    const c = { gates: { V0: { status: 'pass' }, V1: { status: 'timeout' }, V2: { status: 'not_run' }, V3: { status: 'not_run' } } } as unknown as CandidateRecord;
    assert.match(firstStopText(c), /^V1 \(timeout/);
    assert.equal(gatesPassed(c), '1 of 4');
    assert.equal(gatesPassed({ gates: {} } as unknown as CandidateRecord), 'unknown');
  });

  it('a recorded 0 s gate duration reads "not timed"; gate timing needs the validation-cost analysis', () => {
    assert.equal(fmtGateSeconds('fail', 0), 'not timed');
    assert.equal(fmtGateSeconds('pass', 4.25), '4.25s');
    assert.equal(fmtGateSeconds('not_run', 0), '–');
    assert.equal(fmtGateSeconds('pass', undefined), 'not recorded');
    assert.equal(fmtGateTiming(gateTiming(makeSnapshot(2), 'llm', 'V0')), 'unknown', 'fixture has no validation_cost data');
    const published = publishedSnapshot() as EvidenceSnapshot;
    const t = gateTiming(published, 'llm', 'V0');
    assert.ok(t && t.timed != null && t.executions != null && t.timed <= t.executions);
  });
});

describe('snapshot accessors', () => {
  it('shape check names what is missing', () => {
    assert.deepEqual(snapshotProblems({}), ['metadata is missing', 'runs is missing', 'candidates is missing']);
    assert.deepEqual(snapshotProblems([]), ['the file is not a JSON object']);
    assert.deepEqual(snapshotProblems(makeSnapshot(1)), []);
  });

  it('analyse check: schema 1 message and schema 2 field; missing is UNKNOWN', () => {
    assert.deepEqual(analyseCheck(makeSnapshot(1).metadata as any).staleFiles, ['alpha.csv', 'beta.csv']);
    assert.equal(analyseCheck(makeSnapshot(2).metadata as any).status, 'PASS');
    assert.equal(analyseCheck({}).status, 'UNKNOWN');
  });

  it('first stops per cohort: schema 2 field, schema 1 derived and cross-checked against the pooled table', () => {
    for (const v of [1, 2] as const) {
      const fs = firstStops(makeSnapshot(v));
      assert.deepEqual(fs.byCohort?.llm, FIRST_STOPS.llm, `schema ${v}`);
      assert.deepEqual(fs.byCohort?.scripted, FIRST_STOPS.scripted, `schema ${v}`);
    }
    // Schema 1 whose candidate records disagree with the pooled table: unknown, not a guess.
    const bad = makeSnapshot(1) as any;
    bad.first_stop_distribution.V0 += 1;
    assert.equal(firstStops(bad).byCohort, null);
    // Schema 2 without first_stop_by_cohort: unknown (per-candidate first stops would double-count repeats).
    assert.equal(firstStops(without(makeSnapshot(2), ['first_stop_by_cohort'])).byCohort, null);
  });

  it('funnel: units that reached each gate', () => {
    const rows = funnel(firstStops(makeSnapshot(2)), 'llm', 12);
    const at = (g: string) => rows.find((r) => r.stop === g)!;
    assert.deepEqual([at('V0').reached, at('V1').reached, at('V2').reached, at('V3').reached], [12, 6, 4, 4]);
    assert.equal(funnel({ byCohort: null, source: null, problems: [] }, 'llm', 12)[0].stopped, null);
  });

  it('run mode and outcome options come from the record', () => {
    const s = makeSnapshot(2);
    const run = (id: string) => s.runs.find((r) => r.run_id === id)!;
    assert.equal(runMode(run(RUN.llm)), 'llm_patch');
    assert.equal(runMode(run(RUN.liveDiag)), 'llm_diag_scripted_patch');
    assert.equal(runMode(run(RUN.rejected)), 'rule');
    const opts = runOutcomeOptions(s.runs);
    assert.equal(opts.reduce((a, o) => a + o.count, 0), s.runs.length);
  });

  it('candidate keys, origin and deployment state', () => {
    const s = makeSnapshot(2);
    const keys = new Set(s.candidates.map(candidateKey));
    assert.equal(keys.size, s.candidates.length, 'keys are unique although candidate ids repeat');
    const c3 = s.candidates.find((c) => c.candidate_id === 'F02-live-3')!;
    assert.equal(candidateOrigin(c3), 'AI-written patch (qwen2.5-coder:1.5b, replay)');
    assert.equal(deployState(c3), 'unknown');
    const c6 = s.candidates.find((c) => c.candidate_id === 'F09-scripted-bbbb2222')!;
    assert.match(candidateOrigin(c6), /^Hand-built patch \(scripted, not AI-written\); diagnosis: live, qwen2\.5-coder:7b$/);
    assert.equal(deployState({ deployed: null } as unknown as CandidateRecord), 'unknown');
  });

  it('candidate deploy record: per candidate in schema 2, matched by name in schema 1', () => {
    for (const v of [1, 2] as const) {
      const s = makeSnapshot(v);
      assert.equal(candidateDeploy(s, { run_id: RUN.llm, candidate_id: 'F02-live-1' })?.new_image, 'order-service:fx-new');
      assert.equal(candidateDeploy(s, { run_id: RUN.llm, candidate_id: 'F02-live-2' }), null);
    }
  });

  it('fault catalog and featured run come from the snapshot', () => {
    const s = makeSnapshot(2);
    const f = faultCatalog(s);
    assert.deepEqual(f.map((x) => x.id), ['F02', 'F09', 'F11']);
    assert.equal(f.find((x) => x.id === 'F11')!.excludedRuns, 1);
    assert.equal(featuredRunId(s), RUN.llm);
    assert.equal(featuredRunId(without(s, ['case_studies'])), RUN.llm);
  });
});

describe('every page renders the published snapshot and partial copies of it', () => {
  const published = publishedSnapshot() as EvidenceSnapshot;
  const variants: Array<[string, EvidenceSnapshot]> = [
    ['published', published],
    [
      'published without derived tables',
      without(published, [
        'first_stop_distribution',
        'policies',
        'unsafe_first_stop',
        'gate_incremental',
        'rollbacks',
        'deployments',
        'approvals',
        'case_studies',
        'risk_estimation',
        'validation_cost',
      ]),
    ],
    ['published without metadata fields', without(published, [], ['git', 'analyse_check', 'total_units', 'total_evidence_rows', 'acceptance_as_of', 'distinct_faults'])],
  ];
  for (const [name, s] of variants) {
    it(name, () => {
      const pages = [
        <Overview snapshot={s} onNavigate={noop} />,
        <LandingPage snapshot={s} onEnterConsole={noop} />,
        <ResearchResults snapshot={s} onNavigateToExplorer={noop} onNavigateToInspector={noop} />,
        <PatchInspector candidates={s.candidates} runs={s.runs} />,
        <PipelineExplorer runs={s.runs} initialRunId={featuredRunId(s)} />,
        <RiskEstimation snapshot={s} />,
        <ValidationCost snapshot={s} />,
        <TopNav activeTab="overview" onTabChange={noop} metadata={s.metadata as Record<string, unknown>} />,
      ];
      for (const el of pages) assert.ok(text(el).length > 50);
      if (name !== 'published') {
        assert.match(text(<ResearchResults snapshot={s} />), /unknown|not recorded/i);
      }
    });
  }

  it('the app shell renders its loading state without a snapshot', () => {
    assert.match(text(<App />), /Loading/);
  });
});
