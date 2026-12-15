import { useEffect, useState, type FormEvent } from 'react';

type Project = { id: string; slug: string };
type Session = { tenant: string; role: string };
type Job = { id: string; kind: string; state: string; attempts: number; failure: string | null;
  report: { gates?: Record<string, { status: string }> } | null };
type Event = { sequence: number; kind: string; subject_id: string | null; recorded_at: string };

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
  const [events, setEvents] = useState<Event[]>([]);
  const [connection, setConnection] = useState('Connecting');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const canRun = session?.role === 'admin' || session?.role === 'operator';

  async function action(run: () => Promise<void>) {
    setPending(true);
    setError('');
    setNotice('');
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

  return (
    <main className="mx-auto min-h-dvh max-w-5xl bg-page px-4 py-10 text-text sm:px-8">
      <header className="mb-8 flex flex-wrap items-center justify-between gap-3 border-b border-line pb-4">
        <h1 className="text-[28px] font-semibold">Validation Operations</h1>
        <a href="/console" className="min-h-11 py-2 text-sm underline">Research console</a>
      </header>
      {error && <p role="alert" className="mb-4 text-sm text-danger-ink">{error}</p>}
      {notice && <p role="status" className="mb-4 text-sm">{notice}</p>}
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
              setToken(''); setSession(undefined); setEvents([]); setJob(undefined);
              setError(''); setNotice(''); setDigest(''); setConnection('Connecting');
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
                  setNotice('Project registered');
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
            {canRun && projects.length > 0 && (
              <form className="grid max-w-lg gap-3" onSubmit={event => {
                event.preventDefault();
                void action(async () => {
                  const receipt = await request<{ id: string }>('/v1/jobs', token, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID() },
                    body: JSON.stringify({ project: selectedProject, patch_sha256: digest.trim() }),
                  });
                  setJob(await request<Job>(`/v1/jobs/${receipt.id}`, token));
                  setNotice('Validation queued');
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
                {canRun && job.state === 'queued' && (
                  <button className={button} disabled={pending} onClick={() => void action(async () => {
                    await request(`/v1/jobs/${job.id}/cancel`, token, { method: 'POST' });
                    setJob(await request<Job>(`/v1/jobs/${job.id}`, token));
                  })}>Cancel validation</button>
                )}
              </div>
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
