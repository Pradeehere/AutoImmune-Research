// The defects found by the console review of 22 December 2026, as far as they can be checked without a browser.
// The scroll position on a phone (finding 1) is in tests/e2e/checks-research.mjs.
import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { count, htmlText, markup, publishedSnapshot, text } from './render';
import { makeSnapshot, RUN } from './fixtures';
import { labelsWithoutRunNote, labelWithoutRun, runOutcome, runOutcomeOptions, semgrepPass } from '../lib/evidence';
import { focusContent, takesFocus } from '../lib/focus';
import { arrowTarget } from '../components/ui/liquid-glass-navbar';
import { goHome } from '../components/layout/SiteHeader';
import { GateTable } from '../components/common/GateTable';
import { NotFound } from '../components/common/PageStates';
import { Overview } from '../pages/Overview/Overview';
import { PipelineExplorer } from '../pages/PipelineExplorer/PipelineExplorer';
import { PatchInspector } from '../pages/PatchInspector/PatchInspector';
import { ResearchResults } from '../pages/ResearchResults/ResearchResults';
import { RiskEstimation } from '../pages/RiskEstimation/RiskEstimation';
import { ApiError, followEvents, type Connection } from '../pages/Operations/client';
import { Filter } from '../pages/Operations/lists';
import { eventText, releaseSteps, validationSteps, type JobDetail, type PlatformEvent, type Release, type Session } from '../pages/Operations/model';
import { AfterClose, useConfirm } from '../pages/Operations/parts';
import { Approvals, MovedOn } from '../pages/Operations/Releases';
import type { CandidateRecord, EvidenceSnapshot, RunRecord } from '../types/evidence';

type Json = Record<string, any>;
const s = publishedSnapshot() as EvidenceSnapshot;
const g = globalThis as Json;
/** Runs with some browser globals replaced. */
function having<T>(globals: Json, run: () => T): T {
  const before = Object.fromEntries(Object.keys(globals).map((key) => [key, g[key]]));
  Object.assign(g, globals);
  try { return run(); } finally { Object.assign(g, before); }
}
const at = <T,>(path: string, render: () => T) => having({ location: new URL(path, 'http://localhost') }, render);
const explorer = (query = '') => at(`/console/explorer${query}`, () => markup(<PipelineExplorer runs={s.runs} />));
const inspector = (query = '', candidates = s.candidates) => at(`/console/inspector${query}`, () => markup(<PatchInspector candidates={candidates} runs={s.runs} />));
const risk = (query = '') => at(`/console/risk-estimation${query}`, () => markup(<RiskEstimation snapshot={s} />));

const event = (sequence: number, kind: string, body: Json = {}): PlatformEvent => ({ sequence, kind, body, subject_id: 'x', recorded_at: '2026-12-22T10:00:00Z', severity: 'info' });
const release = (n: number, state: string, extra: Partial<Release> = {}): Release => ({
  id: `rel-${n}`, state, requested_by: 'omar', binding_sha256: 'b'.repeat(64), binding: { project: 'orders', patch_sha256: 'a'.repeat(64), revision: 'c'.repeat(40) },
  decision: { decision: 'ESCALATE', reasons: [] }, approval: null, outcome: null, created_at: '2026-12-22T10:00:00Z', ...extra });

describe('a confirmation of an action', () => {
  const lost = new ApiError(0, 'The platform could not be reached.', 'unreachable');
  it('says that nothing was sent only when nothing was sent', () => {
    assert.match(text(<MovedOn state="queued" onClose={() => {}} />), /It is now queued\. Nothing was sent\./);
    const tried = text(<MovedOn state="queued" error={lost} onClose={() => {}} />);
    assert.ok(!tried.includes('Nothing was sent') && tried.includes('Your request was sent but not confirmed.') && tried.includes(lost.message), tried);
  });
  it('that was closed leaves the outcome of its request on the page', () => {
    const Page = ({ pending = false, error }: { pending?: boolean; error?: ApiError }) => <>{useConfirm<string>({ pending, error, clear: () => {} }).late}</>;
    assert.equal(markup(<Page />), '');
    assert.match(markup(<Page pending />), /role="status"[^>]*>Sending/);
    assert.match(markup(<Page error={lost} />), /role="alert".*could not be reached/);
    assert.ok(!text(<AfterClose pending error={lost} />).includes(lost.message), 'an old error stays while a new request is on its way');
  });
});

describe('the approvals page', () => {
  const session: Session = { tenant: 't', role: 'reviewer', subject: 'rita' };
  const page = (n: number) => text(<Approvals session={session} releases={Array.from({ length: n }, (_, i) => release(i, 'promoted'))} />);
  it('claims that nothing waits only when it has read every release', () => {
    assert.ok(page(99).includes('No release is waiting for approval.') && !page(99).includes('newest'));
    const full = page(100);
    assert.ok(full.includes('No release among the newest 100 is waiting for approval.') && full.includes('No release among the newest 100 has a recorded decision.'), full);
    assert.ok(full.includes('Only the newest 100 releases are read here.'));
  });
});

describe('the progress of a job and of a release', () => {
  it('shows no gate as failed while the job waits for its next attempt', () => {
    const timeline = [event(1, 'job.queued'), event(2, 'job.running'), event(3, 'job.progress', { step: 'V0', status: 'pass' }), event(4, 'job.progress', { step: 'V1', status: 'running' }), event(5, 'job.queued')];
    const job = { id: 'x', kind: 'target.validate', attempts: 1, max_attempts: 3, failure: 'lease expired', created_at: 't', finished_at: null, report: null, timeline } as unknown as JobDetail;
    const steps = validationSteps({ ...job, state: 'queued' });
    assert.equal(steps[1].name, 'Waiting for a worker');
    assert.equal(steps.map((step) => step.state).join(' '), 'done active pending pending pending pending pending pending');
    assert.equal(validationSteps({ ...job, state: 'dead' })[4].state, 'failed', 'an attempt that was the last one did fail');
  });
  it('does not call a container replaced that is only about to be', () => {
    const steps = releaseSteps(release(1, 'running', { approval: { reviewer: 'rita', verdict: 'approve' } }), [event(1, 'release.state_changed', { to: 'running' }), event(2, 'release.cutover_intent')]);
    assert.deepEqual([steps[3].name, steps[3].state, steps[4].state], ['Container replacement started', 'done', 'active']);
  });
  it("names the reviewer's decision by the event the server sends", () => {
    assert.ok(readFileSync(join(process.cwd(), '..', 'pipeline', 'releases.py'), 'utf-8').includes('"approval.decided"'));
    assert.equal(eventText(event(1, 'approval.decided')), 'Reviewer decision recorded');
  });
});

describe('the event stream of a tab', () => {
  /** A server with a history up to event 7 and streams that stay open until they are aborted. */
  function platform(visibilityState: string) {
    const listeners = new Set<() => void>();
    const streams: Array<{ after: string; signal: AbortSignal; send: (e: PlatformEvent) => void }> = [];
    let histories = 0;
    const document = { ...g.document, visibilityState,
      addEventListener: (_: string, on: () => void) => listeners.add(on), removeEventListener: (_: string, on: () => void) => listeners.delete(on) };
    const fetch = async (url: string, options: { signal: AbortSignal; headers: Record<string, string> }) => {
      if (url.startsWith('/v1/events/history')) {
        histories += 1;
        return new Response(JSON.stringify({ items: [event(7, 'job.running')], head: 7, next_before: null }), { headers: { 'content-type': 'application/json' } });
      }
      let open!: ReadableStreamDefaultController<Uint8Array>;
      const body = new ReadableStream<Uint8Array>({ start: (c) => { open = c; } });
      options.signal.addEventListener('abort', () => open.error(options.signal.reason));
      streams.push({ after: options.headers['Last-Event-ID'], signal: options.signal, send: (e) => open.enqueue(new TextEncoder().encode(`data: ${JSON.stringify(e)}\n\n`)) });
      return new Response(body, { headers: { 'content-type': 'text/event-stream' } });
    };
    return { document, fetch, streams, listeners, histories: () => histories,
      turn: (to: string) => { document.visibilityState = to; listeners.forEach((on) => on()); } };
  }
  /** Turns of the event loop, not a time, so that a busy computer changes nothing. */
  const settle = async () => { for (let i = 0; i < 10; i += 1) await new Promise((done) => setTimeout(done, 1)); };
  async function follow(visibility: string, act: (server: ReturnType<typeof platform>, seen: () => { connections: Connection[]; events: number[]; latest: Json }, stop: () => void) => Promise<void>) {
    const server = platform(visibility);
    const before = { document: g.document, fetch: g.fetch };
    Object.assign(g, { document: server.document, fetch: server.fetch });
    let state = { events: [] as PlatformEvent[], connection: 'connecting' as Connection, latest: {} as Record<string, number> };
    const connections: Connection[] = [];
    const stop = followEvents((change) => { state = change(state); if (connections.at(-1) !== state.connection) connections.push(state.connection); });
    try {
      await settle();
      await act(server, () => ({ connections, events: state.events.map((e) => e.sequence), latest: state.latest }), stop);
    } finally {
      stop();
      await settle();
      Object.assign(g, before);
    }
  }

  it('is closed while the tab is hidden and resumes after the last event, without a lost connection', () => follow('visible', async (server, seen) => {
    server.streams[0].send(event(8, 'job.succeeded'));
    await settle();
    server.turn('hidden');
    await settle();
    assert.equal(server.streams[0].signal.aborted, true, 'the hidden tab keeps its connection');
    assert.equal(server.streams.length, 1, 'the hidden tab opened another one');
    server.turn('visible');
    await settle();
    assert.deepEqual(server.streams.map((stream) => stream.after), ['7', '8']);
    server.streams[1].send(event(9, 'release.requested'));
    await settle();
    assert.deepEqual(seen().events, [9, 8, 7]);
    assert.deepEqual(seen().connections, ['connecting', 'live', 'connecting', 'live']);
    assert.equal(server.histories(), 1);
  }));
  it('survives a quick change between tabs', () => follow('visible', async (server, seen) => {
    server.turn('hidden');
    server.turn('visible');
    await settle();
    assert.equal(server.streams.length, 2);
    assert.ok(!seen().connections.includes('reconnecting'), seen().connections.join(' '));
  }));
  it('of a tab that opens in the background starts when it is shown, and what happened since then reloads the lists', () => follow('hidden', async (server, seen) => {
    assert.deepEqual([server.histories(), server.streams.length], [1, 0]);
    server.turn('visible');
    await settle();
    assert.equal(server.streams[0].after, '7');
    server.streams[0].send(event(8, 'job.succeeded'));
    await settle();
    assert.deepEqual(seen().latest, { job: 8 });
  }));
  it('still reports a connection that was lost', () => follow('visible', async (server, seen) => {
    g.fetch = async () => { throw new TypeError('offline'); };
    server.streams[0].send({ sequence: 8 } as PlatformEvent);                    // unreadable: the stream breaks off
    await settle();
    assert.equal(seen().connections.at(-1), 'reconnecting');
  }));
  it('ends with the page, also in a hidden tab', () => follow('hidden', async (server, _seen, stop) => {
    stop();
    await settle();
    server.turn('visible');
    await settle();
    assert.deepEqual([server.streams.length, server.listeners.size], [0, 0]);
  }));
});

describe('the outcome of a run', () => {
  it('schema 2 too says "unknown whether it was deployed" where no deployment is recorded', () => {
    const old = 'deployment not recorded (unknown)';
    const exported = { ...s.runs.find((r) => Array.isArray(r.deployments))!, plain_outcome: `AUTO_APPLY decided, ${old}` } as RunRecord;
    assert.equal(runOutcome(exported), 'AUTO_APPLY decided, unknown whether it was deployed');
    const page = at('/console/explorer', () => text(<PipelineExplorer runs={[exported]} />));
    assert.ok(page.includes('AUTO_APPLY decided, unknown whether it was deployed (1)') && !page.includes(old));
    assert.ok(!runOutcomeOptions(s.runs).some((option) => option.value.includes(old)));
    assert.ok(!text(<Overview snapshot={s} onNavigate={() => {}} />).includes(old));
  });
});

describe('a pass of V3', () => {
  const low = 'new findings: WARNING no-field-injection src/A.java:12';
  const changed = (log_tail: string) => {
    const c = s.candidates.find((x) => x.gates?.V3?.status === 'pass')!;
    return { ...c, gates: { ...c.gates, V3: { ...c.gates!.V3, log_tail } } } as CandidateRecord;
  };
  it('is called clean only if the log says that there is no new finding', () => {
    assert.deepEqual(semgrepPass('new findings: none\n'), { clean: true, text: 'No new Semgrep findings' });
    assert.deepEqual(semgrepPass(null), { clean: false, text: 'No new high-severity finding' });
    assert.equal(semgrepPass(low).clean, false);
  });
  it('names new findings of lower severity in the gate table and the inspector', () => {
    const c = changed(low);
    const page = htmlText(inspector(`?run=${c.run_id}&candidate=${c.candidate_id}`, [c]));
    for (const shown of [text(<GateTable candidate={c} label="Gates" />), page]) {
      assert.ok(shown.includes('No new high-severity finding. Of lower severity: WARNING no-field-injection src/A.java:12'), shown.slice(0, 600));
      assert.ok(!/No new Semgrep findings|\bClean\b/.test(shown));
    }
    const clean = changed('new findings: none');
    assert.match(htmlText(inspector(`?run=${clean.run_id}&candidate=${clean.candidate_id}`, [clean])), /No new Semgrep findings\. Clean/);
  });
});

describe('an arrow key in the top navigation', () => {
  const key = (name: string, held: Json = {}) => ({ key: name, altKey: false, ctrlKey: false, metaKey: false, shiftKey: false, ...held });
  it('leads to the neighbour of the focused item, round the ends', () => {
    assert.deepEqual([arrowTarget(key('ArrowRight'), 5, 6), arrowTarget(key('ArrowLeft'), 0, 6), arrowTarget(key('ArrowLeft'), 3, 6)], [0, 5, 2]);
  });
  it('is left to the browser with a modifier, and so is every other key', () => {
    for (const held of ['altKey', 'ctrlKey', 'metaKey', 'shiftKey']) assert.equal(arrowTarget(key('ArrowLeft', { [held]: true }), 1, 6), null, held);
    assert.equal(arrowTarget(key('Enter'), 1, 6), null);
  });
});

describe('the risk page', () => {
  it('has one button per row, a way past the list, and choices that say what is chosen', () => {
    const html = risk();
    const rows = (s.risk_estimation!.data!.candidates).length;
    const table = html.slice(html.indexOf('Skip the list'));
    assert.equal(count(table.slice(0, table.indexOf('</table>')), '<button'), rows);
    assert.equal(count(table, 'aria-current="true"'), 1);
    assert.ok(!/<tr[^>]*tabindex/i.test(html) && !html.includes('role="radio'));
    for (const name of ['Evidence group', 'Cohort']) {
      const group = html.slice(html.indexOf(`role="group" aria-label="${name}"`));
      assert.equal(count(group.slice(0, group.indexOf('</div>')), 'aria-pressed="true"'), 1, name);
    }
  });
});

describe('the focus after a change of page', () => {
  it('goes to content that arrives late, unless it is somewhere else by then', () => {
    let focused = 0;
    const main = { focus: () => { focused += 1; } } as unknown as HTMLElement;
    const body = {};
    const document = (activeElement: unknown) => ({ document: { body, activeElement, getElementById: () => null } });
    having(document(body), () => takesFocus(main));
    assert.equal(focused, 0, "the first page keeps the browser's own start");
    having(document(body), () => { focusContent(); takesFocus(main); });
    assert.equal(focused, 1);
    having(document({}), () => takesFocus(main));
    having(document(body), () => takesFocus(null));
    assert.equal(focused, 1);
  });
  it('can go to the page for an unknown address', () => {
    assert.match(markup(<NotFound path="/x" />), /<main id="content" tabindex="-1"/i);
  });
});

describe('the contrast of small text', () => {
  const css = readFileSync('src/styles/globals.css', 'utf-8');
  // One light theme (":root,\n:root[data-theme=light]"), taken from the landing hero; the dark theme is gone.
  const from = css.indexOf('\n:root[data-theme="light"] {');
  const block = css.slice(from, css.indexOf('\n}', from));
  const light = (name: string) => new RegExp(`--${name}: (#[0-9A-F]{6})`, 'i').exec(block)![1];
  const luminance = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
    .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
  const contrast = (a: string, b: string) => { const [low, high] = [luminance(a), luminance(b)].sort((x, y) => x - y); return (high + 0.05) / (low + 0.05); };
  it('is at least 4.5:1 for the excluded mark in an open row and the counts in a hovered button', () => {
    assert.ok(from >= 0, 'the theme block is found');
    for (const [ink, ground] of [['warning-ink', 'selected'], ['warning-ink', 'warning-tint'], ['text-2', 'control-hover']]) {
      const ratio = contrast(light(ink), light(ground));
      assert.ok(ratio >= 4.5, `${ink} on ${ground}: ${ratio.toFixed(2)}`);
    }
  });

  it('is at least 4.5:1 for every text colour on every ground, and 3:1 for control borders', () => {
    for (const ground of ['page', 'surface', 'surface-2', 'selected', 'control-hover']) {
      for (const ink of ['text', 'text-2', 'text-3']) assert.ok(contrast(light(ink), light(ground)) >= 4.5, `${ink} on ${ground}`);
    }
    for (const tone of ['danger', 'warning', 'success', 'info', 'lead']) {
      assert.ok(contrast(light(`${tone}-ink`), light(`${tone}-tint`)) >= 4.5, `${tone}-ink on its tint`);
      assert.ok(contrast(light(`${tone}-ink`), light('surface')) >= 4.5, `${tone}-ink on a card`);
    }
    for (const [ink, ground] of [['on-action', 'action'], ['on-danger', 'danger'], ['on-success', 'success'], ['on-info', 'info'], ['on-warning', 'warning']]) {
      assert.ok(contrast(light(ink), light(ground)) >= 4.5, `${ink} on ${ground}`);
    }
    for (const ground of ['page', 'surface']) assert.ok(contrast(light('line-strong'), light(ground)) >= 3, `line-strong on ${ground}`);
  });

  it('has no dark theme left to switch to', () => {
    assert.ok(!css.includes('data-theme="dark"'), 'no dark colour set');
    assert.match(readFileSync('public/theme.js', 'utf-8'), /setAttribute\('data-theme', 'light'\)/);
    assert.ok(!readFileSync('src/components/layout/SiteHeader.tsx', 'utf-8').includes('ThemeToggle'), 'no switch in the header');
  });
});

describe('the start of a run', () => {
  it('names its time zone in the lists', () => {
    const run = s.runs.find((r) => r.started_at)!;
    const newest = s.runs.map((r) => r.started_at ?? '').sort().at(-1)!;
    const shown = (time: string) => `${new Date(time).toISOString().slice(0, 16).replace('T', ' ')} UTC`;
    assert.ok(htmlText(explorer()).includes(`${shown(run.started_at!)} ·`));
    assert.ok(text(<Overview snapshot={s} onNavigate={() => {}} />).includes(shown(newest)));
  });
});

describe('the product name in the header', () => {
  const click = (path: string, held: Json = {}, onHome?: () => void) => {
    const done: string[] = [];
    const press = { button: 0, defaultPrevented: false, preventDefault: () => done.push('prevented'), ...held } as unknown as React.MouseEvent;
    having({ location: new URL(path, 'http://localhost'), scrollTo: (to: { top: number }) => done.push(`scroll ${to.top}`), dispatchEvent: () => true }, () => goHome(press, onHome && (() => { done.push('home'); onHome(); })));
    return done;
  };
  it('leads to the top for somebody who is on the landing page already', () => {
    assert.deepEqual(click('/'), ['scroll 0', 'prevented']);
    assert.deepEqual(click('/console', {}, () => {}), ['prevented', 'home']);
  });
  it('leaves a click for a new tab or window to the browser', () => {
    for (const held of ['ctrlKey', 'metaKey', 'shiftKey', 'altKey']) assert.deepEqual(click('/console', { [held]: true }, () => {}), [], held);
  });
});

describe('a filter value that the list of choices lacks', () => {
  /** The choices of a select, by its id. */
  const values = (html: string, id: string) => [...html.slice(html.indexOf(`id="${id}"`)).split('</select>')[0].matchAll(/<option value="([^"]*)"/g)].map((m) => m[1]);
  it('is shown, so that the select does not say "All" above an empty list', () => {
    for (const [html, id] of [[explorer('?fault=F99'), 'fault-select'], [explorer('?mode=F99'), 'mode-select'], [explorer('?outcome=F99'), 'outcome-select'],
      [inspector('?fault=F99'), 'fault-filter-select'], [inspector('?cohort=F99'), 'cohort-filter-select'], [inspector('?decision=F99'), 'decision-filter-select']]) {
      assert.equal(count(values(html, id).join(), 'F99'), 1, id);
      assert.match(html, /<option value="F99" selected=""/, id);
    }
    assert.match(risk('?fault=F99'), /<option value="F99" selected=""/);
    assert.match(at('/operations/releases?state=F99', () => markup(<Filter name="state" label="State" all="All states" options={[['queued', 'Queued']]} />)), /<option value="F99" selected=""/);
  });
  it('is not repeated when it is one of the choices', () => {
    assert.equal(values(explorer('?fault=F06'), 'fault-select').filter((value) => value === 'F06').length, 1);
    assert.equal(values(explorer(), 'fault-select').filter((value) => value === 'ALL').length, 1);
  });
});

describe('a label without a recorded hidden-test run', () => {
  const file = join(process.cwd(), '..', 'results', 'oracle_report.jsonl');
  it('is recognised for exactly the hand-built patches whose fault the oracle report lacks', { skip: !existsSync(file) && 'results/ is not in Git' }, () => {
    const report = readFileSync(file, 'utf-8').trim().split('\n').map((line) => JSON.parse(line) as Json);
    const tested = new Set(report.filter((row) => row.scripted_file).map((row) => row.fault_id));
    const labelled = (s.candidates as unknown as Json[]).filter((c) => c.cohort === 'scripted' && c.offline_oracle_label);
    assert.ok(labelled.length > 0);
    for (const c of labelled) {
      const fault = /^faults\/(F\d+)\//.exec(c.offline_oracle_label_source)![1];
      assert.equal(labelWithoutRun(c as unknown as CandidateRecord), !tested.has(fault), `${c.run_id} ${c.candidate_id}`);
    }
    for (const c of s.candidates.filter((x) => x.cohort === 'llm')) assert.equal(labelWithoutRun(c), false);
  });
  it('is counted on the risk page and the results page', () => {
    const judged = s.risk_estimation!.data!.candidates.filter((c) => c.cohort === 'scripted' && c.judged);
    const without = judged.filter((c) => ['F02', 'F05', 'F07', 'F08'].includes(c.fault_id));   // the test above compares these with the report
    const distinct = (list: typeof judged) => new Set(list.map((c) => c.candidate_id)).size;
    const faults = [...new Set(without.map((c) => c.fault_id))].sort().join(', ');
    const sentence = `${distinct(without)} of the ${distinct(judged)} hand-built patches (${faults}) carry a label without a recorded hidden-test run.`;
    assert.equal(sentence, '15 of the 31 hand-built patches (F02, F05, F07) carry a label without a recorded hidden-test run.');
    assert.equal(labelsWithoutRunNote(s), sentence);
    assert.ok(htmlText(risk()).includes(sentence));
    assert.ok(text(<ResearchResults snapshot={s} onNavigateToExplorer={() => {}} onNavigateToInspector={() => {}} />).includes(sentence));
    assert.equal(labelsWithoutRunNote(makeSnapshot(1)), null);
  });
  it('is named beside the note of the label in the inspector, and only there', () => {
    const note = 'No record of a hidden-test run exists for this label.';
    for (const [fault, missing] of [['F02', true], ['F05', true], ['F07', true], ['F08', true], ['F01', false], ['F06', false]] as const) {
      const c = s.candidates.find((x) => x.cohort === 'scripted' && x.fault_id === fault)!;
      assert.equal(htmlText(inspector(`?run=${c.run_id}&candidate=${c.candidate_id}`)).includes(note), missing, fault);
    }
  });
});

describe('the diagnosis stage of a run', () => {
  const note = "Copied from the fault's description, not found by a diagnosis.";
  it('says where the file came from when it was copied from the fault', () => {
    const runs = s.runs as unknown as Json[];
    for (const copied of [true, false]) {
      const run = runs.find((r) => r.diagnosis?.oracle_localisation === copied && r.diagnosis.causes?.length > 0)!;
      assert.equal(htmlText(explorer(`?run=${run.run_id}&stage=diagnosis`)).includes(note), copied, run.run_id);
    }
    const fixture = at(`/console/explorer?run=${RUN.llm}&stage=diagnosis`, () => markup(<PipelineExplorer runs={makeSnapshot(1).runs} />));
    assert.ok(!htmlText(fixture).includes(note), 'a run without the field makes no such claim');
  });
});
