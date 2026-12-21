// Operations console against a live API: sign-in, upload, queue, cancel, live events, reload, a second tab, separation of
// duties, every page at every width with an accessibility scan, sign-out. The validation it queues is cancelled, so run it
// with no worker attached. The fixture is described in platform.mjs.
import assert from 'node:assert/strict';
import { launch, inspectPage, menu, notice, operator, project, queueValidation, reviewer, shot, signIn, signOut, uploadPatch, url, watch } from './platform.mjs';

const browser = await launch();
try {
  const context = await browser.newContext({ viewport: { width: 1366, height: 768 } });
  const page = await context.newPage();
  const errors = watch(page);
  const problems = [];

  // Signed out: any page asks for a token, a wrong one is refused, and the page asked for opens after signing in.
  await page.goto(`${url}/operations/jobs`);
  await page.getByLabel('Operator token').fill('x'.repeat(32));
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('alert').waitFor();
  problems.push(...await inspectPage(page, 'sign-in'));
  await page.getByLabel('Operator token').fill(operator);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('heading', { level: 1, name: 'Jobs' }).waitFor();

  await uploadPatch(page);
  problems.push(...await inspectPage(page, 'patch'));
  await queueValidation(page);
  const job = page.url();
  problems.push(...await inspectPage(page, 'job'));

  // The session and the place survive a reload, and scripts can read neither the token nor the session.
  await page.reload();
  await page.getByRole('heading', { level: 1, name: `Validation of ${project}` }).waitFor();
  assert.equal(page.url(), job);
  assert.equal(await page.evaluate(() => document.cookie + JSON.stringify({ ...sessionStorage })), '{}');
  assert(!(await page.evaluate(() => JSON.stringify({ ...localStorage }))).includes(operator.slice(0, 12)));

  // A second tab opened later gets the history, then the cancellation as it happens.
  const second = await context.newPage();
  errors.push(...watch(second));
  await second.goto(`${url}/operations/events`);
  await second.getByRole('list', { name: 'Live events' }).getByText('Job queued').first().waitFor();
  const cancelled = second.getByRole('list', { name: 'Live events' }).getByText('Job cancelled');
  const before = await cancelled.count();
  await page.getByRole('button', { name: 'Cancel validation' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Cancel validation' }).click();
  await notice(page, 'Validation cancelled');
  await second.waitForFunction((n) => [...document.querySelectorAll('[aria-label="Live events"] li')]
    .filter((row) => row.textContent.includes('Job cancelled')).length > n, before);
  await second.close();

  for (const name of ['Overview', 'Projects', 'Incidents', 'Jobs', 'Patches', 'Approvals', 'Releases', 'Live events', 'Audit history']) {
    await menu(page, name);
    await page.getByRole('heading', { level: 1, name }).waitFor();
    await page.waitForLoadState('domcontentloaded');
    await page.waitForFunction(() => ![...document.querySelectorAll('main [role="status"]')].some((e) => /^Loading/.test(e.textContent)));
    problems.push(...await inspectPage(page, name.toLowerCase().replace(' ', '-')));
  }

  // On a phone the same pages are reached through the menu button.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`${url}/operations/jobs`);
  await page.getByRole('heading', { level: 1, name: 'Jobs' }).waitFor();
  await page.getByRole('button', { name: 'Open menu' }).click();
  await shot(page, 'phone-menu');
  await page.getByRole('navigation', { name: 'Site menu' }).getByRole('link', { name: 'Releases' }).click();
  await page.getByRole('heading', { level: 1, name: 'Releases' }).waitFor();
  await page.setViewportSize({ width: 1366, height: 768 });

  await page.goto(`${url}/operations/jobs/00000000-0000-0000-0000-000000000000`);
  await page.getByText('Not found').waitFor();
  await signOut(page);
  await page.goto(job);
  await page.getByLabel('Operator token').waitFor();                    // the address alone shows nothing

  if (reviewer) {
    await signIn(page, reviewer);
    await menu(page, 'Patches');
    await page.getByRole('heading', { level: 1, name: 'Patches' }).waitFor();
    assert.equal(await page.getByRole('button', { name: 'Upload a patch' }).count(), 0, 'a reviewer must not be offered an upload');
    await signOut(page);
  }
  assert.deepEqual(problems, []);
  assert.deepEqual(errors, []);
  console.log('Operations: sign-in, upload, queue, cancel, live events, reload, second tab, phone menu, all pages at all widths, sign-out passed');
} finally {
  await browser.close();
}
