// Which browser the console suites run in.
// AUTOIMMUNE_BROWSER_ENGINE: chromium (default), firefox or webkit, Playwright's own builds.
// AUTOIMMUNE_BROWSER_CHANNEL: an installed browser for chromium ("chrome", "msedge"); empty uses Playwright's own Chromium.
import * as playwright from 'playwright';

const ENGINES = ['chromium', 'firefox', 'webkit'];
export const ENGINE = process.env.AUTOIMMUNE_BROWSER_ENGINE || 'chromium';
if (!ENGINES.includes(ENGINE)) throw new Error(`AUTOIMMUNE_BROWSER_ENGINE must be one of ${ENGINES.join(', ')}, not "${ENGINE}"`);

export const launch = () => playwright[ENGINE].launch(ENGINE === 'chromium' ? { channel: process.env.AUTOIMMUNE_BROWSER_CHANNEL ?? 'chrome' } : {});

/** A phone: Firefox has no mobile emulation in Playwright, so there it is the size and the touch screen only. */
export const PHONE = { viewport: { width: 390, height: 844 }, hasTouch: true, ...(ENGINE === 'firefox' ? {} : { isMobile: true }) };

/** What a failed check leaves behind: the address and the start of what the page showed, or that the page is gone. */
export const shown = (page) => Promise.race([
  page.evaluate(() => `${location.pathname}${location.search} shows "${document.body.innerText.replace(/\s+/g, ' ').slice(0, 200)}"`).then((text) => ({ gone: false, text })),
  new Promise((done) => { setTimeout(done, 5_000, { gone: true, text: 'the page does not answer' }).unref(); }),
]).catch((failure) => {
  const text = String(failure?.message ?? failure).split('\n')[0];
  return { gone: /crashed|has been closed/i.test(text), text: `the page cannot be read: ${text}` };
});
