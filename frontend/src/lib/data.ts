import { useCallback, useEffect, useState } from 'react';
import type { CandidateRecord, EvidenceSnapshot, RunRecord } from '../types/evidence';
import { isObj, snapshotProblems } from './evidence';

declare const __EVIDENCE_CORE__: string | undefined;
const CORE = typeof __EVIDENCE_CORE__ === 'undefined' ? 'core.json' : __EVIDENCE_CORE__;

/** The answer that public/theme.js asked for before the app arrived, once; a second attempt asks again. */
function takeEarly(url: string): Promise<Response> | undefined {
  const early = (window as { __earlyData?: Record<string, Promise<Response>> }).__earlyData;
  const answer = early?.[url];
  if (early) delete early[url];
  return answer;
}

async function readJson(url: string): Promise<unknown> {
  const response = await (takeEarly(url) ?? fetch(url));
  if (!response.ok) throw new Error(`HTTP ${response.status}: ${url} could not be loaded`);
  try {
    return await response.json();
  } catch {
    throw new Error('The evidence snapshot is not valid JSON.');
  }
}

/** The split keeps each candidate once; runs get their (summary) candidate rows back here. */
export function joinCore(core: EvidenceSnapshot): EvidenceSnapshot {
  const byRun = new Map<string, CandidateRecord[]>();
  for (const c of core.candidates) {
    if (!isObj(c)) continue;
    const list = byRun.get(c.run_id);
    if (list) list.push(c); else byRun.set(c.run_id, [c]);
  }
  return { ...core, runs: core.runs.map((r) => (isObj(r) && !Array.isArray(r.candidates) ? { ...r, candidates: byRun.get(r.run_id) ?? [] } : r) as RunRecord) };
}

export async function loadSnapshot(): Promise<EvidenceSnapshot> {
  const data = await readJson(`/data/${CORE}`);
  const problems = snapshotProblems(data);
  if (problems.length > 0) throw new Error(`The evidence snapshot has the wrong shape: ${problems.join('; ')}.`);
  return joinCore(data as EvidenceSnapshot);
}

let early: Promise<EvidenceSnapshot> | undefined;
/** Start loading the evidence before anything asks for it. */
export function prefetchSnapshot(): void {
  early ??= loadSnapshot();
  early.catch(() => undefined);                                       // whoever takes it shows the error
}
/** The evidence that was started early, once; after that (a retry) it is loaded again. */
export function takeSnapshot(): Promise<EvidenceSnapshot> {
  const started = early ?? loadSnapshot();
  early = undefined;
  return started;
}

const details = new Map<string, Promise<RunRecord>>();

function loadRun(file: string, runId: string): Promise<RunRecord> {
  let pending = details.get(file);
  if (!pending) {
    pending = readJson(`/data/${file}`).then((run) => {
      if (!isObj(run) || run.run_id !== runId) throw new Error(`The record of run ${runId} is not the expected one.`);
      return run as unknown as RunRecord;
    });
    pending.catch(() => details.delete(file));                       // a failed load may be tried again
    details.set(file, pending);
  }
  return pending;
}

export interface RunDetail {
  /** The full record once it is loaded, else the summary record. */
  run: RunRecord | undefined;
  state: 'ready' | 'loading' | 'error';
  error: string;
  retry: () => void;
}

/** The full record of a run. A record that names no detail file is already complete. */
export function useRunDetail(summary: RunRecord | undefined): RunDetail {
  const file = isObj(summary) ? (summary as unknown as { detail_file?: string }).detail_file : undefined;
  const runId = summary?.run_id ?? '';
  const [loaded, setLoaded] = useState<{ file?: string; run?: RunRecord; error?: string }>({});
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!file) return;
    let current = true;
    setLoaded((previous) => (previous.file === file && previous.run ? previous : { file }));
    loadRun(file, runId).then(
      (run) => { if (current) setLoaded({ file, run }); },
      (failure) => { if (current) setLoaded({ file, error: failure instanceof Error ? failure.message : 'The run could not be loaded.' }); });
    return () => { current = false; };
  }, [file, runId, attempt]);
  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  if (!file) return { run: summary, state: 'ready', error: '', retry };
  const mine = loaded.file === file ? loaded : {};
  return { run: mine.run ?? summary, state: mine.run ? 'ready' : mine.error ? 'error' : 'loading', error: mine.error ?? '', retry };
}
