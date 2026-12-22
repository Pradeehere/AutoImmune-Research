// The redesigned operations console (22 December 2026): the figure shows only what the platform reports, the validation
// console colours a gate only after the server recorded it, and the sign-in page claims nothing it cannot know.
import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { htmlText, markup } from './render';
import { QUIET } from '../components/agent';
import { SignIn, signInCue, LISTENING, SIGNED_OUT } from '../Operations';
import { OperationsContext } from '../pages/Operations/client';
import { LiveProvider, jobCue, workspaceCue } from '../pages/Operations/live';
import { JobRow } from '../pages/Operations/lists';
import { PageHead, Tag } from '../pages/Operations/parts';
import { Approvals } from '../pages/Operations/Releases';
import { ValidationConsole, gateParts } from '../pages/Operations/ValidationConsole';
import { validationSteps, type Job, type JobDetail, type PlatformEvent, type Release, type Session } from '../pages/Operations/model';

const AT = '2026-12-22T10:00:00Z';
const event = (sequence: number, kind: string, body?: Record<string, unknown>): PlatformEvent =>
  ({ sequence, kind, subject_id: 'job-1', recorded_at: AT, severity: 'info', body });
const job = (over: Partial<JobDetail> = {}): JobDetail => ({
  id: '0123456789abcdef', kind: 'target.validate', state: 'running', attempts: 1, max_attempts: 3, failure: null, requested_by: 'ana',
  created_at: AT, started_at: AT, finished_at: null, project: 'orders', patch_sha256: 'a'.repeat(64), revision: 'c'.repeat(40),
  release_id: null, gates: null, result: null, report: null, timeline: [], releases: [], actions: [], ...over,
});
const running = job({ timeline: [event(1, 'job.queued'), event(2, 'job.running'),
  event(3, 'job.progress', { step: 'baseline', status: 'fail' }), event(4, 'job.progress', { step: 'V0', status: 'pass' }),
  event(5, 'job.progress', { step: 'V1', status: 'running' })] });
const release = (state: string, id = 'rel-00000001'): Release => ({
  id, state, requested_by: 'ana', binding_sha256: 'b'.repeat(64), binding: { project: 'orders', patch_sha256: 'a'.repeat(64), revision: 'c'.repeat(40) },
  decision: { decision: 'ESCALATE', reasons: ['diff larger than the size limit'] }, approval: null, outcome: null,
});
const page = (items: Partial<Job>[]) => ({ items, next_cursor: null });

describe('the header figure of the operations console', () => {
  it('rests and says so while the live lists are not read, or could not be read', () => {
    for (const failed of [false, true]) {
      const shown = workspaceCue(undefined, page([]), [], failed);
      assert.equal(shown.state, 'idle');
      assert.equal(shown.tone, 'neutral');
      assert.match(shown.label, failed ? /could not be read/ : /Reading the live state/);
    }
  });

  it('says nothing runs only when all three lists say so', () => {
    assert.deepEqual(workspaceCue(page([]), page([]), [release('promoted')], false), QUIET);
  });

  it('shows a running validation as active, and only then', () => {
    const shown = workspaceCue(page([{ id: '0123456789', kind: 'target.validate', state: 'running', result: null }]), page([]), [], false);
    assert.equal(shown.source, 'live');
    assert.equal(shown.tone, 'info');
    assert.equal(shown.state, 'analyse');
  });

  it('shows a release that waits for a reviewer in amber, asleep', () => {
    const shown = workspaceCue(page([]), page([]), [release('awaiting_approval')], false);
    assert.equal(shown.tone, 'warning');
    assert.equal(shown.state, 'asleep');
  });

  it('does not break, nor guess, on an answer of the wrong shape', () => {
    const shown = workspaceCue({ id: 'x' }, { id: 'x' }, { id: 'x' }, false);
    assert.equal(shown.state, 'idle');
    assert.match(shown.label, /Reading the live state/);
  });

  it('on a job page follows the gate the server reports as running', () => {
    const shown = jobCue(running, validationSteps(running));
    assert.equal(shown.label, 'V1 Target test: running');
    assert.equal(shown.tone, 'info');
  });

  it('never shows a queued job, waiting for a worker, as running', () => {
    const queued = job({ state: 'queued', started_at: null, timeline: [event(1, 'job.queued')] });
    const shown = jobCue(queued, validationSteps(queued));
    assert.notEqual(shown.tone, 'info');
    assert.equal(shown.state, 'asleep');
  });

  it('sits in the page head beside the one h1, resting until the lists are read', () => {
    const session: Session = { tenant: 't', role: 'operator', subject: 'ana' };
    const html = markup(
      <OperationsContext.Provider value={{ session, notify: () => {}, events: [], connection: 'live', latest: {} }}>
        <LiveProvider><PageHead title="Jobs"><Tag state="running" /></PageHead></LiveProvider>
      </OperationsContext.Provider>);
    assert.equal(html.match(/<h1[\s>]/g)?.length, 1);
    assert.match(html, /data-header-figure=""/);
    assert.match(html, /data-agent-state="idle"/);
    assert.match(htmlText(html), /Workspace Live Reading the live state/);
    assert.doesNotMatch(html, /<canvas/, 'no canvas of its own');
  });

  it('is left out where there is no console around the page head (tests, static rendering)', () => {
    const html = markup(<PageHead title="Jobs" />);
    assert.doesNotMatch(html, /data-header-figure/);
  });
});

describe('the validation console of a job page', () => {
  const cards = (html: string) => [...html.matchAll(/data-step="(\w+)" data-gate-step="(\w*)"/g)].map((m) => `${m[2]}:${m[1]}`);

  it('shows the baseline and V0 to V3 exactly as validationSteps reports them', () => {
    const html = markup(<ValidationConsole steps={validationSteps(running)} />);
    assert.deepEqual(cards(html), ['Baseline:done', 'V0:done', 'V1:active', 'V2:pending', 'V3:pending']);
    const words = htmlText(html);
    assert.match(words, /V0 passed Compiles/);
    assert.match(words, /V1 running Target test/);
    assert.match(words, /V2 waiting Full test suite/);
  });

  it('colours green only what passed, cyan only what runs, and sweeps only the running gate', () => {
    const html = markup(<ValidationConsole steps={validationSteps(running)} />);
    assert.equal(html.match(/data-tone="success"/g)?.length, 2, 'baseline and V0');
    assert.equal(html.match(/data-tone="info"/g)?.length, 1, 'V1');
    assert.equal(html.match(/scan-line/g)?.length, 1);
  });

  it('shows nothing green or running for a job that waits for a worker', () => {
    const queued = job({ state: 'queued', started_at: null, timeline: [event(1, 'job.queued')] });
    const html = markup(<ValidationConsole steps={validationSteps(queued)} />);
    assert.doesNotMatch(html, /data-tone="(success|info)"/);
    assert.doesNotMatch(html, /scan-line/);
    assert.match(htmlText(html), /Waiting for a worker now/);
  });

  it('marks a failed gate red and the gates after it as skipped', () => {
    const failed = job({ state: 'succeeded', result: 'failed', finished_at: AT,
      report: { baseline_target: { status: 'fail' }, gates: { V0: { status: 'pass' }, V1: { status: 'fail' } } },
      timeline: [event(1, 'job.queued'), event(2, 'job.running')] });
    const html = markup(<ValidationConsole steps={validationSteps(failed)} />);
    assert.deepEqual(cards(html), ['Baseline:done', 'V0:done', 'V1:failed', 'V2:skipped', 'V3:skipped']);
    assert.equal(html.match(/data-tone="danger"/g)?.length, 1);
  });

  it('splits a gate name into its code and title', () => {
    assert.deepEqual(gateParts({ name: 'V2 Full test suite', state: 'pending', note: '', at: null }, 3), { code: 'V2', title: 'Full test suite' });
    assert.equal(gateParts({ name: 'Fault reproduced on the unpatched source', state: 'done', note: '', at: null }, 0).code, 'Baseline');
  });
});

describe('the lists and state chips', () => {
  it('give every state its words, and colour only states', () => {
    const tone = (state: string) => /data-tone="(\w+)"/.exec(markup(<Tag state={state} />))?.[1];
    assert.equal(tone('promoted'), 'success');
    assert.equal(tone('rolled_back'), 'danger');
    assert.equal(tone('rejected'), 'danger');
    assert.equal(tone('awaiting_approval'), 'warning');
    assert.equal(tone('running'), 'info');
    assert.equal(tone('queued'), undefined, 'waiting work is grey, not active');
    assert.equal(htmlText(markup(<Tag state="awaiting_approval" />)), 'Awaiting approval');
  });

  it('show a short mono id and the state in words on every row', () => {
    const row = markup(<JobRow job={{ ...job(), state: 'succeeded', result: 'passed' }} />);
    assert.match(row, /<code[^>]*title="0123456789abcdef"[^>]*>01234567<\/code>/);
    assert.match(htmlText(row), /Passed all gates/);
  });

  it('keep the approvals list a list of links, named as before', () => {
    const reviewer: Session = { tenant: 't', role: 'reviewer', subject: 'rita' };
    const html = markup(<Approvals session={reviewer} releases={[release('awaiting_approval')]} />);
    assert.match(html, /<ul role="list" aria-label="Releases waiting for approval"/);
    assert.match(html, /<a [^>]*href="\/operations\/releases\/rel-00000001"/);
  });
});

describe('the sign-in page', () => {
  it('keeps its form, one h1 and its words', () => {
    const html = markup(<SignIn onSignedIn={() => {}} />);
    assert.equal(html.match(/<h1[\s>]/g)?.length, 1);
    assert.match(html, /<label[^>]*for="operator-token"[^>]*>Operator token<\/label>/);
    assert.match(html, /id="operator-token"[^>]*type="password"|type="password"[^>]*id="operator-token"/);
    assert.match(htmlText(html), /Sign in/);
  });

  it('shows a resting figure that claims nothing about the platform', () => {
    const html = markup(<SignIn onSignedIn={() => {}} />);
    assert.match(html, /data-agent-state="idle"/);
    assert.doesNotMatch(htmlText(html), /Nothing running/);
    assert.match(htmlText(html), /Signed out No live work is shown until you sign in/);
  });

  it('listens only while a person is at the token field, and never pretends to check it', () => {
    assert.equal(signInCue(false, false), SIGNED_OUT);
    assert.equal(signInCue(true, false), LISTENING);
    assert.equal(signInCue(false, true), LISTENING);
    assert.equal(LISTENING.state, 'listening');
    for (const shown of [SIGNED_OUT, LISTENING]) {
      assert.equal(shown.tone, 'neutral');
      assert.doesNotMatch(shown.label, /verif|check|valid/i);
    }
  });
});
