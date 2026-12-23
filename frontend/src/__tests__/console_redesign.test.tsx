// The research console redesign (22 December 2026): the highlighter of the patch inspector, the diff viewer, the gate
// table, and how the research pages place the figure and label their evidence as recorded, never live.
import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { count, htmlText, markup, publishedSnapshot } from './render';
import { highlightLine, highlightLines, languageOf, MAX_LINE } from '../pages/PatchInspector/highlight';
import { DiffViewer } from '../components/common/DiffViewer';
import { GateTable } from '../components/common/GateTable';
import { Overview } from '../pages/Overview/Overview';
import { PipelineExplorer } from '../pages/PipelineExplorer/PipelineExplorer';
import { PatchInspector } from '../pages/PatchInspector/PatchInspector';
import { ResearchResults } from '../pages/ResearchResults/ResearchResults';
import { RiskEstimation } from '../pages/RiskEstimation/RiskEstimation';
import { ValidationCost } from '../pages/ValidationCost/ValidationCost';
import { ACTOR_LABEL, PIPELINE_STAGES } from '../lib/stages';
import { COHORT_ORDER } from '../lib/evidence';
import type { CandidateRecord, EvidenceSnapshot } from '../types/evidence';

type Json = Record<string, any>;
const s = publishedSnapshot() as EvidenceSnapshot;
const noop = () => {};
function at<T>(path: string, render: () => T): T {
  const g = globalThis as Json;
  const before = g.location;
  g.location = new URL(path, 'http://localhost');
  try { return render(); } finally { g.location = before; }
}
const explorer = (query = '') => at(`/console/explorer${query}`, () => markup(<PipelineExplorer runs={s.runs} />));
const inspector = (query = '') => at(`/console/inspector${query}`, () => markup(<PatchInspector candidates={s.candidates} runs={s.runs} />));
const PAGES: Record<string, () => string> = {
  overview: () => markup(<Overview snapshot={s} onNavigate={noop} />),
  explorer: () => explorer(),
  inspector: () => inspector(),
  results: () => markup(<ResearchResults snapshot={s} onNavigateToExplorer={noop} onNavigateToInspector={noop} />),
  risk: () => at('/console/risk-estimation', () => markup(<RiskEstimation snapshot={s} />)),
  cost: () => markup(<ValidationCost snapshot={s} />),
};
/** The figure's anchors on a page: [source, phase, state]. */
const anchors = (html: string) => [...html.matchAll(/data-agent-state="([^"]+)" data-agent-phase="([^"]+)"[^]*?data-agent-source="([^"]+)"/g)]
  .map((m) => ({ state: m[1], phase: m[2], source: m[3] }));

describe('the highlighter of the patch inspector', () => {
  const lines = [
    '    @GetMapping("/api/orders/{id}")',
    '    public ResponseEntity<Order> get(@PathVariable long id) { return repo.findById(id).orElseThrow(); } // 404',
    '  String s = "a \\" quoted \\\\ string"; char c = \'"\'; int n = 0x1F_FF + 12L;',
    '/* opens a comment', ' * inside it', ' still inside */ int after = 1;',
    '<dependency><groupId>org.x</groupId><!-- note --></dependency>',
    'server:\n  port: 8080 # comment',
    '<img src=x onerror=alert(1)><script>alert(2)</script>',
    '\u0000\u202e odd \t tabs and unicode ✓',
    '',
  ];
  it('never changes the text: the tokens of a line join to exactly that line, in every language', () => {
    for (const language of ['java', 'xml', 'yaml', 'properties', 'text'] as const) {
      for (const line of lines) assert.equal(highlightLine(line, language).map((t) => t.text).join(''), line, `${language}: ${line}`);
      assert.deepEqual(highlightLines(lines, language).map((t) => t.map((x) => x.text).join('')), lines);
    }
  });
  it('tells keywords, types, strings, numbers, comments and annotations apart in Java', () => {
    const kinds = (line: string) => Object.fromEntries(highlightLine(line, 'java').filter((t) => t.kind !== 'plain').map((t) => [t.text.trim(), t.kind]));
    const k = kinds('@Override public Order find(long id) { return "x" + 42; } // done');
    assert.equal(k['@Override'], 'annotation');
    assert.equal(k.public, 'keyword');
    assert.equal(k.Order, 'type');
    assert.equal(k['"x"'], 'string');
    assert.equal(k['42'], 'number');
    assert.equal(k['// done'], 'comment');
  });
  it('carries a block comment from one line to the next', () => {
    const [first, middle, last] = highlightLines(['int a; /* start', 'all comment', 'end */ int b;'], 'java');
    assert.equal(first.at(-1)!.kind, 'comment');
    assert.deepEqual(middle, [{ kind: 'comment', text: 'all comment' }]);
    assert.equal(last[0].kind, 'comment');
    assert.equal(last[0].text, 'end */');
    assert.ok(last.some((t) => t.kind === 'keyword' && t.text === 'int'));
  });
  it('leaves very long lines plain and knows the languages by their file names', () => {
    const long = 'x'.repeat(MAX_LINE + 1);
    assert.deepEqual(highlightLine(long, 'java'), [{ kind: 'plain', text: long }]);
    assert.equal(languageOf('src/main/java/A.java'), 'java');
    assert.equal(languageOf('pom.xml'), 'xml');
    assert.equal(languageOf('config/decision.yaml'), 'yaml');
    assert.equal(languageOf('application.properties'), 'properties');
    assert.equal(languageOf('README.md'), 'text');
  });
});

describe('the diff viewer', () => {
  const twoFiles = [
    'diff --git a/src/A.java b/src/A.java', '--- a/src/A.java', '+++ b/src/A.java', '@@ -1,2 +1,2 @@', ' class A {', '-  int x = 1;', '+  int x = 2;',
    'diff --git a/pom.xml b/pom.xml', '--- a/pom.xml', '+++ b/pom.xml', '@@ -3 +3 @@', '-<v>1</v>', '+<v>2</v>', '',
  ].join('\n');
  it('renders a hostile patch as text, never as markup, and the source never sets HTML itself', () => {
    const html = markup(<DiffViewer diffText={'--- a/X.java\n+++ b/X.java\n@@ -1 +1 @@\n-a\n+<img src=x onerror=alert(1)><script>alert(2)</script>\n'} />);
    assert.ok(!/<img|<script/.test(html));
    assert.ok(htmlText(html).replace(/ /g, '').includes('<img src=x onerror=alert(1)><script>alert(2)</script>'.replace(/ /g, '')), 'the text is shown as it is');
    for (const file of ['src/components/common/DiffViewer.tsx', 'src/pages/PatchInspector/highlight.ts', 'src/pages/PatchInspector/PatchInspector.tsx']) {
      assert.ok(!readFileSync(join(process.cwd(), file), 'utf-8').includes('dangerouslySetInnerHTML'), file);
    }
  });
  it('offers unified and side by side as toggle buttons, unified first', () => {
    const html = markup(<DiffViewer diffText={twoFiles} />);
    const group = html.slice(html.indexOf('role="group" aria-label="Diff layout"'));
    const buttons = [...group.slice(0, group.indexOf('</div>')).matchAll(/aria-pressed="(true|false)"[^>]*>([^<]+)</g)].map((m) => [m[2], m[1]]);
    assert.deepEqual(buttons, [['Unified', 'true'], ['Side by side', 'false']]);
    assert.match(html, /Changes of src\/A\.java, unified/);
  });
  it('lists the files of a patch with more than one, with their counts, and highlights each by its own language', () => {
    const html = markup(<DiffViewer diffText={twoFiles} />);
    const nav = html.slice(html.indexOf('aria-label="Changed files"'), html.indexOf('</nav>'));
    assert.ok(nav.includes('src/A.java') && nav.includes('pom.xml'));
    assert.equal(count(nav, '<button'), 2);
    assert.match(htmlText(html), /2 files, \+2 -2/);
    assert.match(html, /<span class="font-semibold text-text">int<\/span>/, 'a Java keyword');
    assert.match(html, /<span class="font-semibold text-text">&lt;v&gt;<\/span>/, 'an XML tag');
    assert.ok(!/text-info-ink/.test(html), 'no state colour on code tokens');
  });
  it('says so where there is no diff', () => {
    assert.match(htmlText(markup(<DiffViewer diffText={null} />)), /No candidate diff available for this record\./);
  });
});

describe('the gate table', () => {
  const gates = (status: Record<string, string>) => ({ gates: Object.fromEntries(Object.entries(status).map(([g, st]) => [g, { status: st, seconds: 1.5 }])) }) as unknown as CandidateRecord;
  it('names the four gates by what they check', () => {
    const t = htmlText(markup(<GateTable label="Gates" candidate={gates({ V0: 'pass', V1: 'pass', V2: 'pass', V3: 'pass' })} />));
    for (const words of ['V0 apply + compile', 'V1 targeted test', 'V2 regression suite', 'V3 security']) assert.ok(t.includes(words), words);
  });
  it('marks a gate as passed only where the record says exactly "pass"', () => {
    const html = markup(<GateTable label="Gates" candidate={gates({ V0: 'pass', V1: 'fail', V2: 'not_run', V3: 'passed' })} />);
    const part = (gate: string) => html.slice(html.indexOf(`data-gate="${gate}"`), html.indexOf('</tbody>', html.indexOf(`data-gate="${gate}"`)));
    assert.ok(part('V0').includes('var(--success)'));
    for (const gate of ['V1', 'V2', 'V3']) assert.ok(!part(gate).includes('var(--success)'), gate);
    assert.ok(part('V1').includes('var(--danger)'));
    assert.match(htmlText(part('V2')), /NOT RUN/);
    assert.match(htmlText(part('V3')), /UNKNOWN \(passed\)/);
  });
});

describe('the research pages show recorded evidence, never live activity', () => {
  for (const [name, page] of Object.entries(PAGES)) {
    it(`${name}: one h1, said to be recorded, and a figure that is recorded or resting`, () => {
      const html = page();
      assert.equal(html.match(/<h1[\s>]/g)?.length, 1, 'exactly one h1');
      assert.match(htmlText(html), /not live/i);
      // 23 December 2026: the chip is off every page; it is said to screen readers only.
      for (const chip of html.match(/<span[^>]*data-recorded=""[^>]*>/g) ?? []) assert.match(chip, /class="sr-only"/, chip);
      assert.doesNotMatch(html, /class="chip" data-recorded/);
      const found = anchors(html);
      assert.equal(found.length, 1, `${found.length} anchors`);
      assert.ok(found.every((a) => a.source === 'recorded'), JSON.stringify(found));
      assert.ok(!/data-agent-source="live"/.test(html));
      assert.ok(!/<canvas/.test(html), 'no page draws a canvas of its own');
    });
  }
});

describe('the overview, a command center of the record', () => {
  const html = PAGES.overview();
  const t = htmlText(html);
  it('opens with the three research questions, in the snapshot\'s words, each linking to the page that answers it', () => {
    const list = html.match(/<ol[^>]*aria-label="Research questions"[^]*?<\/ol>/)?.[0] ?? '';
    const snap = publishedSnapshot() as { research_questions: Array<{ id: string; question: string }> };
    for (const q of snap.research_questions.filter((x) => ['RQ1', 'RQ2', 'RQ3'].includes(x.id))) assert.ok(htmlText(list).includes(q.question), q.id);
    assert.match(list, /href="\/console\/risk-estimation"/);
    assert.match(list, /href="\/console\/validation-cost"/);
    assert.match(t, /broken on purpose in \d+ ways \(F\d\d/, 'the faults come from the snapshot');
  });
  it('shows the ten stages in order, each with who acts in it', () => {
    const rail = html.slice(html.indexOf('aria-label="Pipeline stages, in order"'), html.indexOf('</ol>', html.indexOf('aria-label="Pipeline stages, in order"')));
    const names = [...rail.matchAll(/<span class="text-sm font-semibold leading-snug text-text">([^<]+)<\/span>/g)].map((m) => m[1].replace(/&amp;/g, '&'));
    assert.deepEqual(names, PIPELINE_STAGES.map((x) => x.name));
    for (const stage of PIPELINE_STAGES) assert.ok(htmlText(rail).includes(ACTOR_LABEL[stage.actor]));
  });
  it('counts the decisions per cohort from the candidate records, never pooled', () => {
    const panel = html.slice(html.indexOf('id="decisions-heading"'), html.indexOf('id="catches-heading"'));
    for (const decision of ['AUTO_APPLY', 'ESCALATE', 'REJECT']) {
      const box = panel.slice(panel.indexOf(`>${decision}<`));
      const numbers = [...box.matchAll(/tabular-nums text-(?:success|warning|danger)-ink">(\d+)</g)].slice(0, 2).map((m) => Number(m[1]));
      const expected = COHORT_ORDER.map((c) => s.candidates.filter((x) => x?.cohort === c && x.decision?.decision === decision).length);
      assert.deepEqual(numbers, expected, decision);
    }
  });
  it('keeps the ways into the evidence and adds the two analysis pages', () => {
    for (const words of ['Open Pipeline Explorer', 'Candidate Records in Patch Inspector', 'View Empirical Research Results & Gate Attrition']) assert.ok(t.includes(words), words);
    assert.match(html, /href="\/console\/risk-estimation"/);
    assert.match(html, /href="\/console\/validation-cost"/);
  });
});

describe('the explorer, a timeline of one recorded run', () => {
  const run = s.runs.find((r) => (r.candidates?.length ?? 0) > 0 && r.timeline_stages?.some((x) => x.status === 'pass') && r.timeline_stages?.some((x) => x.status === 'not_run'))!;
  const stageOf = (status: string) => run.timeline_stages.find((x) => x.status === status)!;
  it('gives every stage its recorded status in words', () => {
    const html = explorer(`?run=${run.run_id}`);
    const nav = html.slice(html.indexOf('aria-label="Pipeline stages"'), html.indexOf('</nav>', html.indexOf('aria-label="Pipeline stages"')));
    assert.equal(count(nav, '<button'), run.timeline_stages.length);
    assert.equal(count(nav, 'lucide-check'), run.timeline_stages.filter((x) => x.status === 'pass').length);
    assert.equal(count(htmlText(nav), 'Pass'), run.timeline_stages.filter((x) => x.status === 'pass').length);
    assert.equal(count(htmlText(nav), 'Not run'), run.timeline_stages.filter((x) => x.status === 'not_run').length);
  });
  it('lets the figure follow the open stage: its recorded phase where it passed, rest where it did not run', () => {
    const passed = stageOf('pass');
    const [a] = anchors(explorer(`?run=${run.run_id}&stage=${passed.id}`));
    assert.equal(a.source, 'recorded');
    assert.notEqual(a.phase, 'quiet');
    const [b] = anchors(explorer(`?run=${run.run_id}&stage=${stageOf('not_run').id}`));
    assert.deepEqual([b.source, b.phase], ['recorded', 'quiet']);
  });
  it('shows a duration only where the record has one', () => {
    const c = run.candidates[0];
    const timed = ['V0', 'V1', 'V2', 'V3'].map((g) => Number((c.gates as Json)[g]?.seconds)).filter((x) => x > 0);
    const html = explorer(`?run=${run.run_id}&stage=validation`);
    const t = htmlText(html);
    if (timed.length) assert.ok(t.includes('Gate time of the selected candidate'), 'the gate time is shown');
    else assert.ok(!t.includes('Gate time of the selected candidate'));
  });
});

describe('the patch inspector, a review of one recorded candidate', () => {
  it('reads the decision when one is recorded, the evidence when none is', () => {
    const decided = s.candidates.find((c) => c.decision?.decision)!;
    const [a] = anchors(inspector(`?run=${decided.run_id}&candidate=${decided.candidate_id}`));
    assert.deepEqual([a.source, a.phase], ['recorded', 'reviewing']);
    const open = s.candidates.find((c) => !c.decision?.decision);
    if (open) {
      const [b] = anchors(inspector(`?run=${open.run_id}&candidate=${open.candidate_id}`));
      assert.deepEqual([b.source, b.phase], ['recorded', 'inspecting']);
    }
  });
  it('says what an approval needs and what was recorded', () => {
    const escalated = s.candidates.find((c) => c.decision?.decision === 'ESCALATE')!;
    const t = htmlText(inspector(`?run=${escalated.run_id}&candidate=${escalated.candidate_id}`));
    assert.ok(t.includes('Required: an escalated patch deploys only after a person approves it'));
    assert.ok(t.includes(`Recorded approval ${escalated.approval_source ?? 'none recorded'}`));
  });
});
