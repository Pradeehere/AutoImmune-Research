// Regression tests for the ledger batch "ui-claims" (F1-F12): every research figure the console
// shows must come from the snapshot, per cohort, and a missing field must read "unknown".
import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { text, markup, publishedSnapshot } from './render';
import { makeSnapshot, without, FAULT_NAME, RUN, type SchemaVersion } from './fixtures';
import { ResearchResults } from '../pages/ResearchResults/ResearchResults';
import { Overview } from '../pages/Overview/Overview';
import { LandingPage } from '../pages/Landing/LandingPage';
import { TopNav } from '../components/layout/TopNav';
import { RiskEstimation } from '../pages/RiskEstimation/RiskEstimation';
import { PatchInspector } from '../pages/PatchInspector/PatchInspector';
import { PipelineExplorer } from '../pages/PipelineExplorer/PipelineExplorer';
import type { EvidenceSnapshot } from '../types/evidence';

const noop = () => {};
const results = (s: EvidenceSnapshot) => text(<ResearchResults snapshot={s} onNavigateToExplorer={noop} onNavigateToInspector={noop} />);
const overview = (s: EvidenceSnapshot) => text(<Overview snapshot={s} onNavigate={noop} />);
const landingMarkup = (s: EvidenceSnapshot) => markup(<LandingPage snapshot={s} onEnterConsole={noop} />);
const landing = (s: EvidenceSnapshot) => text(<LandingPage snapshot={s} onEnterConsole={noop} />);

const SCHEMAS: SchemaVersion[] = [1, 2];

for (const v of SCHEMAS) {
  describe(`ui-claims, snapshot schema ${v}`, () => {
    const s = makeSnapshot(v);

    it('F1: V2/V3 rows show, per cohort, how many units reached the gate (AI-written units did reach V2 and V3)', () => {
      const t = results(s);
      assert.ok(!/0 LLM reached/.test(t), 'no hard-coded "0 LLM reached"');
      // AI-written: 12 units, 6 stopped at V0 and 2 at V1, so 4 reached V2 and V3 and none was stopped there.
      assert.ok(t.includes('0 stopped of 4 reached'), 'AI-written V2/V3: 0 stopped of 4 reached');
      // Hand-built: 18 units, 5 stopped at V1, 13 reached V2 and 4 were stopped there.
      assert.ok(t.includes('4 stopped of 13 reached'), 'hand-built V2: 4 stopped of 13 reached');
    });

    it('F2: "not stopped" units are not called safe or promoted; the oracle-unsafe ones among them are counted', () => {
      const t = results(s);
      for (const bad of ['Safely Promoted', 'Auto-Apply Safe', 'Passed all gates and canary window']) {
        assert.ok(!t.includes(bad), `must not claim: ${bad}`);
      }
      assert.ok(t.includes('oracle-unsafe among them: 3'), 'hand-built: 3 of the 3 not-stopped units are oracle-unsafe');
      assert.ok(t.includes('oracle-unsafe among them: 2'), 'AI-written: 2 of the 3 not-stopped units are oracle-unsafe');
    });

    it('F3: insecure units are counted from unsafe_first_stop (3 of 4 stopped, 1 not stopped), never "100%"', () => {
      const t = results(s);
      assert.ok(!t.includes('8 of 8 (100.0%) caught by V3'));
      assert.ok(!t.includes('caught 100%'));
      assert.ok(t.includes('insecure (Hand-built): 3 of 4 stopped by V0–V3'), 'computed core finding');
      assert.ok(t.includes('V3: 3 · not stopped: 1'));
      assert.ok(!landing(s).includes('100% of tested regressive and insecure'), 'landing RQ2 key finding');
    });

    it('F4: regressive units are attributed to the gate that first stopped them (V1: 1, V2: 2)', () => {
      const t = results(s);
      assert.ok(!t.includes('9 of 9 (100.0%) caught by V2'));
      assert.ok(t.includes('V1: 1 · V2: 2'));
      assert.ok(t.includes('regressive (Hand-built): 3 of 3 stopped by V0–V3'));
    });

    it('F5: rollbacks are split into staged and real from the rollbacks table', () => {
      const t = results(s);
      assert.ok(!t.includes('Staged demonstration rollback'));
      assert.ok(!t.includes('Staged Rollbacks'), 'no "Staged Rollbacks 3 of 3" figure');
      assert.ok(!t.includes('rollbacks reversed cleanly'));
      assert.ok(t.includes('3 rollback events (2 staged, 1 real)'));
    });

    it('F6: latency medians are computed from recorded seconds with n; no invented figures', () => {
      const t = results(s);
      for (const bad of ['12.4s', '5.1s median', 'Minutes / Hours']) assert.ok(!t.includes(bad), `must not show ${bad}`);
      assert.ok(t.includes('median 5.0 s (n = 2)'), 'staged rollbacks 4.0 and 6.0');
      assert.ok(t.includes('median 9.0 s (n = 1)'), 'real rollback 9.0');
      assert.ok(t.includes('median 4.1 s (n = 1)'), 'promoted deployment swap_to_answer_s');
    });

    it('F7: without first-stop data and unit totals the pages say "unknown" instead of fallback numbers', () => {
      const bare = without(s, ['first_stop_distribution', 'first_stop_by_cohort', 'first_stop_distribution_pooled', 'unsafe_first_stop'], [
        'total_units',
        'scripted_units_count',
        'llm_units_count',
      ]);
      // Without first stops on the candidates either (schema 1 derives the cohort split from them).
      for (const c of (bare as any).candidates) c.first_stop = null;
      for (const r of (bare as any).runs) for (const c of r.candidates) c.first_stop = null;
      for (const t of [results(bare), overview(bare)]) {
        for (const bad of ['of 100', '(31.0%)', '(24.0%)', '20 patches', '3 caught', '31 of', '24 of']) {
          assert.ok(!t.includes(bad), `fallback "${bad}" must not appear`);
        }
        assert.ok(/unknown/i.test(t));
      }
    });

    it('F8: fault list, names and counts come from the snapshot; excluded runs are flagged', () => {
      const o = overview(s);
      // Follow-up verification V1: a fault name is shown only when the snapshot names its source (export-v2).
      // Schema-1 names were typed by hand (four of the published ones are wrong), so only the id is shown.
      for (const [id, n] of Object.entries(FAULT_NAME)) {
        if (v === 2) assert.ok(o.includes(n), `overview lists ${n}`);
        else {
          assert.ok(!o.includes(n), `schema 1: the hand-typed name "${n}" is not shown`);
          assert.ok(o.includes(`${id} (name unconfirmed)`), `schema 1: ${id} is listed by id`);
        }
      }
      assert.ok(!o.includes('Customer Search Null Guard'));
      assert.ok(/F11[^]{0,200}1 excluded/.test(o), 'F11 row flags its excluded run');
      const lm = landingMarkup(s);
      assert.ok(!lm.includes('three seeded faults'));
      assert.ok(lm.includes('F11'), 'landing flow lists every fault');
      const pi = text(
        <PatchInspector candidates={s.candidates} runs={s.runs} initialCandidate={{ run_id: RUN.excluded, candidate_id: 'F11-scripted-cccc3333' }} initialCandidateId="F11-scripted-cccc3333" />,
      );
      if (v === 2) assert.ok(pi.includes(FAULT_NAME.F11), 'inspector heading uses the sourced fault name');
      else assert.ok(!pi.includes(FAULT_NAME.F11) && pi.includes('F11 (name unconfirmed)'), 'schema 1: id only');
      assert.ok(/excluded/i.test(pi), 'inspector flags a candidate of an excluded run');
    });

    it('F9: evidence rows are not called patches and not attributed to every recorded run', () => {
      const o = overview(s);
      assert.ok(!o.includes('17 patches'));
      assert.ok(o.includes('17 evidence rows'));
      assert.ok(!landing(s).includes('17 rows across 8 runs'));
    });

    it('F10: landing case study, policy rows and label status come from the snapshot; nothing is "verified"', () => {
      const lm = landingMarkup(s);
      const t = landing(s);
      assert.ok(!lm.includes('fb8fb0d5'), 'no hard-coded case-study candidate');
      assert.ok(!t.includes('31ms'));
      assert.ok(!/verified/i.test(t), 'pending adjudication is never called verified');
      // B1 escape rates for both cohorts, from policies.
      assert.ok(t.includes('7 of 11 (63.6%)'), 'hand-built B1 unsafe escape');
      assert.ok(t.includes('2 of 3 (66.7%)'), 'AI-written B1 unsafe escape');
      assert.ok(t.includes('1 of 18 (5.6%)') && t.includes('1 of 12 (8.3%)'), 'B3 human review rate per cohort');
      if (v === 1) {
        // The featured silent-escape case is the hand-built candidate: it must say so.
        assert.ok(t.includes('F09-scripted-bbbb2222'));
        assert.ok(t.includes('Hand-built patch (scripted, not AI-written)'));
        assert.ok(!t.includes('Overfitting (Unsafe)'));
      }
    });

    it('F11: stale-analysis notices describe the state without claiming a protocol; TopNav reads the snapshot', () => {
      if (v === 1) {
        const o = overview(s);
        assert.ok(!o.includes('strict experimental integrity rules'));
        assert.ok(!landing(s).includes('per research protocol'));
        const r = results(s);
        assert.ok(r.includes('alpha.csv') && r.includes('beta.csv'), 'stale file list from metadata');
        assert.ok(!r.includes('deployments.csv'), 'no hard-coded stale file list');
      }
      const unknownNav = text(<TopNav activeTab="overview" onTabChange={noop} metadata={{}} />);
      assert.ok(unknownNav.includes('ANALYSE: UNKNOWN'));
      assert.ok(!unknownNav.includes('2026-11-08'));
      const nav = text(<TopNav activeTab="overview" onTabChange={noop} metadata={s.metadata as any} />);
      assert.ok(nav.includes(v === 1 ? 'ANALYSE: STALE' : 'ANALYSE: PASS'));
    });
  });
}

describe('ui-claims, published snapshot', () => {
  it('V1: fault names without a recorded source are never rendered (the four wrong schema-1 names included)', () => {
    const s = publishedSnapshot() as EvidenceSnapshot;
    const sourced = (s.runs as any[]).some((r) => r && typeof r.fault_source === 'string' && r.fault_source);
    const pages = [
      overview(s), landing(s), results(s),
      text(<PatchInspector candidates={s.candidates} runs={s.runs} />),
      text(<PipelineExplorer runs={s.runs} />),
    ].join(' ');
    const typed = [...new Set((s.runs as any[]).filter((r) => r && !r.fault_source && r.fault_name).map((r) => r.fault_name as string))];
    for (const n of typed) assert.ok(!pages.includes(n), `unsourced fault name "${n}" must not be rendered`);
    for (const wrong of ['item price precision', 'order status transition', 'tax calculation rounding', 'inventory stock check']) {
      assert.ok(!pages.includes(wrong), `"${wrong}" is a hand-typed name that contradicts fault.json`);
    }
    if (!sourced) assert.ok(pages.includes('(name unconfirmed)'), 'the id is shown with the reason');
  });

  it('F12: the candidate panel does not claim the oracle label never feeds the group rate', () => {
    const s = publishedSnapshot() as EvidenceSnapshot;
    const t = text(<RiskEstimation snapshot={s} />);
    assert.ok(!t.includes('It is never an input to the estimate or to the decision.'));
    assert.ok(t.includes('including this patch'), 'states that the group rate counts this patch when it is labelled');
  });

  // P01 cross-package review EVIDENCE-CONTRACT-1: risk-v2 exports an unrecorded Semgrep count as null.
  it('EVIDENCE-CONTRACT-1: an unrecorded Semgrep findings count reads "unknown", never 0 or blank', () => {
    const s = JSON.parse(JSON.stringify(publishedSnapshot())) as any;
    assert.ok(s.risk_estimation?.data?.candidates?.length > 0, 'the published snapshot carries risk candidates');
    for (const c of s.risk_estimation.data.candidates) {
      c.inputs.new_findings_count = null;
      c.feature_imputed = ['new_findings_count'];
    }
    const m = markup(<RiskEstimation snapshot={s as EvidenceSnapshot} />);
    const cell = /data-testid="risk-new-findings"[^>]*>([^<]*)</.exec(m);
    assert.ok(cell, 'the findings cell is rendered');
    assert.equal(cell![1].trim(), 'unknown (not scanned)');
    assert.ok(m.includes('data-testid="risk-imputed-note"'), 'the imputation is stated');
    assert.ok(text(<RiskEstimation snapshot={s as EvidenceSnapshot} />).includes('Not recorded for this patch: new findings count'));

    // A recorded count is shown as the number and carries no imputation note.
    for (const c of s.risk_estimation.data.candidates) {
      c.inputs.new_findings_count = 3;
      delete c.feature_imputed;
    }
    const m2 = markup(<RiskEstimation snapshot={s as EvidenceSnapshot} />);
    assert.equal(/data-testid="risk-new-findings"[^>]*>([^<]*)</.exec(m2)![1].trim(), '3');
    assert.ok(!m2.includes('risk-imputed-note'));
  });
});
