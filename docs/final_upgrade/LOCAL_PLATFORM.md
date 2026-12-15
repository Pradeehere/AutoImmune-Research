# Private validation platform setup

## Supported workflow

The local control plane registers an operator-configured Git target, records a reported failed test, accepts a checksum for a locally staged patch, and queues validation. The worker checks the pinned source and manifest, runs the candidate gates, and records the outcome. The browser shows the job and committed events. The existing benchmark CLI and research console remain available.

The validation service requires a trusted runner image already present on the Docker host. The image ID in the project manifest must be a full `sha256:` image ID. Maven uses the existing read-only `autoimmune-m2` volume. A Python runner must already contain Python 3.12, pytest and its target dependencies. Host-side source commands read Git objects from a local commit. They do not run target build scripts.

## Local startup

1. Install the platform dependencies from `requirements-platform.txt` into a Python 3.12 virtual environment. Install Git, Node 24 and Docker separately.
2. Provision a local PostgreSQL database. Set `AUTOIMMUNE_DATABASE_URL` to its administrative `postgresql+psycopg://` URL and run `python -m alembic upgrade head`. Provision a separate login with table access and sequence usage. The runtime rejects a superuser or a role with `BYPASSRLS`. Insert the tenant UUID and slug into `tenant` using the administrative connection, then set `AUTOIMMUNE_DATABASE_URL` to the restricted runtime URL.
3. Set `AUTOIMMUNE_REGISTRY` to an operator-controlled JSON file. Each list entry contains `manifest` and `approved_root`, as paths relative to that file or approved absolute paths. Restrict access to the registry and its referenced files. Each manifest contains these fields:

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

The Compose file describes PostgreSQL, migration, API and loopback web services. Its image variables take approved digests, with PostgreSQL 17 for the data mount and a Python base containing Git for source introspection. Start PostgreSQL first and provision the restricted runtime role before starting the API. Use a `postgresql+psycopg://` migration URL and provide at least one operator credential in the mounted token registry. Run the local worker with the same registry and artifact directory as the API. Its restricted database URL uses `127.0.0.1:15432` by default. Set `AUTOIMMUNE_POSTGRES_PORT` to override the loopback port. The API and migration containers connect to `postgres:5432` on their internal network.

## Verification commands

```powershell
python -m pytest -m "not docker" -q
python -m pytest -m docker -q
python -m pipeline evidence-import --source results/evidence.jsonl
python -m tools.study_inputs split-check docs/data_split.json
```

Set `AUTOIMMUNE_TEST_DATABASE_URL` only for a disposable migrated PostgreSQL database with a restricted test login. `python -m pytest -q tests/test_persistence.py` checks archive parity, rollback, lease recovery and API isolation. The tests create their own tenant IDs. The static research view remains usable without the control plane.

## Research reproduction

Run `python analyse.py --check` for the published analysis. `python analyse.py --quiet` regenerates the derived analysis files and archives the previous output when the pilot report changes.

Run the analysis, risk, validation cost and export commands with explicit private output paths. Check a fresh view with `python analyse.py --check --out <private-analysis-directory>`. See [P15](reports/P15.md) for measured and unmeasured quantities and [P19](reports/P19.md) for the pilot claim ledger.
