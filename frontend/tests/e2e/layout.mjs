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
  const pen = document.createElement('canvas').getContext('2d');
  for (const select of [...document.querySelectorAll('select')].filter(visible)) {
    const style = getComputedStyle(select);
    pen.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;   // the `font` shorthand can be empty
    const text = select.selectedOptions[0]?.text ?? '';
    const room = select.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight) - 20;   // 20: the arrow
    if (pen.measureText(text).width > room) problems.push(`the filter "${text}" needs ${Math.ceil(pen.measureText(text).width)} px and has ${Math.floor(room)}`);
  }
  return problems;
});

/** A page that was just resized may still be moving; only what stays counts. */
export async function cramped(page) {
  for (let tries = 0; ; tries++) {
    const problems = await look(page);
    if (problems.length === 0 || tries === 5) return problems;
    await page.waitForTimeout(200);
  }
}
