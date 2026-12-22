// Checks of the research pages for the findings of the December 2026 console review. Expected values come from the snapshot.
import { PHONE } from './browser.mjs';
import { wideLetters } from './layout.mjs';

/** Texts of a chart that lie on each other or outside the drawing, at the size they are shown. */
const badChartText = (page) => page.evaluate(() => {
  const problems = [];
  for (const chart of [...document.querySelectorAll('svg[role="img"]')].filter((e) => e.checkVisibility())) {
    const name = chart.getAttribute('aria-label')?.slice(0, 40);
    const frame = chart.getBoundingClientRect();
    const texts = [...chart.querySelectorAll('text')].filter((e) => e.textContent.trim() && !e.closest('[aria-hidden="true"]'))
      .map((e) => ({ text: e.textContent, box: e.getBoundingClientRect() }));
    texts.forEach(({ text, box }, i) => {
      if (box.left < frame.left - 1 || box.right > frame.right + 1 || box.top < frame.top - 1 || box.bottom > frame.bottom + 1) problems.push(`${name}: "${text}" is cut off`);
      for (const other of texts.slice(i + 1)) {
        const wide = Math.min(box.right, other.box.right) - Math.max(box.left, other.box.left);
        const high = Math.min(box.bottom, other.box.bottom) - Math.max(box.top, other.box.top);
        if (wide > 2 && high > 3) problems.push(`${name}: "${text}" and "${other.text}" overlap`);
      }
    });
  }
  return problems;
});

export function researchChecks({ check, assert, settle, cramped, base, snapshot }) {
  const rows = (page) => page.locator('aside [role="list"] button');
  const head = (page) => page.locator('main h1').first().locator('xpath=..').innerText();
  const llmRun = snapshot.runs.find((r) => r.patch_mode === 'live' && r.candidates?.length > 0);

  check('review 1: a filter closes the record it excludes', {}, async (page) => {
    await page.goto(`${base}/console/explorer?run=${llmRun.run_id}`);
    await settle(page);
    assert((await head(page)).includes(llmRun.run_id), 'the named run is not open');
    await page.locator('#mode-select').selectOption({ label: await page.locator('#mode-select option', { hasText: 'Hand-built' }).first().textContent() });
    assert(!new URL(page.url()).searchParams.has('run'), page.url());
    const open = rows(page).and(page.locator('[aria-current="true"]'));
    await open.first().waitFor();
    assert(await open.count() === 1, `${await open.count()} rows are marked as open`);
    const id = await open.locator('code[title]').getAttribute('title');
    assert(id !== llmRun.run_id && (await head(page)).includes(id), `the list marks ${id}, the page shows ${(await head(page)).slice(0, 80)}`);

    const c = snapshot.candidates.find((x) => x.cohort === 'llm');
    await page.goto(`${base}/console/inspector?run=${c.run_id}&candidate=${c.candidate_id}`);
    await settle(page);
    await page.locator('#cohort-filter-select').selectOption('scripted');
    assert(!(await head(page)).includes(c.run_id), 'the inspector still shows the excluded record');
  });

  check('review 1: a link to a record outside its own filters says so', {}, async (page) => {
    await page.goto(`${base}/console/explorer?run=${llmRun.run_id}&q=zzzz`);
    await settle(page);
    assert((await head(page)).includes(llmRun.run_id), 'the named run is not open');
    await page.getByText('This run does not match the filters of the list.').waitFor();
    await page.locator('[data-pane="detail"]').getByRole('button', { name: 'Clear filters' }).click();
    assert(await rows(page).count() === snapshot.runs.length, 'the filters stay');
  });

  check('review 2: a wrong link names what is missing and offers a way on', {}, async (page) => {
    for (const [path, title] of [['explorer?run=no-such-run', 'Run Not Found'], ['inspector?run=no-such-run&candidate=x', 'Candidate Not Found']]) {
      await page.goto(`${base}/console/${path}`);
      await settle(page);
      assert(await page.locator('main h1').first().innerText() === title, await page.locator('main h1').first().innerText());
      assert((await page.locator('[data-pane="detail"]').innerText()).includes('no-such-run'), 'the missing id is not named');
      await page.locator('[data-pane="detail"]').getByRole('button').last().click();
      await page.waitForFunction((wrong) => document.querySelector('main h1')?.textContent !== wrong, title);
    }
  });

  for (const page_ of ['explorer', 'inspector']) {
    check(`review 5, 15: ${page_} on a phone opens a record at its top and gives the place in the list back`, PHONE, async (page) => {
      await page.goto(`${base}/console/${page_}`);
      await settle(page);
      // The marked record is loaded already: it opens without the short loading text that brings the page back to its top.
      for (const row of [rows(page).nth(20), rows(page).and(page.locator('[aria-current="true"]'))]) {
        await row.scrollIntoViewIfNeeded();
        assert(await page.evaluate(() => window.scrollY) > 100, 'the list is not scrolled, so nothing is tested');
        const key = await row.getAttribute('data-row');
        await row.tap();
        const title = page.locator('[data-pane="detail"] h1').first();
        await title.waitFor();
        await page.waitForFunction(() => window.scrollY < 5);
        const box = await title.boundingBox();
        assert(box.y >= 0 && box.y < 844, `the title of ${key} is at ${Math.round(box.y)} px`);
        assert(await title.evaluate((e) => e === document.activeElement), 'the focus is not on the title');
        await page.getByRole('button', { name: /^(All|Back)/ }).first().tap();
        await page.waitForFunction((wanted) => document.activeElement?.getAttribute('data-row') === wanted, key);
        const back = await page.locator(`[data-row="${key}"]`).boundingBox();
        assert(back.y >= 0 && back.y + back.height <= 844, `the row is at ${Math.round(back.y)} px`);
        await settle(page);
      }
    });
  }

  check('review 16: an open record fits a phone', PHONE, async (page) => {
    const failed = snapshot.candidates.find((c) => c.gates?.V1?.status === 'fail');
    for (const path of [`inspector?run=${failed.run_id}&candidate=${failed.candidate_id}`, `explorer?run=${failed.run_id}&candidate=${failed.candidate_id}&stage=evidence`,
      `explorer?run=${failed.run_id}&candidate=${failed.candidate_id}&stage=validation`]) {
      await page.goto(`${base}/console/${path}`);
      await settle(page);
      const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      assert(over <= 0, `${path} scrolls sideways by ${over}`);
      const chip = page.locator('nav[aria-label="Pipeline stages"] button[aria-current]');
      if (path.startsWith('explorer')) {
        const box = await chip.boundingBox();
        assert(box.x >= 0 && box.x + box.width <= 391, `the open stage is at ${Math.round(box.x)}..${Math.round(box.x + box.width)} px`);
      }
      const gates = page.getByRole('region', { name: /gate/i }).first();
      if (await gates.count() && await gates.isVisible()) {
        const cut = await gates.evaluate((e) => e.scrollWidth - e.clientWidth);
        assert(cut <= 1, `${path}: the gate table is ${cut} px wider than the screen`);
      }
    }
  });

  check('review 8: a gate names its failure and keeps its log', {}, async (page) => {
    const failed = snapshot.candidates.find((c) => c.gates?.V1?.status === 'fail' && /^\[ERROR\] {3}\w+\.\w+:\d+/m.test(c.gates.V1.log_tail ?? ''));
    const test = /^\[ERROR\] {3}(\w+\.\w+):\d+/m.exec(failed.gates.V1.log_tail)[1];
    await page.goto(`${base}/console/inspector?run=${failed.run_id}&candidate=${failed.candidate_id}`);
    await settle(page);
    const gate = page.locator('[data-gate="V1"]');
    assert(!(await gate.locator('pre').isVisible()), 'the log is open from the start');
    assert((await gate.innerText()).includes(test), `${test} is not named: ${(await gate.innerText()).slice(0, 300)}`);
    await gate.locator('summary').click();
    assert((await gate.locator('pre').innerText()).includes(test), 'the log is not the recorded one');
  });

  check('review 14, 15: the pages of the bar are links, name the tab and take the focus along', {}, async (page, context) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`${base}/console`);
    await settle(page);
    const link = page.locator('header').getByRole('link', { name: 'Patch Inspector', exact: true });
    assert(await link.getAttribute('href') === '/console/inspector', 'the item has no address');
    const [tab] = await Promise.all([context.waitForEvent('page'), link.click({ modifiers: ['ControlOrMeta'] })]);
    await tab.waitForURL(`${base}/console/inspector`);
    await tab.close();
    assert(new URL(page.url()).pathname === '/console', 'a click for a new tab also changed this one');
    await link.click();
    await page.waitForURL(`${base}/console/inspector`);
    await settle(page);
    assert(/Patch Inspector/.test(await page.title()), await page.title());
    assert(await page.evaluate(() => document.activeElement?.id) === 'content', `the focus is on ${await page.evaluate(() => document.activeElement?.outerHTML.slice(0, 80))}`);
    await page.locator('header').getByRole('link', { name: /Operations Console/ }).first().waitFor();
  });

  check('review 13: the labels of the charts can be read', {}, async (page) => {
    for (const path of ['results', 'risk-estimation', 'validation-cost']) {
      await page.goto(`${base}/console/${path}`);
      await settle(page);
      for (const width of [1366, 768, 390]) {
        await page.setViewportSize({ width, height: 900 });
        const problems = await badChartText(page);
        assert(problems.length === 0, `${path} at ${width}: ${problems.join(' | ')}`);
      }
    }
  });

  check('review 11: the example of the landing page opens its own run', {}, async (page) => {
    await page.goto(base);
    await settle(page);
    const link = page.locator('a[href*="/console/explorer?run="]').first();
    const run = new URL(await link.getAttribute('href'), base).searchParams.get('run');
    await link.click();
    await page.waitForURL(/\/console\/explorer\?run=/);
    await settle(page);
    assert((await head(page)).includes(run), `opened ${(await head(page)).slice(0, 80)}`);
  });

  check('review 18: the open case study and the choices of the risk page are in the address', {}, async (page) => {
    await page.goto(`${base}/console/results`);
    await settle(page);
    const cases = page.getByRole('list', { name: 'Case studies' }).getByRole('button');
    await cases.nth(1).click();
    assert(new URL(page.url()).searchParams.has('case'), page.url());
    await page.reload();
    await settle(page);
    assert(await cases.nth(1).getAttribute('aria-pressed') === 'true', 'the case study is lost on reload');
    await page.goto(`${base}/console/risk-estimation`);
    await settle(page);
    const cohort = page.getByRole('group', { name: 'Cohort' }).getByRole('button', { name: 'AI-written' });
    await cohort.click();
    const some = await page.getByText(/^\d+ of \d+ shown$/).innerText();
    await page.reload();
    await settle(page);
    assert(await cohort.getAttribute('aria-pressed') === 'true' && await page.getByText(/^\d+ of \d+ shown$/).innerText() === some, 'the filter is lost on reload');
  });

  check('the moving water of the header gives way where its frames are slow', {}, async (page) => {
    await page.addInitScript(() => {                       // a browser that draws WebGL slowly and does not say so
      const real = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function getContext(kind, options) {
        if (kind !== 'webgl') return real.call(this, kind, options);
        const gl = real.call(this, kind, { ...options, failIfMajorPerformanceCaveat: false });
        // The particle figure's one stage canvas has its own context (and its own slow-frame rule); this check is about the header.
        if (this.hasAttribute('data-agent-stage')) return gl;
        window.water = { gl };
        if (gl) { const extension = gl.getExtension.bind(gl); gl.getExtension = (name) => (name === 'WEBGL_debug_renderer_info' ? null : extension(name)); }
        return gl;
      };
      window.requestAnimationFrame = (draw) => window.setTimeout(() => draw(performance.now()), 60);
    });
    await page.goto(`${base}/console`);
    await settle(page);
    await page.waitForFunction(() => window.water && (!window.water.gl || window.water.gl.isContextLost()));
    await page.locator('header').getByRole('link', { name: 'Validation Cost', exact: true }).click();
    await page.waitForURL(`${base}/console/validation-cost`);
    return await page.evaluate(() => (window.water.gl ? 'stopped' : 'this browser has no WebGL at all'));
  });

  check('a page loads its data beside its code, and nothing twice', {}, async (page) => {
    const asked = [];
    page.on('request', (request) => asked.push(new URL(request.url()).pathname));
    let alone = false;                                                 // the evidence was asked for while the app was held back
    await page.route(/\/assets\/index-[^/]*\.js$/, async (route) => {
      for (const until = Date.now() + 5000; Date.now() < until && !alone;) {
        alone = asked.some((url) => url.includes('/core-'));
        if (!alone) await new Promise((wait) => setTimeout(wait, 20));
      }
      await route.continue();
    });
    for (const path of ['/', '/console', '/console/explorer']) {
      asked.length = 0;
      alone = false;
      await page.goto(base + path);
      await settle(page);
      const early = JSON.parse(await page.locator('script[src="/theme.js"]').getAttribute('data-early'))[path];
      assert(early.some((file) => file.includes('/core-')), `${path} does not start loading the evidence early`);
      for (const file of early) assert(asked.filter((url) => url === file).length === 1, `${path} asked for ${file} ${asked.filter((url) => url === file).length} times`);
      assert(alone, `${path}: the evidence was asked for only after the app had arrived`);
    }
  });
  check('a table that is cut off says so, and only such a table does', { ...PHONE }, async (page) => {
    let cut = 0;
    for (const path of ['/', '/console', '/console/results', '/console/risk-estimation', '/console/validation-cost']) {
      await page.goto(base + path);
      await settle(page);
      for (const width of [390, 1440]) {
        await page.setViewportSize({ width, height: 850 });
        const look = () => page.evaluate(() => [...document.querySelectorAll('[role="region"]')].filter((box) => box.querySelector('table') && box.checkVisibility())
          .map((box) => ({ name: box.getAttribute('aria-label'), cut: box.scrollWidth > box.clientWidth + 1, says: box.parentElement.parentElement.querySelector(':scope > [data-wide-table]') !== null })));
        let wrong = await look();                                      // WebKit reports a new size up to a second later
        for (const until = Date.now() + 5000; Date.now() < until && wrong.some((table) => table.cut !== table.says); wrong = await look()) await page.waitForTimeout(100);
        cut += wrong.filter((table) => table.cut).length;
        for (const table of wrong) assert(table.cut === table.says, `${path} at ${width}px: "${table.name}" ${table.cut ? 'is cut off without a word' : 'fits, but says that it is cut off'}`);
        if (path === '/console/results') assert(!wrong.find((table) => table.name === 'Policy comparison').cut, `the policy table does not fit ${width}px`);
      }
    }
    assert(cut > 0, 'no table was cut off, so nothing was tested');
    return `${cut} tables`;
  });
  check('the header fits between the tested widths too', {}, async (page) => {
    const problems = [];
    for (const path of ['/', '/console/risk-estimation']) {
      await page.goto(base + path);
      await settle(page);
      for (const font of ['own', 'wide']) {
        if (font === 'wide') await wideLetters(page);
        for (const width of [320, 360, 390, 640, 767, 768, 1023, 1100, 1280, 1339, 1340, 1366, 1535, 1536]) {
          await page.setViewportSize({ width, height: 800 });
          problems.push(...(await cramped(page)).map((problem) => `${path}, ${font} font, ${width}px: ${problem}`));
        }
      }
    }
    assert(problems.length === 0, problems.join(' | '));
  });
}
