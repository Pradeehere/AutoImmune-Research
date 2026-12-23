// The whole UI in the landing hero's look (22 December 2026): one light sage theme, serif headlines, white cards
// that tilt in 3D, a drifting backdrop, and a character from the hero's crowd in place of the particle figure.
// 22 December 2026, later: every character walks in the first slide; every later scene and page has its own.
import { readFileSync } from 'node:fs';
import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { markup, htmlText, publishedSnapshot } from './render';
import { AgentAnchor, illustrate, cue, QUIET } from '../components/agent';
import { Persona, PERSON_SRC, CAST, PEOPLE, personSrc } from '../components/agent/Persona';
import { SiteBackdrop, mayTilt, tiltFor, TILT_MAX } from '../lib/depth';
import { LandingPage } from '../pages/Landing/LandingPage';
import type { EvidenceSnapshot } from '../types/evidence';

const css = readFileSync('src/styles/globals.css', 'utf-8');
/** The rule's own @media block: the text from the last @media before it. */
const mediaOf = (selector: string) => {
  const at = css.indexOf(selector);
  assert.ok(at >= 0, `${selector} is in globals.css`);
  return css.slice(css.lastIndexOf('@media', at), at);
};

describe('the characters', () => {
  it('stands in every anchor instead of the particle figure, with no canvas, and the anchor still says where its state comes from', () => {
    const html = markup(<AgentAnchor cue={illustrate('validating', 'V2 regression suite')} className="relative h-40" />);
    assert.match(html, /<div class="persona" data-state="analyse" data-tone="info"/);
    assert.ok(html.includes(`src="${PERSON_SRC}"`));
    assert.doesNotMatch(html, /<canvas/);
    assert.match(html, /<div class="relative h-40" aria-hidden="true">/, 'the drawing is decoration; the caption carries the words');
    assert.match(htmlText(html), /Illustration · V2 regression suite/);
  });

  it('acts out each state: gates circle while validating, a patch while drafting, dots while diagnosing, a page while inspecting', () => {
    const of = (phase: Parameters<typeof illustrate>[0]) => markup(<Persona cue={illustrate(phase, 'x')} />);
    assert.deepEqual([...of('validating').matchAll(/<b style="--i:\d">(V\d)<\/b>/g)].map((m) => m[1]), ['V0', 'V1', 'V2', 'V3']);
    assert.match(of('drafting'), /class="persona-orbit"><b class="persona-card">/);
    assert.match(of('diagnosing'), /class="persona-dots"/);
    assert.match(of('inspecting'), /class="persona-doc"/);
    assert.match(of('waiting'), /class="persona-z"/);
    for (const phase of ['quiet', 'detecting', 'failure'] as const) assert.doesNotMatch(of(phase), /persona-(orbit|dots|doc|z)"/, phase);
  });

  it('keeps colour for state: a cross for failure, a check for recovery, "!" when a person is needed, nothing while quiet', () => {
    const badge = (c: ReturnType<typeof cue>) => markup(<Persona cue={c} />).match(/class="persona-badge">([^<]*)</)?.[1] ?? null;
    assert.equal(badge(illustrate('failure', 'x')), '✕');
    assert.equal(badge(illustrate('recovered', 'x')), '✓');
    assert.equal(badge(illustrate('awaiting_approval', 'x')), '!');
    assert.equal(badge(QUIET), null);
    assert.match(markup(<Persona cue={illustrate('failure', 'x')} />), /data-state="error" data-tone="danger"/);
  });

  it('gives every scene of the landing page a character of its own, standing in the middle of its ring', () => {
    const html = markup(<LandingPage snapshot={publishedSnapshot() as EvidenceSnapshot} onEnterConsole={() => {}} />);
    const people = [...html.matchAll(/<div class="persona"[^]*?<img src="([^"]+)"/g)].map((m) => m[1]);
    assert.equal(people.length, 8, 'one in each scene after the hero');
    assert.equal(new Set(people).size, 8, 'no two scenes share a character');
    assert.ok(!people.includes(PERSON_SRC), 'the hero\'s lead walker is not cast again');
    const foot = [...html.matchAll(/--foot:([\d.]+)%/g)].map((m) => +m[1]);
    assert.equal(foot.length, 8);
    for (const f of foot) assert.ok(f > 9 && f < 13.2, `floor at the drawing's foot, got ${f}%`);
  });

  it('casts a different character on every scene and page, from the twenty that exist', () => {
    const ids = Object.values(CAST);
    assert.equal(new Set(ids).size, ids.length, 'every slide has its own');
    for (const id of ids as readonly string[]) assert.ok(id in PEOPLE && id !== '03', id);
    assert.equal(personSrc('14'), '/landing/peeps/peep-14.svg');
    assert.match(markup(<AgentAnchor person={CAST.validation} cue={illustrate('validating', 'x')} />), /src="\/landing\/peeps\/peep-14\.svg"/);
  });

  it('walks all twenty characters through the first slide', () => {
    const hero = readFileSync('src/pages/Landing/scenes/Hero.tsx', 'utf-8');
    assert.match(hero, /<CrowdHero walkers=\{WALKERS\}/);
    assert.match(hero, /const WALKERS = Object\.keys\(PEOPLE\)\.length \* 2;/, 'a whole number of rounds of the twenty');
    assert.equal(Object.keys(PEOPLE).length, 20);
    const crowd = readFileSync('src/components/ui/crowd-hero.tsx', 'utf-8');
    assert.match(crowd, /who: PEEPS\[i % PEEPS\.length\]/, 'walkers are dealt the characters in turn, none left out');
    assert.match(crowd, /p\.img\.src = person \?\? p\.who;/);
    // 23 December 2026: the first slide is one screen under the 56px header, and its parts shrink with the window's height.
    assert.match(crowd, /\.rch\{[^}]*height:calc\(100svh - 3\.5rem\);min-height:520px;/);
    assert.match(crowd, /\.rch \.crowd\{[^}]*height:clamp\(180px,40svh,350px\)/);
    assert.match(crowd, /Math\.min\(W \/ 1240, BH \/ 350\)/, 'people shrink with the crowd, not only with the width');
  });
});

describe('depth', () => {
  it('tilts a card toward the pointer, flat in the middle and never past the limit', () => {
    assert.deepEqual(tiltFor(0.5, 0.5), { rx: 0, ry: 0 });
    const corner = tiltFor(0, 0);
    assert.equal(corner.rx, TILT_MAX.deg);
    assert.equal(corner.ry, -TILT_MAX.deg);
    assert.deepEqual(tiltFor(-3, 9), tiltFor(0, 1), 'outside the card counts as its edge');
  });

  it('never tilts a big card, one marked off, or one holding an open menu or the focus', () => {
    const card = (tilt?: string, inside: unknown = null) => ({ dataset: tilt ? { tilt } : {}, querySelector: () => inside }) as unknown as HTMLElement;
    assert.equal(mayTilt(card(), { width: 320, height: 200 }), true);
    assert.equal(mayTilt(card(), { width: TILT_MAX.width + 1, height: 200 }), false);
    assert.equal(mayTilt(card(), { width: 320, height: TILT_MAX.height + 1 }), false);
    assert.equal(mayTilt(card('off'), { width: 320, height: 200 }), false);
    assert.equal(mayTilt(card(undefined, {}), { width: 320, height: 200 }), false);
  });

  it('moves nothing for a visitor who asks for less motion: tilt, the 3D entrances and the drifting backdrop sit behind no-preference', () => {
    for (const selector of ['.tilt-on.tilt-on {', '[data-enter="wait"] {', '.site-backdrop .f1 { animation']) {
      assert.match(mediaOf(selector), /prefers-reduced-motion: no-preference/, selector);
    }
    assert.match(mediaOf('.tilt-on.tilt-on {'), /hover: hover\) and \(pointer: fine/, 'no tilt on touch');
    assert.doesNotMatch(css.slice(css.indexOf('[data-enter="wait"] {'), css.indexOf('[data-enter="in"] {')), /opacity/, 'movement only, no fade');
  });

  it('draws the backdrop as decoration, from the site itself', () => {
    const html = markup(<SiteBackdrop />);
    assert.match(html, /^<div class="site-backdrop" aria-hidden="true">/);
    assert.doesNotMatch(html, /<canvas|https?:/);
  });
});

describe('the look', () => {
  it('serves its fonts from the site: no font or style is fetched from another', () => {
    const main = readFileSync('src/main.tsx', 'utf-8');
    for (const pkg of ['@fontsource-variable/inter', '@fontsource-variable/source-serif-4', '@fontsource-variable/jetbrains-mono']) assert.ok(main.includes(`import '${pkg}`), pkg);
    for (const file of ['src/styles/globals.css', 'src/components/ui/crowd-hero.tsx', 'index.html']) {
      assert.doesNotMatch(readFileSync(file, 'utf-8'), /fonts\.googleapis|fonts\.gstatic|@import url\(/, file);
    }
  });

  it('sets headlines in the serif and the brand green on the one primary action', () => {
    assert.match(css, /h1, h2 \{\s*font-family: var\(--font-display\);/);
    assert.match(css, /--action: #2E7D5B;/);
    assert.match(css, /--font-display: "Source Serif 4 Variable"/);
  });
});
