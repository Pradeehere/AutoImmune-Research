import React, { useCallback, useId, useMemo, useState, useSyncExternalStore } from 'react';
import { FileCode } from 'lucide-react';
import { parseDiff, sideBySide, type DiffFile, type DiffLine } from '../../lib/diff';
import { HIGHLIGHT_CLASS, highlightLine, languageOf, type HighlightState, type HighlightToken } from '../../pages/PatchInspector/highlight';

interface DiffViewerProps {
  diffText?: string | null;
  /** Shown when the diff itself names no file. */
  filePath?: string | null;
  className?: string;
}

/** Longer diffs open with their first lines only, so that a very large patch cannot freeze the page. */
const FIRST_LINES = 1500;
/** The reader's choice of layout, kept for the next record and the next visit. */
const LAYOUT_KEY = 'autoimmune.diff-layout';
/** Side by side needs room for two columns of code; below this width the diff is shown unified. */
const WIDE_QUERY = '(min-width: 768px)';

const ROW_CLASS = { add: 'bg-success-tint/70', del: 'bg-danger-tint/70', context: '', note: 'text-text-3 italic' } as const;
const SIGN = { add: '+', del: '-', context: ' ', note: '' } as const;
const SIGN_CLASS = { add: 'text-success-ink', del: 'text-danger-ink', context: 'text-text-3', note: '' } as const;
/** A thin bar at the start of a changed line: the change reads by its sign and words too, never by colour alone. */
const EDGE_CLASS = { add: 'shadow-[inset_2px_0_0_var(--success)]', del: 'shadow-[inset_2px_0_0_var(--danger)]', context: '', note: '' } as const;

function readLayout(): boolean {
  try {
    return window.localStorage?.getItem(LAYOUT_KEY) === 'split';
  } catch {
    return false;
  }
}
function keepLayout(split: boolean) {
  try {
    window.localStorage?.setItem(LAYOUT_KEY, split ? 'split' : 'unified');
  } catch {
    /* private mode: the choice lasts for this page only */
  }
}

function subscribeWide(onChange: () => void) {
  const query = window.matchMedia?.(WIDE_QUERY);
  query?.addEventListener?.('change', onChange);
  return () => query?.removeEventListener?.('change', onChange);
}
/** True where the screen is wide enough for two columns of code. Without a window (static rendering) it is. */
function useWide(): boolean {
  return useSyncExternalStore(subscribeWide, () => window.matchMedia?.(WIDE_QUERY).matches ?? true, () => true);
}

/** Tokens of every line of a file, a block comment carried from line to line within each hunk. */
function tokensOf(file: DiffFile): Map<DiffLine, HighlightToken[]> {
  const language = languageOf(file.path);
  const out = new Map<DiffLine, HighlightToken[]>();
  for (const hunk of file.hunks) {
    const state: HighlightState = { inComment: false };
    for (const line of hunk.lines) if (line.kind !== 'note') out.set(line, highlightLine(line.text, language, state));
  }
  return out;
}

/** The code of one line, always as text nodes: a patch is untrusted input. */
const Code: React.FC<{ line: DiffLine; tokens: Map<DiffLine, HighlightToken[]> }> = ({ line, tokens }) => (
  <code className="font-mono text-text">
    {line.kind === 'note' ? line.text : (tokens.get(line) ?? [{ kind: 'plain', text: line.text }]).map((token, i) =>
      token.kind === 'plain' ? <React.Fragment key={i}>{token.text}</React.Fragment> : <span key={i} className={HIGHLIGHT_CLASS[token.kind]}>{token.text}</span>)}
  </code>
);
const LineNo: React.FC<{ value: number | null | undefined; label: string }> = ({ value, label }) => (
  <td className="diff-lineno w-11 select-none px-2 text-right font-mono text-[12px] tabular-nums text-text-3" aria-label={value ? `${label} line ${value}` : undefined}>{value ?? ''}</td>
);
const Sign: React.FC<{ kind: DiffLine['kind'] }> = ({ kind }) => (
  <td className={`w-5 select-none text-center font-mono font-bold ${SIGN_CLASS[kind]}`}>
    {SIGN[kind]}{kind === 'add' ? <span className="sr-only">added</span> : kind === 'del' ? <span className="sr-only">removed</span> : null}
  </td>
);
const HunkHeader: React.FC<{ header: string; span: number; wrap?: boolean }> = ({ header, span, wrap }) => (
  <tr className="border-y border-line bg-surface-2">
    <td colSpan={span} className={`${wrap ? 'whitespace-pre-wrap' : 'whitespace-pre'} px-3 py-1 font-mono text-[12px] text-text-2`}><code>{header}</code></td>
  </tr>
);

const Unified: React.FC<{ file: DiffFile; tokens: Map<DiffLine, HighlightToken[]> }> = ({ file, tokens }) => (
  <table className="w-full border-collapse font-mono text-[13px]">
    <caption className="sr-only">Changes of {file.path}, unified</caption>
    {file.hunks.map((hunk, h) => (
      <tbody key={h}>
        <HunkHeader header={hunk.header} span={4} />
        {hunk.lines.map((line, i) => (
          <tr key={i} className={`${ROW_CLASS[line.kind]} ${EDGE_CLASS[line.kind]}`}>
            <LineNo value={line.oldNo} label="old" /><LineNo value={line.newNo} label="new" /><Sign kind={line.kind} />
            <td className="whitespace-pre pl-1 pr-4"><Code line={line} tokens={tokens} /></td>
          </tr>
        ))}
      </tbody>
    ))}
  </table>
);

const Split: React.FC<{ file: DiffFile; tokens: Map<DiffLine, HighlightToken[]> }> = ({ file, tokens }) => (
  <table className="w-full table-fixed border-collapse font-mono text-[13px]">
    <caption className="sr-only">Changes of {file.path}, before and after</caption>
    <colgroup><col className="w-11" /><col className="w-5" /><col /><col className="w-11" /><col className="w-5" /><col /></colgroup>
    <thead className="sr-only">
      <tr><th scope="col">Old line</th><th scope="col">Change</th><th scope="col">Before</th><th scope="col">New line</th><th scope="col">Change</th><th scope="col">After</th></tr>
    </thead>
    {file.hunks.map((hunk, h) => (
      <tbody key={h}>
        <HunkHeader header={hunk.header} span={6} wrap />
        {sideBySide(hunk).map(([before, after], i) => (
          <tr key={i} className="align-top">
            {([before, after] as const).map((line, side) => {
              const tint = line ? `${ROW_CLASS[line.kind]}` : 'bg-surface-2/60';
              return (
                <React.Fragment key={side}>
                  <td className={`diff-lineno select-none px-2 text-right text-[12px] tabular-nums text-text-3 ${side ? 'border-l border-line' : ''} ${tint} ${line ? EDGE_CLASS[line.kind] : ''}`}>{line ? (side ? line.newNo : line.oldNo) : ''}</td>
                  <td className={`select-none text-center font-bold ${tint} ${line ? SIGN_CLASS[line.kind] : ''}`}>
                    {line ? SIGN[line.kind] : ''}
                    {line?.kind === 'add' ? <span className="sr-only">added</span> : line?.kind === 'del' ? <span className="sr-only">removed</span> : null}
                  </td>
                  <td className={`whitespace-pre-wrap break-words pr-2 ${tint}`}>{line && <Code line={line} tokens={tokens} />}</td>
                </React.Fragment>
              );
            })}
          </tr>
        ))}
      </tbody>
    ))}
  </table>
);

const cut = (files: DiffFile[], limit: number): DiffFile[] => {
  let left = limit;
  return files.map((file) => ({ ...file, hunks: file.hunks.map((hunk) => {
    const lines = hunk.lines.slice(0, Math.max(0, left));
    left -= lines.length;
    return { ...hunk, lines };
  }).filter((hunk) => hunk.lines.length > 0) }));
};

const Counts: React.FC<{ added: number; removed: number }> = ({ added, removed }) => (
  <span className="flex-shrink-0 font-mono text-[12px] tabular-nums">
    <span className="text-success-ink">+{added}<span className="sr-only"> added</span></span>{' '}
    <span className="text-danger-ink">-{removed}<span className="sr-only"> removed</span></span>
  </span>
);

export const DiffViewer: React.FC<DiffViewerProps> = ({ diffText, filePath, className = '' }) => {
  const files = useMemo(() => (diffText ? parseDiff(diffText) : []), [diffText]);
  const [split, setSplitState] = useState(readLayout);
  const setSplit = useCallback((value: boolean) => { setSplitState(value); keepLayout(value); }, []);
  const wide = useWide();
  const [everything, setEverything] = useState(false);
  const id = useId();
  const total = files.reduce((n, f) => n + f.hunks.reduce((m, h) => m + h.lines.length, 0), 0);
  const cutOff = !everything && total > FIRST_LINES;
  const shown = useMemo(() => (cutOff ? cut(files, FIRST_LINES) : files), [cutOff, files]);
  const tokens = useMemo(() => shown.map(tokensOf), [shown]);
  if (!diffText || files.length === 0) {
    return <div className={`panel-quiet p-6 text-sm text-text-3 ${className}`}>No candidate diff available for this record.</div>;
  }
  const sum = (key: 'added' | 'removed') => files.reduce((n, f) => n + f[key], 0);
  const sideBySideShown = split && wide;
  return (
    <div className={`flex min-w-0 flex-col gap-3 text-sm ${className}`}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="font-mono text-[12px] tabular-nums text-text-3">
          {files.length} {files.length === 1 ? 'file' : 'files'}, <span className="font-medium text-success-ink">+{sum('added')}</span>{' '}
          <span className="font-medium text-danger-ink">-{sum('removed')}</span>
        </span>
        <div className="flex overflow-hidden rounded-md border border-line-strong" role="group" aria-label="Diff layout">
          {([['Unified', false], ['Side by side', true]] as const).map(([label, value]) => (
            <button key={label} type="button" aria-pressed={split === value} onClick={() => setSplit(value)}
              className={`min-h-11 px-3 font-mono text-[12px] uppercase tracking-[0.08em] lg:min-h-9 ${split === value ? 'bg-selected font-semibold text-text' : 'bg-transparent text-text-2 hover:bg-surface-2 hover:text-text'}`}>{label}</button>
          ))}
        </div>
      </div>
      {split && !wide && (
        <p role="status" className="text-text-3">This screen is too narrow for two columns of code, so the diff is shown unified.</p>
      )}
      {files.length > 1 && (
        <nav aria-label="Changed files" className="panel-quiet p-1.5">
          <ul className="flex flex-col">
            {files.map((file, i) => (
              <li key={i}>
                <button type="button" className="flex min-h-11 w-full items-center justify-between gap-3 rounded-md px-2.5 text-left hover:bg-surface-2 lg:min-h-9"
                  onClick={() => { const target = document.getElementById(`${id}-${i}`); target?.scrollIntoView({ block: 'start' }); target?.focus({ preventScroll: true }); }}>
                  <span className="flex min-w-0 items-center gap-2">
                    <span className="w-6 flex-shrink-0 font-mono text-[11px] tabular-nums text-text-3">{String(i + 1).padStart(2, '0')}</span>
                    <code className="min-w-0 break-all font-mono text-[13px] text-text-2">{file.path || filePath || 'file not named in the diff'}</code>
                  </span>
                  <Counts added={file.added} removed={file.removed} />
                </button>
              </li>
            ))}
          </ul>
        </nav>
      )}
      {shown.map((file, i) => (
        <div key={i} id={`${id}-${i}`} tabIndex={-1} className="scroll-mt-20 overflow-hidden rounded-xl border border-line bg-surface">
          <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-b border-line bg-surface-2 px-3 py-2">
            <span className="flex min-w-0 items-center gap-2">
              <FileCode size={15} strokeWidth={1.75} className="flex-shrink-0 text-text-3" aria-hidden="true" />
              <code className="min-w-0 break-all font-mono text-[13px] font-medium text-text">{file.path || filePath || 'file not named in the diff'}</code>
            </span>
            <Counts added={files[i].added} removed={files[i].removed} />
          </div>
          {file.hunks.length === 0 ? (
            <pre className="whitespace-pre-wrap break-words p-3 font-mono text-[13px] text-text-3">{file.meta.join('\n') || 'No line changes shown.'}</pre>
          ) : (
            <div className="max-h-[640px] overflow-auto py-1 leading-relaxed" role="region" tabIndex={0} aria-label={`Diff of ${file.path || filePath || 'the patch'}`}>
              {sideBySideShown ? <Split file={file} tokens={tokens[i]} /> : <Unified file={file} tokens={tokens[i]} />}
            </div>
          )}
        </div>
      ))}
      {cutOff && (
        <button type="button" onClick={() => setEverything(true)} className="min-h-11 self-start rounded-md border border-line-strong px-4 font-medium hover:bg-surface-2">
          Show all {total.toLocaleString('en-US')} lines (the first {FIRST_LINES.toLocaleString('en-US')} are shown)
        </button>
      )}
    </div>
  );
};
