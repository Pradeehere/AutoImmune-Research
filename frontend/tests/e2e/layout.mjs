/**
 * What a page that does not scroll sideways can still get wrong at one width: two parts of the header on top of each
 * other, and a filter whose chosen value does not fit its box. One sentence per problem.
 */
const look = (page) => page.evaluate(() => {
  const problems = [];
  const visible = (element) => element.checkVisibility() && element.getBoundingClientRect().width > 1;
  const box = (element) => {                               // the drawn text may stick out of its element, unless it is clipped
    const own = element.getBoundingClientRect();
    let [left, right] = [own.left, own.right];
    const texts = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
    while (texts.nextNode()) {
      const range = document.createRange();
      range.selectNodeContents(texts.currentNode);
      let { left: from, right: to } = range.getBoundingClientRect();
      for (let around = texts.currentNode.parentElement; ; around = around.parentElement) {
        if (getComputedStyle(around).overflowX !== 'visible') {
          from = Math.max(from, around.getBoundingClientRect().left);
          to = Math.min(to, around.getBoundingClientRect().right);
        }
        if (around === element) break;
      }
      if (to > from) [left, right] = [Math.min(left, from), Math.max(right, to)];
    }
    return { left, right };
  };
  const parts = [...document.querySelectorAll('header a, header button')].filter((e) => visible(e) && !e.closest('.sr-only, #site-menu'))
    .map((element) => ({ name: (element.getAttribute('aria-label') ?? element.textContent).trim(), ...box(element) }))
    .sort((a, b) => a.left - b.left);
  parts.slice(1).forEach((part, i) => {
    const over = Math.round(parts[i].right - part.left);
    if (over > 0) problems.push(`"${parts[i].name}" lies ${over} px under "${part.name}"`);
  });
  for (const select of [...document.querySelectorAll('select')].filter(visible)) {
    // The browser itself says how wide a box with only the chosen value would be: the arrow differs between browsers.
    const alone = select.cloneNode(false);
    alone.removeAttribute('id');
    alone.append(new Option(select.selectedOptions[0]?.text ?? ''));
    alone.style.cssText = 'position:absolute;visibility:hidden;width:max-content;min-width:0;max-width:none;flex:none';
    select.after(alone);
    const [needs, has] = [alone, select].map((e) => e.getBoundingClientRect().width);
    alone.remove();
    if (needs > has + 0.5) problems.push(`the filter "${select.selectedOptions[0]?.text}" needs ${Math.ceil(needs)} px and has ${Math.floor(has)}`);
  }
  return problems;
});

/** The letters of a computer without the usual system fonts, as on many Linux machines: a good tenth wider. */
export const wideLetters = (page) => page.addStyleTag({ content: '* { font-family: Verdana, "DejaVu Sans", sans-serif !important; }' });

/** A page that was just resized may still be moving; only what stays counts. */
export async function cramped(page) {
  for (let tries = 0; ; tries++) {
    const problems = await look(page);
    if (problems.length === 0 || tries === 5) return problems;
    await page.waitForTimeout(200);
  }
}
