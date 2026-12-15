import assert from 'node:assert/strict';
import { mkdir } from 'node:fs/promises';
import { join } from 'node:path';
import { chromium } from 'playwright';

const { AUTOIMMUNE_BROWSER_URL: url, AUTOIMMUNE_BROWSER_TOKEN: token,
  AUTOIMMUNE_BROWSER_PATCH: patch, AUTOIMMUNE_BROWSER_EVIDENCE: evidence } = process.env;
assert(url && token && patch && evidence, 'Set the private operations test fixture environment');
await mkdir(evidence, { recursive: true });
const browser = await chromium.launch(process.env.AUTOIMMUNE_BROWSER_CHANNEL
  ? { channel: process.env.AUTOIMMUNE_BROWSER_CHANNEL } : {});
try {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(`${url}/operations`);
  await page.getByLabel('Operator token').fill('x'.repeat(32));
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('alert').getByText('valid bearer credentials required').waitFor();
  await page.getByLabel('Operator token').fill(token);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByLabel('Approved project slug').fill('stock-service');
  await page.getByRole('button', { name: 'Register project' }).click();
  await page.getByRole('status').getByText('Project registered').waitFor();
  await page.getByLabel('Staged patch SHA-256').fill(patch);
  await page.getByRole('button', { name: 'Queue validation' }).click();
  await page.getByRole('status').getByText('Validation queued').waitFor();
  await page.getByRole('button', { name: 'Cancel validation' }).click();
  await page.getByText('job.cancelled', { exact: true }).waitFor();
  for (const [width, height] of [[1920, 1080], [1366, 768], [390, 844]]) {
    await page.setViewportSize({ width, height });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.screenshot({ path: join(evidence, `operations-${width}x${height}.png`) });
  }
  await page.getByRole('button', { name: 'Sign out' }).click();
  await page.getByLabel('Operator token').waitFor();
  assert.deepEqual(errors, []);
  console.log('Operations sign-in, registration, queue, cancellation, event feed and responsive checks passed');
} finally {
  await browser.close();
}
