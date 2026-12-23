// The operations console: the session, the frame around its views, and the notice of the last action.
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Activity, Boxes, CircleAlert, FileDiff, History, LayoutDashboard, ListChecks, LogOut, Radio, Rocket, ShieldCheck, type LucideIcon } from 'lucide-react';
import { SiteHeader } from './components/layout/SiteHeader';
import { ErrorBoundary } from './components/common/ErrorBoundary';
import { LoadError, PageLoading } from './components/common/PageStates';
import { takesFocus } from './lib/focus';
import { linkTo, useLocation } from './lib/router';
import { OPERATIONS_LABEL, matchRoute, operationsPath, type OperationsView } from './lib/routes';
import { api, ApiError, OperationsContext, setCsrf, setSessionEnd, useEventStream, type Connection } from './pages/Operations/client';
import { AgentAnchor, CAST, QUIET, type AgentCue } from './components/agent';
import { LiveProvider } from './pages/Operations/live';
import { ActionError, field, link, primary, Saved, useAction } from './pages/Operations/parts';
import { currentNotice, type Notice, type Release, type Session } from './pages/Operations/model';
import { AuditView, EventsView, IncidentsView, ProjectsView, StatusView } from './pages/Operations/Workspace';
import { JobsView, JobView, PatchesView, PatchView } from './pages/Operations/Work';
import { ApprovalsView, ReleasesView, ReleaseView } from './pages/Operations/Releases';

export { TERMINAL_RELEASE_STATES, actionAllowed, currentNotice, type Notice, type Release, type Session } from './pages/Operations/model';

const VIEWS: Array<{ view: OperationsView; Icon: LucideIcon }> = [
  { view: 'overview', Icon: LayoutDashboard }, { view: 'approvals', Icon: ShieldCheck }, { view: 'jobs', Icon: ListChecks },
  { view: 'patches', Icon: FileDiff }, { view: 'releases', Icon: Rocket }, { view: 'incidents', Icon: CircleAlert },
  { view: 'projects', Icon: Boxes }, { view: 'events', Icon: Radio }, { view: 'audit', Icon: History },
];
const OUTSIDE = [{ label: 'Research Console', href: '/console' }, { label: 'Project Home', href: '/' }];

/** Signed out the figure shows nothing of the platform: it rests, and only listens while a person types a token. */
export const SIGNED_OUT: AgentCue = { ...QUIET, label: 'No live work is shown until you sign in' };
export const LISTENING: AgentCue = { ...QUIET, state: 'listening', label: 'Waiting for your credential' };
export const signInCue = (focused: boolean, typed: boolean): AgentCue => (focused || typed ? LISTENING : SIGNED_OUT);

export const SignIn: React.FC<{ ended?: boolean; onSignedIn: (session: Session) => void }> = ({ ended, onSignedIn }) => {
  const [token, setToken] = useState('');
  const [focused, setFocused] = useState(false);
  const { pending, error, run } = useAction();
  // Nothing is checked here: the platform alone says whether the token is valid.
  const shown = signInCue(focused, token.length > 0);
  return (
    <main id="content" ref={takesFocus} tabIndex={-1}
      className="mx-auto flex w-full max-w-5xl flex-1 flex-col items-center justify-center gap-6 px-4 py-10 outline-none sm:py-16 lg:flex-row lg:gap-16">
      <div className="flex w-full max-w-[16rem] flex-col gap-3 lg:max-w-sm">
        <AgentAnchor person={CAST.operations} cue={shown} caption={false} priority={1} className="relative h-40 w-full sm:h-56 lg:h-[340px]" />
        {/* The figure's caption. Signed out the page knows nothing of the platform, so it claims nothing about it. */}
        <p data-agent-source={shown.source} className="flex flex-col items-center gap-1 text-center">
          <span className="flex items-center gap-2 font-mono text-[11px] uppercase tracking-[0.14em] text-text-3">
            <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-text-3" />{shown === LISTENING ? 'Listening' : 'Signed out'}
          </span>
          <span className="text-sm text-text-2">{shown.label}</span>
        </p>
      </div>
      <div className="w-full max-w-md">
        <p className="eyebrow mb-3">Operations · sign in</p>
        <h1 className="text-[30px] font-semibold leading-tight tracking-tight">Operations Console</h1>
        <p className="mb-8 mt-3 text-sm leading-relaxed text-text-2">Submit patches, follow their validation, and decide on releases. Your administrator gives you a token.</p>
        {ended && <p role="status" className="mb-4 rounded-lg border border-warning-line bg-warning-tint px-4 py-3 text-sm">Your session has ended. Sign in again to continue on this page.</p>}
        <form className="panel flex flex-col gap-3 p-5 sm:p-6" onSubmit={(event) => {
          event.preventDefault();
          void run(async () => {
            const session = await api<Session>('/v1/session', { method: 'POST', body: { token: token.trim() } });
            setToken('');
            onSignedIn(session);
          });
        }}>
          <label className="text-sm font-medium" htmlFor="operator-token">Operator token</label>
          <input id="operator-token" className={`${field} font-mono`} type="password" autoComplete="current-password" required value={token}
            onChange={(event) => setToken(event.target.value)} onFocus={() => setFocused(true)} onBlur={() => setFocused(false)} />
          <ActionError error={error} />
          <button type="submit" className={`${primary} mt-1`} disabled={pending}>{pending ? 'Signing in' : 'Sign in'}</button>
        </form>
        <p className="mt-4 text-xs leading-relaxed text-text-3">
          The platform checks the token. This page keeps it in no browser storage; your session lives in a cookie that scripts cannot read.
        </p>
      </div>
    </main>
  );
};

type State =
  | { kind: 'checking' }
  | { kind: 'signed-out'; ended: boolean }
  | { kind: 'unavailable'; error: ApiError }
  | { kind: 'signed-in'; session: Session };

export const Operations: React.FC = () => {
  const [state, setState] = useState<State>({ kind: 'checking' });
  const [attempt, setAttempt] = useState(0);
  const enter = useCallback((session: Session) => { setCsrf(session.csrf_token ?? ''); setState({ kind: 'signed-in', session }); }, []);
  const leave = useCallback((ended: boolean) => { setCsrf(''); setState({ kind: 'signed-out', ended }); }, []);

  // The browser keeps the session in a cookie this page cannot read, so a reload asks the server who is signed in.
  useEffect(() => {
    const controller = new AbortController();
    setSessionEnd(() => leave(true));
    setState({ kind: 'checking' });
    api<Session>('/v1/session', { signal: controller.signal }).then(enter, (failure) => {
      if (controller.signal.aborted) return;
      if (failure instanceof ApiError && failure.status === 401) leave(false);
      else setState({ kind: 'unavailable', error: failure instanceof ApiError ? failure : new ApiError(0, 'The session could not be checked.') });
    });
    return () => { controller.abort(); setSessionEnd(() => {}); };
  }, [attempt, enter, leave]);

  if (state.kind === 'signed-in') return <Console session={state.session} onSignedOut={() => leave(false)} />;
  return (
    <div className="flex min-h-[100dvh] flex-col text-text">
      <SiteHeader area="Operations Console" menu={OUTSIDE} menuHidden="" />
      {state.kind === 'checking' ? <main id="content" ref={takesFocus} tabIndex={-1} className="outline-none"><PageLoading what="Checking your session" /></main>
        : state.kind === 'signed-out' ? <SignIn ended={state.ended} onSignedIn={enter} /> : (
          <main id="content" ref={takesFocus} tabIndex={-1} className="outline-none">
            <LoadError page title={state.error.code === 'no_platform' ? 'No platform is connected' : 'The platform is not available'} message={state.error.message} onRetry={() => setAttempt((n) => n + 1)}>
              <p className="text-text-2">The recorded experiments do not need it: open the <a {...linkTo('/console')} className={link}>Research Console</a>.</p>
            </LoadError>
          </main>
        )}
    </div>
  );
};

const CONNECTION: Record<Connection, { text: string; dot: string; tone?: string }> = {
  live: { text: 'Live', dot: 'bg-success', tone: 'success' }, connecting: { text: 'Connecting', dot: 'bg-text-3' },
  reconnecting: { text: 'Reconnecting', dot: 'bg-warning', tone: 'warning' },
};

const View: React.FC<{ view: OperationsView; id: string | null }> = ({ view, id }) => {
  switch (view) {
    case 'overview': return <StatusView />;
    case 'approvals': return <ApprovalsView />;
    case 'jobs': return id ? <JobView key={id} id={id} /> : <JobsView />;
    case 'patches': return id ? <PatchView key={id} sha256={id} /> : <PatchesView />;
    case 'releases': return id ? <ReleaseView key={id} id={id} /> : <ReleasesView />;
    case 'incidents': return <IncidentsView />;
    case 'projects': return <ProjectsView />;
    case 'events': return <EventsView />;
    case 'audit': return <AuditView />;
  }
};

const Console: React.FC<{ session: Session; onSignedOut: () => void }> = ({ session, onSignedOut }) => {
  const { path } = useLocation();
  const route = matchRoute(path);
  const view = route.page === 'operations' ? route.view : 'overview';
  const id = route.page === 'operations' ? route.id : null;
  const stream = useEventStream(true);
  const [posted, setPosted] = useState<{ notice: Notice; path: string }>();
  const notify = useCallback((notice: Notice, on = window.location.pathname) => setPosted({ notice, path: on }), []);
  const context = useMemo(() => ({ ...stream, session, notify }), [stream, session, notify]);
  const { pending, error, run } = useAction();

  // A notice belongs to the page it was made for, and goes when the release it speaks of has ended.
  const about = posted?.notice.release;
  const moved = about && stream.events.find((event) => event.kind === 'release.state_changed' && event.subject_id === about.id);
  const notice = posted?.path === path
    ? currentNotice(posted.notice, moved ? [{ id: about!.id, state: String(moved.body?.to) } as Release] : []) : undefined;

  const signOut = () => void run(async () => {
    await api('/v1/session', { method: 'DELETE' });
    onSignedOut();
  });
  const status = CONNECTION[stream.connection];
  return (
    <OperationsContext.Provider value={context}>
      <LiveProvider>
      <div className="flex min-h-[100dvh] flex-col text-text">
        <SiteHeader area="Operations Console" menuHidden="lg:hidden"
          menu={[...VIEWS.map((item) => ({ label: OPERATIONS_LABEL[item.view], href: operationsPath(item.view), current: item.view === view })), ...OUTSIDE]}
          controls={(
            <>
              <span role="status" data-tone={status.tone} className="chip" title="Connection to the event stream">
                <span aria-hidden="true" className={`h-1.5 w-1.5 rounded-full ${status.dot}`} />{status.text}
              </span>
              <span className="hidden border-l border-line pl-3 font-mono text-[12px] text-text-2 md:inline">{session.subject ?? 'no name'}, {session.role}</span>
              <button type="button" onClick={signOut} disabled={pending} aria-label="Sign out" title="Sign out"
                className="flex h-11 items-center gap-2 rounded px-3 font-medium text-text-2 hover:bg-surface-2 hover:text-text">
                <LogOut size={16} aria-hidden="true" /><span className="hidden sm:inline">Sign out</span>
              </button>
            </>
          )} />
        <div className="flex flex-1">
          <nav aria-label="Operations" className="sticky top-14 hidden h-[calc(100dvh-56px)] w-56 flex-shrink-0 flex-col justify-between overflow-y-auto border-r border-line bg-page p-3 text-sm lg:flex">
            <div>
              <p className="eyebrow px-3 pb-3 pt-2">Workspace <span className="normal-case tracking-normal text-text-2">{session.tenant}</span></p>
              <ul role="list" className="flex flex-col gap-0.5">
                {VIEWS.map(({ view: to, Icon }) => (
                  <li key={to}>
                    <a {...linkTo(operationsPath(to))} aria-current={to === view ? 'page' : undefined}
                      className={`relative flex min-h-10 items-center gap-3 rounded-lg px-3 transition-colors ${to === view
                        ? 'bg-selected font-medium text-text before:absolute before:inset-y-2 before:left-0 before:w-px before:bg-text'
                        : 'text-text-2 hover:bg-surface-2 hover:text-text'}`}>
                      <Icon size={16} strokeWidth={1.75} aria-hidden="true" />{OPERATIONS_LABEL[to]}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
            <a {...linkTo('/console')} className="flex min-h-10 items-center gap-3 rounded-lg border-t border-line px-3 pt-px text-text-2 transition-colors hover:bg-surface-2 hover:text-text">
              <Activity size={16} strokeWidth={1.75} aria-hidden="true" />Research Console
            </a>
          </nav>
          <main id="content" ref={takesFocus} tabIndex={-1} className="min-w-0 flex-1 outline-none">
            <div className="mx-auto w-full max-w-7xl px-4 py-6 sm:px-8 sm:py-8">
              {error && <div className="mb-4"><ActionError error={error} /></div>}
              <Saved>{notice?.text}</Saved>
              <ErrorBoundary label="This page" resetKey={path}><View view={view} id={id} /></ErrorBoundary>
            </div>
          </main>
        </div>
      </div>
      </LiveProvider>
    </OperationsContext.Provider>
  );
};
