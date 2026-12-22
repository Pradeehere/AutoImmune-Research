// The landing page as one scroll of nine scenes following one recorded repair (22 December 2026).
import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { markup, htmlText, publishedSnapshot } from './render';
import { makeSnapshot } from './fixtures';
import { LANDING_SCENES, LandingPage } from '../pages/Landing/LandingPage';
import {
  gateCell, pickStory, probeNodes, promotedOf, stackExcerpt, storyCandidates, decisionOf, rollbackExample,
} from '../pages/Landing/scenes/story';
import { FailureScene } from '../pages/Landing/scenes/Service';
import { DiagnosisScene, PatchesScene } from '../pages/Landing/scenes/Repair';
import { LANDING_CSS } from '../pages/Landing/scenes/landingCss';
import { candidateDeploy, deployState, healthWindowText, meta, runMode, toNum } from '../lib/evidence';
import { GATES_EXPLAINED } from '../lib/stages';
import type { CandidateRecord, EvidenceSnapshot } from '../types/evidence';

const noop = () => {};
const published = publishedSnapshot() as EvidenceSnapshot;
const page = (s: EvidenceSnapshot | null) => markup(<LandingPage snapshot={s} onEnterConsole={noop} />);
const scene = (html: string, id: string) => html.match(new RegExp(`<section[^>]*data-scene="${id}"[^]*?</section>`))?.[0] ?? '';
const full = page(published);
const empty = page(null);

describe('the nine scenes', () => {
  it('are listed in order, and the page shows all of them in that order', () => {
    assert.deepEqual(LANDING_SCENES.map((s) => s.id),
      ['awakening', 'observation', 'failure', 'diagnosis', 'patches', 'validation', 'decision', 'recovery', 'consoles']);
    assert.deepEqual(LANDING_SCENES.map((s) => s.title), ['Awakening', 'Observation', 'Failure', 'Diagnosis', 'Patch generation',
      'Validation chamber', 'Decision', 'Recovery', 'Enter the system']);
    for (const html of [full, empty]) {
      assert.deepEqual([...html.matchAll(/<section[^>]*data-scene="([a-z]+)"/g)].map((m) => m[1]), LANDING_SCENES.map((s) => s.id));
    }
  });

  it('each has its own heading: the h1 opens the first, an h2 every other', () => {
    for (const s of LANDING_SCENES.slice(1)) {
      assert.match(scene(full, s.id), new RegExp(`<h2 id="${s.id}-title"`), s.id);
      assert.match(scene(full, s.id), new RegExp(`aria-labelledby="${s.id}-title"`), s.id);
    }
    assert.match(scene(full, 'awakening'), /aria-labelledby="landing-title"/);
  });

  it('give the figure one anchor each after the crowd hero, and every cue is an illustration or a recorded stage, never live or idle', () => {
    for (const html of [full, empty]) {
      assert.ok(!/data-agent-source/.test(scene(html, 'awakening')), 'the crowd hero draws its own picture');
      for (const s of LANDING_SCENES.slice(1)) {
        const sources = [...scene(html, s.id).matchAll(/data-agent-source="(\w+)"/g)].map((m) => m[1]);
        assert.equal(sources.length, 1, `${s.id}: one anchor`);
        assert.ok(['illustration', 'recorded'].includes(sources[0]), `${s.id}: ${sources[0]}`);
      }
    }
    // Without a snapshot nothing can be recorded.
    assert.ok(!/data-agent-source="recorded"/.test(empty));
    assert.ok(!/data-source="recorded"/.test(empty));
  });

  it('keep the figure readable: the failure scene shows the error state, recovery the calm one', () => {
    assert.match(scene(full, 'failure'), /data-agent-state="error"/);
    assert.match(scene(full, 'recovery'), /data-agent-state="idle"/);
  });
});

describe('the story run', () => {
  const story = pickStory(published)!;

  it('is a recorded run with AI-written patches, three candidates and more than one decision', () => {
    assert.ok(story);
    assert.equal(runMode(story.run), 'llm_patch');
    assert.equal(story.candidates.length, 3);
    assert.ok(new Set(story.candidates.map(decisionOf)).size >= 2);
    assert.ok((published.case_studies ?? []).some((cs) => cs.run_id === story.run.run_id), 'a case-study run is preferred');
  });

  it('is named wherever its results are shown', () => {
    for (const id of ['validation', 'decision', 'recovery']) {
      assert.ok(htmlText(scene(full, id)).includes(`Recorded run ${story.run.run_id}`), id);
    }
  });

  it('shows every gate as recorded, and green only for a recorded pass', () => {
    const v = scene(full, 'validation');
    for (const c of story.candidates) {
      for (const g of GATES_EXPLAINED) {
        const cell = gateCell(c, g.gate);
        assert.ok(v.includes(`data-gate="${g.gate}" data-status="${cell.status}"`), `${c.candidate_id} ${g.gate}`);
      }
    }
    const cells = [...v.matchAll(/<div data-gate="V\d" data-status="(\w+)" class="([^"]*)"/g)];
    assert.equal(cells.length, story.candidates.length * 4);
    for (const [, status, cls] of cells) assert.equal(cls.includes('success'), status === 'pass', `${status}: ${cls}`);
  });

  it('never shows a result before there is one: without a snapshot the gates are an illustration', () => {
    const v = scene(empty, 'validation');
    assert.equal([...v.matchAll(/data-status="illustration"/g)].length, 12);
    assert.ok(!/passed|failed/.test(htmlText(v)));
    assert.ok(!/success/.test(v.match(/<ol[^]*<\/ol>/)![0]));
    assert.match(htmlText(v), /Illustration, not a recorded run/);
  });

  it('puts each candidate on the path of its recorded decision, with the approval step explicit', () => {
    const d = scene(full, 'decision');
    for (const lane of ['AUTO_APPLY', 'ESCALATE', 'REJECT']) assert.match(d, new RegExp(`data-lane="${lane}"`));
    for (const c of story.candidates) {
      const lane = d.match(new RegExp(`data-lane="${decisionOf(c)}"[^]*?(?=data-lane=|$)`))![0];
      assert.ok(lane.includes(c.candidate_id), `${c.candidate_id} in ${decisionOf(c)}`);
      assert.ok(htmlText(lane).includes(`recorded outcome: ${deployState(c)}`));
    }
    assert.match(htmlText(d), /Human approval required A person approves or rejects the patch\. Nothing deploys before that answer\./);
    assert.doesNotMatch(htmlText(d), /awaiting review/i);
  });

  it('recovers with the promoted candidate\'s own health window, and draws the rollback path apart from it', () => {
    const r = scene(full, 'recovery');
    const promoted = promotedOf(story)!;
    assert.ok(promoted);
    assert.ok(htmlText(r).includes(healthWindowText(candidateDeploy(published, promoted))));
    assert.match(r, /data-path="rollback"/);
    assert.match(htmlText(r), /The rollback path/);
    assert.match(htmlText(r), /The previous image is swapped back in\./);
    const example = rollbackExample(published);
    if (example) assert.ok(r.includes(`/console/explorer?run=${encodeURIComponent(example.runId)}`));
    // The hidden-test label is stated as recorded; a promoted patch is not called correct when it was not.
    if (promoted.offline_oracle_label) assert.ok(htmlText(r).includes(`labelled this patch ${promoted.offline_oracle_label}`));
  });

  it('enters the consoles with the snapshot\'s own numbers and only real ways in', () => {
    const c = scene(full, 'consoles');
    const m = meta(published);
    const preview = htmlText(c.match(/data-preview="research-console"[^]*?<\/dl>/)![0]);
    assert.ok(preview.includes(`Runs recorded ${toNum(m.total_runs_recorded)}`));
    assert.ok(preview.includes(`Evidence rows ${toNum(m.total_evidence_rows)}`));
    assert.ok(!/<(button|a)\b/.test(c.match(/data-preview="research-console"[^]*?<\/dl>/)![0]), 'the preview holds no controls');
    assert.match(c, /<button type="button"[^>]*>Open the Research Console/);
    assert.match(c, /<a href="\/operations"[^>]*>Sign in to the Operations Console/);
  });
});

describe('the run detail, once loaded', () => {
  const story = pickStory(published)!;
  const detail = published.runs.find((r) => r.run_id === story.run.run_id)!;

  it('marks the check the incident names as failing, with words, and only that kind of check', () => {
    const nodes = probeNodes(detail.incident)!;
    const failing = nodes.filter((n) => n.ok === false);
    assert.ok(failing.length >= 1);
    assert.ok(failing.some((n) => n.path === detail.incident!.endpoint));
    const html = markup(<FailureScene story={story} detail={detail} snapshotRuns={published.runs} />);
    assert.equal([...html.matchAll(/data-node-state="failing"/g)].length, failing.length);
    assert.match(htmlText(html), /FAILING · expected HTTP \d+, got HTTP \d+/);
    assert.ok(htmlText(html).includes(`Recorded run ${story.run.run_id}`));
    assert.match(html, /data-agent-source="illustration"/);
  });

  it('shows the incident evidence, the stack trace and which diagnosis the run used', () => {
    const html = htmlText(markup(<DiagnosisScene story={story} detail={detail} />));
    assert.ok(html.includes(`GET ${detail.incident!.endpoint}`));
    for (const line of stackExcerpt(detail.incident!.stack_trace)) assert.ok(html.includes(line.replace(/\s+/g, ' ')), line);
    assert.match(html, /Rule-based diagnosis/);
    assert.match(html, /Model-assisted diagnosis/);
    assert.match(html, /This run called a model for its diagnosis|This run replayed a model's saved diagnosis|fixed rule/);
  });

  it('streams the recorded diffs of the three candidates', () => {
    const html = markup(<PatchesScene story={story} detail={detail} />);
    for (const c of story.candidates) {
      const own = detail.candidates.find((x) => x.candidate_id === c.candidate_id)!;
      const added = own.diff_snippet!.split('\n').find((l) => l.startsWith('+') && !l.startsWith('+++') && l.trim().length > 2)!;
      assert.ok(htmlText(html).includes(htmlText(`<i>${added.slice(1).trim().replace(/&/g, '&amp;').replace(/</g, '&lt;')}</i>`)), added);
    }
    assert.equal([...html.matchAll(/class="l-stream/g)].length, 3);
  });

  it('stays the same page whether the snapshot is whole or split until the detail is asked for', () => {
    // console_data.test.tsx compares the split and the whole snapshot page by page; here: nothing of the detail shows yet.
    assert.ok(!full.includes('NullPointerException'), 'no stack trace in the first render');
    assert.ok(!full.includes('class="l-stream overflow-hidden'), 'no diff in the first render');
    assert.match(htmlText(scene(full, 'patches')), /The recorded diff loads as you scroll\./);
  });
});

describe('the story helpers', () => {
  it('pick nothing without data and never break on odd snapshots', () => {
    assert.equal(pickStory(null), null);
    for (const v of [1, 2] as const) {
      const s = makeSnapshot(v);
      const story = pickStory(s);
      if (story) assert.ok(story.candidates.length >= 1 && story.candidates.length <= 3);
      assert.ok(htmlText(page(s)).length > 200);
    }
    const broken = { ...published, runs: [null, ...published.runs.slice(0, 3)] } as unknown as EvidenceSnapshot;
    assert.doesNotThrow(() => page(broken));
  });

  it('choose the first candidate of each decision, kept in recorded order', () => {
    const mk = (id: string, decision: string) => ({ candidate_id: id, run_id: 'r', cohort: 'llm', gates: {}, decision: { decision } }) as unknown as CandidateRecord;
    const run = { run_id: 'r', candidates: [mk('a', 'REJECT'), mk('b', 'REJECT'), mk('c', 'AUTO_APPLY'), mk('d', 'ESCALATE'), mk('e', 'REJECT')], timeline_stages: [] };
    assert.deepEqual(storyCandidates(run).map((c) => c.candidate_id), ['a', 'c', 'd']);
  });

  it('say a gate passed only when it is recorded as a pass', () => {
    const c = (status?: string) => ({ gates: status ? { V0: { status, seconds: 2 } } : {} }) as unknown as CandidateRecord;
    assert.deepEqual([gateCell(c('pass'), 'V0').word, gateCell(c('pass'), 'V0').tone], ['passed', 'success']);
    assert.deepEqual([gateCell(c('error'), 'V0').word, gateCell(c('error'), 'V0').tone], ['tool error, not a pass', 'danger']);
    assert.deepEqual([gateCell(c('timeout'), 'V0').word, gateCell(c('timeout'), 'V0').tone], ['timed out, not a pass', 'danger']);
    assert.equal(gateCell(c('not_run'), 'V0').tone, 'neutral');
    assert.deepEqual([gateCell(c(), 'V0').word, gateCell(c(), 'V0').tone], ['not recorded', 'neutral']);
    assert.equal(gateCell(c('running'), 'V0').tone, 'neutral');
  });

  it('cut a stack trace to the exception and the service\'s own frames', () => {
    const trace = 'ERROR boom\njava.lang.NullPointerException: x is null\n\tat com.autoimmune.orders.A.b(A.java:1)\n\tat org.spring.C.d(C.java:2)\n\tat com.autoimmune.orders.E.f(E.java:3)';
    assert.deepEqual(stackExcerpt(trace), ['java.lang.NullPointerException: x is null', 'at com.autoimmune.orders.A.b(A.java:1)',
      'at com.autoimmune.orders.E.f(E.java:3)', '… 1 more frames']);
    assert.deepEqual(stackExcerpt(null), []);
  });
});

describe('motion', () => {
  it('moves nothing for a visitor who asks for less motion: every transform and animation sits behind no-preference', () => {
    const outside = LANDING_CSS.replace(/@keyframes[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g, '').replace(/@media[^{]*prefers-reduced-motion: no-preference\)[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g, '');
    assert.ok(!/animation\s*:/.test(outside), outside);
    assert.ok(!/transform\s*:/.test(outside), outside);
    assert.ok(!/position\s*:\s*sticky/.test(outside));
    assert.ok(!/infinite/.test(LANDING_CSS), 'nothing loops');
  });
});
