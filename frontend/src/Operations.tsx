import { useEffect, useState, type FormEvent } from 'react';

type Project = { id: string; slug: string };
export type Session = { tenant: string; role: string; subject: string | null };
type Job = { id: string; kind: string; state: string; attempts: number; failure: string | null;
  report: { gates?: Record<string, { status: string }>; not_run_reason?: string } | null };
type Event = { sequence: number; kind: string; subject_id: string | null; recorded_at: string };
export type Release = { id: string; state: string; requested_by: string; binding_sha256: string;
  binding: { project: string; patch_sha256: string; revision: string };
  decision: { decision: string; reasons: string[] };
  approval: { reviewer: string; verdict: string } | null;
  outcome: { outcome?: string; reason?: string } | null };
type Pending = { id: string; action: 'approve' | 'reject' | 'abort' };
/** A page notice. One about a release remembers the release and the state it reported. */
export type Notice = { text: string; release?: { id: string; state: string } };
const releaseActive = (state: string) => ['awaiting_approval', 'queued', 'running'].includes(state);
/** pipeline/releases.py TERMINAL. */
export const TERMINAL_RELEASE_STATES = ['promoted', 'rolled_back', 'aborted', 'rejected', 'unverified'];
const ACTION_NOUN = { approve: 'approval', reject: 'rejection', abort: 'abort request' } as const;

/** Whether an action may be offered, or confirmed, for the release as shown now. Approve and reject need the reviewer
 * role and a subject (the API answers 403 without one). The API checks every rule again. */
export function actionAllowed(action: Pending['action'], release: Release, session?: Session): boolean {
  if (action === 'abort') {
    return (session?.role === 'admin' || session?.role === 'operator') && releaseActive(release.state);
  }
  return session?.role === 'reviewer' && Boolean(session.subject) && release.state === 'awaiting_approval'
    && release.requested_by !== session.subject;
}

/** The notice to show: one about a release goes once that release reaches a terminal state it did not report. */
export function currentNotice(notice: Notice | undefined, releases: Release[]): Notice | undefined {
  const about = notice?.release;
  if (!about) return notice;
  const now = releases.find(release => release.id === about.id);
  return now && now.state !== about.state && TERMINAL_RELEASE_STATES.includes(now.state) ? undefined : notice;
}
// The API recomputes the decision and refuses a release unless V0-V3 all passed; do not offer one that must fail.
const gatesPassed = (job: Job) => ['V0', 'V1', 'V2', 'V3'].every(gate => job.report?.gates?.[gate]?.status === 'pass');

const field = 'min-h-11 w-full rounded border border-line-strong bg-surface px-3 text-sm';
const button = 'min-h-11 rounded border border-line-strong bg-control px-3 text-sm hover:bg-control-hover disabled:opacity-50';
const primary = 'min-h-11 rounded bg-action px-3 text-sm font-medium text-on-action hover:bg-action-hover disabled:opacity-50';

async function request<T>(path: string, token: string, options?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...options,
    headers: { Authorization: `Bearer ${token}`, ...options?.headers },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === 'string' ? body.detail : `Request failed (HTTP ${response.status})`);
  }
  return response.json() as Promise<T>;
}

export function Operations() {
  const [tokenInput, setTokenInput] = useState('');
  const [token, setToken] = useState('');
  const [session, setSession] = useState<Session>();
  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedProject, setSelectedProject] = useState('');
  const [slug, setSlug] = useState('');
  const [digest, setDigest] = useState('');
  const [job, setJob] = useState<Job>();
  const [jobProject, setJobProject] = useState('');   // O4: the project the shown job was queued for
  const [events, setEvents] = useState<Event[]>([]);
  const [connection, setConnection] = useState('Connecting');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState<Notice>();
  const [releases, setReleases] = useState<Release[]>([]);
  const [confirming, setConfirming] = useState<Pending>();
  const canRun = session?.role === 'admin' || session?.role === 'operator';
  const shownNotice = currentNotice(notice, releases);

  async function action(run: () => Promise<void>) {
    setPending(true);
    setError('');
    setNotice(undefined);
    try {
      await run();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Request failed');
    } finally {
      setPending(false);
    }
  }

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const credential = tokenInput.trim();
    await action(async () => {
      const account = await request<Session>('/v1/session', credential);
      const available = await request<Project[]>('/v1/projects', credential);
      setToken(credential);
      setTokenInput('');
      setSession(account);
      setProjects(available);
      setSelectedProject(available[0]?.slug ?? '');
      setReleases(await request<Release[]>('/v1/releases', credential));
    });
  }

  async function decideRelease(target: Pending, release: Release) {
    await action(async () => {
      const path = `/v1/releases/${target.id}/${target.action}`;
      const options: RequestInit = target.action === 'abort' ? { method: 'POST' } : {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ binding_sha256_seen: release.binding_sha256 }),
      };
      const after = await request<Partial<Release> | null>(path, token, options);
      const done = target.action === 'approve' ? 'Release approved'
        : target.action === 'reject' ? 'Release rejected' : 'Abort requested';
      setConfirming(undefined);
      setNotice({ text: done, release: { id: release.id, state: after?.state ?? release.state } });
      try {
        setReleases(await request<Release[]>('/v1/releases', token));
      } catch {
        setError(`${done}, but the release list could not be refreshed`);
      }
    });
  }

  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    let cursor = 0;
    let timer: ReturnType<typeof setTimeout>;
    async function receive() {
      try {
        const response = await fetch('/v1/events?once=true', {
          headers: { Authorization: `Bearer ${token}`, 'Last-Event-ID': String(cursor) },
          signal: controller.signal,
        });
        if (!response.ok) throw new Error('Event stream unavailable');
        const records = (await response.text()).split('\n').filter(line => line.startsWith('data: '));
        const received = records.map(line => JSON.parse(line.slice(6)) as Event);
        if (controller.signal.aborted) return;
        if (received.length) {
          cursor = received[received.length - 1].sequence;
          setEvents(previous => [...previous, ...received].slice(-30));
        }
        setConnection('Connected');
      } catch {
        if (!controller.signal.aborted) setConnection('Disconnected. Retrying');
      }
      if (!controller.signal.aborted) timer = setTimeout(receive, 2000);
    }
    void receive();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [token]);

  const jobId = job?.id;
  useEffect(() => {
    if (!token || !jobId || !events.some(event => event.subject_id === jobId)) return;
    const controller = new AbortController();
    void request<Job>(`/v1/jobs/${jobId}`, token, { signal: controller.signal })
      .then(value => { if (!controller.signal.aborted) setJob(value); })
      .catch(() => { if (!controller.signal.aborted) setError('Could not refresh validation status'); });
    return () => controller.abort();
  }, [events, jobId, token]);

  const releaseEvent = events.filter(event => event.kind.startsWith('release.') || event.kind.startsWith('approval.'))
    .reduce((latest, event) => Math.max(latest, event.sequence), 0);
  useEffect(() => {
    if (!token || releaseEvent === 0) return;
    const controller = new AbortController();
    void request<Release[]>('/v1/releases', token, { signal: controller.signal })
      .then(value => { if (!controller.signal.aborted) setReleases(value); })
      .catch(() => { if (!controller.signal.aborted) setError('Could not refresh release status'); });
    return () => controller.abort();
  }, [releaseEvent, token]);

  return (
    <main className="mx-auto min-h-dvh max-w-5xl bg-page px-4 py-10 text-text sm:px-8">
      <header className="mb-8 flex flex-wrap items-center justify-between gap-3 border-b border-line pb-4">
        <h1 className="text-[28px] font-semibold">Validation Operations</h1>
        <a href="/console" className="min-h-11 py-2 text-sm underline">Research console</a>
      </header>
      {error && <p role="alert" className="mb-4 text-sm text-danger-ink">{error}</p>}
      {shownNotice && <p role="status" className="mb-4 text-sm">{shownNotice.text}</p>}
      {!session ? (
        <form className="grid max-w-sm gap-3" onSubmit={signIn}>
          <label className="text-sm font-medium" htmlFor="operator-token">Operator token</label>
          <input id="operator-token" className={field} type="password" autoComplete="off" required
            value={tokenInput} onChange={event => setTokenInput(event.target.value)} />
          <button type="submit" className={primary} disabled={pending}>{pending ? 'Signing in' : 'Sign in'}</button>
        </form>
      ) : (
        <div className="space-y-10">
          <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
            <span>{session.role} · <span role="status">{connection}</span></span>
            <button className={button} disabled={pending} onClick={() => {
              setToken(''); setSession(undefined); setEvents([]); setJob(undefined); setJobProject(''); setReleases([]);
              setConfirming(undefined);
              setError(''); setNotice(undefined); setDigest(''); setConnection('Connecting');
            }}>Sign out</button>
          </div>
          <section aria-labelledby="projects-heading">
            <h2 id="projects-heading" className="mb-3 text-xl font-semibold">Projects</h2>
            {projects.length === 0 ? <p className="text-sm text-text-2">No registered projects.</p> : (
              <ul className="divide-y divide-line border-y border-line">
                {projects.map(project => <li className="break-all py-3 text-sm" key={project.id}>{project.slug}</li>)}
              </ul>
            )}
            {session.role === 'admin' && (
              <form className="mt-4 grid max-w-lg gap-3" onSubmit={event => {
                event.preventDefault();
                void action(async () => {
                  await request(`/v1/projects/${encodeURIComponent(slug)}`, token, { method: 'POST' });
                  const available = await request<Project[]>('/v1/projects', token);
                  setProjects(available);
                  setSelectedProject(slug);
                  setSlug('');
                  setNotice({ text: 'Project registered' });
                });
              }}>
                <label htmlFor="project-slug" className="text-sm">Approved project slug</label>
                <input id="project-slug" className={field} required pattern="[a-z][a-z0-9\-]{2,39}"
                  value={slug} onChange={event => setSlug(event.target.value)} />
                <button type="submit" className={button} disabled={pending}>Register project</button>
              </form>
            )}
          </section>
          <section aria-labelledby="validation-heading">
            <h2 id="validation-heading" className="mb-3 text-xl font-semibold">Validation</h2>
            {!canRun && <p className="text-sm text-text-2">Operators and administrators queue validations.</p>}
            {canRun && projects.length > 0 && (
              <form className="grid max-w-lg gap-3" onSubmit={event => {
                event.preventDefault();
                void action(async () => {
                  const project = selectedProject;
                  const receipt = await request<{ id: string }>('/v1/jobs', token, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID() },
                    body: JSON.stringify({ project, patch_sha256: digest.trim() }),
                  });
                  setJob(await request<Job>(`/v1/jobs/${receipt.id}`, token));
                  setJobProject(project);
                  setNotice({ text: 'Validation queued' });
                });
              }}>
                <label className="text-sm" htmlFor="target-select">Project</label>
                <select id="target-select" className={field} value={selectedProject}
                  onChange={event => setSelectedProject(event.target.value)}>
                  {projects.map(project => <option key={project.id} value={project.slug}>{project.slug}</option>)}
                </select>
                <label className="text-sm" htmlFor="patch-digest">Staged patch SHA-256</label>
                <input id="patch-digest" className={field} value={digest} onChange={event => setDigest(event.target.value)}
                  required pattern="[a-f0-9]{64}" />
                <button type="submit" className={primary} disabled={pending}>Queue validation</button>
              </form>
            )}
            {job && (
              <div className="mt-5 space-y-3 border-t border-line pt-4 text-sm">
                <p role="status">{job.state} · {job.attempts} attempts{job.failure && ` · ${job.failure}`}</p>
                <p className="break-all font-mono text-xs">{job.id}</p>
                <ul className="space-y-1">
                  {Object.entries(job.report?.gates ?? {}).map(([name, gate]) => (
                    <li key={name}>{name} · {gate.status}</li>
                  ))}
                </ul>
                {job.report?.not_run_reason && <p>{job.report.not_run_reason}</p>}
                {canRun && job.state === 'queued' && (
                  <button className={button} disabled={pending} onClick={() => void action(async () => {
                    await request(`/v1/jobs/${job.id}/cancel`, token, { method: 'POST' });
                    setJob(await request<Job>(`/v1/jobs/${job.id}`, token));
                  })}>Cancel validation</button>
                )}
                {canRun && job.state === 'succeeded' && gatesPassed(job) && (
                  <button className={button} disabled={pending} onClick={() => void action(async () => {
                    const receipt = await request<{ id: string; state: string }>('/v1/releases', token, {
                      method: 'POST',
                      headers: { 'Content-Type': 'application/json', 'Idempotency-Key': `release-${job.id}` },
                      body: JSON.stringify({ project: jobProject, validation_job_id: job.id }),
                    });
                    setNotice({ text: 'Release requested', release: { id: receipt.id, state: receipt.state } });
                    setReleases(await request<Release[]>('/v1/releases', token));
                  })}>Request release</button>
                )}
              </div>
            )}
          </section>
          <section aria-labelledby="releases-heading">
            <h2 id="releases-heading" className="mb-3 text-xl font-semibold">Releases</h2>
            {session.role === 'reviewer' && !session.subject && (
              <p className="mb-3 text-sm text-text-2">This credential has no subject, so it cannot approve or reject.</p>
            )}
            {releases.length === 0 ? <p className="text-sm text-text-2">No releases.</p> : (
              <ul className="divide-y divide-line border-y border-line">
                {releases.map(release => (
                  <li key={release.id} className="space-y-2 py-4 text-sm">
                    <p><span className="font-medium">{release.binding.project}</span> · <span>{release.state}</span>
                      {' · '}{release.decision.decision}</p>
                    <p className="break-all font-mono text-xs">{release.id}</p>
                    <p className="text-text-2">Requested by {release.requested_by}
                      {release.approval && ` · ${release.approval.verdict} by ${release.approval.reviewer}`}</p>
                    {release.state === 'awaiting_approval' && (
                      <ul className="list-disc pl-5 text-text-2">
                        {release.decision.reasons.map(reason => <li key={reason}>{reason}</li>)}
                      </ul>
                    )}
                    {release.outcome?.reason && <p>{release.outcome.reason}</p>}
                    {!pending && confirming?.id === release.id && !actionAllowed(confirming.action, release, session) && (
                      <p className="text-text-2">Release is now {release.state}; the {ACTION_NOUN[confirming.action]} was not sent.</p>
                    )}
                    {confirming?.id === release.id && actionAllowed(confirming.action, release, session) ? (
                      <div role="group" aria-label="Confirm release action" className="space-y-2 border-y border-line py-3">
                        <p>{confirming.action === 'abort' ? 'Abort this release? A rollback in progress is never interrupted.'
                          : `${confirming.action === 'approve' ? 'Approve' : 'Reject'} patch ${release.binding.patch_sha256.slice(0, 12)} at revision ${release.binding.revision.slice(0, 12)}?`}</p>
                        <p className="break-all font-mono text-xs">Binding {release.binding_sha256}</p>
                        <div className="flex flex-wrap gap-2">
                          <button className={primary} disabled={pending}
                            onClick={() => void decideRelease(confirming, release)}>
                            Confirm {confirming.action}</button>
                          <button className={button} disabled={pending} onClick={() => setConfirming(undefined)}>
                            Cancel</button>
                        </div>
                      </div>
                    ) : (
                      <div className="flex flex-wrap gap-2">
                        {actionAllowed('approve', release, session) && (
                          <>
                            <button className={button} disabled={pending}
                              onClick={() => setConfirming({ id: release.id, action: 'approve' })}>Approve</button>
                            <button className={button} disabled={pending}
                              onClick={() => setConfirming({ id: release.id, action: 'reject' })}>Reject</button>
                          </>
                        )}
                        {actionAllowed('abort', release, session) && (
                          <button className={button} disabled={pending}
                            onClick={() => setConfirming({ id: release.id, action: 'abort' })}>Abort</button>
                        )}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>
          <section aria-labelledby="events-heading">
            <h2 id="events-heading" className="mb-3 text-xl font-semibold">Recent events</h2>
            {events.length === 0 ? <p className="text-sm text-text-2">No events received.</p> : (
              <ol className="divide-y divide-line border-y border-line">
                {[...events].reverse().map(event => (
                  <li key={event.sequence} className="flex flex-wrap items-baseline justify-between gap-x-4 py-3 text-sm">
                    <span>{event.kind}</span>
                    <time dateTime={event.recorded_at} className="tabular-nums text-text-2">
                      {new Date(event.recorded_at).toLocaleString()}
                    </time>
                  </li>
                ))}
              </ol>
            )}
          </section>
        </div>
      )}
    </main>
  );
}
