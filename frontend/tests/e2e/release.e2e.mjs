// One release through the console against the real API and a running worker: the operator validates and requests, another
// person reviews and approves, the lab deploys. The fixture is described in platform.mjs.
//   node release.e2e.mjs [promoted|rolled_back]      the final state that is expected (default promoted)
import assert from 'node:assert/strict';
import { launch, inspectPage, menu, notice, operator, project, queueValidation, reviewer, shot, signIn, signOut, uploadPatch, watch } from './platform.mjs';

const expected = process.argv[2] ?? 'promoted';
const FINAL = { promoted: 'Promoted', rolled_back: 'Rolled back', aborted: 'Aborted', unverified: 'Unverified' };
assert(expected in FINAL, `unknown final state ${expected}`);
assert(reviewer, 'AUTOIMMUNE_BROWSER_REVIEWER is needed: the requester cannot approve');
const minutes = (n) => n * 60_000;
const browser = await launch();
try {
  const page = await browser.newPage({ viewport: { width: 1366, height: 768 } });
  const errors = watch(page);
  const problems = [];
  const started = Date.now();
  const at = (what) => console.log(`${((Date.now() - started) / 1000).toFixed(0).padStart(4)} s  ${what}`);

  await signIn(page, operator);
  await uploadPatch(page);
  await queueValidation(page);
  at('validation queued');
  await page.getByRole('button', { name: 'Request release' }).waitFor({ timeout: minutes(30) });
  at('validation passed');
  problems.push(...await inspectPage(page, 'release-1-validated'));
  await page.getByRole('button', { name: 'Request release' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Request release' }).click();
  await notice(page, 'Release requested');
  await page.getByRole('heading', { level: 1, name: `Release of ${project}` }).waitFor();
  const release = page.url();
  assert.equal(await page.getByRole('button', { name: 'Approve' }).count(), 0, 'an operator must not see Approve');
  await signOut(page);

  await signIn(page, reviewer);
  await menu(page, 'Approvals');
  await page.getByRole('list', { name: 'Releases waiting for approval' }).getByRole('link').first().waitFor();
  await page.goto(release);
  await page.getByRole('button', { name: 'Approve' }).waitFor();
  problems.push(...await inspectPage(page, 'release-2-review'));
  await page.getByRole('button', { name: 'Approve' }).click();
  await page.getByRole('dialog').getByText(/^Binding [0-9a-f]{64}$/).waitFor();
  await page.keyboard.press('Escape');                                  // a dismissed confirmation changes nothing
  await page.getByRole('dialog').waitFor({ state: 'detached' });
  await page.getByRole('button', { name: 'Approve' }).click();
  await page.getByLabel('Comment (optional)').fill('Reviewed the change and the gate results.');
  await shot(page, 'release-3-confirm');
  await page.getByRole('button', { name: 'Confirm approve' }).click();
  await notice(page, 'Release approved');
  at('approved');
  const head = page.getByRole('heading', { level: 1 }).locator('xpath=..');
  await head.getByText(new RegExp(`^(${Object.values(FINAL).join('|')})$`)).waitFor({ timeout: minutes(30) });
  const state = await head.getByText(new RegExp(`^(${Object.values(FINAL).join('|')})$`)).textContent();
  at(`final state: ${state}`);
  await page.getByText('Reviewed the change and the gate results.').waitFor();
  problems.push(...await inspectPage(page, `release-4-${expected}`));
  assert.deepEqual(problems, []);
  assert.deepEqual(errors, []);
  assert.equal(state, FINAL[expected]);
  console.log(`Release walkthrough reached the expected final state: ${state}`);
} finally {
  await browser.close();
}
