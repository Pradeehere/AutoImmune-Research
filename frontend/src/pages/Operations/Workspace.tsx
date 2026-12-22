// The workspace-wide views: overview, projects, incidents, live events and audit history.
import React, { useState } from 'react';
import { linkTo, useQuery } from '../../lib/router';
import { operationsPath } from '../../lib/routes';
import { api, isWriter, useOperations, useResource, type Resource } from './client';
import { useActiveJobLists, useReleaseList } from './live';
import { Filter, Hash, JobRow, listPath, Pager, ProjectFilter, ReleaseRow, Row, Rows } from './lists';
import { ActionError, button, Confirm, DOT, Empty, EventList, field, link, Loaded, PageHead, Section, Tag, Time, useAction, useConfirm, type Tone } from './parts';
import type { EventPage, Incident, Job, Page, PlatformStatus, Project } from './model';

const REFRESH_MS = 20_000;

const INK: Record<Tone, string> = { success: 'text-success-ink', danger: 'text-danger-ink', warning: 'text-warning-ink', info: 'text-info-ink' };
/** One count of the workspace, linking to the list it counts. It takes the colour of its state only when it is above 0. */
const Count: React.FC<{ name: string; value: number; to: string; tone?: Tone; note?: string }> = ({ name, value, to, tone, note }) => {
  const lit = tone && value > 0 ? tone : undefined;
  return (
    <a {...linkTo(to)} data-tone={lit} className="group flex min-w-0 flex-col gap-1 bg-surface p-4 transition-colors hover:bg-surface-2 sm:p-5">
      <span className="flex items-center gap-2">
        <span aria-hidden="true" className={`h-1.5 w-1.5 rounded-full ${DOT[lit ?? 'neutral']}`} />
        <span className={`font-mono text-[28px] font-medium leading-none tabular-nums ${lit ? INK[lit] : 'text-text'}`}>{value}</span>
      </span>
      <span className="text-sm text-text-2 group-hover:text-text">{name}</span>
      {note && <span className="text-xs text-text-3">{note}</span>}
    </a>
  );
};

/** An empty event list means nothing happened only while the stream is connected. */
const NoEvents: React.FC = () => {
  const { connection } = useOperations();
  return <Empty>{connection === 'live' ? 'No events yet.' : connection === 'connecting' ? 'Loading the events…' : 'The events cannot be loaded now. Trying again.'}</Empty>;
};

export const StatusView: React.FC = () => {
  const { events } = useOperations();
  // Workers report without an event, so their state is also asked for regularly.
  const status = useResource<PlatformStatus>('/v1/status', ['job', 'release', 'incident'], REFRESH_MS);
  // The same three lists as always; the console reads them once and the header figure shows them too.
  const releases = useReleaseList();
  const { running, queued } = useActiveJobLists();
  // Both lists of jobs must have been read before the page may say that nothing is queued or running.
  const active: Resource<Job[]> = {
    data: running.data && queued.data && [...running.data.items, ...queued.data.items],
    error: running.error ?? queued.error, loading: running.loading || queued.loading, reload: () => { running.reload(); queued.reload(); },
  };
  return (
    <>
      <PageHead title="Overview" eyebrow="Operations · command center" intro={(
        <p className="mt-3 max-w-prose text-sm leading-relaxed text-text-2">
          Live records of this workspace. The recorded experiments are in the{' '}
          <a {...linkTo('/console')} className={link}>Research Console</a>.
        </p>
      )} />
      <Loaded from={status}>
        {(now) => (
          <div className="flex flex-col gap-8">
            {now.problems.length > 0 && (
              <div role="alert" className="rounded-xl border border-warning-line bg-warning-tint px-5 py-4 text-sm">
                <p className="font-medium text-warning-ink">Needs attention</p>
                <ul className="mt-1 list-disc pl-5">{now.problems.map((problem) => <li key={problem}>{problem}</li>)}</ul>
              </div>
            )}
            <div className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line md:grid-cols-4">
              <Count name="Awaiting approval" value={now.releases.awaiting_approval ?? 0} to={operationsPath('approvals')} tone="warning" />
              <Count name="Jobs running" value={now.jobs.running ?? 0} to="/operations/jobs?state=running" tone="info" />
              <Count name="Jobs queued" value={now.jobs.queued ?? 0} to="/operations/jobs?state=queued" />
              <Count name="Jobs failed" value={now.jobs.dead ?? 0} to="/operations/jobs?state=dead" tone="danger" />
              <Count name="Validations passed" note="Opens all validations" value={now.validations.passed ?? 0} to="/operations/jobs?kind=target.validate" />
              <Count name="Validations stopped by a gate" note="Opens all validations" value={now.validations.failed ?? 0} to="/operations/jobs?kind=target.validate" />
              <Count name="Releases promoted" value={now.releases.promoted ?? 0} to="/operations/releases?state=promoted" />
              <Count name="Releases rolled back" value={now.releases.rolled_back ?? 0} to="/operations/releases?state=rolled_back" tone="danger" />
            </div>
            <div className="grid gap-8 xl:grid-cols-2">
            <Section title="Waiting for a decision">
              <Loaded from={releases}>
                {(items) => {
                  const waiting = items.filter((release) => release.state === 'awaiting_approval');
                  const all = now.releases.awaiting_approval ?? 0;
                  if (waiting.length === 0) return <Empty>{all > 0 ? `${all} waiting, none of them among the newest ${items.length} releases.` : 'No release is waiting for approval.'}</Empty>;
                  return (
                    <>
                      <Rows label="Releases waiting for approval">{waiting.slice(0, 5).map((release) => <ReleaseRow key={release.id} release={release} />)}</Rows>
                      {waiting.length > 5 && <a {...linkTo(operationsPath('approvals'))} className={`mt-2 inline-flex min-h-11 items-center text-sm ${link}`}>All {waiting.length} waiting</a>}
                    </>
                  );
                }}
              </Loaded>
            </Section>
            <Section title="Active jobs" aside={<a {...linkTo(operationsPath('jobs'))} className={`min-h-9 py-1.5 text-sm ${link}`}>All jobs</a>}>
              <Loaded from={active}>
                {(jobs) => jobs.length === 0 ? <Empty>Nothing is queued or running.</Empty>
                  : <Rows label="Active jobs">{jobs.map((job) => <JobRow key={job.id} job={job} />)}</Rows>}
              </Loaded>
            </Section>
            </div>
            <div className="grid gap-8 xl:grid-cols-2">
            <Section title="Workers">
              {now.workers.length === 0 ? <Empty>No worker has ever reported. Queued work waits until one starts.</Empty> : (
                <Rows label="Workers">
                  {now.workers.map((worker) => (
                    <Row key={worker.id} id={worker.id} title={worker.host} tag={<Tag state={worker.alive ? 'passed' : 'stopped'}>{worker.alive ? 'Running' : 'Not running'}</Tag>}>
                      <span>last seen <Time at={worker.last_seen_at} /></span>
                      <span>{worker.kinds.map((kind) => kind.replace('target.', '')).join(', ')}</span>
                    </Row>
                  ))}
                </Rows>
              )}
            </Section>
            <Section title="Recent events" aside={<a {...linkTo(operationsPath('events'))} className={`min-h-9 py-1.5 text-sm ${link}`}>Live events</a>}>
              {events.length === 0 ? <NoEvents /> : <EventList label="Recent events" events={events.slice(0, 8)} />}
            </Section>
            </div>
          </div>
        )}
      </Loaded>
    </>
  );
};

export const ProjectsView: React.FC = () => {
  const { session, notify } = useOperations();
  const projects = useResource<Project[]>('/v1/projects?limit=100', ['project']);
  const { pending, error, run } = useAction();
  const [slug, setSlug] = useState('');
  return (
    <>
      <PageHead title="Projects" eyebrow="Operations · registered services" />
      <Loaded from={projects}>
        {(items) => items.length === 0 ? (
          <Empty>No project is registered.{session.role === 'admin' ? ' Register one below.' : ' An administrator can register one.'}</Empty>
        ) : (
          <Rows label="Projects">
            {items.map((project) => (
              <Row key={project.id} title={project.slug}
                tag={project.configured ? <Tag state="passed">Configured</Tag> : <Tag state="not_validated">Not in the server's registry</Tag>}>
                {project.configured && <span>{project.adapter}</span>}
                {project.revision && <Hash name="revision" value={project.revision} />}
                {project.configured && <span>{project.releasable ? 'can be released to the lab' : 'validation only'}</span>}
                <a {...linkTo(`/operations/jobs?project=${project.slug}`)} className={link}>Jobs</a>
                <a {...linkTo(`/operations/patches?project=${project.slug}`)} className={link}>Patches</a>
              </Row>
            ))}
          </Rows>
        )}
      </Loaded>
      {session.role === 'admin' && (
        <div className="mt-8"><Section title="Register a project">
          <form className="panel flex max-w-lg flex-col gap-3 p-5 sm:p-6" onSubmit={(event) => {
            event.preventDefault();
            void run(async () => {
              await api(`/v1/projects/${encodeURIComponent(slug)}`, { method: 'POST' });
              setSlug('');
              projects.reload();
              notify({ text: 'Project registered' });
            });
          }}>
            <p className="text-sm text-text-2">The project must already be in the server's registry file. Registering checks its source and records its revision.</p>
            <label htmlFor="project-slug" className="text-sm font-medium">Approved project slug</label>
            <input id="project-slug" className={field} required pattern="[a-z][a-z0-9\-]{2,39}" title="3 to 40 lower-case letters, digits and hyphens"
              autoCapitalize="none" value={slug} onChange={(event) => setSlug(event.target.value)} />
            <ActionError error={error} />
            <button type="submit" className={`${button} self-start`} disabled={pending}>{pending ? 'Registering' : 'Register project'}</button>
          </form>
        </Section></div>
      )}
    </>
  );
};

export const IncidentsView: React.FC = () => {
  const { session, notify } = useOperations();
  const [query] = useQuery();
  const incidents = useResource<Page<Incident>>(listPath('/v1/incidents', query, ['project', 'cursor']), query.get('cursor') ? [] : ['incident']);
  const projects = useResource<Project[]>('/v1/projects?limit=100', ['project']);
  const request = useAction();
  const { pending, error, run } = request;
  const { asking: report, ask, update, close, late } = useConfirm<{ project: string; attempt: string }>(request);
  const configured = projects.data?.filter((project) => project.configured) ?? [];
  return (
    <>
      <PageHead title="Incidents" eyebrow="Operations · observed faults">
        {isWriter(session) && configured.length > 0 && (
          <button type="button" className={button} onClick={() => ask({ project: configured[0].slug, attempt: crypto.randomUUID() })}>Report a failed test</button>
        )}
      </PageHead>
      {late && <div className="mb-4">{late}</div>}
      <div className="mb-5 flex flex-wrap gap-3"><ProjectFilter /></div>
      <Loaded from={incidents}>
        {({ items, next_cursor }) => (
          <>
            {items.length === 0 ? <Empty>No incident is recorded{query.get('project') ? ' for this project' : ''}.</Empty> : (
              <Rows label="Incidents">
                {items.map((incident) => (
                  <Row key={incident.id} title={incident.observation.kind === 'failed_test' ? 'Failed test' : String(incident.observation.kind ?? 'Incident')}
                    tag={<Tag state="incident">{incident.project}</Tag>}>
                    <Time at={incident.observed_at} />
                    {typeof incident.observation.test === 'string' && <code className="break-all">{incident.observation.test}</code>}
                    {typeof incident.observation.revision === 'string' && <Hash name="revision" value={incident.observation.revision} />}
                  </Row>
                ))}
              </Rows>
            )}
            <Pager param="cursor" next={next_cursor} />
          </>
        )}
      </Loaded>
      {report && (
        <Confirm title="Report a failed test" confirm="Record incident" pending={pending} error={error} onClose={close}
          onConfirm={() => void run(async () => {
            await api(`/v1/projects/${report.project}/incidents`, { method: 'POST', body: { attempt_id: report.attempt } });
            close();
            incidents.reload();
            notify({ text: 'Incident recorded' });
          })}>
          <p>This records that the project's registered target test failed. It starts nothing by itself.</p>
          <label className="flex flex-col gap-1 font-medium text-text">Project
            <select className={field} value={report.project} onChange={(event) => update({ ...report, project: event.target.value })}>
              {configured.map((project) => <option key={project.id}>{project.slug}</option>)}
            </select>
          </label>
        </Confirm>
      )}
    </>
  );
};

const AREAS: Array<[string, string]> = [['job', 'Jobs'], ['release', 'Releases'], ['approval', 'Approvals'], ['patch', 'Patches'],
  ['project', 'Projects'], ['incident', 'Incidents'], ['session', 'Sign-ins'], ['credential', 'Credentials'],
  // evidence.imported (pipeline/persistence.py): an evidence archive was imported. The history API accepts this area too.
  ['evidence', 'Evidence imports']];

export const EventsView: React.FC = () => {
  const { events, connection } = useOperations();
  const [query] = useQuery();
  const area = query.get('area');
  const shown = area ? events.filter((event) => event.kind.startsWith(`${area}.`)) : events;
  return (
    <>
      <PageHead title="Live events" eyebrow="Operations · event stream" />
      <p className="-mt-2 mb-5 flex items-center gap-2 text-sm text-text-2" role="status">
        <span aria-hidden="true" className={`h-1.5 w-1.5 rounded-full ${connection === 'live' ? DOT.success : connection === 'connecting' ? DOT.neutral : DOT.warning}`} />
        {connection === 'live' ? 'Connected. New events appear at the top.' : connection === 'connecting' ? 'Connecting.' : 'Connection lost. Reconnecting; no event is missed.'}
      </p>
      <div className="mb-5 flex flex-wrap gap-3"><Filter name="area" label="Kind" all="All events" options={AREAS} /></div>
      {events.length === 0 ? <NoEvents /> : shown.length === 0 ? <Empty>No matching event among the newest {events.length}.</Empty> : <EventList label="Live events" events={shown} />}
      <p className="mt-4 text-sm text-text-2">
        {events.length > 0 && `The newest ${events.length} events are kept here. `}Older ones are in the <a {...linkTo(operationsPath('audit'))} className={link}>audit history</a>.
      </p>
    </>
  );
};

export const AuditView: React.FC = () => {
  const [query, setQuery] = useQuery();
  const history = useResource<EventPage>(listPath('/v1/events/history?limit=50', query, ['area', 'subject', 'before']),
    query.get('before') ? [] : AREAS.map(([area]) => area));
  const subject = query.get('subject');
  return (
    <>
      <PageHead title="Audit history" eyebrow="Operations · every recorded event" />
      <div className="mb-5 flex flex-wrap items-end gap-3">
        <Filter name="area" label="Kind" all="All events" options={AREAS} />
        {subject && <button type="button" className={button} onClick={() => setQuery({ subject: null, before: null })}>Show all subjects</button>}
      </div>
      {subject && <p className="mb-4 break-all text-sm text-text-2">Only events of <code>{subject}</code></p>}
      <Loaded from={history}>
        {({ items, next_before }) => (
          <>
            {items.length === 0 ? <Empty>No event matches.</Empty> : <EventList label="Audit history" events={items} details />}
            <Pager param="before" next={next_before} />
          </>
        )}
      </Loaded>
    </>
  );
};
