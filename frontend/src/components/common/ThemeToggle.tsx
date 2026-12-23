/**
 * The site has one theme, light: public/theme.js marks it before the first paint and globals.css holds its one set of
 * colours. The light/dark switch is gone; this hook stays for the parts that colour themselves from the theme (the
 * liquid-glass navigation's water).
 */
export type Theme = 'light';

/** The theme applied to <html>: always light. */
export function useResolvedTheme(): Theme {
  return 'light';
}
