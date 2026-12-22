/** Where the keyboard focus goes when another page is opened. */
let opened = false;

/** Another page was opened: keyboard and screen-reader users start at its content. */
export function focusContent(): void {
  opened = true;
  document.getElementById('content')?.focus({ preventScroll: true });
}

/**
 * The ref of every page's <main>. The content may arrive after its address, or replace a placeholder that had the focus:
 * it then takes the focus that was lost. A focus that is somewhere else by now stays there.
 */
export function takesFocus(main: HTMLElement | null): void {
  if (!main || !opened) return;
  const at = document.activeElement;
  if (!at || at === document.body) main.focus({ preventScroll: true });
}
