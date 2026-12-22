/**
 * A small syntax highlighter for the lines of a recorded patch: Java, XML, YAML and properties files.
 *
 * It never changes the text. Every line is cut into tokens whose texts, joined, are exactly the line; the
 * diff viewer renders each token as a React text node, so a patch (untrusted input) is never read as HTML.
 * A block comment that is open at the end of one line carries on into the next (`state`).
 * Colour stays for state: the token kinds are shown in weights and shades of grey only.
 */
export type HighlightKind =
  | 'plain'
  | 'keyword'
  | 'type'
  | 'string'
  | 'number'
  | 'comment'
  | 'annotation'
  | 'punct'
  | 'tag'
  | 'attr'
  | 'key';

export interface HighlightToken { kind: HighlightKind; text: string }
export type Language = 'java' | 'xml' | 'yaml' | 'properties' | 'text';
/** What carries over from one line to the next: inside a block comment or not. */
export interface HighlightState { inComment: boolean }

/** Lines longer than this are shown plain: minified or hostile input is not worth the scan. */
export const MAX_LINE = 500;

const JAVA_KEYWORDS = new Set(
  ('abstract assert boolean break byte case catch char class const continue default do double else enum exports extends final ' +
    'finally float for goto if implements import instanceof int interface long module native new null package permits private ' +
    'protected public record requires return sealed short static strictfp super switch synchronized this throw throws transient ' +
    'true false try var void volatile while yield').split(' '),
);

export function languageOf(path: string | null | undefined): Language {
  const name = (path ?? '').toLowerCase();
  if (/\.(java|kt|groovy|scala)$/.test(name)) return 'java';
  if (/\.(xml|pom|html?)$/.test(name)) return 'xml';
  if (/\.ya?ml$/.test(name)) return 'yaml';
  if (/\.properties$/.test(name)) return 'properties';
  return name ? 'text' : 'java';                                   // a diff without a file name is most often Java here
}

type Rule = [HighlightKind, RegExp];
const sticky = (source: string) => new RegExp(source, 'y');

const JAVA_RULES: Rule[] = [
  ['comment', sticky(String.raw`\/\/.*`)],
  ['string', sticky(String.raw`"""[^]*?(?:"""|$)|"(?:[^"\\]|\\.)*"?|'(?:[^'\\]|\\.)*'?`)],
  ['annotation', sticky(String.raw`@[A-Za-z_$][\w$]*`)],
  ['number', sticky(String.raw`(?:0[xX][\da-fA-F_]+|\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?)[LlFfDd]?\b`)],
  ['plain', sticky(String.raw`[A-Za-z_$][\w$]*`)],                // a word: keyword, type or name, decided below
  ['punct', sticky(String.raw`[{}()[\];,.<>=!&|+\-*/%^~?:]+`)],
  ['plain', sticky(String.raw`\s+`)],
];
const XML_RULES: Rule[] = [
  ['comment', sticky(String.raw`<!--.*?(?:-->|$)`)],
  ['tag', sticky(String.raw`<\/?[\w:.-]+|\/?>`)],
  ['string', sticky(String.raw`"[^"]*"?|'[^']*'?`)],
  ['attr', sticky(String.raw`[\w:.-]+(?==)`)],
  ['punct', sticky(String.raw`=`)],
  ['plain', sticky(String.raw`[^<"'=\w]+|\w+`)],
];
const YAML_RULES: Rule[] = [
  ['comment', sticky(String.raw`#.*`)],
  ['key', sticky(String.raw`[\w.\-]+(?=\s*:(?:\s|$))`)],
  ['string', sticky(String.raw`"(?:[^"\\]|\\.)*"?|'[^']*'?`)],
  ['number', sticky(String.raw`-?\d+(?:\.\d+)?\b`)],
  ['keyword', sticky(String.raw`\b(?:true|false|null|yes|no|on|off)\b`)],
  ['punct', sticky(String.raw`[:\-\[\]{},|>]`)],
  ['plain', sticky(String.raw`\s+|[^\s#"':\-\[\]{},|>\d]+|.`)],
];
const PROPERTIES_RULES: Rule[] = [
  ['comment', sticky(String.raw`^\s*[#!].*`)],
  ['key', sticky(String.raw`^\s*[^=:\s]+(?=\s*[=:])`)],
  ['punct', sticky(String.raw`[=:]`)],
  ['plain', sticky(String.raw`.+`)],
];

function push(out: HighlightToken[], kind: HighlightKind, text: string) {
  if (!text) return;
  const last = out[out.length - 1];
  if (last && last.kind === kind) last.text += text;
  else out.push({ kind, text });
}

function javaWord(word: string): HighlightKind {
  if (JAVA_KEYWORDS.has(word)) return 'keyword';
  if (/^[A-Z][\w$]*[a-z][\w$]*$/.test(word) || /^[A-Z]$/.test(word)) return 'type';   // Order, ResponseEntity; not CONSTANT
  return 'plain';
}

function scan(line: string, rules: Rule[], out: HighlightToken[], from: number, java: boolean, state: HighlightState) {
  let at = from;
  while (at < line.length) {
    if (java && line.startsWith('/*', at)) {
      const end = line.indexOf('*/', at + 2);
      if (end === -1) { push(out, 'comment', line.slice(at)); state.inComment = true; return; }
      push(out, 'comment', line.slice(at, end + 2));
      at = end + 2;
      continue;
    }
    let matched = false;
    for (const [kind, rule] of rules) {
      rule.lastIndex = at;
      const m = rule.exec(line);
      if (!m || m[0].length === 0) continue;
      push(out, java && kind === 'plain' && /^[A-Za-z_$]/.test(m[0]) ? javaWord(m[0]) : kind, m[0]);
      at += m[0].length;
      matched = true;
      break;
    }
    if (!matched) { push(out, 'plain', line[at]); at += 1; }
  }
}

/** Tokens of one line. `state` is read and updated: pass the same object for the lines of one file, in order. */
export function highlightLine(line: string, language: Language, state: HighlightState = { inComment: false }): HighlightToken[] {
  if (line.length > MAX_LINE || language === 'text') return line ? [{ kind: 'plain', text: line }] : [];
  const out: HighlightToken[] = [];
  let at = 0;
  if (language === 'java') {
    if (state.inComment) {
      const end = line.indexOf('*/');
      if (end === -1) return line ? [{ kind: 'comment', text: line }] : [];
      push(out, 'comment', line.slice(0, end + 2));
      state.inComment = false;
      at = end + 2;
    } else if (/^\s*\*(?!\/)/.test(line) && !/\*\//.test(line)) {
      // A Javadoc line whose opening "/*" lies outside the shown part of the hunk.
      return [{ kind: 'comment', text: line }];
    }
  }
  const rules = language === 'java' ? JAVA_RULES : language === 'xml' ? XML_RULES : language === 'yaml' ? YAML_RULES : PROPERTIES_RULES;
  scan(line, rules, out, at, language === 'java', state);
  return out;
}

/** Tokens of consecutive lines of one file, with a block comment carried from line to line. */
export function highlightLines(lines: string[], language: Language): HighlightToken[][] {
  const state: HighlightState = { inComment: false };
  return lines.map((line) => highlightLine(line, language, state));
}

/** Tailwind classes per kind: grey shades and weight only, never a state colour. */
export const HIGHLIGHT_CLASS: Record<HighlightKind, string> = {
  plain: '',
  keyword: 'font-semibold text-text',
  type: 'text-text',
  string: 'text-support-ink',
  number: 'text-text-2',
  comment: 'italic text-text-3',
  annotation: 'text-text-2',
  punct: 'text-text-3',
  tag: 'font-semibold text-text',
  attr: 'text-text-2',
  key: 'font-semibold text-text',
};
