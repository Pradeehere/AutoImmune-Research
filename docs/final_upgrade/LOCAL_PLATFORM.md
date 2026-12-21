# Private validation platform setup

> **Replaced on 2026-12-21.** To install and run the platform, use the [deployment guide](../upgrade/DEPLOYMENT_GUIDE.md):
> `platform.ps1` now does the steps under "Local startup" for you. Tokens are kept in the database, expire and can be
> revoked at once; the token file described in step 4 still works but is optional. Patches can also be uploaded in the
> console. The manifest fields and the release rules below are still correct.

## Supported workflow

The local control plane registers an operator-configured Git target, records a reported failed test, accepts a checksum for a locally staged patch, and queues validation. The worker checks the pinned source and manifest, runs the candidate gates, and records the outcome. The browser shows the job and committed events. The existing benchmark CLI and research console remain available.

The worker validates a repair only when the target test fails by assertion on the unpatched source. If that baseline test passes, or errors (for example with an uncaught exception, as F01's NullPointerException does), V0–V3 stay `not_run` and the job report's `not_run_reason` states the baseline status and counts. The operations view shows that reason. A release request for such a job is refused, because a gate that did not run is never a pass.

The validation service requires a trusted runner image already present on the Docker host. The image ID in the project manifest must be a full `sha256:` image ID. Maven uses the existing read-only `autoimmune-m2` volume. A Python runner must already contain Python 3.12, pytest and its target dependencies. Host-side source commands read Git objects from a local commit. They do not run target build scripts.

## Local startup

1. Install the platform dependencies from `requirements-platform.txt` into a Python 3.12 virtual environment. Install Git, Node 24 and Docker separately.
2. Provision a local PostgreSQL database. Set `AUTOIMMUNE_DATABASE_URL` to its administrative `postgresql+psycopg://` URL and run `python -m alembic upgrade head`. Provision a separate login with table access and sequence usage. The runtime rejects a superuser or a role with `BYPASSRLS`. Insert the tenant UUID and slug into `tenant` using the administrative connection, then set `AUTOIMMUNE_DATABASE_URL` to the restricted runtime URL.
3. Set `AUTOIMMUNE_REGISTRY` to an operator-controlled JSON file. Each list entry contains `manifest` and `approved_root`, as paths relative to that file or approved absolute paths, and `tenants`, the list of tenant slugs that may use the project (required as soon as there is more than one tenant). Restrict access to the registry and its referenced files. Each manifest contains these fields:

   | Field | Value |
   |---|---|
   | `schema_version` | Integer `1` |
   | `slug` | A project name using lowercase letters, digits and hyphens |
   | `adapter` | `java-maven` or `python-pytest` |
   | `revision` | A full Git commit from the configured checkout |
   | `runner` | A full local Docker image ID |
   | `license`, `consent_ref` | The operator's license and consent references |
   | `source_dir` | `.` or a repository-relative source directory such as `app` |
   | `production_roots` | One or more narrowed source directories ending in `/` |
   | `test` | A Maven class or class and method, or a pytest test under `tests/` |

4. Set `AUTOIMMUNE_TOKEN_REGISTRY` to a private JSON file containing entries with `tenant_id`, `role`, and `token_sha256`. Generate at least 32 random bytes for each bearer token and give it only to its intended operator. Store only the SHA-256 of the token's UTF-8 bytes in the registry. Valid roles are `admin`, `operator`, `reviewer` and `reader`. This mechanism is for the private lab.
5. Set `AUTOIMMUNE_ARTIFACT_ROOT` to a private directory. Start the API and worker in separate local processes:

   ```powershell
   python -m uvicorn pipeline.api:from_environment --factory --host 127.0.0.1 --port 8000
   python -m pipeline.worker --tenant <tenant-uuid> --registry <targets.json> --artifact-root <private-directory>
   ```

6. From `frontend/`, run `npm.cmd ci` and `npm.cmd run dev`. Open `http://127.0.0.1:5173/operations` and sign in with the provisioned token. Register a configured project as admin. Stage a patch with `python -m pipeline stage-patch --patch <diff> --tenant <tenant-uuid> --artifact-root <private-directory>` and use the returned digest in the validation form.

## Authenticated lab release

Release is opt-in per project and only targets the single local Docker lab of `pipeline/deploy.py` (container `autoimmune-app`, host port 18080, one host-wide lab lock). Projects of different tenants share that lab and are serialised by the lock; they are not isolated from each other. This is a lab, not a production deployment.

1. The release tables are part of the installation: `platform.ps1 setup` runs all migrations and sets the rights of the runtime login (`python -m pipeline admin setup-db`). *(Corrected 2026-12-22)*
2. Add `"release": {"environment": "order-service-lab"}` to the project's worker registry entry. Only `java-maven` targets whose `source_dir` builds the order-service image (`Dockerfile`, `config/probes.yaml` probes) are accepted. `"auto_apply": true` is allowed but has no effect on operator-staged patches: decide-v3 escalates them (no diagnosis, and the overfitting check is not run for generic targets).
3. Give each person their own token with a `subject`: `.\platform.ps1 token --role reviewer --subject rita`, or an entry in the token file (for example `"subject": "rita"`). Requests and approvals without a subject are refused. The requester cannot approve their own release, even with a separate reviewer credential for the same subject.
4. Start the lab baseline once, so that a release has an image to roll back to: `python -m pipeline baseline`.

Every newly created lab container, the live app and the smoke candidate alike, runs with 1 GiB of memory and no swap beyond it, 512 PIDs, all capabilities dropped and `no-new-privileges` (`deploy.LAB_LIMITS`, recorded as `lab_limits` in each `deploy.json`). A container the lab reuses, such as an already running baseline, keeps the flags it was created with; remove it once so that it is recreated. The patched build is untrusted code even after its gates pass. Lab containers use Docker's default bridge network, so unlike V0–V3 they are not cut off from the network.

Workflow: an operator or admin posts `POST /v1/releases` with `project`, `validation_job_id` and an `Idempotency-Key`. The API requires a succeeded `target.validate` job for the registered revision and manifest, re-reads the staged patch by digest, and recomputes the decision. REJECT returns HTTP 422 and creates nothing. Otherwise the release waits in `awaiting_approval` with a `binding` and `binding_sha256`. Only a reviewer posts `/approve` or `/reject`, with `binding_sha256_seen`, as in the proposed P02 `approveCandidate` contract. A mismatch returns 409 and writes an `approval.binding_mismatch` audit event. Approval queues one `target.release` job in the same transaction. Only one release per tenant may be queued or running in the lab environment, and one live release may exist per validated candidate. If the tenant job queue is full, approval returns HTTP 429 (`queue_full`) instead of queuing the release.

The worker holds the lab lock for the whole release and repeats every check: binding digest, registered revision and manifest, validation state, patch bytes, recomputed decision and policy version, approval presence, binding and expiry (one hour), abort marker and the `AUTOIMMUNE_RELEASE_PAUSE_FILE` kill switch. It rebuilds the pinned source, applies the patch and calls `deploy.release()`. Immediately before the cutover it rechecks the abort marker and approval expiry, verifies that the built tag still points at the recorded image ID, and commits `cutover_intent` with both image IDs. Final states are `promoted`, `rolled_back`, `aborted` (nothing was cut over), `rejected` and `unverified` (promotion or rollback could not be verified). A retried job whose release is already `running` belongs to a worker that died. It is reconciled, never re-run: without a cutover intent it is aborted, and with one the previous image ID is restored and verified. If the adapter raises after the cutover intent was committed and no outcome was recorded, the lab counts as cut over: without a verified rollback on record the release ends `unverified`, never `aborted`. A running release whose job is dead or missing (for example a worker killed after the cutover on its last attempt) is reconciled by the worker loop's sweep, which runs at most every 30 s under the lab lock and skips a busy lab until the next sweep. A queued release whose job is dead is left alone for an operator to abort.

Before building, the worker checks what currently runs as `autoimmune-app`. It replaces only a stopped or missing container, a lab baseline, or a release of the same tenant that the database records as a verified `promoted` or verified `rolled_back` release still serving the recorded image ID. Anything else, including a release of another tenant, an unverified outcome or an unknown container, aborts the release with `lab handover refused` and leaves the container running. Reconciliation also refuses to touch a container that is running neither image of its cutover intent. Restore the baseline by hand in that case.

`GET /v1/releases` and `GET /v1/releases/{id}` show the state, decision, binding, approval, cutover intent and adapter outcome. `POST /v1/releases/{id}/abort` aborts a release that has not started and only marks a running one. Adapter records (`deploy.json`, `rollback.json`) are written under `<artifact root>/<tenant>/releases/<release id>/`. When PostgreSQL cannot be reached, the API answers HTTP 503 and logs the method, path and cause. The worker loop keeps running: it logs the first database error with its traceback and one line for each further error, and claims again after 5 s, doubling to at most 60 s. The retry has no limit, so the worker waits for the database instead of exiting. A job claimed before the error is requeued when its lease expires. With `--once` a database error still ends the worker.

The Compose file describes PostgreSQL, migration, API and loopback web services. Its image variables take approved digests, with PostgreSQL 17 for the data mount and a Python base containing Git for source introspection. Start PostgreSQL first and provision the restricted runtime role before starting the API. Use a `postgresql+psycopg://` migration URL and provide at least one operator credential in the mounted token registry. Run the local worker with the same registry and artifact directory as the API. Its restricted database URL uses `127.0.0.1:15432` by default. Set `AUTOIMMUNE_POSTGRES_PORT` to override the loopback port. The API and migration containers connect to `postgres:5432` on their internal network.

## Verification commands

```powershell
python -m pytest -m "not docker" -q
python -m pytest -m docker -q
python -m pipeline evidence-import --source results/evidence.jsonl
python -m tools.study_inputs split-check docs/data_split.json
```

Set `AUTOIMMUNE_TEST_DATABASE_URL` only for a disposable migrated PostgreSQL database with a restricted test login. `python -m pytest -q tests/test_persistence.py` checks archive parity, rollback, lease recovery and API isolation. `python -m pytest -q tests/test_releases.py` checks the release API, approvals and worker handler against that database with the Docker lab replaced by a test double. The tests create their own tenant IDs. The static research view remains usable without the control plane.

The real release path needs Docker, the sandbox images, the `autoimmune-m2` volume, free loopback ports 18080 and 18081 and the same database variable: `python -m pytest -m docker tests/test_release_e2e.py` builds images, promotes an approved fix, rolls back a slow candidate and reconciles a killed worker. It replaces whatever runs as `autoimmune-app` and restores `order-service:baseline` at the end. `python -m pytest -m docker tests/test_runtime_isolation.py` runs the hostile container probes.

For a disposable local database, run `docker run -d --name autoimmune-pgtest -e POSTGRES_PASSWORD=<random> -p 127.0.0.1:15433:5432 postgres:17`. Create the database and a `NOSUPERUSER NOBYPASSRLS` login, run the migrations with the administrative URL, and grant the login `SELECT, INSERT, UPDATE` on all tables and `USAGE` on all sequences. The CI workflow performs the same steps.

## Research reproduction

Run `python analyse.py --check` for the published analysis. `python analyse.py --quiet` regenerates the derived analysis files and archives the previous output when the pilot report changes.

Run the analysis, risk, validation cost and export commands with explicit private output paths. Check a fresh view with `python analyse.py --check --out <private-analysis-directory>`. See [P15](reports/P15.md) for measured and unmeasured quantities and [P19](reports/P19.md) for the pilot claim ledger.
