// Approvals and releases: what a reviewer decides on, and what happened afterwards.
import React, { useState } from 'react';
import { DiffViewer } from '../../components/common/DiffViewer';
import { linkTo, useQuery } from '../../lib/router';
import { operationsPath } from '../../lib/routes';
import { api, useOperations, useResource, type ApiError } from './client';
import { Filter, ReleaseRow, Rows } from './lists';
import { button, Confirm, danger, Empty, EventList, Facts, field, GateTable, link, Loaded, PageHead, primary, Section, Steps, Tag, Time, useAction, useConfirm } from './parts';
import { TERMINAL_RELEASE_STATES, actionAllowed, releaseSteps, whyNoVerdict, words, type Release, type ReleaseAction, type ReleaseEvidence, type Session } from './model';

const NEWEST = 100;
const useReleases = () => useResource<Release[]>(`/v1/releases?limit=${NEWEST}`, ['release']);

/** The API gives the newest releases only: beside a full list there may be older ones that are not shown. */
const among = (releases: Release[]) => (releases.length === NEWEST ? ` among the newest ${NEWEST}` : '');
const OnlyNewest: React.FC<{ releases: Release[] }> = ({ releases }) => (
  among(releases) ? <p className="mt-4 text-sm text-text-2">Only the newest {NEWEST} releases are read here.</p> : null
);

export const Approvals: React.FC<{ releases: Release[]; session: Session }> = ({ releases, session }) => {
  const waiting = releases.filter((release) => release.state === 'awaiting_approval');
  const decided = releases.filter((release) => release.approval);
  return (
    <div className="flex flex-col gap-10">
      <Section title={`Waiting (${waiting.length})`}>
        {waiting.length === 0 ? <Empty>No release{among(releases)} is waiting for approval.</Empty> : (
          <>
            {!waiting.some((release) => actionAllowed('approve', release, session)) && (
              <p className="mb-3 text-sm text-text-2">{whyNoVerdict(waiting[0], session)}</p>)}
            <Rows label="Releases waiting for approval">{waiting.map((release) => <ReleaseRow key={release.id} release={release} />)}</Rows>
          </>
        )}
      </Section>
      <Section title="Decided">
        {decided.length === 0 ? <Empty>No release{among(releases)} has a recorded decision.</Empty>
          : <Rows label="Decided releases">{decided.map((release) => <ReleaseRow key={release.id} release={release} />)}</Rows>}
        <OnlyNewest releases={releases} />
      </Section>
    </div>
  );
};

export const ApprovalsView: React.FC = () => {
  const { session } = useOperations();
  return (
    <>
      <PageHead title="Approvals" />
      <Loaded from={useReleases()}>{(releases) => <Approvals releases={releases} session={session} />}</Loaded>
    </>
  );
};

const STATES: Array<[string, string]> = ['awaiting_approval', 'queued', 'running', ...TERMINAL_RELEASE_STATES].map((state) => [state, words(state)]);

export const ReleasesView: React.FC = () => {
  const [query] = useQuery();
  const state = query.get('state');
  return (
    <>
      <PageHead title="Releases" />
      <div className="mb-4 flex flex-wrap gap-3"><Filter name="state" label="State" all="All states" options={STATES} /></div>
      <Loaded from={useReleases()}>
        {(releases) => {
          const shown = state ? releases.filter((release) => release.state === state) : releases;
          return releases.length === 0 ? <Empty>No releases yet. Request one from a validation that passed all gates.</Empty> : (
            <>
              {shown.length === 0 ? <Empty>No release has this state{among(releases)}.</Empty>
                : <Rows label="Releases">{shown.map((release) => <ReleaseRow key={release.id} release={release} />)}</Rows>}
              <OnlyNewest releases={releases} />
            </>
          );
        }}
      </Loaded>
    </>
  );
};

const ACTIONS: Record<ReleaseAction, { title: string; confirm: string; done: string; tone: 'primary' | 'danger' }> = {
  approve: { title: 'Approve this release?', confirm: 'Confirm approve', done: 'Release approved', tone: 'primary' },
  reject: { title: 'Reject this release?', confirm: 'Confirm reject', done: 'Release rejected', tone: 'danger' },
  abort: { title: 'Abort this release?', confirm: 'Confirm abort', done: 'Abort requested', tone: 'danger' },
};
const TIERS: Record<string, string> = {
  AUTO_APPLY: 'Low risk: every gate passed and nothing needs a closer look.',
  ESCALATE: 'Medium risk: every gate passed, but the policy asks for a person to decide.',
  REJECT: 'High risk: a gate failed or a new high-severity finding appeared.',
};

/** Takes the place of a confirmation whose action the release no longer allows. After an attempt, only the record says what happened. */
export const MovedOn: React.FC<{ state: string; error?: ApiError; onClose: () => void }> = ({ state, error, onClose }) => (
  <Confirm title="The release has moved on" confirm="Close" pending={false} error={error} onClose={onClose} onConfirm={onClose}>
    <p>It is now {words(state).toLowerCase()}. {error ? 'Your request was sent but not confirmed. The page behind this dialog shows what is recorded.' : 'Nothing was sent.'}</p>
  </Confirm>
);

export const ReleaseView: React.FC<{ id: string }> = ({ id }) => {
  const { session, notify } = useOperations();
  const evidence = useResource<ReleaseEvidence>(`/v1/releases/${encodeURIComponent(id)}/evidence`, ['release']);
  const request = useAction();
  const { pending, error, run } = request;
  // The digest the person saw when they opened the dialog is the one that is sent, whatever is loaded meanwhile.
  const { asking, ask: open, close, late } = useConfirm<{ action: ReleaseAction; binding: string }>(request);
  const [comment, setComment] = useState('');
  return (
    <Loaded page from={evidence}>
      {({ release, validation, diff, changes, integrity_problems: problems, implications, timeline }) => {
        const { binding, decision, approval, outcome } = release;
        const may = (action: ReleaseAction) => actionAllowed(action, release, session);
        // Every dialog starts empty: a comment written for an approval that was not sent must not go out with a rejection.
        const ask = (action: ReleaseAction) => { setComment(''); open({ action, binding: release.binding_sha256 }); };
        const send = (action: ReleaseAction, seen: string) => void run(async () => {
          const after = await api<{ state?: string } | null>(`/v1/releases/${release.id}/${action}`, {
            method: 'POST', body: action === 'abort' ? undefined : { binding_sha256_seen: seen, comment: comment.trim() } });
          close();
          notify({ text: ACTIONS[action].done, release: { id: release.id, state: after?.state ?? release.state } });
          evidence.reload();
        });
        const noVerdict = whyNoVerdict(release, session);
        return (
          <>
            <PageHead title={`Release of ${binding.project}`} back={{ label: 'Releases', href: operationsPath('releases') }}><Tag state={release.state} /></PageHead>
            <div className="grid gap-10 xl:grid-cols-[minmax(0,1fr)_320px]">
              <div className="flex min-w-0 flex-col gap-10">
                {problems.length > 0 && (
                  <div role="alert" className="rounded border border-danger-line/50 bg-danger-tint/40 px-4 py-3 text-sm">
                    <p className="font-medium text-danger-ink">This evidence cannot be trusted</p>
                    <ul className="mt-1 list-disc pl-5">{problems.map((problem) => <li key={problem}>{problem}</li>)}</ul>
                  </div>
                )}
                {outcome?.reason && <p className="break-words rounded border border-line bg-surface px-4 py-3 text-sm"><span className="font-medium">Outcome:</span> {outcome.reason}</p>}
                <Section title="Decision">
                  <div className="flex flex-col gap-3 text-sm">
                    <p className="flex flex-wrap items-center gap-3"><Tag state={decision.decision}>{decision.decision}</Tag><span>{TIERS[decision.decision]}</span></p>
                    {decision.reasons.length > 0 && <ul className="list-disc pl-5 text-text-2">{decision.reasons.map((reason) => <li key={reason} className="break-words">{reason}</li>)}</ul>}
                    {release.state === 'awaiting_approval' && implications.length > 0 && (
                      <><h3 className="mt-2 font-medium">If it is approved</h3>
                        <ul className="list-disc pl-5 text-text-2">{implications.map((note) => <li key={note}>{note}</li>)}</ul></>
                    )}
                    {approval && (
                      <p className="break-words">
                        {approval.verdict === 'approve' ? 'Approved' : 'Rejected'} by <span className="font-medium">{approval.reviewer}</span>, <Time at={approval.recorded_at} />
                        {approval.comment && <span className="mt-1 block whitespace-pre-wrap text-text-2">{approval.comment}</span>}
                      </p>
                    )}
                    {noVerdict && <p className="text-text-2">{noVerdict}</p>}
                    <div className="flex flex-wrap gap-3 empty:hidden">
                      {may('approve') && problems.length === 0 && <button type="button" className={primary} onClick={() => ask('approve')}>Approve</button>}
                      {may('reject') && <button type="button" className={danger} onClick={() => ask('reject')}>Reject</button>}
                      {may('abort') && !release.abort_requested_at && <button type="button" className={button} onClick={() => ask('abort')}>Abort</button>}
                      {release.abort_requested_at && may('abort') && <span>An abort was requested.</span>}
                    </div>
                    {late}
                  </div>
                </Section>
                <Section title="What this release is">
                  <Facts facts={[
                    ['Requested', <><Time at={release.created_at} /> by {release.requested_by}</>],
                    ['Environment', release.environment ?? 'not recorded'],
                    ['Patch', <a key="p" {...linkTo(operationsPath('patches', binding.patch_sha256))} className={`break-all ${link}`}><code>{binding.patch_sha256}</code></a>],
                    ['Source revision', <code key="r" className="break-all">{binding.revision}</code>],
                    ['Files changed', changes ? changes.files.map((file) => <code key={file.path} className="block break-all">{file.path} (+{file.added} -{file.removed})</code>) : 'could not be read'],
                    ['Origin', 'Uploaded or staged patch. It has no incident or diagnosis, so the overfitting check did not run.'],
                    ['Binding digest', <code key="b" className="break-all">{release.binding_sha256}</code>],
                    ['Release', <code key="i" className="break-all">{release.id}</code>],
                  ]} />
                </Section>
                <Section title="Validation evidence" aside={validation && <a {...linkTo(operationsPath('jobs', validation.id))} className={`min-h-9 py-1.5 text-sm ${link}`}>Open the job</a>}>
                  {validation?.report ? <GateTable gates={validation.report.gates} baseline={validation.report.baseline_target} /> : <Empty>No validation evidence could be read.</Empty>}
                </Section>
                <Section title="Changes"><DiffViewer diffText={diff} /></Section>
              </div>
              <div className="flex min-w-0 flex-col gap-10">
                <Section title="Progress"><Steps label="Progress of this release" steps={releaseSteps(release, timeline)} /></Section>
                <Section title="Events"><EventList label="Events of this release" events={[...timeline].reverse()} /></Section>
              </div>
            </div>
            {asking && !may(asking.action) && !pending && <MovedOn state={release.state} error={error} onClose={close} />}
            {asking && (may(asking.action) || pending) && (
              <Confirm title={ACTIONS[asking.action].title} confirm={ACTIONS[asking.action].confirm} tone={ACTIONS[asking.action].tone}
                pending={pending} error={error} onClose={close} onConfirm={() => send(asking.action, asking.binding)}>
                {asking.action === 'abort' ? <p>A release that already started is stopped and the previous image is restored. A rollback in progress is never interrupted.</p> : (
                  <>
                    <p>{asking.action === 'approve'
                      ? `This deploys patch ${binding.patch_sha256.slice(0, 12)} at revision ${binding.revision.slice(0, 12)} to ${release.environment ?? 'the lab'}. The previous image is restored if the health window fails.`
                      : 'The release ends here. The same patch can be validated and requested again.'}</p>
                    <p className="break-all">Binding <code>{asking.binding}</code></p>
                    <label className="flex flex-col gap-1 font-medium text-text">Comment (optional)
                      <textarea className={`${field} min-h-24 py-2`} maxLength={2000} value={comment} onChange={(event) => setComment(event.target.value)} />
                    </label>
                  </>
                )}
              </Confirm>
            )}
          </>
        );
      }}
    </Loaded>
  );
};
