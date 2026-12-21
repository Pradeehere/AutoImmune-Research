// Checks of the signed-in Operations pages against invented API answers: no platform is involved, so they show what the
// pages say for a given answer, not that the platform gives it. operations.e2e.mjs and release.e2e.mjs use a real one.
import { cramped, wideLetters } from './layout.mjs';

const PATCH = 'a'.repeat(64);
const NOW = '2026-12-21T10:00:00Z';
const id = (n) => `00000000-0000-4000-8000-00000000000${n}`;
const DIFF = '--- a/src/A.java\n+++ b/src/A.java\n@@ -1,2 +1,2 @@\n-int a;\n+int b;\n int c;\n';
const CHANGES = { files: [{ path: 'src/A.java', op: 'M', added: 1, removed: 1 }], added: 1, removed: 1 };
const release = (n, state) => ({ id: id(n), state, requested_by: 'omar', binding_sha256: 'b'.repeat(64), environment: 'lab', created_at: NOW, updated_at: NOW,
  binding: { project: `service-${n}`, patch_sha256: PATCH, revision: 'c'.repeat(40) }, decision: { decision: 'ESCALATE', tier: 'medium', reasons: ['diff larger than the size limit'] }, approval: null, outcome: null });
const RELEASES = [release(1, 'awaiting_approval'), release(2, 'promoted'), release(3, 'rolled_back')];
const upload = (n) => ({ sha256: n.toString(16).padStart(64, '0'), project: 'order-service', filename: `p${n}.diff`, files: CHANGES.files, uploaded_by: 'omar', uploaded_at: NOW, validation: null });
const ANSWERS = {
  '/v1/session': { tenant: 'lab', role: 'operator', subject: 'dana', csrf_token: 'x' },
  '/v1/status': { jobs: {}, releases: { awaiting_approval: 1, promoted: 1, rolled_back: 1 }, validations: { passed: 5, failed: 6 }, incidents: 0, workers: [], worker_alive: true, oldest_queued_s: null, problems: [], streams: 1 },
  '/v1/releases': RELEASES,
  '/v1/jobs': { items: [], next_cursor: null },
  '/v1/patches': [],
  [`/v1/patches/${PATCH}`]: { sha256: PATCH, diff: DIFF, ...CHANGES },
  '/v1/projects': [{ id: 'p', slug: 'order-service', configured: true, adapter: 'maven', revision: 'c'.repeat(40), releasable: true }],
  '/v1/events/history': { items: [], head: 0, next_before: null },
  [`/v1/releases/${id(1)}/evidence`]: { release: RELEASES[0], validation: null, diff: DIFF, changes: CHANGES, integrity_problems: [], implications: [], timeline: [] },
};
const FAILS = Symbol('HTTP 500');

/** Answers every API request from ANSWERS and `change`; the event stream opens and stays silent. Returns what was sent. */
export async function platform(page, change = {}) {
  const answers = { ...ANSWERS, ...change };
  const sent = [];
  await page.addInitScript(() => {
    const real = window.fetch;
    window.fetch = (url, options) => (url === '/v1/events' ? Promise.resolve(new Response(new ReadableStream({}), { headers: { 'content-type': 'text/event-stream' } })) : real(url, options));
  });
  await page.route('**/v1/**', (route) => {
    const request = route.request();
    if (request.method() !== 'GET') sent.push({ path: new URL(request.url()).pathname, body: request.postDataJSON(), key: request.headers()['idempotency-key'] });
    const answer = answers[new URL(request.url()).pathname];
    const status = answer === FAILS ? 500 : answer === undefined ? 404 : 200;
    return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(status === 200 ? answer : { detail: 'Request failed' }) });
  });
  return sent;
}

export function operationsChecks({ check, assert, settle, base }) {
  const open = async (page, path) => {
    await page.goto(`${base}/operations${path}`);
    await page.locator('main h1').first().waitFor();
    await settle(page);
  };
  const main = (page) => page.locator('main').innerText();

  check('review 6 (invented answers): the overview gives no all-clear for what it could not read', {}, async (page) => {
    await platform(page, { '/v1/releases': FAILS, '/v1/jobs': FAILS, '/v1/events/history': FAILS });
    await open(page, '');
    await page.getByText('Trying again').waitFor();
    const text = await main(page);
    for (const wrong of ['No release is waiting', 'Nothing is queued', 'No events yet']) assert(!text.includes(wrong), `"${wrong}" although the answer was an error`);
    assert(await page.getByRole('main').getByRole('alert').count() >= 2, 'the errors are not shown');
  });
  check('review 6 (invented answers): the overview says so when there really is nothing', {}, async (page) => {
    await platform(page, { '/v1/releases': [], '/v1/status': { ...ANSWERS['/v1/status'], releases: {} } });
    await open(page, '');
    for (const right of ['No release is waiting for approval.', 'Nothing is queued or running.', 'No events yet.']) await page.getByText(right).waitFor();
  });
  check('review 7 (invented answers): a patch page says only what the list of uploads shows', {}, async (page) => {
    const sent = await platform(page, { '/v1/patches': Array.from({ length: 100 }, (_, n) => upload(n)), '/v1/jobs': { id: id(9) } });
    await open(page, `/patches/${PATCH}`);
    await page.getByText('not among the newest 100 uploads').waitFor();
    await page.getByRole('button', { name: 'Queue validation for order-service' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Queue validation' }).click();
    await page.waitForURL(/\/operations\/jobs\//);
    assert(sent.length === 1 && sent[0].body.patch_sha256 === PATCH && sent[0].body.project === 'order-service', JSON.stringify(sent));
  });
  check('review 7 (invented answers): a patch page does not guess when the uploads cannot be read', {}, async (page) => {
    await platform(page, { '/v1/patches': FAILS });
    await open(page, `/patches/${PATCH}`);
    await page.getByRole('main').getByRole('alert').first().waitFor();
    assert(!(await main(page)).includes('staged on the server'), 'it claims that the patch was staged on the server');
  });
  check('review 7 (invented answers): a patch without an upload record was staged on the server', {}, async (page) => {
    await platform(page, { '/v1/patches': [upload(1)] });
    await open(page, `/patches/${PATCH}`);
    await page.getByText('This patch has no upload record: it was staged on the server.').waitFor();
  });
  check('review 12 (invented answers): a comment written for an approval does not go into a rejection', {}, async (page) => {
    const sent = await platform(page, { '/v1/session': { ...ANSWERS['/v1/session'], role: 'reviewer' } });
    await open(page, `/releases/${id(1)}`);
    await page.getByRole('button', { name: 'Approve', exact: true }).click();
    await page.getByLabel('Comment (optional)').fill('Looks good, ship it');
    await page.getByRole('dialog').getByRole('button', { name: 'Cancel', exact: true }).click();
    await page.getByRole('button', { name: 'Reject', exact: true }).click();
    assert(await page.getByLabel('Comment (optional)').inputValue() === '', 'the comment is still there');
    assert(sent.length === 0, 'a cancelled dialog sent something');
  });
  check('a validation sent again keeps its key, and one for another project gets its own (invented answers)', {}, async (page) => {
    const projects = ['one', 'two'].map((slug) => ({ ...ANSWERS['/v1/projects'][0], id: slug, slug }));
    const sent = await platform(page, { '/v1/projects': projects, '/v1/jobs': FAILS });          // the answer never arrives
    await open(page, `/patches/${PATCH}`);
    const queue = async (slug, times) => {
      await page.getByRole('button', { name: `Queue validation for ${slug}` }).click();
      const dialog = page.getByRole('dialog');
      for (let i = 0; i < times; i += 1) {
        const answer = page.waitForResponse((r) => r.request().method() === 'POST');
        await dialog.getByRole('button', { name: 'Queue validation', exact: true }).click();
        await answer;
        await dialog.getByRole('alert').waitFor();
      }
      await dialog.getByRole('button', { name: 'Cancel', exact: true }).click();
    };
    await queue('one', 2);
    await queue('two', 1);
    const [first, again, other] = sent.map((request) => request.key);
    assert(first && first === again, 'the repeated request has another key, so it would become a second job');
    assert(other && other !== first, 'the request for another project reuses the key, so it would be refused');
  });
  check('what a page asks for by itself does not count as use (invented answers)', {}, async (page) => {
    const asked = [];
    page.on('request', (request) => { if (request.url().endsWith('/v1/status')) asked.push(request.headers()['x-autoimmune-background'] ?? 'person'); });
    await page.clock.install();
    await platform(page);
    await open(page, '');
    await page.clock.runFor(60_000);
    await page.waitForTimeout(300);
    assert(asked[0] === 'person', 'opening the page does not count as use');
    assert(asked.length > 1 && asked.slice(1).every((by) => by === '1'), `the repeated requests are marked ${asked.slice(1).join(', ') || 'not at all: there were none'}`);
  });
  check('a release without recorded consequences shows no empty heading (invented answers)', {}, async (page) => {
    await platform(page);
    await open(page, `/releases/${id(1)}`);
    await page.getByRole('heading', { name: 'What this release is' }).waitFor();
    assert(await page.getByRole('heading', { name: 'If it is approved' }).count() === 0, 'the heading "If it is approved" stands above nothing');
  });
  check('review 15 (invented answers): every Operations page names the tab', {}, async (page) => {
    await platform(page);
    const titles = [];
    for (const path of ['', '/approvals', '/releases', `/releases/${id(1)}`, '/jobs', '/patches', '/projects', '/events']) {
      await open(page, path);
      titles.push(await page.title());
    }
    assert(new Set(titles).size === titles.length, titles.join(' | '));
  });
  check('review 20 (invented answers): a count opens the list it counts', {}, async (page) => {
    await platform(page);
    await open(page, '');
    const text = await main(page);
    assert(text.includes('Validations stopped by a gate') && !/Patches (passed|stopped)/.test(text), 'the counts are of validations, not of patches');
    await page.getByRole('link', { name: /Releases rolled back/ }).click();
    await page.waitForURL(`${base}/operations/releases?state=rolled_back`);
    const listed = page.getByRole('list', { name: 'Releases' }).getByRole('listitem');
    await listed.first().waitFor();
    assert(await listed.count() === 1 && (await listed.first().innerText()).includes('service-3'), await main(page));
    await page.getByLabel('State').selectOption('aborted');
    await page.getByText('No release has this state.').waitFor();
  });
  check('an upload that is too large says why it cannot be sent (invented answers)', {}, async (page) => {
    await platform(page);
    await open(page, '/patches');
    await page.getByRole('button', { name: 'Upload a patch' }).click();
    await page.getByRole('radio', { name: 'Paste a diff' }).check();
    await page.getByLabel('Unified diff').fill(`${DIFF}${'+é'.repeat(100_000)}`);             // fewer than 256 K characters, more than 256 KB
    await page.getByRole('alert').getByText('larger than 256 KB').waitFor();
    assert(await page.getByRole('button', { name: 'Upload patch' }).isDisabled(), 'it can be sent');
  });
  check('an Operations page fits every width (invented answers)', {}, async (page) => {
    await platform(page);
    for (const path of ['', '/releases', `/releases/${id(1)}`, `/patches/${PATCH}`, '/patches', '/events']) {
      await open(page, path);
      for (const font of ['own', 'wide']) {
        if (font === 'wide') await wideLetters(page);
        for (const width of [320, 390, 768, 1024, 1440]) {
          await page.setViewportSize({ width, height: 800 });
          const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
          assert(over <= 0, `/operations${path} at ${width}, ${font} font, scrolls sideways by ${over}`);
          const problems = await cramped(page);
          assert(problems.length === 0, `/operations${path} at ${width}, ${font} font: ${problems.join(' | ')}`);
        }
      }
    }
  });
}
