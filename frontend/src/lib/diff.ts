/** Reads a unified diff into files, hunks and numbered lines. It never changes or interprets the text. */
export type LineKind = 'add' | 'del' | 'context' | 'note';
export interface DiffLine { kind: LineKind; text: string; oldNo: number | null; newNo: number | null }
export interface DiffHunk { header: string; lines: DiffLine[] }
export interface DiffFile { path: string; oldPath: string | null; added: number; removed: number; meta: string[]; hunks: DiffHunk[] }

const HUNK = /^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@/;
const stripPrefix = (path: string) => path.replace(/\t.*$/, '').replace(/^"?[ab]\//, '').replace(/"$/, '');

export function parseDiff(text: string): DiffFile[] {
  const files: DiffFile[] = [];
  let file: DiffFile | null = null;
  let hunk: DiffHunk | null = null;
  let oldNo = 0, newNo = 0, oldLeft = 0, newLeft = 0;
  const start = () => {
    file = { path: '', oldPath: null, added: 0, removed: 0, meta: [], hunks: [] };
    hunk = null;
    oldLeft = newLeft = 0;
    files.push(file);
    return file;
  };
  const lines = text.replace(/\r\n/g, '\n').replace(/\n$/, '').split('\n');
  for (const line of lines) {
    const inHunk = hunk !== null && (oldLeft > 0 || newLeft > 0);
    const current: DiffFile = file ?? start();
    if (inHunk) {
      const rows = hunk!.lines;
      if (line.startsWith('+')) { rows.push({ kind: 'add', text: line.slice(1), oldNo: null, newNo: newNo++ }); newLeft--; current.added++; continue; }
      if (line.startsWith('-')) { rows.push({ kind: 'del', text: line.slice(1), oldNo: oldNo++, newNo: null }); oldLeft--; current.removed++; continue; }
      if (line.startsWith(' ') || line === '') { rows.push({ kind: 'context', text: line.slice(1), oldNo: oldNo++, newNo: newNo++ }); oldLeft--; newLeft--; continue; }
      if (line.startsWith('\\')) { rows.push({ kind: 'note', text: line, oldNo: null, newNo: null }); continue; }
    }
    const match = HUNK.exec(line);
    if (match) {
      oldNo = Number(match[1]); newNo = Number(match[3]);
      oldLeft = Number(match[2] ?? 1); newLeft = Number(match[4] ?? 1);
      hunk = { header: line, lines: [] };
      current.hunks.push(hunk);
    } else if (line.startsWith('diff --git ')) {
      const next = current.path || current.meta.length || current.hunks.length ? start() : current;
      next.meta.push(line);
      next.path = stripPrefix(line.split(' b/').pop() ?? '');
    } else if (line.startsWith('--- ')) {
      const next = current.hunks.length ? start() : current;
      next.oldPath = line.slice(4) === '/dev/null' ? null : stripPrefix(line.slice(4));
      next.path ||= next.oldPath ?? '';
    } else if (line.startsWith('+++ ')) {
      if (line.slice(4) !== '/dev/null') current.path = stripPrefix(line.slice(4));
    } else if (line.startsWith('\\') && hunk) {
      (hunk as DiffHunk).lines.push({ kind: 'note', text: line, oldNo: null, newNo: null });
    } else if (line !== '') {
      current.meta.push(line);                        // a line the format does not explain is shown as it is
    }
  }
  return files.filter((f) => f.path || f.meta.length || f.hunks.length);
}

/** Rows of the side-by-side view: removed lines stand beside the added lines that replace them. */
export function sideBySide(hunk: DiffHunk): Array<[DiffLine | null, DiffLine | null]> {
  const rows: Array<[DiffLine | null, DiffLine | null]> = [];
  let removed: DiffLine[] = [], added: DiffLine[] = [];
  const flush = () => {
    for (let i = 0; i < Math.max(removed.length, added.length); i++) rows.push([removed[i] ?? null, added[i] ?? null]);
    removed = []; added = [];
  };
  for (const line of hunk.lines) {
    if (line.kind === 'del') { if (added.length) flush(); removed.push(line); }
    else if (line.kind === 'add') added.push(line);
    else if (line.kind === 'context') { flush(); rows.push([line, line]); }
  }
  flush();
  return rows;
}

export type TokenKind = 'plain' | 'comment' | 'string' | 'keyword' | 'number' | 'annotation';
const TOKENS = new RegExp([
  String.raw`(?<comment>\/\/.*$|\/\*.*?(?:\*\/|$)|^\s*\*.*$|^\s*#.*$|<!--.*?(?:-->|$))`,
  String.raw`(?<string>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')`,
  String.raw`(?<annotation>@[A-Za-z_]\w*)`,
  String.raw`(?<keyword>\b(?:abstract|boolean|break|case|catch|class|continue|default|do|double|else|enum|extends|final|finally|float|for|if|implements|import|instanceof|int|interface|long|new|null|package|private|protected|public|record|return|static|super|switch|synchronized|this|throw|throws|try|true|false|var|void|while)\b)`,
  String.raw`(?<number>\b\d[\d_]*(?:\.\d+)?[LlFfDd]?\b)`,
].join('|'), 'g');

/** Light highlighting for Java, YAML and XML. The joined tokens are always exactly the input. */
export function tokenize(line: string): Array<{ kind: TokenKind; text: string }> {
  const out: Array<{ kind: TokenKind; text: string }> = [];
  let at = 0;
  if (line.length > 500) return [{ kind: 'plain', text: line }];       // minified or hostile input is not worth the scan
  for (const match of line.matchAll(TOKENS)) {
    if (match.index > at) out.push({ kind: 'plain', text: line.slice(at, match.index) });
    const kind = Object.entries(match.groups ?? {}).find(([, value]) => value !== undefined)?.[0] as TokenKind;
    out.push({ kind, text: match[0] });
    at = match.index + match[0].length;
  }
  if (at < line.length) out.push({ kind: 'plain', text: line.slice(at) });
  return out;
}
