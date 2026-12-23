// The landing page's opening scene (22 December 2026). First the particle figure through an anchor; then the crowd
// hero (components/ui/crowd-hero), with the figure joining the story from the second scene.
import { existsSync, readFileSync } from 'node:fs';
import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { markup, htmlText, publishedSnapshot } from './render';
import { LandingPage } from '../pages/Landing/LandingPage';
import { ParticleAgent } from '../components/ui/particle-agent';
import { REPAIR_BEATS } from '../components/ui/crowd-hero';
import { ACTOR_LABEL, PIPELINE_STAGES } from '../lib/stages';
import type { EvidenceSnapshot } from '../types/evidence';

const noop = () => {};
const page = (snapshot: EvidenceSnapshot | null = null) => markup(<LandingPage snapshot={snapshot} onEnterConsole={noop} />);
const hero = (html = page()) => html.match(/<section[^>]*data-scene="awakening"[^]*?<\/section>/)?.[0] ?? '';
const scene = (html: string, id: string) => html.match(new RegExp(`<section[^>]*data-scene="${id}"[^]*?</section>`))?.[0] ?? '';

describe('the hero of the landing page', () => {
  it('keeps one main heading, the new title and both ways in, and nothing else above the crowd', () => {
    const html = page();
    assert.equal(html.match(/<h1[\s>]/g)?.length, 1, 'exactly one h1');
    assert.equal(htmlText(html.match(/<h1[^]*?<\/h1>/)![0]), 'Software That Learns to Heal.');
    const top = htmlText(hero(html));
    // 23 December 2026: the kicker line, the lead paragraph and the header's area label were taken off the page.
    assert.doesNotMatch(top, /Detect failures|self-healing pipeline · research prototype|Scroll to follow/);
    assert.doesNotMatch(hero(html), /class="(kick|lead)"/);
    assert.doesNotMatch(html.slice(0, html.indexOf('<main')), />Research Prototype</);
    assert.doesNotMatch(html.slice(html.indexOf('<footer')), /research prototype, not a production service/);
    for (const note of html.match(/<p[^>]*data-source="illustration"[^>]*>/g) ?? []) assert.match(note, /class="sr-only/, 'example tables say so to screen readers only');
    assert.ok((html.match(/data-source="illustration"/g) ?? []).length > 0, 'the example tables still carry the label');
    assert.match(hero(html), /<button type="button"[^>]*>Explore the research/);
    assert.match(hero(html), /<a href="\/operations"[^>]*>Operations console<\/a>/);
  });

  it('leaves the particle figure to the story and says the crowd is an illustration', () => {
    for (const html of [page(), page(publishedSnapshot() as EvidenceSnapshot)]) {
      const h = hero(html);
      assert.ok(!/agent-anchor|data-agent-source/.test(h), 'the hero has an opaque picture of its own: no anchor behind it');
      assert.match(htmlText(h), /Illustration · nothing here is live/);
      assert.match(scene(html, 'observation'), /class="agent-anchor"/, 'the figure joins at the second scene');
    }
  });

  it('draws one decorative canvas of its own, which screen readers skip, and no particle component', () => {
    for (const html of [page(), page(publishedSnapshot() as EvidenceSnapshot)]) {
      const content = html.slice(html.indexOf('<main'));
      assert.ok(content.length > 1000);
      assert.deepEqual([...content.matchAll(/<canvas([^>]*)>/g)].map((m) => m[1]), [' class="fx" aria-hidden="true"']);
      assert.ok(/<canvas class="fx"/.test(hero(html)), 'the one page canvas is the hero\'s beams');
      // The other canvas is the header's shared navigation (its moving water).
      assert.deepEqual([...html.matchAll(/<canvas([^>]*)>/g)].map((m) => m[1]), [' class="nimbus-water" aria-hidden="true"', ' class="fx" aria-hidden="true"']);
      assert.ok(!html.includes('overflow-hidden bg-black'), 'no <ParticleAgent> wrapper');
      for (const id of ['crowd', 'beacon']) assert.match(hero(html), new RegExp(`class="${id}" aria-hidden="true"`));
    }
  });

  it('plays on its own only with a pause control, and holds still with reduced motion', () => {
    const h = hero();
    assert.match(h, /<button type="button" class="btn pause" aria-pressed="false">[^]*?Pause animation<\/button>/);
    const css = h.match(/<style>([^]*?)<\/style>/)![1];
    assert.match(css, /@media \(prefers-reduced-motion:reduce\)\{\.rch \*\{animation:none!important;transition:none!important\}\.rch \.pause\{display:none\}\}/);
    assert.match(css, /\.rch\.rch-still \.bg i,\.rch\.rch-still \.caret\{animation-play-state:paused\}/, 'pausing stops the looping CSS too');
  });

  it('loads nothing from other sites: the crowd is served by the site, as its Content-Security-Policy requires', () => {
    const h = hero();
    assert.ok(!/https?:\/\//.test(h.replace(/xmlns="[^"]*"/g, '')), 'no remote fonts, images or styles');
    for (let i = 1; i <= 20; i++) {
      const svg = readFileSync(`public/landing/peeps/peep-${String(i).padStart(2, '0')}.svg`, 'utf-8');
      assert.ok(!/<script|<foreignObject|\bon[a-z]+=|href="http/i.test(svg), `peep ${i} is a plain drawing`);
    }
    assert.ok(existsSync('public/landing/peeps/README.md'), 'where the drawings come from, and their licence');
  });

  it('acts out outcomes the decision rules can give, in the colour of each, and only AI steps that may use a model', () => {
    for (const b of REPAIR_BEATS) {
      assert.ok(['Promoted', 'Rolled back', 'Needs approval', 'Rejected'].includes(b.rtag), b.rtag);
      assert.equal(b.rtone, { Promoted: 'ok', 'Rolled back': 'fail', 'Needs approval': 'risk', Rejected: 'fail' }[b.rtag]);
      assert.ok(['AI · Diagnosis', 'AI · Patch'].includes(b.lab), b.lab);
      assert.ok(!/\bmodels?\b/i.test(Object.values(b).join(' ')));
    }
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
