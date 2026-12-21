import React, { useId, useMemo, useState } from 'react';
import { parseDiff, sideBySide, tokenize, type DiffFile, type DiffLine, type TokenKind } from '../../lib/diff';

interface DiffViewerProps {
  diffText?: string | null;
  /** Shown when the diff itself names no file. */
  filePath?: string | null;
  className?: string;
}

/** Longer diffs open with their first lines only, so that a very large patch cannot freeze the page. */
const FIRST_LINES = 1500;

const TOKEN_CLASS: Record<TokenKind, string> = {
  plain: '', comment: 'text-text-3 italic', string: 'text-support-ink', keyword: 'text-lead-ink font-semibold',
  number: 'text-info-ink', annotation: 'text-info-ink',
};
const ROW_CLASS = { add: 'bg-success-tint/60', del: 'bg-danger-tint/60', context: '', note: 'text-text-3 italic' } as const;
const SIGN = { add: '+', del: '-', context: ' ', note: '' } as const;
const SIGN_CLASS = { add: 'text-success-ink', del: 'text-danger-ink', context: '', note: '' } as const;

/** The code of one line, always as text nodes: a patch is untrusted input. */
const Code: React.FC<{ line: DiffLine }> = ({ line }) => (
  <code className="text-text">
    {line.kind === 'note' ? line.text : tokenize(line.text).map((token, i) =>
      token.kind === 'plain' ? <React.Fragment key={i}>{token.text}</React.Fragment> : <span key={i} className={TOKEN_CLASS[token.kind]}>{token.text}</span>)}
  </code>
);
const LineNo: React.FC<{ value: number | null | undefined; label: string }> = ({ value, label }) => (
  <td className="diff-lineno w-11 select-none px-2 text-right text-[13px] tabular-nums text-text-3" aria-label={value ? `${label} line ${value}` : undefined}>{value ?? ''}</td>
);
const Sign: React.FC<{ kind: DiffLine['kind'] }> = ({ kind }) => (
  <td className={`w-5 select-none text-center font-bold ${SIGN_CLASS[kind]}`}>
    {SIGN[kind]}{kind === 'add' ? <span className="sr-only">added</span> : kind === 'del' ? <span className="sr-only">removed</span> : null}
  </td>
);

const Unified: React.FC<{ file: DiffFile }> = ({ file }) => (
  <table className="w-full border-collapse text-sm">
    <caption className="sr-only">Changes of {file.path}, unified</caption>
    {file.hunks.map((hunk, h) => (
      <tbody key={h}>
        <tr className="bg-surface-2"><td colSpan={4} className="whitespace-pre px-2 py-1 text-lead-ink"><code>{hunk.header}</code></td></tr>
        {hunk.lines.map((line, i) => (
          <tr key={i} className={ROW_CLASS[line.kind]}>
            <LineNo value={line.oldNo} label="old" /><LineNo value={line.newNo} label="new" /><Sign kind={line.kind} />
            <td className="whitespace-pre pl-1 pr-3"><Code line={line} /></td>
          </tr>
        ))}
      </tbody>
    ))}
  </table>
);

const Split: React.FC<{ file: DiffFile }> = ({ file }) => (
  <table className="w-full table-fixed border-collapse text-sm">
    <caption className="sr-only">Changes of {file.path}, before and after</caption>
    <colgroup><col className="w-11" /><col className="w-5" /><col /><col className="w-11" /><col className="w-5" /><col /></colgroup>
    {file.hunks.map((hunk, h) => (
      <tbody key={h}>
        <tr className="bg-surface-2"><td colSpan={6} className="whitespace-pre-wrap px-2 py-1 text-lead-ink"><code>{hunk.header}</code></td></tr>
        {sideBySide(hunk).map(([before, after], i) => (
          <tr key={i} className="align-top">
            {([before, after] as const).map((line, side) => {
              const tint = line ? ROW_CLASS[line.kind] : 'bg-surface-2/60';
              return (
                <React.Fragment key={side}>
                  <td className={`diff-lineno select-none px-2 text-right text-[13px] tabular-nums text-text-3 ${side ? 'border-l border-line' : ''} ${tint}`}>{line ? (side ? line.newNo : line.oldNo) : ''}</td>
                  <td className={`select-none text-center font-bold ${tint} ${line ? SIGN_CLASS[line.kind] : ''}`}>{line ? SIGN[line.kind] : ''}</td>
                  <td className={`whitespace-pre-wrap break-words pr-2 ${tint}`}>{line && <Code line={line} />}</td>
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

export const DiffViewer: React.FC<DiffViewerProps> = ({ diffText, filePath, className = '' }) => {
  const files = useMemo(() => (diffText ? parseDiff(diffText) : []), [diffText]);
  const [split, setSplit] = useState(false);
  const [everything, setEverything] = useState(false);
  const id = useId();
  if (!diffText || files.length === 0) {
    return <div className={`rounded border border-line bg-surface p-6 text-sm text-text-3 ${className}`}>No candidate diff available for this record.</div>;
  }
  const total = files.reduce((n, f) => n + f.hunks.reduce((m, h) => m + h.lines.length, 0), 0);
  const cutOff = !everything && total > FIRST_LINES;
  const shown = cutOff ? cut(files, FIRST_LINES) : files;
  const sum = (key: 'added' | 'removed') => files.reduce((n, f) => n + f[key], 0);
  return (
    <div className={`flex flex-col gap-3 text-sm ${className}`}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="text-text-3 tabular-nums">
          {files.length} {files.length === 1 ? 'file' : 'files'}, <span className="font-medium text-success-ink">+{sum('added')}</span>{' '}
          <span className="font-medium text-danger-ink">-{sum('removed')}</span>
        </span>
        <div className="flex overflow-hidden rounded border border-line-strong" role="group" aria-label="Diff layout">
          {([['Unified', false], ['Side by side', true]] as const).map(([label, value]) => (
            <button key={label} type="button" aria-pressed={split === value} onClick={() => setSplit(value)}
              className={`min-h-9 px-3 ${split === value ? 'bg-selected font-semibold text-text' : 'bg-page text-text-2 hover:bg-surface-2'}`}>{label}</button>
          ))}
        </div>
      </div>
      {files.length > 1 && (
        <nav aria-label="Changed files">
          <ul className="flex flex-col gap-1 rounded border border-line bg-surface p-2">
            {files.map((file, i) => (
              <li key={i}>
                <button type="button" className="flex min-h-9 w-full items-center justify-between gap-3 rounded px-2 text-left hover:bg-surface-2"
                  onClick={() => { const target = document.getElementById(`${id}-${i}`); target?.scrollIntoView({ block: 'start' }); target?.focus({ preventScroll: true }); }}>
                  <code className="min-w-0 break-all">{file.path}</code>
                  <span className="flex-shrink-0 tabular-nums"><span className="text-success-ink">+{file.added}</span> <span className="text-danger-ink">-{file.removed}</span></span>
                </button>
              </li>
            ))}
          </ul>
        </nav>
      )}
      {shown.map((file, i) => (
        <div key={i} id={`${id}-${i}`} tabIndex={-1} className="scroll-mt-20 overflow-hidden rounded border border-line bg-surface">
          <div className="flex flex-wrap items-center justify-between gap-x-3 border-b border-line bg-surface-2 px-3 py-2">
            <code className="min-w-0 break-all font-medium">{file.path || filePath || 'file not named in the diff'}</code>
            <span className="flex-shrink-0 tabular-nums text-text-3">+{files[i].added} -{files[i].removed}</span>
          </div>
          {file.hunks.length === 0 ? (
            <pre className="whitespace-pre-wrap break-words p-3 text-text-3">{file.meta.join('\n') || 'No line changes shown.'}</pre>
          ) : (
            <div className="max-h-[640px] overflow-auto py-1 leading-relaxed" role="region" tabIndex={0} aria-label={`Diff of ${file.path || filePath || 'the patch'}`}>
              {split ? <Split file={file} /> : <Unified file={file} />}
            </div>
          )}
        </div>
      ))}
      {cutOff && (
        <button type="button" onClick={() => setEverything(true)} className="min-h-11 self-start rounded border border-line-strong px-4 font-medium hover:bg-surface-2">
          Show all {total.toLocaleString('en-US')} lines (the first {FIRST_LINES.toLocaleString('en-US')} are shown)
        </button>
      )}
    </div>
  );
};
