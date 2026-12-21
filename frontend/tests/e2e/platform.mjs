// Shared by the browser scripts that need a running platform (operations, release, reduced-motion).
//
// The fixture comes from the environment. `.\platform.ps1 setup --demo` makes one: it prints the tokens and writes the
// patches; `start --no-worker` serves the console with nothing picking up queued work.
//   AUTOIMMUNE_BROWSER_URL        the served console, e.g. http://127.0.0.1:8080
//   AUTOIMMUNE_BROWSER_OPERATOR   operator token          AUTOIMMUNE_BROWSER_REVIEWER  token of another person, a reviewer
//   AUTOIMMUNE_BROWSER_PATCH      a patch file (.diff) inside the project's repair scope
//   AUTOIMMUNE_BROWSER_PROJECT    the registered project (default orders-demo)
//   AUTOIMMUNE_BROWSER_EVIDENCE   a private directory for screenshots
//   AUTOIMMUNE_BROWSER_CHANNEL    an installed browser ("chrome"); empty uses Playwright's own Chromium
import assert from 'node:assert/strict';
import { mkdir, readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { join } from 'node:path';
import { chromium } from 'playwright';
import { cramped } from './layout.mjs';

const env = process.env;
export const url = env.AUTOIMMUNE_BROWSER_URL?.replace(/\/$/, '');
export const operator = env.AUTOIMMUNE_BROWSER_OPERATOR;
export const reviewer = env.AUTOIMMUNE_BROWSER_REVIEWER;
export const patchFile = env.AUTOIMMUNE_BROWSER_PATCH;
export const project = env.AUTOIMMUNE_BROWSER_PROJECT || 'orders-demo';
export const evidence = env.AUTOIMMUNE_BROWSER_EVIDENCE;
export const WIDTHS = [320, 375, 390, 768, 1024, 1440, 1920];

assert(url && operator && patchFile && evidence, 'Set the platform fixture environment (see tests/e2e/platform.mjs)');
await mkdir(evidence, { recursive: true });
const axe = await readFile(createRequire(import.meta.url).resolve('axe-core/axe.min.js'), 'utf-8');

export const launch = () => chromium.launch(env.AUTOIMMUNE_BROWSER_CHANNEL ? { channel: env.AUTOIMMUNE_BROWSER_CHANNEL } : {});
export const shot = (page, name) => page.screenshot({ path: join(evidence, `${name}.png`) });

/** Script errors and server failures of a page, collected as they happen. */
export function watch(page) {
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('response', (response) => {
    if (response.status() >= 500) errors.push(`HTTP ${response.status()} ${new URL(response.url()).pathname}`);
  });
  return errors;
}

export async function signIn(page, token) {
  await page.goto(`${url}/operations`);
  await page.getByLabel('Operator token').fill(token);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('heading', { level: 1, name: 'Overview' }).waitFor();
}
export async function signOut(page) {
  await page.getByRole('button', { name: 'Sign out' }).click();
  await page.getByLabel('Operator token').waitFor();
}
export const menu = (page, name) => page.getByRole('navigation', { name: 'Operations' }).getByRole('link', { name }).click();
export const notice = (page, text) => page.getByRole('status').getByText(text).waitFor();

/** Upload the patch file (the same content is stored once) and end on its page. */
export async function uploadPatch(page) {
  await menu(page, 'Patches');
  await page.getByRole('button', { name: 'Upload a patch' }).click();
  await page.getByLabel('Patch file').setInputFiles(patchFile);
  await page.getByText('What will be uploaded').waitFor();
  await page.getByRole('button', { name: 'Upload patch' }).click();
  await notice(page, 'Patch uploaded');
  await page.getByRole('heading', { level: 2, name: 'Validation' }).waitFor();
}

/** Queue a validation of the patch on this page and end on the page of its job. */
export async function queueValidation(page) {
  await page.getByRole('button', { name: /validat/i }).first().click();
  const dialog = page.getByRole('dialog');
  await dialog.getByText(project).first().waitFor();
  await dialog.getByRole('button', { name: 'Queue validation' }).click();
  await notice(page, 'Validation queued');
  await page.getByRole('heading', { level: 1, name: `Validation of ${project}` }).waitFor();
}

/** The page fits at every width, and axe finds nothing at a desktop and a phone width. */
export async function inspectPage(page, name) {
  const before = page.viewportSize();
  const problems = [];
  for (const width of WIDTHS) {
    await page.setViewportSize({ width, height: width < 700 ? 844 : 900 });
    const over = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    if (over > 0) problems.push(`${name} scrolls sideways at ${width} px by ${over}`);
    problems.push(...(await cramped(page)).map((problem) => `${name} at ${width} px: ${problem}`));
    if (width === 390 || width === 1440) {
      await page.evaluate(axe);
      const { violations } = await page.evaluate(() => window.axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'] }));
      problems.push(...violations.map((v) => `${name} at ${width} px: ${v.id} (${v.impact}, ${v.nodes.length}) ${v.nodes[0].html.slice(0, 120)}`));
    }
    if ([390, 768, 1440].includes(width)) await shot(page, `${name}-${width}`);
  }
  await page.setViewportSize(before);
  return problems;
}
