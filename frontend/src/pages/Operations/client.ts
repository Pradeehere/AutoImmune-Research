import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import type { EventPage, Notice, PlatformEvent, Session } from './model';

export class ApiError extends Error {
  constructor(public status: number, message: string, public code = 'error', public problems: string[] = [], public requestId = '') {
    super(message);
  }
}

let csrf = '';
let onSessionEnd: () => void = () => {};
export const setCsrf = (token: string) => { csrf = token; };
export const setSessionEnd = (handler: () => void) => { onSessionEnd = handler; };

interface Options { method?: string; body?: unknown; signal?: AbortSignal; headers?: Record<string, string>; background?: boolean }

/**
 * One request with the session cookie. The credential itself is never kept in the page or in browser storage.
 * background: the page asks by itself, nobody clicked. The API then doesn't count it as use, so a forgotten tab signs out.
 */
export async function api<T>(path: string, { method = 'GET', body, signal, headers, background }: Options = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method, signal, credentials: 'same-origin', cache: 'no-store',
      body: body === undefined ? undefined : JSON.stringify(body),
      headers: {
        ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
        ...(method === 'GET' ? {} : { 'X-CSRF-Token': csrf }), ...(background ? { 'X-AutoImmune-Background': '1' } : {}), ...headers,
      },
    });
  } catch (failure) {
    if (signal?.aborted) throw failure;
    throw new ApiError(0, 'The platform could not be reached. Check the connection and that its services are running.', 'unreachable');
  }
  if (response.status === 204) return undefined as T;
  const json = (response.headers.get('content-type') ?? '').includes('json');
  const data = json ? await response.json().catch(() => null) : null;
  if (response.ok && json) return data as T;
  // A static host answers unknown addresses with its own page: there is no platform behind this site.
  if (response.ok || (!json && response.status === 404)) {
    throw new ApiError(0, 'No platform service answers at this address. This copy of the site may only hold the research console.', 'no_platform');
  }
  if (response.status === 401 && path !== '/v1/session') onSessionEnd();
  const detail = typeof data?.detail === 'string' ? data.detail
    : response.status >= 500 ? 'The platform service is not running or is restarting.' : `Request failed (HTTP ${response.status})`;
  throw new ApiError(response.status, detail, data?.code, Array.isArray(data?.problems) ? data.problems.map(String) : [], data?.request_id ?? '');
}

export type Connection = 'connecting' | 'live' | 'reconnecting';
interface EventState {
  /** Newest first, without repeats. */
  events: PlatformEvent[];
  connection: Connection;
  /** The newest event number of an area ("job", "release", ...) received since the page opened. */
  latest: Record<string, number>;
}
interface Operations extends EventState {
  session: Session;
  /** Says what an action did, on the page it was made on or the one it leads to. */
  notify: (notice: Notice, path?: string) => void;
}
export const OperationsContext = createContext<Operations | null>(null);
export function useOperations() {
  const state = useContext(OperationsContext);
  if (!state) throw new Error('useOperations needs a signed-in session');
  return state;
}
export const isWriter = (session: Session) => session.role === 'admin' || session.role === 'operator';

export interface Resource<T> { data?: T; error?: ApiError; loading: boolean; reload: () => void }

/**
 * GET with reload on request, whenever an event of one of the areas arrives, and every `pollMs` while the page is visible.
 * Old data stays visible while reloading.
 */
export function useResource<T>(path: string | null, areas: string[] = [], pollMs = 0): Resource<T> {
  const { latest } = useOperations();
  const [state, setState] = useState<{ path: string | null; data?: T; error?: ApiError; loading: boolean }>({ path: null, loading: true });
  const [attempt, setAttempt] = useState(0);
  const version = Math.max(0, ...areas.map((area) => latest[area] ?? 0));
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!pollMs) return;
    const timer = setInterval(() => { if (document.visibilityState === 'visible') setTick((n) => n + 1); }, pollMs);
    return () => clearInterval(timer);
  }, [pollMs]);
  const shown = useRef<{ path: string | null; attempt: number }>({ path: null, attempt: 0 });
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    const fresh = shown.current.path !== path;
    const background = !fresh && shown.current.attempt === attempt;    // an event or the clock, not a person
    shown.current = { path, attempt };
    setState((old) => (old.path === path ? { ...old, loading: true } : { path, loading: true }));
    // Events come in bursts: a reload caused by one waits a moment and covers the rest.
    const timer = setTimeout(() => {
      api<T>(path, { signal: controller.signal, background }).then(
        (data) => { if (!controller.signal.aborted) setState({ path, data, loading: false }); },
        (failure) => { if (!controller.signal.aborted) setState((old) => ({ ...old, error: failure as ApiError, loading: false })); });
    }, fresh ? 0 : 300);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [path, attempt, version, tick]);
  const reload = useCallback(() => setAttempt((n) => n + 1), []);
  return state.path === path ? { data: state.data, error: state.error, loading: state.loading, reload } : { loading: true, reload };
}

const KEEP = 200;

/** Adds events to a newest-first list; a repeated number is dropped. Live ones also mark their area as changed. */
export function mergeEvents(old: EventState, incoming: PlatformEvent[], live: boolean): EventState {
  const known = new Set(old.events.map((e) => e.sequence));
  const added = incoming.filter((e) => !known.has(e.sequence));
  if (added.length === 0) return old;
  const latest = { ...old.latest };
  if (live) {
    for (const e of added) {
      const kind = e.kind.split('.')[0];
      const area = kind === 'approval' ? 'release' : kind;
      latest[area] = Math.max(latest[area] ?? 0, e.sequence);
    }
  }
  return { ...old, latest, events: [...added, ...old.events].sort((x, y) => y.sequence - x.sequence).slice(0, KEEP) };
}

/** The complete messages of a server-sent event buffer, and what is left of an incomplete one. */
export function readMessages(buffer: string): { events: PlatformEvent[]; rest: string } {
  const messages = buffer.split('\n\n');
  const rest = messages.pop() ?? '';
  return { rest, events: messages.flatMap((message) => message.split('\n').filter((line) => line.startsWith('data: '))
    .map((line) => JSON.parse(line.slice(6)) as PlatformEvent)) };
}

/**
 * The newest events first, then a stream that continues exactly after them and resumes from its last event.
 * A hidden tab holds no stream: over HTTP/1.1 a browser keeps at most six connections to one address, so the streams of
 * six tabs would leave none for a request. Returns what ends it.
 */
export function followEvents(update: (change: (old: EventState) => EventState) => void): () => void {
  const controller = new AbortController();
  const { signal } = controller;
  let stream = new AbortController();
  let cursor: number | null = null;
  let failures = 0;
  let wake = () => {};
  const pause = (ms?: number) => new Promise<void>((done) => {
    const timer = ms === undefined ? undefined : setTimeout(done, ms);
    wake = () => { clearTimeout(timer); done(); };
  });
  const hidden = () => document.visibilityState === 'hidden';
  const online = () => wake();
  const shownOrHidden = () => { if (hidden()) stream.abort(); else wake(); };
  window.addEventListener('online', online);
  document.addEventListener('visibilitychange', shownOrHidden);
  signal.addEventListener('abort', () => { stream.abort(); wake(); });
  async function follow() {
    const response = await fetch('/v1/events', { signal: stream.signal, credentials: 'same-origin', headers: { 'Last-Event-ID': String(cursor) } });
    if (response.status === 401) onSessionEnd();
    if (!response.ok || !response.body) throw new Error('stream unavailable');
    update((old) => ({ ...old, connection: 'live' }));
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = '';
    for (;;) {
      const { value, done } = await reader.read();
      if (done) return;                              // the server ends every stream after a while; the next one resumes
      failures = 0;
      const { events, rest } = readMessages(buffer + value);
      buffer = rest;
      if (events.length > 0) {
        cursor = events[events.length - 1].sequence;
        update((old) => mergeEvents(old, events, true));
      }
    }
  }
  void (async () => {
    while (!signal.aborted) {
      let closed = () => false;
      try {
        if (cursor === null) {                       // in a hidden tab too: what comes after this is new to the lists the page has loaded
          const page = await api<EventPage>('/v1/events/history?limit=50', { signal, background: true });
          update((old) => mergeEvents(old, page.items, false));
          cursor = page.head;
        }
        if (hidden()) {
          update((old) => ({ ...old, connection: 'connecting' }));
          while (hidden() && !signal.aborted) await pause();
        }
        if (signal.aborted) return;
        stream = new AbortController();
        closed = () => stream.signal.aborted;
        const started = Date.now();
        await follow();
        if (Date.now() - started > 2000) continue;   // a stream that ends at once is treated like a failed one
      } catch { /* reconnect below */ }
      if (closed()) continue;                        // closed here because the tab was hidden: nothing was lost
      if (signal.aborted) return;
      failures += 1;
      update((old) => ({ ...old, connection: 'reconnecting' }));
      await pause(Math.min(15_000, 500 * 2 ** failures));
    }
  })();
  return () => {
    controller.abort();
    window.removeEventListener('online', online);
    document.removeEventListener('visibilitychange', shownOrHidden);
  };
}

export function useEventStream(active: boolean): EventState {
  const [state, setState] = useState<EventState>({ events: [], connection: 'connecting', latest: {} });
  useEffect(() => {
    if (!active) return;
    setState({ events: [], connection: 'connecting', latest: {} });
    return followEvents(setState);
  }, [active]);
  return state;
}
