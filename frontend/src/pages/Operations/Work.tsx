// Jobs and patches: what was submitted, how far its validation is, and what it found.
import React, { useMemo, useRef, useState } from 'react';
import { DiffViewer } from '../../components/common/DiffViewer';
import { linkTo, navigate, useQuery } from '../../lib/router';
import { operationsPath } from '../../lib/routes';
import { api, isWriter, useOperations, useResource } from './client';
import { FocusCue, jobCue } from './live';
import { Filter, JobRow, listPath, Pager, ProjectFilter, Row, Rows } from './lists';
import { ActionError, button, Confirm, danger, Empty, EventList, Facts, field, GateTable, link, Loaded, PageHead, primary, Section, smallLabel, Tag, Time, useAction, useConfirm } from './parts';
import { ValidationConsole } from './ValidationConsole';
import { jobLabel, jobTone, validationSteps, words, type Changes, type Job, type JobDetail, type Page, type PatchItem, type Project } from './model';

export const JobsView: React.FC = () => {
  const [query] = useQuery();
  const jobs = useResource<Page<Job>>(listPath('/v1/jobs', query, ['state', 'kind', 'project', 'cursor']), ['job']);
  const filtered = ['state', 'kind', 'project'].some((name) => query.get(name));
  return (
    <>
      <PageHead title="Jobs" eyebrow="Operations · validation and release work" />
      <div className="mb-5 flex flex-wrap gap-3">
        <Filter name="state" label="State" all="All states"
          options={[['queued', 'Queued'], ['running', 'Running'], ['succeeded', 'Finished'], ['dead', 'Failed'], ['cancelled', 'Cancelled']]} />
        <Filter name="kind" label="Kind" all="All kinds" options={[['target.validate', 'Validation'], ['target.release', 'Release']]} />
        <ProjectFilter />
      </div>
      <Loaded from={jobs}>
        {({ items, next_cursor }) => (
          <>
            {items.length === 0 ? (
              <Empty>{filtered ? 'No job matches these filters.' : <>No jobs yet. <a {...linkTo(operationsPath('patches'))} className={link}>Upload a patch</a> to start one.</>}</Empty>
            ) : <Rows label="Jobs">{items.map((job) => <JobRow key={job.id} job={job} />)}</Rows>}
            <Pager param="cursor" next={next_cursor} />
          </>
        )}
      </Loaded>
    </>
  );
};

export const JobView: React.FC<{ id: string }> = ({ id }) => {
  const { notify } = useOperations();
  const detail = useResource<JobDetail>(`/v1/jobs/${encodeURIComponent(id)}`, ['job', 'release']);
  const request = useAction();
  const { pending, error, run } = request;
  const { asking, ask, close, isOpen, late } = useConfirm<'cancel' | 'request_release'>(request);
  return (
    <Loaded page from={detail}>
      {(job) => {
        const validation = job.kind === 'target.validate';
        const steps = validation ? validationSteps(job) : null;
        return (
          <>
            <FocusCue cue={jobCue(job, steps)} />
            <PageHead title={`${words(job.kind)}${job.project ? ` of ${job.project}` : ''}`} eyebrow={`Operations · job ${job.id.slice(0, 8)}`}
              back={{ label: 'Jobs', href: operationsPath('jobs') }}>
              <Tag state={jobTone(job)}>{jobLabel(job)}</Tag>
            </PageHead>
            <div className="flex flex-col gap-8">
              {job.failure && <p role="alert" className="break-words rounded-xl border border-danger-line bg-danger-tint px-5 py-4 text-sm">{job.failure}</p>}
              {job.actions.length > 0 && (
                <div className="flex flex-wrap items-center gap-3">
                  {job.actions.includes('request_release') && <button type="button" className={primary} onClick={() => ask('request_release')}>Request release</button>}
                  {job.actions.includes('cancel') && <button type="button" className={danger} onClick={() => ask('cancel')}>Cancel validation</button>}
                </div>
              )}
              {late}
              {steps && (
                <Section title="Validation console" aside={<span className={smallLabel}>As the server reports it</span>}>
                  <ValidationConsole steps={steps} />
                </Section>
              )}
              <div className="grid gap-8 xl:grid-cols-[minmax(0,1fr)_320px] xl:gap-10">
                <div className="flex min-w-0 flex-col gap-8">
                  <Section title="This job">
                    <div className="panel p-5 sm:p-6">
                      <Facts facts={[
                        ['Requested', <><Time at={job.created_at} />{job.requested_by && ` by ${job.requested_by}`}</>],
                        ['Finished', job.finished_at ? <Time at={job.finished_at} /> : 'not yet'],
                        ['Attempts', `${job.attempts} of ${job.max_attempts}`],
                        ['Job', <code key="id" className="break-all">{job.id}</code>],
                        ...(job.patch_sha256 ? [['Patch', <a key="p" {...linkTo(operationsPath('patches', job.patch_sha256))} className={`break-all ${link}`}><code>{job.patch_sha256}</code></a>] as [string, React.ReactNode]] : []),
                        ...(job.revision ? [['Source revision', <code key="r" className="break-all">{job.revision}</code>] as [string, React.ReactNode]] : []),
                      ]} />
                    </div>
                  </Section>
                  {validation && (
                    <Section title="Validation results">
                      {job.report ? (
                        <>
                          {job.report.not_run_reason && <p className="mb-3 break-words text-sm text-warning-ink">The gates did not run: {job.report.not_run_reason}</p>}
                          <GateTable gates={job.report.gates} baseline={job.report.baseline_target} />
                        </>
                      ) : <Empty>{job.state === 'queued' || job.state === 'running' ? 'The results are recorded when the last gate has ended.' : 'No results were recorded.'}</Empty>}
                    </Section>
                  )}
                  {(job.releases.length > 0 || job.release_id) && (
                    <Section title="Release">
                      <Rows label="Releases of this job">
                        {job.releases.map((release) => (
                          <Row key={release.id} to={operationsPath('releases', release.id)} id={release.id} title="Release request" tag={<Tag state={release.state} />}><Time at={release.created_at} /></Row>
                        ))}
                      </Rows>
                    </Section>
                  )}
                </div>
                <div className="flex min-w-0 flex-col gap-8">
                  <Section title="Events"><EventList label="Events of this job" events={[...job.timeline].reverse()} /></Section>
                </div>
              </div>
            </div>
            {asking === 'cancel' && (
              <Confirm title="Cancel this validation?" confirm="Cancel validation" tone="danger" pending={pending} error={error} onClose={close}
                onConfirm={() => void run(async () => {
                  await api(`/v1/jobs/${job.id}/cancel`, { method: 'POST' });
                  close();
                  notify({ text: 'Validation cancelled' });
                  detail.reload();
                })}>
                <p>The job has not started. It will not run, and the patch stays available to queue again.</p>
              </Confirm>
            )}
            {asking === 'request_release' && (
              <Confirm title="Request a release?" confirm="Request release" pending={pending} error={error} onClose={close}
                onConfirm={() => void run(async () => {
                  const receipt = await api<{ id: string; state: string }>('/v1/releases', {
                    // The same request sent twice is one release; a new one is possible once the earlier one was aborted.
                    method: 'POST', headers: { 'Idempotency-Key': `release-${job.id}-${job.releases.length}` },
                    body: { project: job.project, validation_job_id: job.id },
                  });
                  const page = isOpen() ? operationsPath('releases', receipt.id) : undefined;
                  notify({ text: 'Release requested', release: { id: receipt.id, state: receipt.state } }, page);
                  if (page) navigate(page); else detail.reload();
                })}>
                <p>The server decides again from the recorded gates. A release that needs approval waits for a reviewer, who cannot be you.</p>
              </Confirm>
            )}
          </>
        );
      }}
    </Loaded>
  );
};

const MAX_PATCH = 256 * 1024;
const FILENAME = /^[A-Za-z0-9][A-Za-z0-9._ -]{0,110}\.(diff|patch)$/;
const sha256 = async (content: string) => Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(content))),
  (byte) => byte.toString(16).padStart(2, '0')).join('');

/** The text of a chosen patch file, or why it cannot be sent. The text must encode to exactly the file's bytes. */
export async function readPatchFile(file: Pick<File, 'name' | 'size' | 'arrayBuffer'>): Promise<{ content: string } | { problem: string }> {
  if (!FILENAME.test(file.name)) return { problem: 'The file name must end in .diff or .patch and use only letters, digits, spaces, dots, hyphens and underscores.' };
  if (file.size === 0) return { problem: 'The file is empty.' };
  if (file.size > MAX_PATCH) return { problem: 'The file is larger than 256 KB.' };
  try {
    return { content: new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(await file.arrayBuffer()) };
  } catch {
    return { problem: 'The file is not UTF-8 text.' };
  }
}

const UploadForm: React.FC<{ projects: Project[]; onDone: () => void }> = ({ projects, onDone }) => {
  const { notify } = useOperations();
  const { pending, error, run, clear } = useAction();
  const [project, setProject] = useState(projects[0].slug);
  const [source, setSource] = useState<'file' | 'paste'>('file');
  const [file, setFile] = useState<{ name: string; content: string }>();
  const [problem, setProblem] = useState('');
  const [pasted, setPasted] = useState('');
  const chosenLast = useRef<File | undefined>(undefined);
  const content = source === 'file' ? file?.content ?? '' : pasted && !pasted.endsWith('\n') ? `${pasted}\n` : pasted;
  const tooLarge = content.length > MAX_PATCH || new TextEncoder().encode(content).length > MAX_PATCH;
  return (
    <form className="panel flex flex-col gap-4 p-5 sm:p-6" onSubmit={(event) => {
      event.preventDefault();
      void run(async () => {
        const filename = source === 'file' ? file!.name : 'pasted.diff';
        const stored = await api<{ sha256: string }>('/v1/patches', { method: 'POST', body: { project, filename, sha256: await sha256(content), content } });
        const page = operationsPath('patches', stored.sha256);
        notify({ text: 'Patch uploaded. Queue its validation to run the gates.' }, page);
        onDone();
        navigate(page);
      });
    }}>
      <p className="max-w-prose text-sm leading-relaxed text-text-2">
        The server accepts only a patch that applies to the registered revision and stays inside the project's production source. Uploading runs nothing.
      </p>
      <label className="flex max-w-sm flex-col gap-1 text-sm font-medium">Project
        <select className={field} value={project} onChange={(event) => setProject(event.target.value)}>
          {projects.map((p) => <option key={p.id}>{p.slug}</option>)}
        </select>
      </label>
      <fieldset className="flex flex-wrap gap-x-6 text-sm">
        <legend className="mb-1 font-medium">Patch</legend>
        {([['file', 'Choose a file'], ['paste', 'Paste a diff']] as const).map(([value, label]) => (
          <label key={value} className="flex min-h-11 items-center gap-2">
            <input type="radio" name="source" className="h-4 w-4 accent-[var(--lead)]" checked={source === value} onChange={() => { setSource(value); clear(); }} />{label}
          </label>
        ))}
      </fieldset>
      {source === 'file' ? (
        <div className="flex flex-col gap-1 text-sm">
          <label htmlFor="patch-file" className="font-medium">Patch file</label>
          <input id="patch-file" type="file" accept=".diff,.patch" aria-describedby="patch-file-help"
            className="min-h-11 w-full max-w-lg rounded border border-line-strong bg-page p-1.5 file:mr-3 file:min-h-8 file:rounded file:border-0 file:bg-surface-2 file:px-3 file:text-sm file:font-medium file:text-text"
            onChange={(event) => {
              const chosen = event.target.files?.[0];
              chosenLast.current = chosen;
              setFile(undefined); setProblem(''); clear();
              if (chosen) {
                void readPatchFile(chosen).then((read) => {
                  if (chosenLast.current !== chosen) return;      // another file was chosen while this one was read
                  if ('problem' in read) setProblem(read.problem); else setFile({ name: chosen.name, content: read.content });
                });
              }
            }} />
          <span id="patch-file-help" className="text-text-3">.diff or .patch, up to 256 KB</span>
          {problem && <p role="alert" className="text-danger-ink">{problem}</p>}
        </div>
      ) : (
        <label className="flex flex-col gap-1 text-sm font-medium">Unified diff
          <textarea className={`${field} min-h-48 py-2 font-mono`} spellCheck={false} value={pasted} onChange={(event) => { setPasted(event.target.value); clear(); }}
            placeholder={'--- a/src/main/java/...\n+++ b/src/main/java/...'} />
        </label>
      )}
      {content && <div className="flex flex-col gap-2"><h2 className="text-sm font-medium">What will be uploaded</h2><DiffViewer diffText={content} /></div>}
      {tooLarge && <p role="alert" className="text-sm text-danger-ink">The diff is larger than 256 KB, so it cannot be uploaded.</p>}
      <ActionError error={error} />
      <button type="submit" className={`${primary} self-start`} disabled={pending || !content || tooLarge}>{pending ? 'Uploading' : 'Upload patch'}</button>
    </form>
  );
};

/**
 * Queues one validation and opens its job, unless `stay` says that the person has left the dialog meanwhile.
 * Sending the same one again after a lost answer uses the same key, so it stays one job.
 */
function useQueueValidation() {
  const { notify } = useOperations();
  const action = useAction();
  const sent = useRef({ what: '', key: '' });
  const queue = (project: string, digest: string, stay = () => false) => action.run(async () => {
    const what = `${project} ${digest}`;
    if (sent.current.what !== what) sent.current = { what, key: crypto.randomUUID() };
    const receipt = await api<{ id: string }>('/v1/jobs', {
      method: 'POST', headers: { 'Idempotency-Key': sent.current.key }, body: { project, patch_sha256: digest } });
    sent.current = { what: '', key: '' };
    const page = stay() ? undefined : operationsPath('jobs', receipt.id);
    notify({ text: 'Validation queued' }, page);
    if (page) navigate(page);
  });
  return { ...action, queue };
}

const StagedForm: React.FC<{ projects: Project[] }> = ({ projects }) => {
  const { pending, error, queue, clear } = useQueueValidation();
  const [project, setProject] = useState(projects[0].slug);
  const [digest, setDigest] = useState('');
  return (
    <details className="panel mt-8">
      <summary className="flex min-h-11 cursor-pointer items-center px-4 text-sm font-medium hover:text-text">Validate a patch staged on the server</summary>
      <form className="flex max-w-xl flex-col gap-3 border-t border-line p-4" onSubmit={(event) => { event.preventDefault(); void queue(project, digest.trim()); }}>
        <label className="flex flex-col gap-1 text-sm font-medium">Project
          <select className={field} value={project} onChange={(event) => { setProject(event.target.value); clear(); }}>
            {projects.map((p) => <option key={p.id}>{p.slug}</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm font-medium">Staged patch SHA-256
          <input className={`${field} font-mono`} required pattern="\s*[a-f0-9]{64}\s*" title="64 lower-case hexadecimal characters" value={digest}
            onChange={(event) => { setDigest(event.target.value); clear(); }} />
        </label>
        <ActionError error={error} />
        <button type="submit" className={`${button} self-start`} disabled={pending}>{pending ? 'Queueing' : 'Queue validation'}</button>
      </form>
    </details>
  );
};

export const PatchesView: React.FC = () => {
  const { session } = useOperations();
  const [query] = useQuery();
  const [uploading, setUploading] = useState(false);
  const patches = useResource<PatchItem[]>(listPath('/v1/patches', query, ['project']), ['patch', 'job']);
  const projects = useResource<Project[]>('/v1/projects?limit=100', ['project']);
  const usable = useMemo(() => projects.data?.filter((project) => project.configured) ?? [], [projects.data]);
  const canUpload = isWriter(session) && usable.length > 0;
  return (
    <>
      <PageHead title="Patches" eyebrow="Operations · uploads">
        {canUpload && <button type="button" className={uploading ? button : primary} aria-expanded={uploading} onClick={() => setUploading(!uploading)}>{uploading ? 'Close' : 'Upload a patch'}</button>}
      </PageHead>
      {isWriter(session) && projects.data && usable.length === 0 && <p className="mb-4 text-sm text-text-2">A patch needs a registered project first.</p>}
      {uploading && canUpload && <div className="mb-8"><UploadForm projects={usable} onDone={() => setUploading(false)} /></div>}
      <div className="mb-5 flex flex-wrap gap-3"><ProjectFilter /></div>
      <Loaded from={patches}>
        {(items) => items.length === 0 ? <Empty>No patch was uploaded{query.get('project') ? ' for this project' : ''}.</Empty> : (
          <Rows label="Patches">
            {items.map((patch) => (
              <Row key={`${patch.sha256}-${patch.project}`} to={operationsPath('patches', patch.sha256)} title={patch.filename}
                tag={patch.job_state ? <Tag state={patch.job_state}>Validation {words(patch.job_state).toLowerCase()}</Tag> : <Tag state="not_run">Not validated yet</Tag>}>
                <span>{patch.project}</span>
                <span><Time at={patch.uploaded_at} />{patch.uploaded_by && ` by ${patch.uploaded_by}`}</span>
                <code className="text-[12px] text-text">{patch.sha256.slice(0, 12)}</code>
                <span>{patch.size_bytes.toLocaleString('en-US')} bytes</span>
              </Row>
            ))}
          </Rows>
        )}
      </Loaded>
      {canUpload && <StagedForm projects={usable} />}
    </>
  );
};

const NEWEST_UPLOADS = 100;                                     // the most the API returns
export const PatchView: React.FC<{ sha256: string }> = ({ sha256: digest }) => {
  const { session } = useOperations();
  const patch = useResource<Changes & { sha256: string; diff: string }>(`/v1/patches/${encodeURIComponent(digest)}`);
  const uploads = useResource<PatchItem[]>(`/v1/patches?limit=${NEWEST_UPLOADS}`, ['patch', 'job']);
  const request = useQueueValidation();
  const { pending, error, queue } = request;
  const { asking, ask, close, isOpen, late } = useConfirm<string>(request);
  const projects = useResource<Project[]>('/v1/projects?limit=100', ['project']);
  const mine = uploads.data?.filter((item) => item.sha256 === digest) ?? [];
  return (
    <Loaded page from={patch}>
      {(found) => (
        <>
          <PageHead title={mine[0]?.filename ?? 'Patch'} eyebrow={`Operations · patch ${found.sha256.slice(0, 12)}`} back={{ label: 'Patches', href: operationsPath('patches') }} />
          <div className="flex flex-col gap-8">
            <div className="panel p-5 sm:p-6"><Facts facts={[
              ['SHA-256', <code key="s" className="break-all">{found.sha256}</code>],
              ['Changes', `${found.files.length} ${found.files.length === 1 ? 'file' : 'files'}, ${found.added} added, ${found.removed} removed`],
              ...mine.map((item): [string, React.ReactNode] => [`Uploaded for ${item.project}`, <><Time at={item.uploaded_at} />{item.uploaded_by && ` by ${item.uploaded_by}`}</>]),
            ]} /></div>
            <Section title="Validation">
              {/* The API lists the newest uploads only and cannot look one up by its digest. */}
              <Loaded from={uploads}>
              {(newest) => mine.length === 0 ? (
                <div className="flex flex-col items-start gap-3 text-sm text-text-2">
                  <p className="max-w-prose">
                    {newest.length < NEWEST_UPLOADS ? 'This patch has no upload record: it was staged on the server.'
                      : `This patch is not among the newest ${NEWEST_UPLOADS} uploads. It was uploaded earlier or staged on the server, so its upload record and latest validation cannot be shown here.`}{' '}
                    Its validations are in the <a {...linkTo('/operations/jobs?kind=target.validate')} className={link}>list of jobs</a>.
                  </p>
                  {isWriter(session) && projects.data?.filter((p) => p.configured).map((p) => (
                    <button key={p.id} type="button" className={button} onClick={() => ask(p.slug)}>Queue validation for {p.slug}</button>
                  ))}
                </div>
              ) : (
              <Rows label="Validations of this patch">
                {mine.map((item) => (
                  <Row key={item.project} to={item.job_id ? operationsPath('jobs', item.job_id) : undefined} title={item.job_id ? `Latest validation for ${item.project}` : `Not validated for ${item.project} yet`}
                    tag={item.job_state && <Tag state={item.job_state} />}>
                    {isWriter(session) && item.job_state !== 'queued' && item.job_state !== 'running' && (
                      <button type="button" className={item.job_id ? button : primary} onClick={() => ask(item.project)}>
                        {item.job_id ? 'Validate again' : 'Queue validation'}</button>
                    )}
                  </Row>
                ))}
              </Rows>
              )}
              </Loaded>
              {late}
            </Section>
            <Section title="Changes"><DiffViewer diffText={found.diff} /></Section>
          </div>
          {asking && (
            <Confirm title={`Validate this patch for ${asking}?`} confirm="Queue validation" pending={pending} error={error} onClose={close}
              onConfirm={() => void queue(asking, digest, () => !isOpen())}>
              <p>A worker applies the patch to a copy of the registered source and runs V0 to V3 in containers without network access. Nothing is deployed.</p>
            </Confirm>
          )}
        </>
      )}
    </Loaded>
  );
};
