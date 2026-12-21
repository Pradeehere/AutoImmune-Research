// Regression tests for the ledger batch "ui-behaviour" (B1-B7).
import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { text, markup, htmlText, count } from './render';
import { makeSnapshot, without, RUN, EXCLUSION_REASON, type SchemaVersion } from './fixtures';
import { PatchInspector } from '../pages/PatchInspector/PatchInspector';
import { PipelineExplorer } from '../pages/PipelineExplorer/PipelineExplorer';
import { ResearchResults } from '../pages/ResearchResults/ResearchResults';
import { Overview } from '../pages/Overview/Overview';
import { LandingPage } from '../pages/Landing/LandingPage';
import type { EvidenceSnapshot } from '../types/evidence';

const noop = () => {};

function inspector(s: EvidenceSnapshot, run_id: string, candidate_id: string, extra: Record<string, unknown> = {}) {
  const props = { candidates: s.candidates, runs: s.runs, initialCandidate: { run_id, candidate_id }, initialCandidateId: candidate_id, ...extra };
  return <PatchInspector {...(props as any)} />;
}

function explorer(s: EvidenceSnapshot, run_id: string, extra: Record<string, unknown> = {}) {
  return <PipelineExplorer {...({ runs: s.runs, initialRunId: run_id, ...extra } as any)} />;
}

/** The <button> of the run list whose markup contains the run id. */
function runRow(html: string, runId: string): string {
  const parts = html.split('<button').filter((p) => p.includes(`title="${runId}"`));
  assert.equal(parts.length, 1, `exactly one list row for ${runId}`);
  return htmlText('<button' + parts[0].split('</button>')[0]);
}

function selectOptions(html: string, id: string): string[] {
  const m = html.match(new RegExp(`<select[^>]*id="${id}"[^>]*>([^]*?)</select>`));
  assert.ok(m, `select #${id} rendered`);
  return [...m[1].matchAll(/<option[^>]*>([^]*?)<\/option>/g)].map((x) => htmlText(x[1]));
}

const SCHEMAS: SchemaVersion[] = [1, 2];

for (const v of SCHEMAS) {
  describe(`ui-behaviour, snapshot schema ${v}`, () => {
    const s = makeSnapshot(v);

    it("B1: the inspector shows the candidate's recorded model and mode, never a hard-coded model", () => {
      const t = text(inspector(s, RUN.llm, 'F02-live-1'));
      assert.ok(t.includes('qwen2.5-coder:7b'));
      assert.ok(!t.includes('gpt-oss-120b'));
      const replay = text(inspector(s, RUN.llm, 'F02-live-3'));
      assert.ok(replay.includes('qwen2.5-coder:1.5b'));
      assert.ok(replay.includes('replay'));
      assert.ok(!replay.includes('Live LLM'), 'a replayed patch is not labelled live');
      const scripted = text(inspector(s, RUN.liveDiag, 'F09-scripted-bbbb2222'));
      assert.ok(scripted.includes('Hand-built patch (scripted, not AI-written)'), 'scripted patch of a live-diagnosis run');
    });

    it('B2: missing file, decision and diff size are shown as unknown, not invented', () => {
      const t = text(inspector(s, RUN.llm, 'F02-live-3'));
      assert.ok(!t.includes('OrderService.java'), 'no invented target file');
      assert.ok(!t.includes('12 lines'), 'no invented diff size');
      assert.ok(!t.includes(', REJECT'), 'a null decision is not shown as REJECT');
      assert.ok(t.includes('No decision recorded'));
      assert.ok(!t.includes('All validation gates passed; diff bounded within diagnosed file.'), 'no invented rationale');
      assert.ok(t.includes('changed lines: unknown'));
      const zero = text(inspector(s, RUN.llm, 'F02-live-2'));
      assert.ok(zero.includes('0 changed lines'), 'a recorded 0 stays 0');
      const ex = text(explorer(s, RUN.llm, { initialStageId: 'candidate_generation' }));
      assert.ok(!ex.includes('12 lines'));
    });

    it('B3: the explorer shows recorded incident and deployment fields only, and maps snapshot stage ids', () => {
      const det = text(explorer(s, RUN.llm));
      for (const bad of ['HTTP 500 / Latency Breach', '/api/health']) assert.ok(!det.includes(bad), `no invented ${bad}`);
      assert.ok(det.includes('not recorded'));
      const dep = text(explorer(s, RUN.llm, { initialStageId: 'deployment' }));
      assert.ok(dep.includes('order-service:fx-new') && dep.includes('order-service:fx-faulty'));
      assert.ok(dep.includes('3.3 s'), 'build_s');
      assert.ok(!dep.includes('order-service:patched') && !dep.includes('order-service:healthy'));
      const val = text(explorer(s, RUN.llm, { initialStageId: 'validation' }));
      assert.ok(val.includes('V0–V3 Validation Matrix'), 'snapshot stage id "validation" renders the gate panel');
      const appr = text(explorer(s, RUN.rejected, { initialStageId: 'approval' }));
      assert.ok(!appr.includes('Escalated to engineer'), 'a REJECT is not shown as escalated');
      const health = text(explorer(s, RUN.rejected, { initialStageId: 'recovery' }));
      assert.ok(!health.includes('UP (Healthy)'), 'a run that never deployed has no healthy window');
      assert.ok(/not deployed/i.test(health));
    });

    it('B4: candidates are selected by (run_id, candidate_id); one row is selected', () => {
      const el = inspector(s, RUN.rejected, 'F09-scripted-aaaa1111');
      const t = text(el);
      assert.ok(t.includes(`Run ID: ${RUN.rejected}`), 'the record of the requested run is shown');
      // The list is a list of links to records, not a listbox: the open record is the current one (axe: aria-allowed-attr).
      assert.equal(count(markup(el), 'aria-current="true"'), 1);
      assert.equal(count(markup(el), 'aria-selected'), 0);
    });

    it('B5: outcome filter options are the recorded run outcomes; mode labels do not call scripted patches LLM', () => {
      const html = markup(explorer(s, RUN.llm));
      const opts = selectOptions(html, 'outcome-select');
      // Schema 2: the exporter's plain_outcome. Schema 1 (review R1): derived from each run's candidate rows and
      // deploy artifacts, because its plain_outcome calls runs "Auto-applied" that deployed nothing.
      const expected = new Map<string, number>();
      if (v === 2) {
        for (const r of s.runs) {
          const k = (r as any).plain_outcome as string;
          expected.set(k, (expected.get(k) ?? 0) + 1);
        }
      } else {
        expected.set('Promoted', 2);
        expected.set('Rolled back', 1);
        expected.set('Rejected', 1);
        expected.set('AUTO_APPLY decided, deployment not recorded (unknown)', 2);
        expected.set('AUTO_APPLY decided, not deployed (gates-only run)', 1);
        expected.set('No candidates', 1);
      }
      for (const [k, n] of expected) assert.ok(opts.includes(`${k} (${n})`), `option ${k} (${n}) in ${JSON.stringify(opts)}`);
      assert.equal(opts.length, expected.size + 1, `only "All Outcomes" and the outcomes above: ${JSON.stringify(opts)}`);
      const row = runRow(html, RUN.liveDiag);
      assert.ok(row.includes('AI diagnosis · hand-built patches'), row);
      assert.ok(!row.includes('Live LLM'));
      assert.ok(runRow(html, RUN.llm).includes('AI-written patches'));
      assert.ok(/excluded/i.test(runRow(html, RUN.excluded)), 'excluded run flagged in the list');
      const exT = text(explorer(s, RUN.excluded));
      assert.ok(exT.includes(EXCLUSION_REASON));
    });

    it('B6: no demo default for a missing row count; pages link to each other; a missing git block does not crash', () => {
      const lm = markup(<LandingPage snapshot={without(s, [], ['total_evidence_rows'])} onEnterConsole={noop} />);
      assert.ok(!lm.includes('128 EVIDENCE ROWS'));
      assert.ok(lm.includes('EVIDENCE ROWS: UNKNOWN'));
      const rr = text(<ResearchResults snapshot={s} onNavigateToExplorer={noop} onNavigateToInspector={noop} />);
      assert.ok(rr.includes('Open run in Pipeline Explorer') && rr.includes('Open candidate in Patch Inspector'));
      assert.ok(text(inspector(s, RUN.llm, 'F02-live-1', { onSelectRun: noop })).includes('Open run in Pipeline Explorer'));
      assert.ok(text(explorer(s, RUN.llm, { onSelectCandidate: noop })).includes('Open in Patch Inspector'));
      const noGit = without(s, [], ['git']);
      const o = text(<Overview snapshot={noGit} onNavigate={noop} />);
      assert.ok(/unknown/i.test(o));
    });
  });
}

describe('B7: error boundary and favicon', () => {
  it('index.html declares a favicon that exists', () => {
    const html = readFileSync(join(process.cwd(), 'index.html'), 'utf-8');
    assert.ok(/<link[^>]+rel="icon"[^>]+href="\/favicon\.svg"/.test(html), 'icon link');
    const svg = join(process.cwd(), 'public', 'favicon.svg');
    assert.ok(existsSync(svg), 'public/favicon.svg');
    assert.ok(readFileSync(svg, 'utf-8').includes('<svg'), 'favicon is an SVG');
  });

  it('main.tsx wraps the app in an error boundary', () => {
    const src = readFileSync(join(process.cwd(), 'src', 'main.tsx'), 'utf-8');
    assert.ok(/<ErrorBoundary[^>]*>/.test(src));
  });
});
