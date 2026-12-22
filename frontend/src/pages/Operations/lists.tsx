import React from 'react';
import { NamedOption } from '../../components/common/NamedOption';
import { linkTo, useQuery } from '../../lib/router';
import { operationsPath } from '../../lib/routes';
import { useResource } from './client';
import { button, field, link, smallLabel, Tag, Time } from './parts';
import { jobLabel, jobTone, short, words, type Job, type Project, type Release } from './model';

/**
 * One record of a list, laid out as a row of a table: its short id in mono, a link to its page, what identifies it, and
 * its state in words. On a narrow screen the same row stacks.
 */
export const Row: React.FC<{ to?: string; id?: string; title: React.ReactNode; tag?: React.ReactNode; children?: React.ReactNode }> = ({ to, id, title, tag, children }) => (
  <li className="grid gap-x-6 gap-y-1.5 px-4 py-3 text-sm sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center">
    <div className="min-w-0">
      <div className="flex flex-wrap items-baseline gap-x-3">
        {id && <code className="text-[12px] text-text-3" title={id}>{short(id, 8)}</code>}
        {to ? <a {...linkTo(to)} className={`inline-flex min-h-9 min-w-0 items-center break-words text-[15px] font-medium ${link}`}>{title}</a>
          : <span className="inline-flex min-h-9 min-w-0 items-center break-words text-[15px] font-medium">{title}</span>}
      </div>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-[13px] text-text-2 empty:hidden">{children}</div>
    </div>
    {tag && <div className="flex min-w-0 sm:justify-end">{tag}</div>}
  </li>
);
export const Rows: React.FC<{ label: string; children: React.ReactNode }> = ({ label, children }) => (
  <ul role="list" aria-label={label} className="panel divide-y divide-line">{children}</ul>
);
export const Hash: React.FC<{ name: string; value: string | null | undefined }> = ({ name, value }) => (
  <span title={value ?? undefined}>{name} <code className="text-[12px] text-text">{short(value)}</code></span>
);

export const JobRow: React.FC<{ job: Job }> = ({ job }) => (
  <Row to={operationsPath('jobs', job.id)} id={job.id} title={`${words(job.kind)}${job.project ? ` of ${job.project}` : ''}`}
    tag={<Tag state={jobTone(job)}>{jobLabel(job)}</Tag>}>
    <Time at={job.created_at} />
    {job.patch_sha256 && <Hash name="patch" value={job.patch_sha256} />}
    {job.requested_by && <span>by {job.requested_by}</span>}
    {job.attempts > 1 && <span>attempt {job.attempts} of {job.max_attempts}</span>}
    {job.failure && <span className="break-words text-danger-ink">{job.failure}</span>}
  </Row>
);
export const ReleaseRow: React.FC<{ release: Release }> = ({ release }) => (
  <Row to={operationsPath('releases', release.id)} id={release.id} title={`Release of ${release.binding.project}`} tag={<Tag state={release.state} />}>
    <Time at={release.created_at} />
    <Hash name="patch" value={release.binding.patch_sha256} />
    <span>requested by {release.requested_by}</span>
    {release.approval && <span>{release.approval.verdict === 'approve' ? 'approved' : 'rejected'} by {release.approval.reviewer}</span>}
  </Row>
);

/** A filter kept in the address; changing it starts again at the newest page. */
export const Filter: React.FC<{ name: string; label: string; all: string; options: Array<[string, string]> }> = ({ name, label, all, options }) => {
  const [query, setQuery] = useQuery();
  return (
    <label className="flex min-w-[10rem] flex-1 flex-col gap-1.5 text-sm sm:max-w-[16rem]">
      <span className={smallLabel}>{label}</span>
      <select className={field} value={query.get(name) ?? ''} onChange={(event) => setQuery({ [name]: event.target.value, cursor: null, before: null })}>
        <option value="">{all}</option>
        <NamedOption value={query.get(name) ?? ''} known={options.map(([value]) => value)} />
        {options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
      </select>
    </label>
  );
};
export const ProjectFilter: React.FC = () => {
  const { data } = useResource<Project[]>('/v1/projects?limit=100', ['project']);
  return <Filter name="project" label="Project" all="All projects" options={(data ?? []).map((p) => [p.slug, p.slug])} />;
};
/** Pages are addresses, so an older page can be shared and the browser's back button returns to the newer one. */
export const Pager: React.FC<{ param: 'cursor' | 'before'; next: string | number | null }> = ({ param, next }) => {
  const [query, setQuery] = useQuery();
  if (!query.get(param) && next === null) return null;
  return (
    <div className="mt-5 flex flex-wrap gap-2">
      {query.get(param) && <button type="button" className={button} onClick={() => setQuery({ [param]: null }, true)}>Newest</button>}
      {next !== null && <button type="button" className={button} onClick={() => { setQuery({ [param]: String(next) }, true); window.scrollTo({ top: 0 }); }}>Older</button>}
    </div>
  );
};
/** The query of a list request: the filters of the address that this list knows. */
export function listPath(path: string, query: URLSearchParams, names: string[]): string {
  const wanted = new URLSearchParams();
  for (const name of names) {
    const value = query.get(name);
    if (value) wanted.set(name, value);
  }
  const text = wanted.toString();
  return text ? `${path}${path.includes('?') ? '&' : '?'}${text}` : path;
}
