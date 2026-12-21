// Splits the published evidence snapshot into what every page needs at once (the core) and one file per run with the
// full record. Nothing is computed or changed: a run's detail file holds the exporter's own objects.
import { createHash } from 'node:crypto';
import { existsSync, readdirSync, readFileSync, rmSync } from 'node:fs';
import { join } from 'node:path';

const RUN_DETAIL = ['patches_meta', 'incident', 'deploy_artifact', 'diagnosis', 'provenance', 'config', 'rollback_artifact',
  'timeline_stages', 'candidates', 'deployments'];
const without = (record, keys) => Object.fromEntries(Object.entries(record).filter(([key]) => !keys.includes(key)));
const isRecord = (x) => typeof x === 'object' && x !== null && !Array.isArray(x);

function coreCandidate(candidate) {
  if (!isRecord(candidate)) return candidate;
  const core = without(candidate, ['diff_snippet', 'offline_oracle_note']);
  if (isRecord(core.gates)) {
    core.gates = Object.fromEntries(Object.entries(core.gates).map(([name, gate]) =>
      [name, isRecord(gate) ? without(gate, ['log_tail']) : gate]));
  }
  return core;
}

/** The few deploy fields the summary pages read; the whole deploy.json is in the run's detail file. */
function coreDeployment(entry) {
  if (!isRecord(entry)) return entry;
  const { deploy } = entry;
  return { candidate_id: entry.candidate_id, deploy_outcome: entry.deploy_outcome,
    deploy: isRecord(deploy) ? { outcome: deploy.outcome, run_id: deploy.run_id, swap_to_answer_s: deploy.swap_to_answer_s,
      health_window: isRecord(deploy.health_window)
        ? { window_s: deploy.health_window.window_s, passed: deploy.health_window.passed } : deploy.health_window } : deploy };
}

/** @returns {{core: object, details: Map<string, string>}} detail file name -> its JSON text */
export function splitSnapshot(snapshot) {
  const details = new Map();
  const runs = snapshot.runs.map((run) => {
    if (!isRecord(run)) return run;
    const text = JSON.stringify(run);
    const file = `run-${createHash('sha256').update(text).digest('hex').slice(0, 16)}.json`;
    details.set(file, text);
    const core = without(run, RUN_DETAIL);
    if (Array.isArray(run.deployments)) core.deployments = run.deployments.map(coreDeployment);
    return { ...core, detail_file: file };
  });
  return { core: { ...snapshot, runs, candidates: snapshot.candidates.map(coreCandidate) }, details };
}

/**
 * What this checkout says about the snapshot at build time: runs it does not contain, and whether it was made from the
 * evidence file that is there now. null where the checkout has no such files. (pytest-* directories are test leftovers.)
 */
export function compareWithCheckout(snapshot, repo) {
  const runs = join(repo, 'runs');
  const evidence = join(repo, 'results', 'evidence.jsonl');
  const known = new Set(snapshot.runs.map((run) => run?.run_id));
  const recorded = snapshot.metadata?.data_sources?.evidence_sha256_12;
  return {
    unexported_runs: !existsSync(runs) ? null
      : readdirSync(runs, { withFileTypes: true }).filter((d) => d.isDirectory() && !known.has(d.name) && !d.name.startsWith('pytest-')
        && existsSync(join(runs, d.name, 'run.json'))).map((d) => d.name).sort(),
    evidence_matches: !recorded || !existsSync(evidence) ? null
      : createHash('sha256').update(readFileSync(evidence)).digest('hex').startsWith(recorded),
  };
}

/** Vite plugin: serves the split files in development and writes them, content-addressed, into the build. */
export function evidencePlugin({ root }) {
  const source = join(root, 'public', 'data', 'evidence_snapshot.json');
  const load = () => {
    const snapshot = JSON.parse(readFileSync(source, 'utf-8'));
    const { core, details } = splitSnapshot(snapshot);
    core.metadata = { ...core.metadata, build_check: compareWithCheckout(snapshot, join(root, '..')) };
    return { core: JSON.stringify(core), details };
  };
  let built;
  return {
    name: 'autoimmune-evidence',
    config(_, { command }) {
      if (command !== 'build') return { define: { __EVIDENCE_CORE__: JSON.stringify('core.json') } };
      built = load();
      const file = `core-${createHash('sha256').update(built.core).digest('hex').slice(0, 16)}.json`;
      built.file = file;
      return { define: { __EVIDENCE_CORE__: JSON.stringify(file) } };
    },
    configureServer(server) {
      let cached;
      server.middlewares.use('/data', (req, res, next) => {
        const name = (req.url ?? '').split('?')[0].slice(1);
        if (name !== 'core.json' && !name.startsWith('run-')) return next();
        cached ??= load();
        const body = name === 'core.json' ? cached.core : cached.details.get(name);
        if (body === undefined) return next();
        res.setHeader('Content-Type', 'application/json');
        res.end(body);
      });
    },
    generateBundle() {
      this.emitFile({ type: 'asset', fileName: `data/${built.file}`, source: built.core });
      for (const [name, text] of built.details) this.emitFile({ type: 'asset', fileName: `data/${name}`, source: text });
    },
    closeBundle() {                                   // public/ is copied as it is; the build must not also ship the whole file
      if (built) rmSync(join(root, 'dist', 'data', 'evidence_snapshot.json'), { force: true });
    },
  };
}
