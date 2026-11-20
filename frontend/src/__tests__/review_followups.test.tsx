// Regression tests for the review follow-ups R1-R9 on the console defect-fix package.
// The library and the app shell are imported as namespaces, so that a missing export fails the
// test that needs it instead of failing the whole file at bundle time.
import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { text, markup, htmlText, publishedSnapshot } from './render';
import { makeSnapshot, without, RUN } from './fixtures';
import * as ev from '../lib/evidence';
import * as AppModule from '../App';
import * as Boundary from '../components/common/ErrorBoundary';
import { TopNav } from '../components/layout/TopNav';
import { Overview } from '../pages/Overview/Overview';
import { LandingPage } from '../pages/Landing/LandingPage';
import { ResearchResults } from '../pages/ResearchResults/ResearchResults';
import { PipelineExplorer } from '../pages/PipelineExplorer/PipelineExplorer';
import type { EvidenceSnapshot, RunRecord } from '../types/evidence';

type Json = Record<string, any>;
const lib = ev as unknown as Record<string, (...args: any[]) => any>;
const noop = () => {};
const copy = (s: EvidenceSnapshot): Json => without(s, []) as unknown as Json;
const snap = (j: Json) => j as unknown as EvidenceSnapshot;

const results = (s: Json) => text(<ResearchResults snapshot={snap(s)} onNavigateToExplorer={noop} onNavigateToInspector={noop} />);
const overview = (s: Json) => text(<Overview snapshot={snap(s)} onNavigate={noop} />);
const overviewMarkup = (s: Json) => markup(<Overview snapshot={snap(s)} onNavigate={noop} />);
const landing = (s: Json) => text(<LandingPage snapshot={snap(s)} onEnterConsole={noop} />);
const landingMarkup = (s: Json) => markup(<LandingPage snapshot={snap(s)} onEnterConsole={noop} />);
const explorerMarkup = (s: Json, runId: string) => markup(<PipelineExplorer runs={s.runs} initialRunId={runId} />);

const runOf = (s: Json, id: string): Json => s.runs.find((r: Json) => r && r.run_id === id);
/** Applies `fn` to the record in snapshot.candidates and to its copy inside the run. */
function editCandidate(s: Json, runId: string, candidateId: string, fn: (c: Json) => void) {
  const hits = [...s.candidates, ...runOf(s, runId).candidates].filter((c: Json) => c.run_id === runId && c.candidate_id === candidateId);
  assert.equal(hits.length, 2, 'record found in candidates and in its run');
  hits.forEach(fn);
}

/** A run record of the schema-1 shape (no deployments list) with the given fields. */
function run1(fields: Json): RunRecord {
  return { run_id: 'fx-run', fault_id: 'F09', diag_mode: 'rule', patch_mode: 'scripted', timeline_stages: [], candidates: [], ...fields } as unknown as RunRecord;
}
const cand1 = (fields: Json): Json => ({ candidate_id: 'c', run_id: 'fx-run', cohort: 'scripted', deployed: false, rolled_back: false, outcome: null, gates: {}, decision: null, ...fields });

const PASS_ICON = /lucide-circle-check/; // CheckCircle2
const CHECK_ICON = /lucide-check(?![\w-])/; // Check

// ─── R1 ──────────────────────────────────────────────────────────────────────

describe('R1: a schema-1 run is never shown as applied or deployed without a recorded deployment', () => {
  it('the false "Auto-applied" is replaced by what the candidate rows and the artifacts record', () => {
    const s = copy(makeSnapshot(1));
    const out = (id: string) => lib.runOutcome(runOf(s, id));
    assert.equal(runOf(s, RUN.liveDiag).plain_outcome, 'Auto-applied', 'the fixture reproduces the published value');
    // Raw "finished" is the schema-1 exporter's fallback, so whether the run deployed is not recorded.
    assert.equal(out(RUN.liveDiag), 'AUTO_APPLY decided, deployment not recorded (unknown)');
    // run.json records gates_only: nothing was deployed.
    assert.equal(out(RUN.unitsScripted), 'AUTO_APPLY decided, not deployed (gates-only run)');
    assert.equal(out(RUN.rejected), 'Rejected');
    assert.equal(out(RUN.llm), 'Promoted');
    assert.equal(out(RUN.rolledBack), 'Rolled back');
    assert.equal(out(RUN.excluded), 'Promoted', 'a candidate row records the promotion');
    assert.equal(out(RUN.watch), 'No candidates');
  });

  it('schema 1: deploy-each runs, run-level artifacts and records with nothing usable', () => {
    const promoted = cand1({ deployed: true, outcome: 'promoted', decision: { decision: 'AUTO_APPLY' } });
    const rolled = cand1({ deployed: true, rolled_back: true, outcome: 'rolled_back', decision: { decision: 'AUTO_APPLY' } });
    assert.equal(lib.runOutcome(run1({ plain_outcome: 'Rolled back', outcome: 'completed', candidates: [promoted, promoted, rolled] })), 'Deployed: 2 promoted, 1 rolled back');
    assert.equal(lib.runOutcome(run1({ plain_outcome: 'Promoted', outcome: 'completed', candidates: [cand1({ deployed: true })] })), 'Deployed: 1 unknown');
    // The invented raw fallbacks "deployed" and "finished" are never shown as an outcome.
    assert.equal(lib.runOutcome(run1({ plain_outcome: 'Auto-applied', outcome: 'deployed', candidates: [] })), 'No candidates');
    assert.equal(lib.runOutcome(run1({ plain_outcome: 'Auto-applied', outcome: 'deployed', candidates: undefined })), 'unknown');
    assert.equal(lib.runOutcome(run1({ plain_outcome: 'Auto-applied', outcome: 'finished', candidates: [cand1({ decision: { decision: 'ESCALATE' } })] })), 'Escalated');
    // A run-level deploy record without a flagged candidate row is still a recorded deployment.
    assert.equal(lib.runOutcome(run1({ outcome: 'completed', candidates: [cand1({})], deploy_artifact: { outcome: 'promoted' } })), 'Promoted');
    assert.equal(lib.runOutcome(run1({ outcome: 'completed', candidates: [cand1({})], deploy_artifact: { outcome: 'rolled_back' }, rollback_artifact: { event: 'rollback' } })), 'Rolled back');
    // A candidate without a decision: only what is recorded.
    const gated = cand1({ gates: { V0: { status: 'pass' } } });
    assert.equal(lib.runOutcome(run1({ outcome: 'finished', candidates: [gated] })), 'Gates evaluated, deployment not recorded (unknown)');
    assert.equal(lib.runOutcome(run1({ outcome: 'finished', candidates: [cand1({})] })), 'unknown');
  });

  it('schema 2 shows the exporter-derived outcome as given', () => {
    const s = copy(makeSnapshot(2));
    for (const r of s.runs) assert.equal(lib.runOutcome(r), r.plain_outcome);
  });

  it('the explorer lists and filters on the derived outcome', () => {
    const s = copy(makeSnapshot(1));
    const html = explorerMarkup(s, RUN.liveDiag);
    const t = htmlText(html);
    assert.ok(!t.includes('Auto-applied'), 'no run reads "Auto-applied"');
    assert.ok(t.includes('AUTO_APPLY decided, deployment not recorded (unknown) (2)'), 'filter option with its count');
    assert.ok(t.includes('F09 (name unconfirmed), AUTO_APPLY decided, deployment not recorded (unknown)'), 'page heading of the selected run (schema 1: the hand-typed fault name is not shown)');
    assert.ok(t.includes("Outcome derived from this run's candidate rows and deploy records"), 'the page says the outcome is derived');
    const s2 = copy(makeSnapshot(2));
    assert.ok(!htmlText(explorerMarkup(s2, RUN.liveDiag)).includes('Outcome derived from'), 'schema 2 outcomes are shown as exported');
  });

  it('published snapshot: no run without a recorded deployment reads as applied, deployed, promoted or rolled back', () => {
    const s = publishedSnapshot() as Json;
    let withoutRecord = 0;
    for (const r of s.runs) {
      const recorded =
        (r.candidates ?? []).some((c: Json) => c.deployed === true || c.rolled_back === true) ||
        !!r.deploy_artifact ||
        !!r.rollback_artifact ||
        (Array.isArray(r.deployments) && r.deployments.length > 0);
      if (recorded) continue;
      withoutRecord += 1;
      const shown = lib.runOutcome(r);
      assert.ok(!/auto-applied|promoted|^deployed|rolled back/i.test(shown), `${r.run_id} deployed nothing but reads "${shown}"`);
    }
    assert.ok(withoutRecord > 0, 'the snapshot has runs without a deployment');
    const firstWithCandidates = s.runs.find((r: Json) => (r.candidates ?? []).length > 0);
    assert.ok(!htmlText(explorerMarkup(s, firstWithCandidates.run_id)).includes('Auto-applied'));
  });
});

// ─── R2 ──────────────────────────────────────────────────────────────────────

describe('R2: first-stop counts are checked, and an unreadable count is unknown', () => {
  const at = (rows: Json[], g: string) => rows.find((r) => r.stop === g)!;

  it('a non-numeric count is unknown, not 0, and so is every figure that depends on it', () => {
    const s = copy(makeSnapshot(2));
    s.first_stop_by_cohort.llm.V1 = 'n/a';
    const fs = lib.firstStops(snap(s));
    assert.equal(fs.byCohort.llm.V1, null);
    assert.ok(Array.isArray(fs.problems) && fs.problems.some((p: string) => p.includes('V1')), 'the unreadable count is reported');
    const rows = lib.funnel(fs, 'llm', 12);
    assert.deepEqual([at(rows, 'V0').stopped, at(rows, 'V0').reached], [6, 12]);
    assert.deepEqual([at(rows, 'V1').stopped, at(rows, 'V1').reached], [null, 6]);
    assert.deepEqual([at(rows, 'V2').stopped, at(rows, 'V2').reached], [null, null], 'V2 depends on the unknown V1 count');
    assert.equal(at(rows, 'V3').reached, null);
    // The other cohort is unaffected.
    assert.deepEqual([at(lib.funnel(fs, 'scripted', 18), 'V2').stopped, at(lib.funnel(fs, 'scripted', 18), 'V2').reached], [4, 13]);
    const t = results(s);
    assert.ok(!t.includes('0 stopped of 4 reached'), 'no figure computed with the unreadable count as 0');
    assert.ok(t.includes('4 stopped of 13 reached'), 'hand-built figures still shown');
    assert.ok(/data inconsistency/i.test(t), 'visible notice');
  });

  it('schema 2: counts that do not add up to the cohort units give a notice instead of numbers', () => {
    const s = copy(makeSnapshot(2));
    s.first_stop_by_cohort.llm.V0 = 5; // 11 first stops for 12 units
    const fs = lib.firstStops(snap(s));
    assert.equal(fs.byCohort, null, 'inconsistent first stops are not shown');
    assert.ok(fs.problems.some((p: string) => p.includes('11') && p.includes('12')), `reason names both numbers: ${JSON.stringify(fs.problems)}`);
    for (const t of [results(s), overview(s), landing(s)]) {
      assert.ok(/data inconsistency/i.test(t), 'visible notice');
      assert.ok(!t.includes('5 stopped of 12 reached'), 'the inconsistent count is not shown');
    }
  });

  it('schema 2: per-cohort counts that disagree with the pooled table give a notice', () => {
    const s = copy(makeSnapshot(2));
    s.first_stop_distribution_pooled.V1 += 1;
    const fs = lib.firstStops(snap(s));
    assert.equal(fs.byCohort, null);
    assert.ok(fs.problems.length > 0);
  });

  it('a category the table does not list is 0 only when the listed counts account for every unit', () => {
    const fs = lib.firstStops(makeSnapshot(2));
    assert.deepEqual(fs.problems, []);
    assert.equal(at(lib.funnel(fs, 'llm', 12), 'V2').stopped, 0, 'verified: 6 + 2 + 1 + 3 = 12 units');
    const unverified = lib.funnel(fs, 'llm', null);
    assert.equal(at(unverified, 'V2').stopped, null, 'without the unit count nothing proves the category is empty');
    assert.equal(at(unverified, 'V0').reached, null);
    assert.equal(at(unverified, 'not stopped').n, null, 'no denominator is made up from the table');
  });

  it('schema 1: a mismatch with the pooled table or with the unit counts is reported, not hidden', () => {
    const bad = copy(makeSnapshot(1));
    bad.first_stop_distribution.V0 += 1;
    const fs = lib.firstStops(snap(bad));
    assert.equal(fs.byCohort, null);
    assert.ok(Array.isArray(fs.problems) && fs.problems.length > 0, 'reason recorded');
    assert.ok(/data inconsistency/i.test(results(bad)));
    const short = copy(makeSnapshot(1));
    short.metadata.llm_units_count = 13;
    assert.equal(lib.firstStops(snap(short)).byCohort, null, '12 first stops for 13 units');
    assert.ok(/data inconsistency/i.test(overview(short)));
  });

  it('consistent snapshots, and snapshots that simply lack the data, show no notice', () => {
    const published = publishedSnapshot() as Json;
    const absent = without(makeSnapshot(2), ['first_stop_by_cohort']) as unknown as Json;
    for (const s of [copy(makeSnapshot(1)), copy(makeSnapshot(2)), published, absent]) {
      assert.deepEqual(lib.firstStops(snap(s)).problems, []);
      for (const t of [results(s), overview(s), landing(s)]) assert.ok(!/data inconsistency/i.test(t));
    }
    assert.notEqual(lib.firstStops(snap(published)).byCohort, null, 'the published first stops pass the checks');
  });
});

// ─── R3 ──────────────────────────────────────────────────────────────────────

describe('R3: schema 1 keeps only the last deployment of each run, and the page says so', () => {
  it('the promotion time carries the caveat and its n; schema 2 needs none', () => {
    const s1 = makeSnapshot(1);
    const n = lib.promotedSwapSeconds(s1).length;
    assert.equal(n, 1);
    const note = lib.deployScopeNote(s1, n);
    // Two candidate rows are recorded as promoted, but only one promoted deploy record is in the snapshot.
    assert.equal(note, 'last deployment per run only; n = 1 of 2 candidates recorded as promoted');
    assert.ok(results(copy(s1)).includes(note));
    const s2 = makeSnapshot(2);
    assert.equal(lib.deployScopeNote(s2, lib.promotedSwapSeconds(s2).length), null);
    assert.ok(!results(copy(s2)).includes('last deployment per run only'));
  });

  it('published snapshot: the caveat is shown exactly when the snapshot has no per-candidate deployments', () => {
    const s = publishedSnapshot() as Json;
    const perCandidate = s.runs.every((r: Json) => Array.isArray(r.deployments));
    assert.equal(results(s).includes('last deployment per run only'), !perCandidate);
  });
});

// ─── R4 ──────────────────────────────────────────────────────────────────────

describe('R4: a malformed runs entry does not take down the navigation', () => {
  const broken = (): Json => {
    const s = copy(makeSnapshot(2));
    s.runs.unshift(null);
    return s;
  };

  it('the console frame computes nothing from the snapshot in its own render', () => {
    const Shell = (AppModule as Json).ConsoleShell;
    assert.equal(typeof Shell, 'function', 'App exports the console frame');
    for (const tab of ['overview', 'explorer', 'inspector', 'results', 'risk-estimation', 'validation-cost']) {
      // Calling the component function builds its element tree without rendering the pages: whatever
      // throws here would throw outside the per-page error boundary.
      assert.doesNotThrow(
        () => Shell({ snapshot: broken(), activeTab: tab, explorerRunId: null, inspectorRef: null, onNavigate: noop, onOpenInExplorer: noop, onOpenInInspector: noop }),
        `tab ${tab}`,
      );
    }
  });

  it('App itself calls no snapshot accessor', () => {
    const src = readFileSync(join(process.cwd(), 'src', 'App.tsx'), 'utf-8');
    const start = src.indexOf('export const App:');
    assert.ok(start >= 0, 'App component found');
    const body = src.slice(start, src.indexOf('\n};', start));
    assert.ok(body.length > 500 && !body.includes('featuredRunId('), 'featuredRunId is not called in the body of App');
  });

  it('library accessors skip a malformed entry instead of throwing', () => {
    assert.equal(lib.featuredRunId(snap(broken())), RUN.llm);
    assert.equal(lib.runMode(null), 'unknown');
    assert.equal(lib.runOutcome(null), 'unknown');
    assert.deepEqual(lib.runOutcomeOptions([null]), [{ value: 'unknown', count: 1 }]);
  });

  it('the landing page and the overview still render', () => {
    assert.ok(landing(broken()).includes(RUN.llm), 'featured run shown');
    assert.ok(overview(broken()).length > 50);
  });

  it('an error boundary with a fallback renders the fallback, not the error block', () => {
    const EB = (Boundary as Json).ErrorBoundary;
    const b = new EB({ children: 'child', fallback: (e: Error) => `fallback: ${e.message}` });
    assert.equal(b.render(), 'child');
    b.state = EB.getDerivedStateFromError(new Error('boom'));
    assert.equal(b.render(), 'fallback: boom');
  });
});

// ─── R5 ──────────────────────────────────────────────────────────────────────

describe('R5: the featured-run badge follows the outcome', () => {
  function badge(s: Json): { tone: string | null; html: string; text: string } {
    const html = landingMarkup(s);
    const m = html.match(/<span[^>]*data-outcome-tone="([a-z]+)"[^>]*>([^]*?)<\/span>/);
    if (m) return { tone: m[1], html: m[2], text: htmlText(m[2]) };
    // Before the fix the badge had no tone: find it by the featured outcome text.
    const run = runOf(s, lib.featuredRunId(snap(s)));
    const part = html.split('<span').find((p) => htmlText('<span' + p.split('</span>')[0]) === lib.runOutcome(run)) ?? '';
    return { tone: null, html: part.split('</span>')[0], text: htmlText('<span' + part.split('</span>')[0]) };
  }
  /** The featured run falls back to the first run with candidates, whose candidate 1 gets the given state. */
  function fallbackFeatured(outcome: string | null, state: Json): Json {
    const s = without(makeSnapshot(2), ['case_studies']) as unknown as Json;
    editCandidate(s, RUN.llm, 'F02-live-1', (c) => Object.assign(c, state));
    // No AI-written promotion is left, so the first run with candidates (this one) is featured.
    const r = runOf(s, RUN.llm);
    r.plain_outcome = outcome;
    if (outcome === null) r.outcome = null;
    r.deployments = state.deployed ? [{ candidate_id: 'F02-live-1', deploy_outcome: state.deploy_outcome, deployed: true, deploy: null, rollback: null }] : [];
    r.deploy_artifact = null;
    assert.equal(lib.featuredRunId(snap(s)), RUN.llm);
    return s;
  }

  it('a recorded promotion gets the pass icon', () => {
    for (const v of [1, 2] as const) {
      const b = badge(copy(makeSnapshot(v)));
      assert.equal(b.text, 'Promoted');
      assert.equal(b.tone, 'pass', `schema ${v}`);
      assert.ok(PASS_ICON.test(b.html));
    }
  });

  it('a rolled-back, rejected or errored featured run gets a warning, never the pass icon', () => {
    const rolled = badge(fallbackFeatured('Rolled back', { deployed: true, rolled_back: true, deploy_outcome: 'rolled_back', outcome: 'rolled_back' }));
    assert.equal(rolled.text, 'Rolled back');
    assert.ok(!PASS_ICON.test(rolled.html), 'no pass icon next to "Rolled back"');
    assert.equal(rolled.tone, 'warning');
    const rejected = badge(fallbackFeatured('Rejected', { deployed: false, rolled_back: false, deploy_outcome: 'not_deployed', outcome: 'not_deployed' }));
    assert.ok(!PASS_ICON.test(rejected.html), 'no pass icon next to "Rejected"');
    assert.equal(rejected.tone, 'warning');
  });

  it('an unknown outcome is neutral', () => {
    const b = badge(fallbackFeatured(null, { deployed: null, rolled_back: null, deploy_outcome: 'unknown', outcome: 'unknown' }));
    assert.equal(b.text, 'unknown');
    assert.ok(!PASS_ICON.test(b.html), 'no pass icon next to "unknown"');
    assert.equal(b.tone, 'neutral');
  });

  it('the tone needs a recorded promotion, not just the word', () => {
    assert.equal(lib.runOutcomeTone(runOf(copy(makeSnapshot(2)), RUN.llm)), 'pass');
    const claimed = fallbackFeatured('Promoted', { deployed: false, rolled_back: false, deploy_outcome: 'not_deployed', outcome: 'not_deployed' });
    assert.equal(lib.runOutcomeTone(runOf(claimed, RUN.llm)), 'neutral', '"Promoted" without a promoted candidate or deploy record');
    assert.equal(lib.runOutcomeTone(run1({ deployments: [], plain_outcome: 'Deployed: 2 promoted, 1 rolled back' })), 'warning');
    assert.equal(lib.runOutcomeTone(run1({ deployments: [], plain_outcome: 'No candidates', outcome: 'error' })), 'warning');
    assert.equal(lib.runOutcomeTone(run1({ deployments: [], plain_outcome: 'AUTO_APPLY decided, not deployed (gates-only run)' })), 'neutral');
    assert.equal(lib.runOutcomeTone(null), 'neutral');
  });
});

// ─── R6 ──────────────────────────────────────────────────────────────────────

describe('R6: regenerate instructions work in Windows PowerShell 5.1', () => {
  it('two separate commands, no shell operator, and the approval step is named', () => {
    const props = { activeTab: 'overview', onTabChange: noop, metadata: makeSnapshot(1).metadata, initialAnalyseOpen: true };
    const html = markup(<TopNav {...(props as any)} />);
    const t = htmlText(html);
    assert.ok(t.includes('How to regenerate outputs'), 'the dialog is rendered');
    assert.ok(!t.includes('&&'), 'no && (a parse error in Windows PowerShell 5.1)');
    const codes = [...html.matchAll(/<code[^>]*>([^]*?)<\/code>/g)].map((m) => htmlText(m[1]));
    assert.ok(codes.includes('python analyse.py'), `first command on its own line: ${JSON.stringify(codes)}`);
    assert.ok(codes.includes('python tools/export_ui_data.py'), 'second command on its own line');
    assert.match(t, /only after (a )?human approval/i);
    assert.match(t, /Phase 1 comparison/);
  });
});

// ─── R7 ──────────────────────────────────────────────────────────────────────

describe('R7: hand-written case-study titles are not shown as findings', () => {
  const HAND_WRITTEN = ['Fixture: all gates pass but the patch is wrong', 'fixture subtitle one', 'Fixture: AI patch promoted', 'fixture subtitle two'];

  it('schema 1: a heading derived from the candidate record replaces title and subtitle', () => {
    const s = copy(makeSnapshot(1));
    for (const [page, html] of [['results', markup(<ResearchResults snapshot={snap(s)} />)], ['overview', overviewMarkup(s)], ['landing', landingMarkup(s)]] as const) {
      for (const bad of HAND_WRITTEN) assert.ok(!html.includes(bad), `${page} must not show "${bad}"`);
    }
    assert.ok(results(s).includes('F09-scripted-bbbb2222: AUTO_APPLY, not deployed'), 'results heading');
    const o = overviewMarkup(s);
    assert.ok(o.includes('F09-scripted-bbbb2222: AUTO_APPLY, not deployed') && o.includes('F02-live-1: AUTO_APPLY, promoted'), 'carousel cards');
    assert.ok(landing(s).includes('F09-scripted-bbbb2222: AUTO_APPLY, not deployed'), 'landing case');
    assert.deepEqual(lib.caseStudyHeading(snap(s), s.case_studies[0]), {
      title: 'F09-scripted-bbbb2222: AUTO_APPLY, not deployed',
      subtitle: `Fault F09 · run ${RUN.liveDiag}`,
      derived: true,
    });
    const orphan = { ...s.case_studies[0], candidate_id: 'missing' };
    assert.equal(lib.caseStudyHeading(snap(s), orphan).title, 'missing: candidate record not found (decision and outcome unknown)');
  });

  it('schema 2: the exporter derives title and subtitle from its selection rule, so they are shown', () => {
    const s = copy(makeSnapshot(2));
    const t = results(s);
    assert.ok(t.includes('LLM patch auto-applied and promoted, oracle label correct'));
    assert.equal(lib.caseStudyHeading(snap(s), s.case_studies[0]).derived, false);
  });

  it('published snapshot: its case-study titles appear only if the exporter derived them', () => {
    const s = publishedSnapshot() as Json;
    const derivedByExporter = lib.schemaVersion(snap(s)) >= 2;
    const pages = [markup(<ResearchResults snapshot={snap(s)} />), overviewMarkup(s), landingMarkup(s)].map(htmlText).join(' ');
    assert.ok(s.case_studies.length > 0);
    for (const cs of s.case_studies) {
      if (derivedByExporter) continue;
      assert.ok(!pages.includes(cs.title), `hand-written title shown: ${cs.title}`);
      assert.ok(!pages.includes(cs.subtitle), `hand-written subtitle shown: ${cs.subtitle}`);
    }
    if (derivedByExporter) assert.ok(pages.includes(s.case_studies[0].title));
  });
});

// ─── R8 ──────────────────────────────────────────────────────────────────────

describe('R8: an unrecognised timeline stage status is unknown, never a pass', () => {
  function stageButton(html: string, name: string): string {
    const parts = html.split('<button').filter((p) => p.split('</button>')[0].includes(`>${name}<`));
    assert.equal(parts.length, 1, `one stage button named ${name}`);
    return '<button' + parts[0].split('</button>')[0];
  }

  it('status kinds', () => {
    const kind = (x: unknown) => lib.stageStatusKind(x);
    assert.equal(kind('pass'), 'pass');
    assert.deepEqual([kind('fail'), kind('error')], ['fail', 'fail']);
    assert.deepEqual([kind('timeout'), kind('escalate')], ['warning', 'warning']);
    assert.deepEqual([kind('skipped'), kind('not_run')], ['skipped', 'skipped']);
    for (const odd of ['unknown', '', null, undefined, 'passed', 'PASS', 'ok', 'weird_status', 7]) assert.equal(kind(odd), 'unknown', `status ${String(odd)}`);
  });

  it('the stage list shows "Unknown" with the raw value and a neutral icon', () => {
    const s = copy(makeSnapshot(2));
    const stages = runOf(s, RUN.llm).timeline_stages;
    stages[2] = { id: 'diagnosis', name: 'Fixture Odd Stage', status: 'weird_status', details: '' };
    stages[3] = { id: 'candidate_generation', name: 'Fixture Passed Stage', status: 'passed', details: '' };
    const html = explorerMarkup(s, RUN.llm);
    for (const [name, raw] of [['Fixture Odd Stage', 'weird_status'], ['Fixture Passed Stage', 'passed']]) {
      const b = stageButton(html, name);
      assert.ok(!CHECK_ICON.test(b), `${name}: no pass icon`);
      const t = htmlText(b);
      assert.ok(/unknown/i.test(t), `${name} reads unknown: ${t}`);
      assert.ok(t.includes(raw), `${name} shows the raw value: ${t}`);
    }
    assert.ok(CHECK_ICON.test(stageButton(html, 'Fault Detection')), 'a recorded pass keeps the pass icon');
    assert.ok(!CHECK_ICON.test(stageButton(html, 'Human Approval')), 'a skipped stage has no pass icon');
  });
});

// ─── R9 ──────────────────────────────────────────────────────────────────────

describe('R9: the test runner is discoverable and its dependency is declared', () => {
  const read = (...p: string[]) => JSON.parse(readFileSync(join(process.cwd(), ...p), 'utf-8'));

  it('npm scripts run the component and browser tests', () => {
    const pkg = read('package.json');
    assert.equal(pkg.scripts.test, 'node tests/run-tests.mjs');
    assert.equal(pkg.scripts['test:e2e'], 'node tests/e2e/regressions.e2e.mjs');
  });

  it('esbuild is a declared devDependency at the installed version, in package.json and the lock file', () => {
    const pkg = read('package.json');
    const installed = read('node_modules', 'esbuild', 'package.json').version;
    const declared = pkg.devDependencies.esbuild;
    assert.ok(declared, 'esbuild is declared');
    assert.equal(String(declared).replace(/^[\^~]/, ''), installed);
    const lock = read('package-lock.json');
    assert.equal(lock.packages[''].devDependencies.esbuild, declared, 'lock file root entry');
    assert.equal(lock.packages['node_modules/esbuild'].version, installed, 'locked version');
  });
});

describe('V2 (follow-up verification): gate and decision badges', () => {
  it('only the exact pipeline values look positive; look-alikes are unknown with their raw text', async () => {
    const { StatusBadge } = await import('../components/common/StatusBadge');
    const html = (s: string) => markup(<StatusBadge status={s} />);
    assert.ok(html('pass').includes('PASS') && html('pass').includes('success'), 'pass');
    assert.ok(html('AUTO_APPLY').includes('success') && html('promoted').includes('success'));
    for (const look of ['passed', 'PASS', ' pass ', 'Pass', 'auto_apply', 'PROMOTED']) {
      const h = html(look);
      assert.ok(!h.includes('success'), `"${look}" must not get the pass colours`);
      assert.ok(h.includes('UNKNOWN'), `"${look}" reads unknown`);
    }
    assert.ok(html('fail').includes('FAIL') && html('REJECT').includes('REJECT'));
  });
});
