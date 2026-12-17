# Post-freeze live runs, 2026-12-17 (Groq, `openai/gpt-oss-120b`)

Three live runs of the pipeline, one for each development fault (F01, F04, F06), made on 2026-12-17 on the owner's
instruction. They are descriptive post-freeze data. They are not pilot data and not held-out data, and they appear in
no pilot table, no paper number and not in the UI snapshot. With three runs, compute no rates from them.

Protocol records: deviation PD-12 in
[07 Research protocol versioning](../../docs/final_upgrade/architecture/07_research_protocol_versioning.md) §6.2,
and the 2026-12-17 rows of the [protocol v1 change log](../../docs/protocol_v1.md) §9.

## Setup

- Code: commit `77c9f37`, clean tree (the `provenance` block of each `run.json`).
- Gates `gates-v4` (V0–V3, then the overfitting check `overfit-v1`), policy `decide-v3+e2f24a09`, health window
  `health-window-v2`, evidence schema 3. These are the first recorded runs with `gates-v4` and `decide-v3`.
- Provider: live mode for both diagnosis and patch drafting, through Groq's OpenAI-compatible endpoint
  (`https://api.groq.com/openai/v1`, free tier). Model `openai/gpt-oss-120b`, temperature 0.2, one diagnosis sample
  (`diag_samples: 1`). The pipeline asks for up to 3 patches.
- Lab: the local Docker lab only. After each run the pipeline restored `order-service:baseline`, and its health check
  answered UP.
- Commands, one fault at a time with 60 s between runs, each exit 0:

  ```
  set -a; . ./.env; set +a    # LLM_BASE_URL, LLM_MODEL, LLM_API_KEY from the gitignored .env
  python -m pipeline run --fault F01 --diag-mode live --patch-mode live --data-dir <private data dir>
  ```

  `--data-dir` wrote the runs and their evidence rows to a private folder, not to `runs/` and
  `results/evidence.jsonl`.

## Results

| Fault | Rank-1 diagnosis | Patch | V0–V3; overfitting check | Decision | Deploy | Offline oracle |
|---|---|---|---|---|---|---|
| F01 | `OrderService.java:46`: `customer.trim()` on a missing parameter (top-1 hit) | throws `MissingCustomerException` for a null or blank `customer` (16-line diff) | pass; pass | AUTO_APPLY (low) | promoted | correct |
| F04 | `CatalogHealthIndicator.java:23` (miss: the injected fault is `orders.catalog.enabled=false` in `application.properties`) | reports UP whether or not the catalog is enabled (14-line diff) | pass; pass | AUTO_APPLY (low) | promoted | incorrect: `F04HiddenTest` failed 1 of 4 |
| F06 | `OrderService.java:37`: strict `>` at the discount threshold (top-1 hit) | `> 0` to `>= 0`, but the last context line has 5 leading spaces where the source has 4 | V0 fail (`patch does not apply`); the rest not run | REJECT (high) | not deployed | invalid: the diff does not apply |

Wall time per run, measured by the batch script: 204 s, 265 s and 50 s.

## Observations

- **F04 passed every gate and the overfitting check, was auto-applied and promoted, and is wrong.** The rank-1 cause
  names the disabled catalog flag but points at the Java health indicator, and the patch hides the symptom instead of
  restoring the setting. The scope rule compares the diff with the model's own diagnosed file, so it cannot catch a
  misdiagnosis. The pilot recorded the same failure mode for F04: the limitation "AI patches can pass every gate and
  still be wrong" in `docs/audit/acceptance.json`, claim C112 in `docs/claim_ledger.csv`.
- **One patch per response.** The patch prompt in this code says "Generate between 1 and 3 candidate patches.
  Correctness is more important than quantity." The pilot's five `gpt-oss-120b` runs (2026-11-08, same endpoint, model
  and temperature) were asked to "Give exactly 3 distinct alternative patches", and each returned 3. The wording
  changed during the pilot without a log entry (`56d0c5b`, logged afterwards as PD-13). These runs therefore do not
  repeat a pilot condition.
- The F01 and F04 raw diffs had a malformed hunk header (`@@`), and the F01 diff had no final newline. The diff
  normaliser repaired both (`format_status: normalized` in `patches.json`). The F06 diff was well formed but did not
  match the source.

## Offline oracle

The offline oracle (`oracle-v2`) ran on 2026-12-17 in a private copy of the repository that held these three runs and
the hidden tests:
`python tools/oracle.py --repo <private view> --out <private>/oracle_report.jsonl --labels-out <private>/labels --workers 1`
(exit 0). The copy was then deleted. The published `results/oracle_report.jsonl` and label files had the same SHA-256
before and after. `oracle_summary.jsonl` keeps each candidate's label, reasons, test-suite counts and hashes. It leaves
out the oracle's Maven output (`log_tail`), which contains hidden-test output.

## Files

- `evidence.jsonl`: the three evidence rows (schema 3).
- `runs/<run_id>/`: each run's files as the pipeline wrote them, without the `evidence.jsonl.lock` files. The
  `log_tail` fields in `gates.json` are the gate logs from the sandbox, which holds only the visible tests.
- `cache/`: the six raw provider exchanges (three diagnoses, three patch drafts) as the live provider saved them, each
  with its prompt and response. They hold no API key or request header.
- `oracle_summary.jsonl`: one row per candidate, as above.
- `REDACTIONS.txt`: the files changed in copying, with each original's SHA-256.

The files are stored byte for byte (`post_freeze/** -text` in `.gitattributes`). Some run files have CRLF line
endings because the pipeline wrote them on Windows.

## Redaction

The `data_dir` and `evidence_file` fields of each `run.json` held the private data folder's path, which contains the
operating-system login name. The path is replaced by `<private data dir>`. Nothing else was changed.

## Replay

Not tried. Replay mode reads `cache/<key>.json`, where the key is a hash of the cache-key version, provider, model,
prompt, temperature and sample. A replayed run needs these files in `cache/` and a prompt identical to the recorded
one.

## Unchanged

`results/`, the pilot tables and paper numbers, `docs/data_split.json` and the UI snapshot
`frontend/public/data/evidence_snapshot.json`. `analyse.py`, the UI exporter and the oracle do not read this folder.
