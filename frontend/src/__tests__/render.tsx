import './setup-dom';
import type React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

/** Static HTML of an element. */
export function markup(el: React.ReactElement): string {
  return renderToStaticMarkup(el);
}

/** Visible text of an element: tags become spaces, React's text separators vanish, entities are decoded. */
export function text(el: React.ReactElement): string {
  return htmlText(markup(el));
}

export function htmlText(html: string): string {
  return html
    .replace(/<!--[^]*?-->/g, '')
    .replace(/<style[^]*?<\/style>/g, ' ')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, ' ')
    .trim();
}

/** The published snapshot committed with the console (frontend/public/data); tests are run from frontend/. */
export function publishedSnapshot(): unknown {
  return JSON.parse(readFileSync(join(process.cwd(), 'public', 'data', 'evidence_snapshot.json'), 'utf-8'));
}

/** Number of non-overlapping occurrences of `needle` in `hay`. */
export function count(hay: string, needle: string): number {
  return hay.split(needle).length - 1;
}
