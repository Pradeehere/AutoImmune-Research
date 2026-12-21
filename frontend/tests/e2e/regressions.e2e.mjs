// End-to-end regression checks for the interactive console defects (ledger batch ui-behaviour) and for
// the review follow-ups that need a browser (R1, R4, R6, R8).
// Drives a served build in a headless browser (AUTOIMMUNE_BROWSER_ENGINE and _CHANNEL, see browser.mjs); reads the published snapshot (public/data) to know the
// expected values: the build serves it split into a core file and one file per run. Writes nothing.
//
// Usage (from frontend/, with a build served, e.g. `npx vite preview --port 4174 --strictPort`):
//   npm run test:e2e -- http://localhost:4174     (or: node tests/e2e/regressions.e2e.mjs http://localhost:4174)
// Exit code 1 if any check fails.
import { readFileSync } from 'node:fs';
import { launch, shown } from './browser.mjs';

const base = (process.argv[2] || 'http://localhost:4174').replace(/\/$/, '');
const published = readFileSync(new URL('../../public/data/evidence_snapshot.json', import.meta.url), 'utf-8');
const results = [];

async function check(name, fn) {
  const browser = await launch();
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 } });
  const page = await ctx.newPage();
  const pageErrors = [];
  const badResponses = [];
  page.on('pageerror', (e) => pageErrors.push(String(e).slice(0, 200)));
  page.on('response', (r) => {
    if (r.status() >= 400) badResponses.push(`${r.status()} ${r.url()}`);
  });
  try {
    const detail = await fn(page, { pageErrors, badResponses });
    results.push({ name, ok: true, detail });
  } catch (e) {
    results.push({ name, ok: false, detail: `${String(e?.message ?? e).slice(0, 400)}\n      ${(await shown(page)).text}` });
  } finally {
    await browser.close();
  }
}

function assert(cond, msg) {
  if (!cond) throw new Error(msg);
}

const snapshot = async () => JSON.parse(published);

/** Open a page and wait until it has drawn: a quiet network can come before a page that is loaded on demand. */
async function open(page, path) {
  await page.goto(base + path, { waitUntil: 'networkidle' });
  await page.waitForFunction(() => document.querySelector('h1, h2, [role="heading"], [role="alert"]')
    && ![...document.querySelectorAll('[role="status"]')].some((e) => /^Loading|^Checking/.test(e.textContent)));
}

const CORE = /\/data\/core[^/]*\.json$/;
const RUN = /\/data\/run-[^/]*\.json$/;
/** Serves the real data after `mutate(json)` changed it, for checks that need a malformed or unusual record. */
async function serveModified(page, files, mutate) {
  await page.route(files, async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    mutate(json);
    await route.fulfill({ response, json });
  });
}

/** A deployment on record for the run: a candidate row, a per-candidate deployment entry or a run-level artifact. */
function hasDeploymentRecord(r) {
  return (
    (r.candidates ?? []).some((c) => c && (c.deployed === true || c.rolled_back === true)) ||
    !!r.deploy_artifact ||
    !!r.rollback_artifact ||
    (Array.isArray(r.deployments) && r.deployments.length > 0)
  );
}

/** The run list rows as {id, outcome}: the outcome is the text after the fault name on the first line. */
async function runRows(page) {
  const rows = await page.locator('aside [role="list"] button').evaluateAll((els) =>
    els.map((e) => ({ id: e.querySelector('code[title]')?.getAttribute('title') ?? null, text: e.innerText })),
  );
  return rows.map((r) => {
    const first = r.text.split('\n')[0];
    return { id: r.id, outcome: first.slice(first.indexOf(' · ') + 3).trim() };
  });
}

async function headerText(page) {
  return (await page.locator('main h1').first().locator('xpath=..').innerText()).replace(/\s+/g, ' ');
}

// B1: the model shown for the default candidate is the candidate's recorded model.
await check('B1 inspector shows the recorded model', async (page) => {
  await open(page, '/console/inspector');
  const s = await snapshot(page);
  const head = await headerText(page);
  const cid = head.match(/Candidate ID: (\S+)/)?.[1];
  const rid = head.match(/Run ID: (\S+)/)?.[1];
  const c = s.candidates.find((x) => x.candidate_id === cid && x.run_id === rid);
  assert(c, `selected record ${rid}/${cid} exists`);
  if (c.cohort === 'llm') assert(head.includes(c.model), `header names ${c.model}: ${head.slice(0, 300)}`);
  for (const m of ['openai/gpt-oss-120b', 'qwen2.5-coder:7b', 'qwen2.5-coder:1.5b']) {
    if (m !== c.model) assert(!head.includes(m), `header must not name ${m} for a ${c.model} record`);
  }
  return `${rid}/${cid} model=${c.model}`;
});

// B3: a run without an incident record shows no invented detection telemetry.
await check('B3 explorer shows no invented incident fields', async (page) => {
  await open(page, '/console/explorer');
  const s = await snapshot(page);
  const run = s.runs.find((r) => !r.incident && (r.candidates?.length ?? 0) > 0) ?? s.runs.find((r) => !r.incident);
  assert(run, 'a run without incident exists');
  await page.locator(`aside button:has(code[title="${run.run_id}"])`).first().click();
  const body = (await page.locator('main').last().innerText()).replace(/\s+/g, ' ');
  for (const bad of ['HTTP 500 / Latency Breach', '/api/health']) assert(!body.includes(bad), `invented "${bad}" shown for ${run.run_id}`);
  return run.run_id;
});

// B4: clicking the second record of a repeated candidate id shows that record.
await check('B4 inspector selects by (run_id, candidate_id)', async (page) => {
  await open(page, '/console/inspector');
  const s = await snapshot(page);
  const counts = new Map();
  for (const c of s.candidates) counts.set(c.candidate_id, (counts.get(c.candidate_id) ?? 0) + 1);
  // A repeated id that no other id contains, so the search box lists exactly its records.
  // The search box also matches run ids (case-insensitively): use an id whose search hits only its own records.
  const hits = (q) => s.candidates.filter((c) => c.candidate_id.toLowerCase().includes(q) || c.run_id.toLowerCase().includes(q)).length;
  const id = [...counts.entries()].find(([k, n]) => n >= 2 && hits(k.toLowerCase()) === n)?.[0];
  assert(id, 'a repeated candidate id exists');
  const records = s.candidates.filter((c) => c.candidate_id === id);
  await page.getByLabel('Search candidate ID, oracle label, file').fill(id);
  const rows = page.locator('aside [role="list"] button');
  const shown = await rows.count();
  assert(shown === records.length, `list shows ${shown} rows for ${id}; the snapshot has ${records.length} records`);
  await rows.nth(1).click();
  const head = await headerText(page);
  assert(head.includes(`Run ID: ${records[1].run_id}`), `header shows run ${records[1].run_id}: ${head.slice(0, 200)}`);
  const selected = await page.locator('aside [role="list"] button[aria-current="true"]').count();
  assert(selected === 1, `exactly one selected row, got ${selected}`);
  return `${id} second record ${records[1].run_id}`;
});

// B5: the "Rolled back" outcome filter lists exactly the runs whose deployments were all rolled back.
// Schema 2: the runs whose exporter-derived plain_outcome is "Rolled back". Schema 1 (review R1): the runs
// whose candidate rows record a rollback and no promotion; its plain_outcome is not what the console shows.
await check('B5 explorer outcome filter matches recorded outcomes', async (page) => {
  await open(page, '/console/explorer');
  const s = await snapshot(page);
  const select = page.locator('#outcome-select');
  const options = await select.locator('option').allInnerTexts();
  const label = options.find((o) => /^rolled back \(\d+\)$/i.test(o.trim()));
  assert(label, `a "Rolled back (n)" option exists in ${JSON.stringify(options)}`);
  const value = label.trim().replace(/ \(\d+\)$/, '').toLowerCase();
  const counted = Number(label.trim().match(/\((\d+)\)$/)[1]);
  const state = (c) => String(c.deploy_outcome ?? c.outcome ?? '').replace(/_/g, ' ');
  const expectedRuns =
    s.schema_version >= 2
      ? s.runs.filter((r) => (r.plain_outcome ?? '').toLowerCase() === value)
      : s.runs.filter((r) => {
          const cands = r.candidates ?? [];
          const rolledBack = cands.filter((c) => c.rolled_back === true || state(c) === 'rolled back').length;
          const others = cands.filter((c) => c.rolled_back !== true && state(c) !== 'rolled back' && (c.deployed === true || state(c) === 'promoted')).length;
          return rolledBack > 0 && others === 0;
        });
  assert(expectedRuns.length > 0, `snapshot has runs whose deployments were all rolled back`);
  await select.selectOption({ label });
  const rows = await runRows(page);
  assert(rows.length === counted, `the option counts ${counted} runs, the list shows ${rows.length}`);
  assert(rows.every((r) => r.outcome.toLowerCase() === value), 'every listed run reads that outcome');
  const listed = rows.map((r) => r.id).sort();
  const expected = expectedRuns.map((r) => r.run_id).sort();
  assert(JSON.stringify(listed) === JSON.stringify(expected), `listed ${JSON.stringify(listed)}, expected ${JSON.stringify(expected)}`);
  return `${rows.length} runs`;
});

// B6: a case study links to its run in the Pipeline Explorer.
await check('B6 results page links to the explorer', async (page) => {
  await open(page, '/console/results');
  const s = await snapshot(page);
  const cs = s.case_studies?.[0];
  assert(cs, 'a case study exists');
  await page.getByRole('button', { name: 'Open run in Pipeline Explorer' }).first().click();
  await page.locator('main h1').first().locator('xpath=..').getByText(cs.run_id).first().waitFor({ timeout: 10_000 });
  assert(new URL(page.url()).pathname === '/console/explorer', `navigated to explorer, at ${page.url()}`);
  const head = await headerText(page);
  assert(head.includes(cs.run_id), `explorer shows ${cs.run_id}`);
  return cs.run_id;
});

// B7: a snapshot of the wrong shape never leaves a blank page.
await check('B7 empty snapshot renders an error, not a blank page', async (page, { pageErrors }) => {
  await page.route(CORE, (r) => r.fulfill({ status: 200, contentType: 'application/json', body: '{}' }));
  await open(page, '/console/results');
  await page.waitForTimeout(500);
  const t = await page.evaluate(() => document.body.innerText);
  assert(pageErrors.length === 0, `uncaught page errors: ${pageErrors.join(' | ')}`);
  assert(t.trim().length > 40 && /snapshot/i.test(t), `page explains the problem: "${t.slice(0, 120)}"`);
  return t.slice(0, 80).replace(/\s+/g, ' ');
});

// B7: the favicon is served (no 404).
await check('B7 favicon is served', async (page, { badResponses }) => {
  await open(page, '/');
  await page.waitForTimeout(1500);
  const bad = badResponses.filter((x) => /favicon/i.test(x));
  assert(bad.length === 0, `favicon requests failed: ${bad.join(', ')}`);
  return 'no favicon 404';
});

// R1: a run without any recorded deployment never reads as applied, deployed, promoted or rolled back.
await check('R1 no run without a deployment record reads as applied or deployed', async (page) => {
  await open(page, '/console/explorer');
  const s = await snapshot(page);
  const rows = await runRows(page);
  assert(rows.length === s.runs.length, `the list shows ${rows.length} of ${s.runs.length} runs`);
  const byId = new Map(s.runs.map((r) => [r.run_id, r]));
  let withoutRecord = 0;
  for (const row of rows) {
    const r = byId.get(row.id);
    assert(r, `run ${row.id} is in the snapshot`);
    if (hasDeploymentRecord(r)) continue;
    withoutRecord += 1;
    assert(!/auto-applied|promoted|^deployed|rolled back/i.test(row.outcome), `${row.id} deployed nothing but reads "${row.outcome}"`);
  }
  assert(withoutRecord > 0, 'the snapshot has runs without a deployment record');
  const options = await page.locator('#outcome-select option').allInnerTexts();
  const offered = new Set(options.map((o) => o.trim().replace(/ \(\d+\)$/, '')));
  for (const row of rows) assert(offered.has(row.outcome), `outcome "${row.outcome}" is a filter option`);
  return `${withoutRecord} runs without a deployment record`;
});

// R4: a malformed runs entry costs the page that reads it, not the navigation.
await check('R4 a malformed runs entry leaves the navigation usable', async (page, { pageErrors }) => {
  // Without case studies the run the explorer opens first is searched for in the runs themselves, null entry included.
  await serveModified(page, CORE, (json) => {
    json.runs.unshift(null);
    delete json.case_studies;
  });
  await open(page, '/console/explorer');
  await page.waitForTimeout(500);
  const body = await page.evaluate(() => document.body.innerText);
  assert(!/research console could not be displayed/i.test(body), 'the whole console was replaced by the root error boundary');
  const nav = page.locator('header').first();
  assert((await nav.getByRole('button', { name: /ANALYSE:/ }).count()) === 1, 'the navigation bar is still rendered');
  assert(/This page could not be displayed/.test(body), `the page reports its own error: "${body.slice(0, 160).replace(/\s+/g, ' ')}"`);
  await nav.getByRole('link', { name: 'Validation Cost', exact: true }).click();
  await page.waitForTimeout(400);
  assert(new URL(page.url()).pathname === '/console/validation-cost', `navigation still works, at ${page.url()}`);
  const next = await page.evaluate(() => document.body.innerText);
  assert(!/could not be displayed/i.test(next), 'another page renders after the failed one');
  assert(pageErrors.length === 0, `uncaught page errors: ${pageErrors.join(' | ')}`);
  return 'navigation kept; the explorer shows its own error; Validation Cost renders';
});

// R6: the regenerate instructions are two separate commands (no && for Windows PowerShell 5.1).
await check('R6 regenerate instructions are shell-neutral', async (page) => {
  await open(page, '/console');
  await page.locator('header').first().getByRole('button', { name: /ANALYSE:/ }).click();
  const dialog = page.getByRole('dialog');
  const t = (await dialog.innerText()).replace(/\s+/g, ' ');
  assert(!t.includes('&&'), 'the instructions use &&');
  const codes = (await dialog.locator('code').allInnerTexts()).map((c) => c.trim());
  for (const cmd of ['python analyse.py', 'python tools/export_ui_data.py']) assert(codes.includes(cmd), `"${cmd}" is on its own line: ${JSON.stringify(codes)}`);
  assert(/only after human approval/i.test(t) && /Phase 1 comparison/.test(t), 'the approval step is named');
  return codes.filter((c) => c.startsWith('python')).join(' ; ');
});

// R8: an unrecognised timeline stage status reads "Unknown" with its raw value, without the pass icon.
await check('R8 unrecognised stage status is unknown, not a pass', async (page) => {
  const recorded = (await snapshot()).runs.find((r) => (r.candidates?.length ?? 0) > 0 && (r.timeline_stages?.length ?? 0) > 1);
  const runId = recorded.run_id;
  await serveModified(page, RUN, (run) => {
    if (run.run_id === runId) run.timeline_stages[0].status = 'weird_status';
  });
  await open(page, '/console/explorer');
  await page.locator(`aside button:has(code[title="${runId}"])`).first().click();
  const stages = page.locator('nav[aria-label="Pipeline stages"] button');
  const first = stages.first();
  const t = (await first.innerText()).replace(/\s+/g, ' ');
  assert(/unknown/i.test(t) && t.includes('weird_status'), `stage reads unknown with its raw value: "${t}"`);
  assert((await first.locator('svg.lucide-check').count()) === 0, 'the unrecognised status has the pass icon');
  const passes = await stages.evaluateAll((els) => els.filter((e) => e.querySelector('svg.lucide-check')).length);
  const recordedPasses = recorded.timeline_stages.slice(1).filter((x) => x.status === 'pass').length;
  assert(passes === recordedPasses, `${passes} pass icons for ${recordedPasses} stages recorded as pass`);
  return `${runId}: "${t}"`;
});

let failed = 0;
for (const r of results) {
  if (!r.ok) failed += 1;
  console.log(`${r.ok ? 'PASS' : 'FAIL'}  ${r.name}  -- ${r.detail}`);
}
console.log(`\n${results.length - failed} passed, ${failed} failed`);
process.exitCode = failed ? 1 : 0;
