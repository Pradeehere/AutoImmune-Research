// The landing page's opening scene with the particle figure (22 December 2026; redesigned the same day: the
// step-toggle tour that rendered its own <ParticleAgent> is gone, the figure is placed through an anchor).
import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { markup, htmlText, publishedSnapshot } from './render';
import { LandingPage } from '../pages/Landing/LandingPage';
import { ParticleAgent } from '../components/ui/particle-agent';
import { ACTOR_LABEL, PIPELINE_STAGES } from '../lib/stages';
import type { EvidenceSnapshot } from '../types/evidence';

const noop = () => {};
const page = (snapshot: EvidenceSnapshot | null = null) => markup(<LandingPage snapshot={snapshot} onEnterConsole={noop} />);
const hero = (html = page()) => html.match(/<section[^>]*data-scene="awakening"[^]*?<\/section>/)?.[0] ?? '';
const scene = (html: string, id: string) => html.match(new RegExp(`<section[^>]*data-scene="${id}"[^]*?</section>`))?.[0] ?? '';

describe('the hero of the landing page', () => {
  it('keeps one main heading, the new title and line, and both ways in', () => {
    const html = page();
    assert.equal(html.match(/<h1[\s>]/g)?.length, 1, 'exactly one h1');
    assert.equal(htmlText(html.match(/<h1[^]*?<\/h1>/)![0]), 'Software That Learns to Heal.');
    const top = htmlText(hero(html));
    assert.match(top, /Detect failures\. Understand their causes\. Validate repairs\. Recover safely\./);
    assert.match(hero(html), /<button type="button"[^>]*>Explore the research/);
    assert.match(hero(html), /<a href="\/operations"[^>]*>Operations console<\/a>/);
  });

  it('places the figure through an anchor, as an illustration, never as a live view', () => {
    const h = hero();
    assert.match(h, /class="agent-anchor"/);
    assert.deepEqual([...h.matchAll(/data-agent-source="(\w+)"/g)].map((m) => m[1]), ['illustration']);
    assert.match(htmlText(h), /Illustration · Acts out each step; nothing here is live/);
  });

  it('draws no canvas of its own and no longer renders the particle component directly', () => {
    for (const html of [page(), page(publishedSnapshot() as EvidenceSnapshot)]) {
      const content = html.slice(html.indexOf('<main'));
      assert.ok(content.length > 1000 && !/<canvas[\s>]/.test(content), 'the one figure canvas belongs to the stage, not the page');
      // The only other canvas is the header's shared navigation (its moving water), not the figure.
      assert.deepEqual([...html.matchAll(/<canvas([^>]*)>/g)].map((m) => m[1]), [' class="nimbus-water" aria-hidden="true"']);
      assert.ok(!html.includes('overflow-hidden bg-black'), 'no <ParticleAgent> wrapper');
    }
  });

  it('has no motion that plays on its own, so it needs no pause control: the scroll tells the story', () => {
    const h = hero();
    assert.ok(!/aria-pressed/.test(h), 'the step toggles of the old tour are gone');
    assert.ok(!/Pause motion|Play motion/.test(htmlText(h)));
  });

  it('names a model only where one may be used: diagnosis and patch drafting', () => {
    for (const html of [page(), page(publishedSnapshot() as EvidenceSnapshot)]) {
      for (const id of ['awakening', 'observation', 'failure', 'validation', 'decision', 'recovery', 'consoles']) {
        assert.ok(!/\bmodels?\b/i.test(htmlText(scene(html, id))), `${id} mentions a model`);
      }
      assert.match(htmlText(scene(html, 'diagnosis')), /one of only two steps where a model may be used/);
      assert.match(htmlText(scene(html, 'patches')), /the other step where a model may be used/);
    }
    assert.deepEqual(PIPELINE_STAGES.filter((s) => s.actor === 'model').map((s) => s.id), ['diagnosis', 'candidate_generation']);
    assert.equal(ACTOR_LABEL.model, 'AI model in live runs');
  });
});

describe('the particle figure', () => {
  it('draws on a canvas that screen readers skip, in a black box sized by the caller', () => {
    const html = markup(<ParticleAgent className="absolute inset-0" />);
    assert.match(html, /<canvas aria-hidden="true"/);
    assert.match(html, /^<div class="overflow-hidden bg-black absolute inset-0"/);
  });

  it('has a default size when the caller gives none', () => {
    assert.match(markup(<ParticleAgent />), /class="overflow-hidden bg-black relative h-\[560px\] w-full"/);
  });
});
