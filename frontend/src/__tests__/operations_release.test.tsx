// Operations release actions (review of bdc1aad, 2026-12-15): O5 approve/reject need a subject, G the confirmation
// closes once the release moves on, H a release notice goes once its release reaches another terminal state.
import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { text } from './render';
import { SignIn, TERMINAL_RELEASE_STATES, actionAllowed, currentNotice,
  type Notice, type Release, type Session } from '../Operations';

function release(state: string, extra: Partial<Release> = {}): Release {
  return { id: 'rel-1', state, requested_by: 'operator-ana', binding_sha256: 'b'.repeat(64),
    binding: { project: 'orders', patch_sha256: 'a'.repeat(64), revision: 'c'.repeat(40) },
    decision: { decision: 'ESCALATE', reasons: ['diff larger than the size limit'] },
    approval: null, outcome: null, ...extra };
}

const reviewer: Session = { tenant: 't1', role: 'reviewer', subject: 'reviewer-ravi' };
const operator: Session = { tenant: 't1', role: 'operator', subject: 'operator-ana' };
const admin: Session = { tenant: 't1', role: 'admin', subject: 'admin-li' };

describe('O5: approve and reject need a reviewer credential with a subject', () => {
  it('a reviewer without a subject is offered neither (the API answers 403)', () => {
    for (const subject of [null, '']) {
      assert.equal(actionAllowed('approve', release('awaiting_approval'), { ...reviewer, subject }), false);
      assert.equal(actionAllowed('reject', release('awaiting_approval'), { ...reviewer, subject }), false);
    }
  });

  it('a reviewer with a subject is offered both, except on a release they requested', () => {
    assert.equal(actionAllowed('approve', release('awaiting_approval'), reviewer), true);
    assert.equal(actionAllowed('reject', release('awaiting_approval'), reviewer), true);
    const own = release('awaiting_approval', { requested_by: 'reviewer-ravi' });
    assert.equal(actionAllowed('approve', own, reviewer), false);
  });

  it('operators, administrators and a signed-out page are never offered approve or reject', () => {
    for (const session of [operator, admin, undefined]) {
      assert.equal(actionAllowed('approve', release('awaiting_approval'), session), false);
      assert.equal(actionAllowed('reject', release('awaiting_approval'), session), false);
    }
  });
});

describe('G: the confirmation is offered only while the release still allows its action', () => {
  it('approve and reject close once the release is no longer awaiting approval', () => {
    for (const state of ['queued', 'running', ...TERMINAL_RELEASE_STATES]) {
      assert.equal(actionAllowed('approve', release(state), reviewer), false, state);
      assert.equal(actionAllowed('reject', release(state), reviewer), false, state);
    }
  });

  it('abort is open to operators and administrators while the release is active, never at a terminal state', () => {
    for (const session of [operator, admin]) {
      for (const state of ['awaiting_approval', 'queued', 'running']) {
        assert.equal(actionAllowed('abort', release(state), session), true, state);
      }
      for (const state of TERMINAL_RELEASE_STATES) assert.equal(actionAllowed('abort', release(state), session), false, state);
    }
    assert.equal(actionAllowed('abort', release('running'), reviewer), false, 'reviewers do not abort');
  });
});

describe('H: a notice about a release goes once that release reaches a terminal state it did not report', () => {
  const approved: Notice = { text: 'Release approved', release: { id: 'rel-1', state: 'queued' } };

  it('"Release approved" stays while the release is active and goes at every terminal state', () => {
    for (const state of ['queued', 'running']) assert.equal(currentNotice(approved, [release(state)]), approved, state);
    for (const state of TERMINAL_RELEASE_STATES) assert.equal(currentNotice(approved, [release(state)]), undefined, state);
  });

  it('a notice that reported a terminal state stays', () => {
    const rejected: Notice = { text: 'Release rejected', release: { id: 'rel-1', state: 'rejected' } };
    assert.equal(currentNotice(rejected, [release('rejected')]), rejected);
  });

  it('other notices, and a release missing from the list, are left alone', () => {
    const queued: Notice = { text: 'Validation queued' };
    assert.equal(currentNotice(queued, [release('aborted')]), queued);
    assert.equal(currentNotice(approved, [release('aborted', { id: 'rel-2' })]), approved);
    assert.equal(currentNotice(undefined, [release('aborted')]), undefined);
  });
});

describe('Operations page', () => {
  it('knows the same terminal states as pipeline/releases.py TERMINAL', () => {
    const source = readFileSync(join(process.cwd(), '..', 'pipeline', 'releases.py'), 'utf-8');
    const m = source.match(/^TERMINAL = frozenset\(\{([^}]*)\}\)/m);
    assert.ok(m, 'TERMINAL found in pipeline/releases.py');
    const states = [...m[1].matchAll(/"([a-z_]+)"/g)].map((x) => x[1]).sort();
    assert.deepEqual(states, [...TERMINAL_RELEASE_STATES].sort());
  });

  it('still renders its sign-in form', () => {
    const t = text(<SignIn onSignedIn={() => {}} />);
    assert.ok(t.includes('Operator token') && t.includes('Sign in'));
  });
});
