// Layout, accessibility and navigation checks of the served console, in a real browser. Needs no platform API and
// writes nothing (screenshots only when AUTOIMMUNE_BROWSER_EVIDENCE names a directory).
//
// Usage (from frontend/, with a build served, e.g. `npx vite preview --port 4174 --strictPort`):
//   npm run test:e2e:console -- http://localhost:4174 [words a check's name must contain one of]
// The browser is chosen by AUTOIMMUNE_BROWSER_ENGINE and AUTOIMMUNE_BROWSER_CHANNEL, see browser.mjs.
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { join } from 'node:path';
import { ENGINE, PHONE, launch, shown } from './browser.mjs';
import { operationsChecks } from './checks-operations.mjs';
import { researchChecks } from './checks-research.mjs';
import { cramped } from './layout.mjs';

const base = (process.argv[2] || 'http://localhost:4174').replace(/\/$/, '');
const words = process.argv.slice(3);
const evidence = process.env.AUTOIMMUNE_BROWSER_EVIDENCE;
const axe = readFileSync(createRequire(import.meta.url).resolve('axe-core/axe.min.js'), 'utf-8');
const snapshot = JSON.parse(readFileSync(new URL('../../public/data/evidence_snapshot.json', import.meta.url), 'utf-8'));
const WIDTHS = [320, 375, 390, 768, 1024, 1440, 1920];
const ROUTES = { landing: '/', overview: '/console', explorer: '/console/explorer', inspector: '/console/inspector', results: '/console/results',
  risk: '/console/risk-estimation', cost: '/console/validation-cost', operations: '/operations', missing: '/no/such/page' };
if (evidence) await mkdir(evidence, { recursive: true });

const checks = [];
const check = (name, options, run) => {
  if (words.length === 0 || words.some((word) => name.includes(word))) checks.push({ name, options, run });
};
const assert = (condition, message) => { if (!condition) throw new Error(message); };
const settle = async (page) => {
  await page.waitForLoadState('networkidle');
  await page.locator('h1:visible, [role="heading"]:visible, h2:visible').first().waitFor();
  await page.waitForFunction(() => ![...document.querySelectorAll('[role="status"]')].some((e) => /^Loading|^Checking/.test(e.textContent)));
};

for (const [name, path] of Object.entries(ROUTES)) {
  check(`${name}: fits every width, with one main heading`, {}, async (page) => {
    await page.goto(base + path);
    await settle(page);
    const wide = [];
    const tight = [];
    for (const width of WIDTHS) {
      await page.setViewportSize({ width, height: width < 700 ? 800 : 900 });
      const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      if (over > 0) wide.push(`${width}px by ${over}`);
      tight.push(...(await cramped(page)).map((problem) => `${width}px: ${problem}`));
      if (evidence) await page.screenshot({ path: join(evidence, `${name}-${width}.png`) });
    }
    assert(wide.length === 0, `scrolls sideways at ${wide.join(', ')}`);
    assert(tight.length === 0, tight.join(' | '));
    const headings = await page.getByRole('heading', { level: 1 }).count();
    assert(headings === 1, `${headings} visible h1`);
    return WIDTHS.join(', ');
  });
  for (const theme of ['light', 'dark']) {
    check(`${name}: no accessibility violations (${theme})`, { colorScheme: theme }, async (page) => {
      await page.addInitScript((value) => localStorage.setItem('theme', value), theme);
      await page.goto(base + path);
      await settle(page);
      const found = [];
      for (const width of [1366, 390]) {
        await page.setViewportSize({ width, height: 800 });
        await page.evaluate(axe);
        const result = await page.evaluate(() => window.axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'] }));
        found.push(...result.violations.map((v) => `${width}px ${v.id} (${v.impact}, ${v.nodes.length}): ${v.nodes[0].html.slice(0, 120)}`));
      }
      assert(found.length === 0, found.join(' | '));
      return '1366 and 390 px';
    });
  }
}

check('an unknown address says so and links back', {}, async (page) => {
  await page.goto(`${base}/console/nothing-here`);
  await page.getByRole('heading', { name: 'There is no page at this address' }).waitFor();
  await page.getByRole('main').getByRole('link', { name: 'Research Console' }).click();
  await page.waitForURL(`${base}/console`);
});

const run = snapshot.runs.at(-1).run_id;
check('a run has an address: it opens, survives a reload, and Back returns to the previous run', {}, async (page) => {
  const heading = page.locator('main h1').first().locator('xpath=..');
  await page.goto(`${base}/console/explorer?run=${run}`);
  await heading.getByText(run).first().waitFor();
  await page.reload();
  await heading.getByText(run).first().waitFor();
  const other = page.locator(`aside [role="list"] button:not(:has(code[title="${run}"]))`).first();
  const id = await other.locator('code[title]').getAttribute('title');
  await other.click();
  await heading.getByText(id).first().waitFor();
  assert(new URL(page.url()).searchParams.get('run') === id, page.url());
  await page.goBack();
  await heading.getByText(run).first().waitFor();
});

check('filters are kept in the address', {}, async (page) => {
  await page.goto(`${base}/console/explorer`);
  await settle(page);
  const rows = page.locator('aside [role="list"] button');
  const all = await rows.count();
  await page.locator('#outcome-select').selectOption({ index: 1 });
  const some = await rows.count();
  assert(some > 0 && some < all, `${some} of ${all}`);
  await page.reload();
  await settle(page);
  assert(await rows.count() === some, 'the filter was lost on reload');
  return `${some} of ${all} runs`;
});

for (const [name, path] of [['explorer', '/console/explorer'], ['inspector', '/console/inspector']]) {
  check(`${name}: list and detail scroll by themselves on a wide screen`, {}, async (page) => {
    await page.goto(base + path);
    await settle(page);
    const height = await page.evaluate(() => [document.documentElement.scrollHeight, window.innerHeight]);
    assert(height[0] <= height[1], `the page is ${height[0]} px high in a window of ${height[1]}`);
    const row = page.locator('aside [role="list"] button').last();
    await row.scrollIntoViewIfNeeded();
    await row.click();
    const top = await page.locator('main h1').first().boundingBox();
    assert(top && top.y >= 0 && top.y < height[1], 'the opened record is not in view');
  });
  check(`${name}: on a phone the list opens a record and Back returns to it`, PHONE, async (page) => {
    await page.goto(base + path);
    await settle(page);
    const list = page.locator('aside [role="list"]');
    const row = list.locator('button').nth(3);
    assert(!(await page.locator('[data-pane="detail"]').isVisible()), 'both panes are shown');
    await row.tap();
    await page.locator('[data-pane="detail"] h1').first().waitFor();
    assert(!(await list.isVisible()), 'the list still covers the record');
    await page.getByRole('button', { name: /^(All|Back)/ }).first().tap();
    await list.waitFor();
  });
}

check('a run record that cannot be loaded says so and can be tried again', {}, async (page) => {
  let broken = true;
  await page.route(/\/data\/run-/, (route) => (broken ? route.abort() : route.continue()));
  await page.goto(`${base}/console/explorer?run=${run}`);
  const again = page.getByRole('button', { name: 'Try again' });
  await again.waitFor();
  broken = false;
  await again.click();
  await again.waitFor({ state: 'detached' });
});

check('the phone menu reaches every page', PHONE, async (page) => {
  await page.goto(`${base}/console`);
  await settle(page);
  const names = ['Overview', 'Pipeline Explorer', 'Patch Inspector', 'Research Results', 'Risk Estimation', 'Validation Cost', 'Operations Console', 'Project Home'];
  await page.getByRole('button', { name: 'Open menu' }).tap();
  const menu = page.getByRole('navigation', { name: 'Site menu' });
  for (const name of names) assert(await menu.getByRole('link', { name, exact: true }).isVisible(), `${name} is missing`);
  await menu.getByRole('link', { name: 'Validation Cost' }).tap();
  await page.waitForURL(`${base}/console/validation-cost`);
  assert(await menu.count() === 0, 'the menu stays open');
});

check('the keyboard reaches the content first and a dialog keeps and returns the focus', {}, async (page) => {
  await page.goto(`${base}/console`);
  await settle(page);
  await page.keyboard.press('Tab');
  assert(await page.evaluate(() => document.activeElement.textContent) === 'Skip to content', 'the first stop is not the skip link');
  await page.keyboard.press('Enter');
  assert(await page.evaluate(() => document.activeElement.id) === 'content', 'the skip link does not move the focus');
  const opener = page.getByRole('button', { name: /ANALYSE:/ });
  await opener.focus();
  await page.keyboard.press('Enter');
  await page.getByRole('dialog').waitFor();
  for (let i = 0; i < 8; i += 1) {
    await page.keyboard.press('Tab');
    assert(await page.evaluate(() => document.activeElement === document.body || Boolean(document.activeElement.closest('dialog'))), 'the focus left the dialog');
  }
  await page.keyboard.press('Escape');
  assert(await page.getByRole('dialog').count() === 0, 'Escape does not close the dialog');
  assert(await opener.evaluate((e) => e === document.activeElement), 'the focus did not return');
});

check('losing the network is announced and what is shown stays', {}, async (page, context) => {
  await page.goto(`${base}/console`);
  await settle(page);
  await context.setOffline(true);
  await page.getByText('You are offline').waitFor();
  assert(await page.locator('main h1').isVisible(), 'the page went away');
  await context.setOffline(false);
  await page.getByText('You are offline').waitFor({ state: 'detached' });
});

check('a diff can be read side by side', {}, async (page) => {
  await page.goto(`${base}/console/inspector`);
  await settle(page);
  await page.getByRole('button', { name: 'Side by side' }).first().click();
  const table = page.getByRole('table', { name: /before and after/ }).first();
  await table.waitFor();
  assert(await table.locator('.diff-lineno').count() > 0, 'no line numbers');
});

check('nothing moves for a visitor who asked for less motion', { reducedMotion: 'reduce' }, async (page) => {
  for (const path of [ROUTES.landing, ROUTES.overview, ROUTES.explorer]) {
    await page.goto(base + path);
    await settle(page);
    const moving = await page.evaluate(() => document.getAnimations().filter((a) => (a.effect?.getComputedTiming().activeDuration ?? 0) > 0.1).length);
    assert(moving === 0, `${moving} animations on ${path}`);
  }
});

check('every page comes without script or loading errors', {}, async (page) => {
  const problems = [];
  // Leaving a page makes the browser cancel what it was still loading. Each engine reports that as a failed request, in its own words.
  const cancelled = /ERR_ABORTED|NS_BINDING_ABORTED|cancell?ed/i;
  page.on('requestfailed', (request) => {
    const reason = request.failure()?.errorText ?? 'no reason given';
    if (!cancelled.test(reason)) problems.push(`${request.url()}: ${reason}`);
  });
  page.on('response', (response) => { if (response.status() >= 400) problems.push(`${response.url()}: HTTP ${response.status()}`); });
  for (const path of Object.values(ROUTES).slice(0, 7)) {
    await page.goto(base + path);
    await settle(page);
  }
  assert(problems.length === 0, problems.join(' | '));
});

const tools = { check, assert, settle, cramped, base, snapshot };
researchChecks(tools);
operationsChecks(tools);

if (checks.length === 0) {
  console.error(`No check has a name with ${words.map((word) => `"${word}"`).join(' or ')}, so nothing was tested.`);
  process.exit(1);
}

let passed = 0;
let failed = 0;
const quickly = (work) => Promise.race([work, new Promise((done) => { setTimeout(done, 5_000).unref(); })]).catch(() => {});

/** Runs one check in a page of its own. `browserGone`: the page crashed or no longer answers, whatever it was asked. */
async function attempt(browser, { run, options }) {
  let context;
  let page;
  const errors = [];
  try {
    context = await browser.newContext({ viewport: { width: 1366, height: 768 }, ...options });
    page = await context.newPage();
    page.setDefaultTimeout(15_000);
    page.on('pageerror', (e) => errors.push(e.message));
    const detail = await run(page, context);
    assert(errors.length === 0, `page errors: ${errors.join(' | ')}`);
    return { ok: true, detail };
  } catch (failure) {
    const seen = page ? await shown(page) : { gone: true, text: 'no page could be opened' };
    return { ok: false, browserGone: seen.gone,
      detail: `${String(failure?.message ?? failure).slice(0, 700)}\n      ${seen.text}${errors.length ? `\n      page errors: ${errors.join(' | ').slice(0, 400)}` : ''}` };
  } finally {
    if (context) await quickly(context.close());
  }
}

/**
 * Every worker has a browser of its own, so that a browser that stalls or crashes cannot fail the checks beside it.
 * A check that lost its browser is run once more in a new one, and the log says so; a page that freezes or crashes
 * the browser itself does it again and fails. A check whose page still answers is never repeated.
 */
async function worker() {
  let browser = await launch();
  for (let next = checks.shift(); next; next = checks.shift()) {
    let result = await attempt(browser, next);
    if (result.browserGone) {
      console.log(`AGAIN ${next.name}  -- the browser stopped answering: ${result.detail}`);
      restarts += 1;
      await quickly(browser.close());
      browser = await launch();
      result = await attempt(browser, next);
    }
    if (result.ok) passed += 1; else failed += 1;
    console.log(`${result.ok ? 'PASS' : 'FAIL'}  ${next.name}${result.detail ? `  -- ${result.detail}` : ''}`);
  }
  await quickly(browser.close());
}
let restarts = 0;
await Promise.all(Array.from({ length: Number(process.env.AUTOIMMUNE_BROWSER_PARALLEL ?? 2) }, worker));
console.log(`\n${ENGINE}: ${passed} passed, ${failed} failed${restarts ? `, ${restarts} run again because the browser stopped answering` : ''}`);
process.exitCode = failed ? 1 : 0;
setTimeout(() => process.exit(), 5_000).unref();             // a browser that could not be closed must not keep the suite open
