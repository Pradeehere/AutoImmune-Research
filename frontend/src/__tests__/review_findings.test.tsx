// One block per finding of the independent console review of December 2026 that can be checked without a browser.
// The rest is in tests/e2e/checks-research.mjs and checks-operations.mjs. Expected values come from the snapshot.
import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { count, htmlText, markup, publishedSnapshot, text } from './render';
import { makeSnapshot, RUN } from './fixtures';
import {
  UNKNOWN, deployState, featuredCandidate, fmtGateSeconds, gateFinding, filterCandidates, filterRuns, isReplayed, judgedPatches, researchQuestion,
  runModeLabel, runOutcome,
} from '../lib/evidence';
import { operationsTitle } from '../lib/routes';
import { placeLabels } from '../components/research/charts';
import { GateTable } from '../components/common/GateTable';
import { Overview } from '../pages/Overview/Overview';
import { LandingPage } from '../pages/Landing/LandingPage';
import { ResearchResults } from '../pages/ResearchResults/ResearchResults';
import { PipelineExplorer } from '../pages/PipelineExplorer/PipelineExplorer';
import { PatchInspector } from '../pages/PatchInspector/PatchInspector';
import { RiskEstimation } from '../pages/RiskEstimation/RiskEstimation';
import { ValidationCost } from '../pages/ValidationCost/ValidationCost';
import type { CandidateRecord, EvidenceSnapshot, RunRecord } from '../types/evidence';

type Json = Record<string, any>;
const s = publishedSnapshot() as EvidenceSnapshot;
const j = s as unknown as Json;
const noop = () => {};
/** Renders with the page's address set to `path`. */
function at<T>(path: string, render: () => T): T {
  const g = globalThis as Json;
  const before = g.location;
  g.location = new URL(path, 'http://localhost');
  try { return render(); } finally { g.location = before; }
}
const explorer = (query = '') => at(`/console/explorer${query}`, () => markup(<PipelineExplorer runs={s.runs} />));
const inspector = (query = '') => at(`/console/inspector${query}`, () => markup(<PatchInspector candidates={s.candidates} runs={s.runs} />));
const heading = (html: string) => htmlText(html.match(/<h1[^]*?<\/h1>/)?.[0] ?? '');
const PAGES: Record<string, () => string> = {
  landing: () => markup(<LandingPage snapshot={s} onEnterConsole={noop} />),
  overview: () => markup(<Overview snapshot={s} onNavigate={noop} />),
  results: () => markup(<ResearchResults snapshot={s} onNavigateToExplorer={noop} onNavigateToInspector={noop} />),
  risk: () => markup(<RiskEstimation snapshot={s} />),
  cost: () => markup(<ValidationCost snapshot={s} />),
};
const everyRun = { fault: 'ALL', mode: 'ALL', outcome: 'ALL', q: '', sort: '' };
const noCandidates = s.runs.filter((r) => (r.candidates?.length ?? 0) === 0) as unknown as Json[];

describe('1, 2: the list and the record beside it agree, and a wrong link says so', () => {
  it('a link to a run or a candidate that is not in the snapshot opens no other one', () => {
    for (const html of [explorer('?run=no-such-run'), inspector('?run=no-such-run&candidate=x')]) {
      assert.match(heading(html), /Not Found$/);
      assert.ok(htmlText(html).includes('no-such-run'), 'the name in the link is repeated');
      assert.equal(count(html, 'aria-current="true"'), 0, 'no row is marked as open');
    }
    const c = s.candidates[0];
    assert.match(heading(inspector(`?run=${c.run_id}&candidate=no-such-candidate`)), /Not Found$/, 'a known run does not hide a wrong candidate');
  });
  it('a run that exists, with a candidate that does not, shows the run and names the missing candidate', () => {
    const t = htmlText(explorer(`?run=${s.candidates[0].run_id}&candidate=no-such-candidate`));
    assert.ok(t.includes('no-such-candidate'));
  });
  it('filters that leave nothing leave no record either', () => {
    for (const html of [explorer('?q=zzzz'), inspector('?q=zzzz')]) assert.match(heading(html), /^No Matching/);
  });
  it('without a name the record that opens is one of the list', () => {
    const runs = new Map(s.runs.map((r) => [r.run_id, r]));
    const listed = filterCandidates(s.candidates, runs, { fault: 'ALL', cohort: 'scripted', decision: 'REJECT', q: '', sort: '' });
    const html = inspector('?cohort=scripted&decision=REJECT');
    assert.equal(count(html, 'aria-current="true"'), 1);
    const [, id, run] = /Candidate ID: (\S+).*?Run ID: (\S+)/.exec(htmlText(html)) ?? [];
    assert.ok(listed.length > 0 && listed.some((c) => c.candidate_id === id && c.run_id === run), `${run}/${id}`);
  });
  it('a case study that is not in the snapshot is named', () => {
    assert.ok(htmlText(at('/console/results?case=no-such-case', PAGES.results)).includes('There is no case study no-such-case in this snapshot'));
  });
});

describe('3: a run without candidates says how it ended', () => {
  it('in words from its recorded outcome and error, or that the cause is not recorded', () => {
    assert.ok(noCandidates.length > 0);
    for (const run of noCandidates) {
      const label = runOutcome(run as RunRecord);
      const type = /\((\w+)\)\s*$/.exec(run.outcome_detail ?? '')?.[1];
      assert.notEqual(label, 'No candidates', `${run.run_id} (${run.outcome}: ${run.outcome_detail})`);
      if (run.outcome === 'error' && type) assert.equal(label.replace(/\W/g, '').toLowerCase(), `failed${type}`.toLowerCase());
      if (run.outcome === 'error' && !type) assert.match(label, /not recorded/);
      assert.doesNotMatch(label, /promoted|deployed|auto-applied|rolled back/i);
    }
  });
  it('and the page repeats the recorded sentence', () => {
    const run = noCandidates.find((r) => r.outcome === 'error' && r.outcome_detail)!;
    assert.ok(htmlText(explorer(`?run=${run.run_id}`)).includes(run.outcome_detail.replace(/\s+/g, ' ').trim()));
  });
});

describe('4: one wording of the research questions', () => {
  it('every page that names a question uses the text of the snapshot', () => {
    const uses: Record<string, string[]> = { landing: ['RQ1', 'RQ2', 'RQ3'], overview: ['RQ1', 'RQ2', 'RQ3'], results: ['RQ1', 'RQ2', 'RQ3'], risk: ['RQ2'], cost: ['RQ3'] };
    for (const [page, ids] of Object.entries(uses)) {
      const shown = htmlText(PAGES[page]());
      for (const id of ids) assert.ok(shown.includes(researchQuestion(s, id)!.question), `${page} asks ${id} in other words`);
    }
  });
  it('and none is made up when the snapshot has none', () => {
    const without = { ...j, research_questions: undefined } as unknown as EvidenceSnapshot;
    assert.equal(researchQuestion(without, 'RQ1'), null);
    assert.doesNotMatch(text(<ResearchResults snapshot={without} onNavigateToExplorer={noop} onNavigateToInspector={noop} />), /What validation evidence/);
  });
});

describe('8: a gate says what it found, not the last lines of its log', () => {
  const failed = 'Running shop.OrderTest\nTests run: 3, Failures: 1, Errors: 0, Skipped: 0\n[ERROR]   OrderTest.total:21 expected: <2> but was: <1>\n[INFO] BUILD FAILURE';
  it('counts the tests and quotes the failure', () => {
    const found = gateFinding('fail', failed, 'Target test passes');
    assert.match(found, /3 tests?.*1 fail/i);
    assert.match(found, /expected: <2> but was: <1>/);
    assert.doesNotMatch(found, /BUILD FAILURE|\[ERROR\]/);
  });
  it('every recorded log that names a failed test is summed up with that test', () => {
    let checked = 0;
    for (const c of s.candidates) for (const g of Object.values(c.gates ?? {})) {
      const test = g?.status === 'fail' ? /^\[ERROR\] {3}(\w+\.\w+):\d+/m.exec(g.log_tail ?? '')?.[1] : undefined;
      if (!test) continue;
      checked += 1;
      assert.ok(gateFinding('fail', g!.log_tail, 'passed').includes(test), `${c.run_id}/${c.candidate_id}: ${test}`);
    }
    assert.ok(checked > 0);
  });
  it('a gate that did not run, timed out or broke is never described as passed', () => {
    for (const status of ['not_run', 'timeout', 'error', 'fail', 'weird']) assert.doesNotMatch(gateFinding(status, '', 'Target test passes'), /^Target test passes/);
  });
  it('the whole log stays available', () => {
    const gates = { V0: { status: 'pass', seconds: 3, log_tail: 'ok' }, V1: { status: 'fail', seconds: 4, log_tail: failed } } as unknown as CandidateRecord['gates'];
    const html = markup(<GateTable label="Gates" candidate={{ gates } as unknown as CandidateRecord} />);
    assert.match(html, /<details/);
    assert.ok(htmlText(html).includes('BUILD FAILURE'));
  });
});

describe('9: replayed answers are not shown as a call to a model', () => {
  it('every run with a replayed diagnosis or patch says so', () => {
    const replayed = s.runs.filter((r) => isReplayed(r));
    assert.ok(replayed.length > 0);
    for (const r of s.runs) {
      const o = r as unknown as Json;
      assert.equal(isReplayed(r), o.diag_mode === 'replay' || o.patch_mode === 'replay');
      assert.equal(/replayed/.test(runModeLabel(r)), isReplayed(r), r.run_id);
    }
  });
  it('the two AI filters share out exactly the runs of the AI-written one', () => {
    const ids = (mode: string) => filterRuns(s.runs, { ...everyRun, mode }).map((r) => r.run_id);
    const [all, live, replay] = [ids('llm_patch'), ids('llm_patch_live'), ids('llm_patch_replay')];
    assert.ok(live.length > 0 && replay.length > 0);
    assert.deepEqual([...live, ...replay].sort(), [...all].sort());
    assert.ok(s.runs.filter((r) => live.includes(r.run_id)).every((r) => (r as unknown as Json).patch_mode === 'live'));
  });
});

describe('10, 11: the landing page claims and links what is recorded', () => {
  it('states how many patches have a verdict, per cohort', () => {
    const shown = text(<LandingPage snapshot={s} onEnterConsole={noop} />);
    for (const cohort of ['llm', 'scripted'] as const) {
      const n = judgedPatches(s, cohort);
      assert.ok(n !== null && shown.includes(String(n)));
    }
  });
  it('the featured example links to its own run', () => {
    const c = featuredCandidate(s)!;
    assert.equal(c.cohort, 'llm');
    assert.ok(PAGES.landing().includes(`/console/explorer?run=${encodeURIComponent(c.run_id)}`));
  });
});

describe('13: chart labels', () => {
  const area = { left: 0, top: 0, right: 300, bottom: 200 };
  const apart = (labels: ReturnType<typeof placeLabels>) => labels.every((a, i) => labels.slice(i + 1).every((b) =>
    a.left + a.width <= b.left || b.left + b.width <= a.left || a.top + a.height <= b.top || b.top + b.height <= a.top));
  it('stay inside the chart and off each other, also for points in one place', () => {
    for (const points of [
      [{ x: 150, y: 100, r: 5, text: '3 of 7' }, { x: 152, y: 101, r: 5, text: '2 of 5' }, { x: 149, y: 99, r: 5, text: '11 of 18' }],
      [{ x: 299, y: 1, r: 6, text: '100%' }, { x: 1, y: 199, r: 6, text: '0%' }],
    ]) {
      const placed = placeLabels(points, area);
      assert.equal(placed.length, points.length);
      assert.ok(apart(placed), JSON.stringify(placed));
      for (const l of placed) assert.ok(l.left >= 0 && l.top >= 0 && l.left + l.width <= area.right && l.top + l.height <= area.bottom, JSON.stringify(l));
    }
  });
});

describe('13: labels of a curve', () => {
  it('do not lie on the curve', () => {
    const curve = [{ x: 20, y: 100 }, { x: 120, y: 100 }, { x: 220, y: 100 }];
    const placed = placeLabels(curve.map((p) => ({ ...p, r: 4, text: 'V1 4/7' })), { left: 0, top: 0, right: 300, bottom: 200 }, [curve]);
    for (const l of placed) assert.ok(l.top + l.height <= 100 || l.top >= 100 || l.left >= 220, JSON.stringify(l));     // 220: the end of the curve
  });
});

describe('15: every Operations view has its own title', () => {
  it('and a record is named by its id', () => {
    const id = '00000000-0000-4000-8000-000000000001';
    const titles = [operationsTitle('overview', null), operationsTitle('approvals', null), operationsTitle('releases', null), operationsTitle('jobs', null),
      operationsTitle('releases', id), operationsTitle('jobs', id)];
    assert.equal(new Set(titles).size, titles.length, titles.join(' | '));
  });
});

describe('17, 18: results', () => {
  it('no section title appears twice', () => {
    const titles = [...PAGES.results().matchAll(/<h2[^]*?<\/h2>/g)].map((m) => htmlText(m[0]));
    assert.ok(titles.length > 3);
    assert.equal(new Set(titles).size, titles.length, titles.join(' | '));
  });
  it('the address opens a case study and a candidate of the risk page', () => {
    const cs = (j.case_studies as Json[]).at(-1)!;
    const html = at(`/console/results?case=${encodeURIComponent(cs.id)}`, PAGES.results);
    const pressed = html.split('<button').filter((b) => b.split('>')[0].includes('aria-pressed="true"'));
    assert.equal(pressed.length, 1);
    assert.ok(htmlText(`<button${pressed[0].split('</button>')[0]}`).includes(cs.title));
    assert.match(htmlText(at('/console/risk-estimation?candidate=no-such-candidate', PAGES.risk)), /no-such-candidate/);
  });
});

describe('19: what opens first', () => {
  it('the newest run heads the list; the order of the snapshot can be chosen', () => {
    const order = (sort: string) => filterRuns(s.runs, { ...everyRun, sort }).map((r) => r.run_id);
    const times = filterRuns(s.runs, everyRun).map((r) => Date.parse(r.started_at ?? '') || 0);
    assert.ok(times.length === s.runs.length && times.every((t, i) => i === 0 || t <= times[i - 1]), 'newest first');
    assert.deepEqual(order('snapshot'), s.runs.map((r) => r.run_id));
  });
});

describe('20: small wordings', () => {
  it('an escalation nobody answered is not "awaiting review"', () => {
    for (const c of s.candidates) assert.doesNotMatch(deployState(c), /awaiting/i);
    const page = PAGES.landing() + PAGES.overview() + PAGES.results();
    assert.doesNotMatch(htmlText(page), /awaiting review/i);
  });
  it('a gate without a recorded time says so, and an executed gate never reads 0 s', () => {
    assert.match(fmtGateSeconds('pass', 0), /not timed/);
    assert.equal(/\b0(\.0)? ?s\b/.test(fmtGateSeconds('pass', 0)), false);
  });
  it('no fault name repeats its own id', () => {
    for (const html of Object.values(PAGES)) assert.doesNotMatch(htmlText(html()), /\b(F\d\d)\b[ :·-]+\1\b/);
  });
  it('the fixture snapshot keeps its featured run', () => assert.ok(htmlText(at(`/console/explorer?run=${RUN.llm}`, () => markup(<PipelineExplorer runs={makeSnapshot(2).runs} />))).includes(RUN.llm)));
  it('an unknown outcome stays unknown', () => assert.equal(runOutcome(null as unknown as RunRecord), UNKNOWN));
});
