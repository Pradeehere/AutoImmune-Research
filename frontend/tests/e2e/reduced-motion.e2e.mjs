// Reduced-motion check of the operations view (P17 acceptance: "reduced-motion"), against a live API.
//
// Environment: AUTOIMMUNE_BROWSER_URL (the served console), AUTOIMMUNE_BROWSER_OPERATOR (an operator token),
// AUTOIMMUNE_BROWSER_PATCH (a staged patch digest of an already registered project), AUTOIMMUNE_BROWSER_EVIDENCE
// (a private screenshot directory) and optionally AUTOIMMUNE_BROWSER_CHANNEL. Run with no worker attached: the
// validation it queues is cancelled before anything picks it up.
//
// In a context that asks for reduced motion it walks the view's states (signed out, sign-in error, signed in, validation
// queued, validation cancelled with its event, signed out again) and, in each, after hovering and focusing every
// control, requires:
//   - the media query (prefers-reduced-motion: reduce) to match, so the emulation is in effect;
//   - no element or ::before/::after with an animation or transition longer than 0.1 ms (globals.css cuts both);
//   - no running Web Animation longer than 0.1 ms (document.getAnimations(), CSS animations and transitions included).
//     The global rule sets 0.01 ms, not 0, so a hover or focus change starts a 0.01 ms transition that did not exist
//     without reduced motion (first run, 2026-12-17: 2 to 6 of them per state, all 0.01 ms). Those are counted and
//     printed, but they are not motion;
//   - scroll-behavior auto on the root element.
// The same states without reduced motion are measured first and printed, so the report shows how much motion the view
// has at all and a pass is not mistaken for proof that motion was removed. Exit code 1 if any check fails.
import assert from 'node:assert/strict';
import { mkdir } from 'node:fs/promises';
import { join } from 'node:path';
import { chromium } from 'playwright';

const { AUTOIMMUNE_BROWSER_URL: url, AUTOIMMUNE_BROWSER_OPERATOR: operator,
  AUTOIMMUNE_BROWSER_PATCH: patch, AUTOIMMUNE_BROWSER_EVIDENCE: evidence } = process.env;
assert(url && operator && patch && evidence, 'Set the private operations test fixture environment');
await mkdir(evidence, { recursive: true });

/** Motion now on the page: animations and transitions per element (ms), running Web Animations, media query. */
function measure() {
  const ms = (value) => value.split(',').map((s) => s.trim())
    .map((s) => (s.endsWith('ms') ? parseFloat(s) : parseFloat(s) * 1000));
  let elements = 0;
  let withMotion = 0;
  const offenders = [];
  for (const el of document.querySelectorAll('*')) {
    elements += 1;
    for (const pseudo of [null, '::before', '::after']) {
      const cs = getComputedStyle(el, pseudo);
      const animation = cs.animationName !== 'none' ? Math.max(...ms(cs.animationDuration)) : 0;
      const transition = cs.transitionProperty !== 'none' ? Math.max(...ms(cs.transitionDuration)) : 0;
      if (animation > 0.1 || transition > 0.1) {
        withMotion += 1;
        if (offenders.length < 10) {
          offenders.push(`${el.tagName.toLowerCase()}${pseudo ?? ''}.${String(el.className).slice(0, 60)} `
            + `animation ${animation} ms (${cs.animationName}), transition ${transition} ms (${cs.transitionProperty})`);
        }
      }
    }
  }
  const running = document.getAnimations().filter((a) => a.playState === 'running').map((a) => ({
    type: a.constructor.name,
    what: a.transitionProperty ?? a.animationName ?? '',
    ms: a.effect?.getComputedTiming?.().activeDuration ?? null,
  }));
  return {
    reduce: matchMedia('(prefers-reduced-motion: reduce)').matches,
    elements,
    withMotion,
    offenders,
    running: running.length,
    runningLongest: running.reduce((m, a) => Math.max(m, a.ms ?? Infinity), 0),
    runningLong: running.filter((a) => a.ms === null || a.ms > 0.1),
    runningKinds: [...new Set(running.map((a) => `${a.type}:${a.what}:${a.ms}ms`))].slice(0, 8),
    scroll: getComputedStyle(document.documentElement).scrollBehavior,
  };
}

/** Hover and focus every control (transitions start on these), then measure while any would still be running. */
async function exercise(page) {
  const controls = page.locator('button:visible, input:visible, select:visible, a:visible');
  const n = await controls.count();
  for (let i = 0; i < n; i += 1) {
    const c = controls.nth(i);
    await c.hover({ trial: false }).catch(() => {});
    await c.focus().catch(() => {});
  }
  return page.evaluate(measure);
}

async function walk(reducedMotion, states) {
  const browser = await chromium.launch(process.env.AUTOIMMUNE_BROWSER_CHANNEL
    ? { channel: process.env.AUTOIMMUNE_BROWSER_CHANNEL } : {});
  const results = [];
  try {
    const context = await browser.newContext({ viewport: { width: 1366, height: 768 }, reducedMotion });
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));
    for (const [name, step] of states) {
      await step(page);
      const m = await exercise(page);
      results.push({ mode: reducedMotion, state: name, ...m });
      console.log(JSON.stringify(results.at(-1)));
      if (reducedMotion === 'reduce') {
        for (const [width, height] of [[1366, 768], [390, 844]]) {
          await page.setViewportSize({ width, height });
          await page.screenshot({ path: join(evidence, `reduced-motion-${name}-${width}x${height}.png`) });
        }
        await page.setViewportSize({ width: 1366, height: 768 });
      }
    }
    assert.deepEqual(errors, [], 'page errors');
  } finally {
    await browser.close();
  }
  return results;
}

const signedOut = ['signed-out', async (page) => {
  await page.goto(`${url}/operations`);
  await page.getByLabel('Operator token').waitFor();
}];
const signInError = ['sign-in-error', async (page) => {
  await page.getByLabel('Operator token').fill('x'.repeat(32));
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('alert').getByText('valid bearer credentials required').waitFor();
}];
const signedIn = ['signed-in', async (page) => {
  await page.getByLabel('Operator token').fill(operator);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('heading', { name: 'Releases' }).waitFor();
}];
const queued = ['validation-queued', async (page) => {
  await page.getByLabel('Staged patch SHA-256').fill(patch);
  await page.getByRole('button', { name: 'Queue validation' }).click();
  await page.getByRole('status').getByText('Validation queued').waitFor();
}];
const cancelled = ['validation-cancelled', async (page) => {
  await page.getByRole('button', { name: 'Cancel validation' }).click();
  await page.getByText('job.cancelled', { exact: true }).waitFor();
}];
const signedOutAgain = ['signed-out-again', async (page) => {
  await page.getByRole('button', { name: 'Sign out' }).click();
  await page.getByLabel('Operator token').waitFor();
}];

// Without reduced motion: the read-only states, to show what motion the view has at all.
const normal = await walk('no-preference', [signedOut, signInError, signedIn]);
// With reduced motion: every state, including the ones that write (one validation queued, then cancelled).
const reduced = await walk('reduce', [signedOut, signInError, signedIn, queued, cancelled, signedOutAgain]);

const failures = reduced.filter((r) => !r.reduce || r.offenders.length || r.runningLong.length || r.scroll !== 'auto');
console.log('REDUCED_MOTION_SUMMARY ' + JSON.stringify({
  states_checked: reduced.length,
  failures: failures.map((r) => r.state),
  normal_mode_elements_with_motion: Math.max(...normal.map((r) => r.withMotion)),
  normal_mode_running_animations: Math.max(...normal.map((r) => r.running)),
  reduced_mode_running_animations_max: Math.max(...reduced.map((r) => r.running)),
  reduced_mode_longest_running_ms: Math.max(...reduced.map((r) => r.runningLongest)),
}));
assert.equal(failures.length, 0, `reduced-motion failures: ${JSON.stringify(failures)}`);
console.log('Reduced motion: every operations state checked; no animation or transition over 0.1 ms, no smooth scroll');
