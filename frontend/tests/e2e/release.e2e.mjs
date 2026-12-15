// Browser walkthrough of an authenticated lab release against the real API and a running worker loop.
// Needs a private fixture: AUTOIMMUNE_BROWSER_URL (the console), AUTOIMMUNE_BROWSER_OPERATOR and
// AUTOIMMUNE_BROWSER_REVIEWER (two different identities), AUTOIMMUNE_BROWSER_PATCH (a staged patch digest of a
// release-enabled, already registered project) and AUTOIMMUNE_BROWSER_EVIDENCE (a private screenshot directory).
import assert from 'node:assert/strict';
import { mkdir } from 'node:fs/promises';
import { join } from 'node:path';
import { chromium } from 'playwright';

const { AUTOIMMUNE_BROWSER_URL: url, AUTOIMMUNE_BROWSER_OPERATOR: operator, AUTOIMMUNE_BROWSER_REVIEWER: reviewer,
  AUTOIMMUNE_BROWSER_PATCH: patch, AUTOIMMUNE_BROWSER_EVIDENCE: evidence } = process.env;
assert(url && operator && reviewer && patch && evidence, 'Set the private release walkthrough fixture environment');
await mkdir(evidence, { recursive: true });
const minutes = n => n * 60_000;
const browser = await chromium.launch(process.env.AUTOIMMUNE_BROWSER_CHANNEL
  ? { channel: process.env.AUTOIMMUNE_BROWSER_CHANNEL } : {});
try {
  const page = await browser.newPage({ viewport: { width: 1366, height: 768 } });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('response', response => {
    if (response.status() >= 500) errors.push(`HTTP ${response.status()} ${response.url()}`);
  });
  const signIn = async token => {
    await page.goto(`${url}/operations`);
    await page.getByLabel('Operator token').fill(token);
    await page.getByRole('button', { name: 'Sign in' }).click();
    await page.getByRole('heading', { name: 'Releases' }).waitFor();
  };

  await signIn(operator);
  await page.getByLabel('Staged patch SHA-256').fill(patch);
  await page.getByRole('button', { name: 'Queue validation' }).click();
  await page.getByRole('status').getByText('Validation queued').waitFor();
  await page.getByRole('button', { name: 'Request release' }).waitFor({ timeout: minutes(30) });
  await page.screenshot({ path: join(evidence, 'release-1-validated.png') });
  await page.getByRole('button', { name: 'Request release' }).click();
  await page.getByRole('status').getByText('Release requested').waitFor();
  await page.getByText('awaiting_approval').first().waitFor();
  assert.equal(await page.getByRole('button', { name: 'Approve' }).count(), 0, 'an operator must not see Approve');
  await page.getByRole('button', { name: 'Sign out' }).click();

  await signIn(reviewer);
  await page.getByText('awaiting_approval').first().waitFor();
  await page.getByRole('button', { name: 'Approve' }).first().click();
  const confirm = page.getByRole('group', { name: 'Confirm release action' });
  await confirm.getByText(/^Binding [0-9a-f]{64}$/).waitFor();
  await page.screenshot({ path: join(evidence, 'release-2-confirm-approval.png') });
  await page.getByRole('button', { name: 'Cancel' }).click();            // a cancelled confirmation changes nothing
  await page.getByText('awaiting_approval').first().waitFor();
  await page.getByRole('button', { name: 'Approve' }).first().click();
  await page.getByRole('button', { name: 'Confirm approve' }).click();
  await page.getByRole('status').getByText('Release approved', { exact: true }).waitFor();
  await page.keyboard.press('Tab');                                       // keyboard focus reaches the controls
  await page.getByText(/^(promoted|rolled_back|aborted|unverified)$/).first().waitFor({ timeout: minutes(30) });
  const state = await page.getByText(/^(promoted|rolled_back|aborted|unverified)$/).first().textContent();
  await page.getByText('release.cutover_intent', { exact: true }).waitFor();
  for (const [width, height] of [[1920, 1080], [1366, 768], [390, 844]]) {
    await page.setViewportSize({ width, height });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `overflow at ${width}`);
    await page.screenshot({ path: join(evidence, `release-3-final-${width}x${height}.png`) });
  }
  assert.deepEqual(errors, []);
  console.log(`Release walkthrough reached final state: ${state}`);
  if (state !== 'promoted') process.exitCode = 1;
} finally {
  await browser.close();
}
