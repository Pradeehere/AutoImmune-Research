// The one particle figure of the app: state mapping, placement and anchors (22 December 2026).
import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { markup, htmlText } from './render';
import {
  AgentAnchor, PHASE_STATE, PHASE_TONE, QUIET, SOURCE_LABEL, Travel, cueForJob, cueForRelease, cueForStage,
  cueForStep, easeRig, emptyRig, illustrate, overallCue, pickAnchor, placeIn,
} from '../components/agent';
import { PARTICLE_AGENT_STATES } from '../components/ui/particle-agent';
import { PIPELINE_STAGES } from '../lib/stages';
import type { Job } from '../pages/Operations/model';

const job = (over: Partial<Job> = {}) => ({ id: 'abcdef0123456789', kind: 'target.validate', state: 'running', result: null, ...over }) as Job;

describe('the state mapping', () => {
  it('maps every phase of the brief to a real figure state, and never to voice or speaking', () => {
    const known = new Set(PARTICLE_AGENT_STATES.map((s) => s.id));
    for (const [phase, state] of Object.entries(PHASE_STATE)) {
      assert.ok(known.has(state), `${phase} -> ${state}`);
      assert.notEqual(state, 'voice');
      assert.notEqual(state, 'speaking');
    }
    assert.equal(PHASE_STATE.healthy, 'idle');
    assert.equal(PHASE_STATE.detecting, 'research');
    assert.equal(PHASE_STATE.diagnosing, 'thinking');
    assert.equal(PHASE_STATE.inspecting, 'reading');
    assert.equal(PHASE_STATE.reviewing, 'review');
    assert.equal(PHASE_STATE.validating, 'analyse');
    assert.equal(PHASE_STATE.deploying, 'streaming');
    assert.equal(PHASE_STATE.failure, 'error');
    assert.equal(PHASE_STATE.recovered, 'idle');
    assert.ok(['idle', 'asleep'].includes(PHASE_STATE.awaiting_approval));
  });

  it('keeps colour for state: red for failure, amber for approval, green for recovery, cyan while working', () => {
    assert.equal(PHASE_TONE.failure, 'danger');
    assert.equal(PHASE_TONE.awaiting_approval, 'warning');
    assert.equal(PHASE_TONE.recovered, 'success');
    assert.equal(PHASE_TONE.validating, 'info');
    assert.equal(PHASE_TONE.quiet, 'neutral');
  });

  it('reads jobs as the platform reports them', () => {
    assert.equal(cueForJob(job()).phase, 'validating');
    assert.equal(cueForJob(job({ kind: 'target.release' })).phase, 'deploying');
    assert.equal(cueForJob(job({ state: 'queued' })).phase, 'waiting');
    assert.equal(cueForJob(job({ state: 'dead' })).phase, 'failure');
    assert.equal(cueForJob(job({ state: 'succeeded', result: 'failed' })).phase, 'failure');
    assert.equal(cueForJob(job({ state: 'succeeded', result: 'passed' })).phase, 'healthy');
    assert.equal(cueForJob(job({ state: 'succeeded', result: 'not_validated' })).tone, 'neutral');
    assert.equal(cueForJob(job()).source, 'live');
    assert.match(cueForJob(job()).label, /abcdef01/);
  });

  it('reads releases, and rests on a state it does not know', () => {
    assert.equal(cueForRelease({ id: 'r1', state: 'awaiting_approval' }).phase, 'awaiting_approval');
    assert.equal(cueForRelease({ id: 'r1', state: 'running' }).state, 'streaming');
    assert.equal(cueForRelease({ id: 'r1', state: 'promoted' }).phase, 'recovered');
    assert.equal(cueForRelease({ id: 'r1', state: 'rolled_back' }).tone, 'danger');
    assert.equal(cueForRelease({ id: 'r1', state: 'something_new' }).phase, 'quiet');
  });

  it('never shows a gate as passed before the server says so', () => {
    assert.equal(cueForStep('V1', 'active').phase, 'validating');
    assert.notEqual(cueForStep('V1', 'active').tone, 'success');
    assert.notEqual(cueForStep('V1', 'pending').tone, 'success');
    assert.equal(cueForStep('V1', 'done').tone, 'success');
    assert.equal(cueForStep('V1', 'failed').phase, 'failure');
  });

  it('shows rest, not activity, when nothing is running', () => {
    const finished = [job({ state: 'succeeded', result: 'passed' }), job({ state: 'dead' })];
    assert.deepEqual(overallCue(finished, [{ id: 'r', state: 'promoted' }]), QUIET);
    assert.equal(QUIET.source, 'idle');
    assert.equal(QUIET.state, 'idle');
  });

  it('picks the selected item first, then the most pressing live work', () => {
    const jobs = [job({ id: 'a1', state: 'queued' }), job({ id: 'b2' }), job({ id: 'c3' })];
    assert.match(overallCue(jobs, []).label, /2 jobs running/);
    assert.equal(overallCue(jobs, [{ id: 'r', state: 'running' }]).phase, 'deploying');
    assert.equal(overallCue(jobs, [], { job: jobs[0] }).phase, 'waiting');
    assert.equal(overallCue([], [{ id: 'r', state: 'awaiting_approval' }]).phase, 'awaiting_approval');
  });

  it('covers every recorded pipeline stage, as recorded, not live', () => {
    for (const stage of PIPELINE_STAGES) {
      const c = cueForStage(stage.id, stage.name);
      assert.notEqual(c.phase, 'quiet', stage.id);
      assert.equal(c.source, 'recorded');
    }
    assert.equal(illustrate('failure', 'x').source, 'illustration');
  });
});

describe('placement', () => {
  it('centres the figure in its anchor and keeps it inside the box', () => {
    const p = placeIn({ left: 100, top: 50, width: 400, height: 450 });
    assert.equal(p.x, 300);
    assert.equal(p.y, 275);
    assert.ok(p.u * 2.25 <= 450);
    const narrow = placeIn({ left: 0, top: 0, width: 100, height: 600 });
    assert.ok(narrow.u * 2.6 <= 100, 'never wider than the box');
  });

  it('chooses the anchor nearest the middle of the screen, higher priority first, none when all are off screen', () => {
    const box = (top: number) => ({ left: 0, top, width: 300, height: 300 });
    const a = { id: 1, priority: 0, box: box(-250) };
    const b = { id: 2, priority: 0, box: box(300) };
    assert.equal(pickAnchor([a, b], 1000, 900)?.id, 2);
    assert.equal(pickAnchor([a, { ...b, priority: -1 }], 1000, 900)?.id, 1);
    assert.equal(pickAnchor([{ ...a, box: box(-400) }, { ...b, box: box(950) }], 1000, 900), null);
    assert.equal(pickAnchor([{ ...b, box: { ...b.box, height: 0 } }], 1000, 900), null);
  });

  it('tracks an anchor exactly, glides to a new one, and jumps there with reduced motion', () => {
    const t = new Travel();
    assert.deepEqual(t.step(1, { x: 100, y: 100, u: 50 }, 0.016), { x: 100, y: 100, u: 50 });
    assert.deepEqual(t.step(1, { x: 100, y: 180, u: 50 }, 0.016), { x: 100, y: 180, u: 50 }, 'scrolls with the page, no lag');
    const mid = t.step(2, { x: 700, y: 180, u: 100 }, 0.016);
    assert.ok(mid.x > 100 && mid.x < 700, `glides: ${mid.x}`);
    assert.ok(t.moving);
    for (let i = 0; i < 200; i++) t.step(2, { x: 700, y: 180, u: 100 }, 0.016);
    assert.equal(t.moving, false);
    const r = new Travel();
    r.step(1, { x: 0, y: 0, u: 10 }, 0, false);
    assert.deepEqual(r.step(2, { x: 500, y: 0, u: 10 }, 0, false), { x: 500, y: 0, u: 10 });
  });

  it('eases arm weights but copies positions, so a hand stays on its target while scrolling', () => {
    const rig = emptyRig();
    const want = { ...emptyRig(), rReach: 1, rHx: 640, rHy: 220 };
    easeRig(rig, want, 0.016);
    assert.ok(rig.rReach > 0 && rig.rReach < 1);
    assert.equal(rig.rHx, 640);
    easeRig(rig, want, 0);
    assert.equal(rig.rReach, 1);
  });
});

describe('the anchor', () => {
  it('holds its space and says where its state comes from, without a stage', () => {
    const html = markup(<AgentAnchor cue={illustrate('validating', 'V2 regression suite')} className="h-40" />);
    assert.match(html, /data-agent-state="analyse"/);
    assert.match(html, /data-agent-source="illustration"/);
    const words = htmlText(html);
    assert.match(words, /Illustration/);
    assert.match(words, /V2 regression suite/);
    assert.doesNotMatch(html, /<canvas/, 'no canvas of its own');
  });

  it('labels every source differently', () => {
    assert.equal(new Set(Object.values(SOURCE_LABEL)).size, 4);
    const html = markup(<AgentAnchor cue={QUIET} />);
    assert.match(htmlText(html), /Nothing running/);
  });
});
