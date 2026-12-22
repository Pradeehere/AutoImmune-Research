// The split evidence files, the addresses, the diff reader, the stage list and the operations console's own logic.
import { afterEach, describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { markup, publishedSnapshot, text } from './render';
import { compareWithCheckout, splitSnapshot } from '../../build/split-snapshot.mjs';
import { joinCore, loadSnapshot } from '../lib/data';
import { snapshotCurrency } from '../lib/evidence';
import { consolePath, matchRoute, operationsPath, OPERATIONS_VIEWS } from '../lib/routes';
import { parseDiff, sideBySide, tokenize } from '../lib/diff';
import { PIPELINE_STAGES } from '../lib/stages';
import { DiffViewer } from '../components/common/DiffViewer';
import { LoadError } from '../components/common/PageStates';
import { Overview } from '../pages/Overview/Overview';
import { ResearchResults } from '../pages/ResearchResults/ResearchResults';
import { RiskEstimation } from '../pages/RiskEstimation/RiskEstimation';
import { ValidationCost } from '../pages/ValidationCost/ValidationCost';
import { LandingPage } from '../pages/Landing/LandingPage';
import { mergeEvents, readMessages } from '../pages/Operations/client';
import { eventLink, eventText, jobLabel, releaseSteps, validationSteps, whyNoVerdict,
  type JobDetail, type PlatformEvent, type Release, type Session } from '../pages/Operations/model';
import { readPatchFile } from '../pages/Operations/Work';
import type { EvidenceSnapshot } from '../types/evidence';

const full = publishedSnapshot() as EvidenceSnapshot;
const split = splitSnapshot(full);
const core = JSON.parse(JSON.stringify(split.core)) as EvidenceSnapshot;

describe('the evidence that public/theme.js asks for before the app arrives', () => {
  const theme = readFileSync('public/theme.js', 'utf-8');
  /** Runs theme.js as the browser does, with `answer` as the network; returns the addresses asked for and the links made. */
  const startEarly = (answer: (url: string) => Promise<Response>) => {
    const asked: string[] = [];
    const links: string[] = [];
    const ask = (url: string) => { asked.push(url); return answer(url); };
    const early = JSON.stringify({ '/console': ['/assets/app.js', '/data/core.json'] });
    new Function('window', 'document', 'location', 'localStorage', 'fetch', theme)(
      globalThis.window ?? globalThis,
      { documentElement: { setAttribute: () => undefined }, currentScript: { getAttribute: () => early }, head: { appendChild: (link: { rel: string; href: string }) => links.push(`${link.rel} ${link.href}`) }, createElement: () => ({}) },
      { pathname: '/console/' }, { getItem: () => 'dark' }, ask);
    globalThis.fetch = ask as unknown as typeof fetch;
    return { asked, links };
  };
  const good = () => Promise.resolve(new Response(JSON.stringify(full)));
  const real = globalThis.fetch;
  globalThis.window ??= globalThis as never;
  afterEach(() => { globalThis.fetch = real; });

  it('is loaded once, and again only for a second attempt', async () => {
    const { asked, links } = startEarly(good);
    assert.deepEqual([asked, links], [['/data/core.json'], ['modulepreload /assets/app.js']]);
    await loadSnapshot();
    assert.equal(asked.length, 1);
    await loadSnapshot();
    assert.equal(asked.length, 2);
  });
  it('shows an early failure to the app, and a second attempt can work', async () => {
    let down = true;
    const { asked } = startEarly(() => (down ? Promise.reject(new TypeError('no network')) : good()));
    await new Promise((wait) => setTimeout(wait, 5));                    // an unhandled rejection would end the test run here
    await assert.rejects(loadSnapshot(), /no network/);
    down = false;
    assert.equal((await loadSnapshot()).runs.length, full.runs.length);
    assert.equal(asked.length, 2);
  });
});

describe('the split evidence files', () => {
  it('keep every run record byte for byte, under a name made from its content', () => {
    assert.equal(split.details.size, full.runs.length);
    for (const [i, run] of core.runs.entries()) {
      const file = (run as unknown as { detail_file: string }).detail_file;
      const body = split.details.get(file)!;
      assert.equal(file, `run-${createHash('sha256').update(body).digest('hex').slice(0, 16)}.json`);
      assert.deepEqual(JSON.parse(body), full.runs[i]);
    }
  });

  it('show exactly the same summary pages as the whole snapshot', () => {
    const joined = joinCore(core);
    const nothing = () => {};
    const pages: Array<[string, (s: EvidenceSnapshot) => React.ReactElement]> = [
      ['overview', (s) => <Overview snapshot={s} onNavigate={nothing} onOpenRun={nothing} />],
      ['results', (s) => <ResearchResults snapshot={s} onNavigateToExplorer={nothing} onNavigateToInspector={nothing} />],
      ['risk', (s) => <RiskEstimation snapshot={s} />],
      ['cost', (s) => <ValidationCost snapshot={s} />],
      ['landing', (s) => <LandingPage snapshot={s} onEnterConsole={nothing} />],
    ];
    for (const [name, page] of pages) assert.equal(markup(page(joined)), markup(page(full)), name);
  });

  it('are far smaller than the snapshot they come from', () => {
    assert.ok(JSON.stringify(split.core).length < 0.2 * JSON.stringify(full).length);
  });

  it('never carry an offline label into the first download without its candidate being shown with it already', () => {
    // The oracle label is published on purpose; the reviewers' free-text note belongs to the detail only.
    assert.ok(core.candidates.every((c) => !('offline_oracle_note' in c)));
  });
});

describe('the status of the snapshot', () => {
  const at = (build_check?: unknown) => snapshotCurrency({ build_check } as Record<string, unknown>).state;
  it('is current only when the build compared it with the checkout and nothing had changed', () => {
    assert.equal(at({ unexported_runs: [], evidence_matches: true }), 'current');
    assert.equal(at({ unexported_runs: ['run-1'], evidence_matches: true }), 'outdated');
    assert.equal(at({ unexported_runs: [], evidence_matches: false }), 'outdated');
    assert.equal(at({ unexported_runs: null, evidence_matches: null }), 'unverified');
    assert.equal(at(undefined), 'unverified');
  });

  it('is compared with the run directories and the evidence file of the checkout', () => {
    const repo = mkdtempSync(join(tmpdir(), 'autoimmune-ui-'));
    try {
      const evidence = '{"row":1}\n';
      const snapshot = { runs: [{ run_id: 'known' }], candidates: [],
        metadata: { data_sources: { evidence_sha256_12: createHash('sha256').update(evidence).digest('hex').slice(0, 12) } } };
      assert.deepEqual(compareWithCheckout(snapshot, repo), { unexported_runs: null, evidence_matches: null });
      for (const name of ['known', 'later', 'pytest-1', 'unfinished']) mkdirSync(join(repo, 'runs', name), { recursive: true });
      for (const name of ['known', 'later', 'pytest-1']) writeFileSync(join(repo, 'runs', name, 'run.json'), '{}');
      mkdirSync(join(repo, 'results'));
      writeFileSync(join(repo, 'results', 'evidence.jsonl'), evidence);
      assert.deepEqual(compareWithCheckout(snapshot, repo), { unexported_runs: ['later'], evidence_matches: true });
      writeFileSync(join(repo, 'results', 'evidence.jsonl'), evidence + evidence);
      assert.equal(compareWithCheckout(snapshot, repo).evidence_matches, false);
    } finally {
      rmSync(repo, { recursive: true, force: true });
    }
  });
});

describe('addresses', () => {
  it('open the page they name, and nothing else opens a page', () => {
    assert.deepEqual(matchRoute('/'), { page: 'landing' });
    assert.deepEqual(matchRoute('/console'), { page: 'console', tab: 'overview' });
    assert.deepEqual(matchRoute('/console/pipeline'), { page: 'console', tab: 'explorer' });
    for (const tab of ['explorer', 'inspector', 'results', 'risk-estimation', 'validation-cost'] as const) {
      assert.deepEqual(matchRoute(consolePath(tab)), { page: 'console', tab });
    }
    for (const view of OPERATIONS_VIEWS) assert.deepEqual(matchRoute(operationsPath(view)), { page: 'operations', view, id: null });
    assert.deepEqual(matchRoute(operationsPath('jobs', 'abc')), { page: 'operations', view: 'jobs', id: 'abc' });
    for (const path of ['/nothing', '/console/nothing', '/console/explorer/x', '/console/constructor', '/operations/nothing',
      '/operations/events/1', '/operations/jobs/1/2', '//', '/admin']) {
      assert.deepEqual(matchRoute(path), { page: 'missing' }, path);
    }
  });
});

describe('the diff reader', () => {
  const diff = ['diff --git a/A.java b/A.java', '--- a/A.java', '+++ b/A.java', '@@ -10,3 +10,4 @@ class A {', ' keep', '-old', '+new', '+more', ' end',
    'diff --git a/B.java b/B.java', '--- a/B.java', '+++ b/B.java', '@@ -1 +1 @@', '--- a dashed line', '+++ a plus line', '\\ No newline at end of file'].join('\n');
  const files = parseDiff(diff);
  it('counts lines per file and numbers them on both sides', () => {
    assert.deepEqual(files.map((f) => [f.path, f.added, f.removed]), [['A.java', 2, 1], ['B.java', 1, 1]]);
    assert.deepEqual(files[0].hunks[0].lines.map((l) => [l.kind, l.oldNo, l.newNo]),
      [['context', 10, 10], ['del', 11, null], ['add', null, 11], ['add', null, 12], ['context', 12, 13]]);
  });
  it('does not take a changed line that starts with dashes for a file header', () => {
    assert.deepEqual(files[1].hunks[0].lines.slice(0, 2).map((l) => [l.kind, l.text]), [['del', '-- a dashed line'], ['add', '++ a plus line']]);
  });
  it('puts replaced lines side by side', () => {
    assert.deepEqual(sideBySide(files[0].hunks[0]).map(([a, b]) => [a?.text ?? null, b?.text ?? null]),
      [['keep', 'keep'], ['old', 'new'], [null, 'more'], ['end', 'end']]);
  });
  it('highlights without changing the text', () => {
    for (const line of ['return "a\\"b"; // done', '@Override public int x = 0x1F;', "'", '"open', '   ', '/* c */ if (a) b();']) {
      assert.equal(tokenize(line).map((t) => t.text).join(''), line);
    }
  });
  it('shows markup inside a patch as text', () => {
    const html = markup(<DiffViewer diffText={'--- a/X.java\n+++ b/X.java\n@@ -1 +1 @@\n-a\n+<img src=x onerror=alert(1)><script>alert(2)</script>\n'} />);
    assert.ok(!/<img|<script/.test(html) && html.includes('&lt;'));
  });
});

describe('the pipeline stages', () => {
  it('are those of every recorded run, in the same order', () => {
    const expected = PIPELINE_STAGES.map((s) => [s.id, s.name]);
    for (const run of full.runs) {
      assert.deepEqual(run.timeline_stages?.map((s) => [s.id, s.name]), expected, run.run_id);
    }
  });
});

const event = (sequence: number, kind: string, body: Record<string, unknown> = {}): PlatformEvent => ({
  sequence, kind, body, subject_id: 'job-1', recorded_at: `2026-12-21T10:00:${String(sequence % 60).padStart(2, '0')}Z`, severity: 'info' });
const progress = (sequence: number, step: string, status: string) => event(sequence, 'job.progress', { step, status });
const job = (extra: Partial<JobDetail>): JobDetail => ({
  id: 'job-1', kind: 'target.validate', state: 'running', attempts: 1, max_attempts: 3, failure: null, requested_by: 'omar',
  created_at: '2026-12-21T10:00:00Z', started_at: null, finished_at: null, project: 'orders', patch_sha256: null, revision: null,
  release_id: null, gates: null, result: null, report: null, timeline: [], releases: [], actions: [], ...extra });
const states = (j: JobDetail) => validationSteps(j).map((s) => s.state).join(' ');

describe('the steps of a validation', () => {
  it('wait while the job is queued', () => {
    assert.equal(states(job({ state: 'queued' })), 'done active pending pending pending pending pending pending');
  });
  it('follow the reported progress', () => {
    const timeline = [event(1, 'job.queued'), event(2, 'job.running'), progress(3, 'baseline', 'running'), progress(4, 'baseline', 'fail'),
      progress(5, 'V0', 'running'), progress(6, 'V0', 'pass'), progress(7, 'V1', 'running')];
    assert.equal(states(job({ timeline })), 'done done done done active pending pending pending');
  });
  it('start again with a new attempt', () => {
    const timeline = [event(1, 'job.running'), progress(2, 'V0', 'pass'), event(3, 'job.queued'), event(4, 'job.running')];
    assert.equal(states(job({ timeline, attempts: 2 })), 'done done pending pending pending pending pending pending');
  });
  it('stop at the gate that failed; later gates are not run, never passed', () => {
    const report = { baseline_target: { status: 'fail' }, gates: { V0: { status: 'pass' }, V1: { status: 'fail' }, V2: { status: 'not_run' }, V3: { status: 'not_run' } } };
    assert.equal(states(job({ state: 'succeeded', result: 'failed', report, timeline: [event(1, 'job.running')] })), 'done done done done failed skipped skipped done');
  });
  it('say when the unpatched source did not show the fault', () => {
    const report = { baseline_target: { status: 'pass' }, not_run_reason: 'the target test must fail', gates: {} };
    const steps = validationSteps(job({ state: 'succeeded', result: 'not_validated', report, timeline: [event(1, 'job.running')] }));
    assert.deepEqual([steps[2].state, steps[2].note, steps[3].state], ['failed', 'the target test must fail', 'skipped']);
  });
  it('never read a finished job as a pass by itself', () => {
    assert.equal(jobLabel({ state: 'succeeded', result: 'failed' }), 'Stopped by a gate');
    assert.equal(jobLabel({ state: 'succeeded', result: 'not_validated' }), 'Not validated');
    assert.equal(jobLabel({ state: 'dead', result: null }), 'Failed');
  });
});

const release = (state: string, extra: Partial<Release> = {}): Release => ({
  id: 'rel-1', state, requested_by: 'omar', binding_sha256: 'b'.repeat(64), binding: { project: 'orders', patch_sha256: 'a'.repeat(64), revision: 'c'.repeat(40) },
  decision: { decision: 'ESCALATE', reasons: [] }, approval: null, outcome: null, ...extra });

describe('the steps of a release', () => {
  const approval = { reviewer: 'rita', verdict: 'approve' };
  const steps = (r: Release, timeline: PlatformEvent[] = []) => releaseSteps(r, timeline).map((s) => s.state).join(' ');
  const deployed = [event(1, 'release.state_changed', { to: 'queued' }), event(2, 'release.state_changed', { to: 'running' }), event(3, 'release.cutover_intent')];
  it('wait for the reviewer', () => assert.equal(steps(release('awaiting_approval')), 'done active pending pending pending'));
  it('end with a promotion', () => assert.equal(steps(release('promoted', { approval }), deployed), 'done done done done done'));
  it('show a rollback as a failed health window', () => assert.equal(steps(release('rolled_back', { approval }), deployed), 'done done done done failed'));
  it('deploy nothing after a rejection', () => {
    assert.equal(steps(release('rejected', { approval: { reviewer: 'rita', verdict: 'reject' } })), 'done failed skipped skipped skipped');
  });
  it('explain why approving is not offered', () => {
    const who = (role: string, subject: string | null): Session => ({ tenant: 't', role, subject });
    assert.match(whyNoVerdict(release('awaiting_approval'), who('operator', 'olga')), /Only a reviewer/);
    assert.match(whyNoVerdict(release('awaiting_approval'), who('reviewer', null)), /names no person/);
    assert.match(whyNoVerdict(release('awaiting_approval'), who('reviewer', 'omar')), /You requested this release/);
    assert.equal(whyNoVerdict(release('awaiting_approval'), who('reviewer', 'rita')), '');
    assert.equal(whyNoVerdict(release('promoted'), who('operator', 'omar')), '');
  });
});

describe('the event stream', () => {
  const empty = { events: [], connection: 'live' as const, latest: {} };
  it('orders newest first and drops repeats', () => {
    const once = mergeEvents(empty, [event(5, 'job.running'), event(4, 'job.queued')], false);
    const twice = mergeEvents(once, [event(5, 'job.running'), event(6, 'approval.recorded')], true);
    assert.deepEqual(twice.events.map((e) => e.sequence), [6, 5, 4]);
    assert.deepEqual([once.latest, twice.latest], [{}, { release: 6 }]);      // only what arrives live reloads a list
    assert.equal(mergeEvents(twice, [event(6, 'approval.recorded')], true), twice);
  });
  it('keeps an incomplete message for the next piece', () => {
    const message = `id: 7\ndata: ${JSON.stringify(event(7, 'job.dead'))}\n\n`;
    const first = readMessages(`: open\n\n${message}${message.slice(0, 20)}`);
    assert.deepEqual(first.events.map((e) => e.sequence), [7]);
    assert.deepEqual(readMessages(first.rest + message.slice(20)).events.map((e) => e.sequence), [7]);
  });
  it('names events in words and links them to their page', () => {
    assert.equal(eventText(progress(1, 'V1', 'fail')), 'V1 ended: failed');
    assert.equal(eventText(event(1, 'release.state_changed', { to: 'rolled_back' })), 'Release is now rolled back');
    assert.equal(eventLink(event(1, 'approval.recorded')), '/operations/releases/job-1');
    assert.equal(eventLink(event(1, 'session.started')), null);
  });
});

describe('a chosen patch file', () => {
  const file = (name: string, bytes: Uint8Array) => ({ name, size: bytes.length, arrayBuffer: async () => bytes.buffer.slice(0) as ArrayBuffer });
  const utf8 = (s: string) => new TextEncoder().encode(s);
  it('is sent unchanged, line endings included', async () => {
    assert.deepEqual(await readPatchFile(file('fix 1.diff', utf8('\ufeffa\r\nb\n'))), { content: '\ufeffa\r\nb\n' });
  });
  it('is refused when its name, size or encoding cannot be accepted', async () => {
    for (const bad of [file('fix.txt', utf8('a')), file('../x.diff', utf8('a')), file('a.diff', utf8('')), file('a.diff', new Uint8Array([0xff, 0xfe, 0x41])),
      file('a.diff', new Uint8Array(256 * 1024 + 1))]) assert.ok('problem' in await readPatchFile(bad), bad.name);
  });
});

describe('an error in place of a page', () => {
  it('has the main heading of the page, and only a section heading inside a page that has one', () => {
    const title = 'The platform is not available';
    for (const [page, tag] of [[true, 'h1'], [false, 'h2']] as const) {
      const html = markup(<LoadError page={page} title={title} message="No answer" />);
      assert.deepEqual(html.match(/<h[1-6]/g), [`<${tag}`]);
      assert.ok(html.includes(`${title}</${tag}>`));
    }
  });
});

describe('the landing page', () => {
  it('names every stage and claims no canary release', () => {
    const page = text(<LandingPage snapshot={null} onEnterConsole={() => {}} />);
    for (const stage of PIPELINE_STAGES) assert.ok(page.includes(stage.name), stage.name);
    assert.ok(!/canary/i.test(page));
  });
});
