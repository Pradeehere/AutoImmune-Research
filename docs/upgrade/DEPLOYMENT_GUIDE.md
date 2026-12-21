# Installing and running AutoImmune

There are three ways to run it. Pick the smallest one that does what you need.

| You want to | Use | Needs |
|---|---|---|
| Look at the recorded research | [1. Research console](#1-research-console-only) | Node 24 |
| Watch a fault being repaired | [2. Local demonstration](#2-local-demonstration-of-a-repair) | Python 3.12, Docker Desktop |
| Sign in, upload, approve and release patches | [3. Full platform](#3-full-platform) | Python 3.12, Docker Desktop, Git |

All commands are for PowerShell, run in the project folder.

## 1. Research console only

```powershell
cd frontend
npm.cmd ci
npm.cmd run build
npx.cmd vite preview --port 4174 --strictPort
```

Open http://localhost:4174. Everything on these pages is recorded evidence; nothing is live. The Operations page needs way 3.

## 2. Local demonstration of a repair

Prepare once:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-platform.txt
.\.venv\Scripts\python -m pipeline preflight --pull
```

`preflight` names everything that is missing. If it reports the Maven cache, fill it with the `docker run` command in the [README](../../README.md#setup-and-tests).

Run a repair. `--data-dir` keeps the demonstration out of the research evidence:

```powershell
.\.venv\Scripts\python -m pipeline run --fault F06 --diag-mode rule --patch-mode scripted --data-dir $env:TEMP\autoimmune-demo
```

This uses rule-based diagnosis and hand-built patches. **It isn't an AI repair, and should not be presented as one.** The four demonstrations are in the [demo guide](FINAL_DEMO_GUIDE.md).

## 3. Full platform

### Start it

```powershell
.\.venv\Scripts\python -m pip install -r requirements-platform.txt   # also after an update
.\platform.ps1 check              # what this computer still needs
.\platform.ps1 setup --demo       # about 2 minutes the first time
.\.venv\Scripts\python -m pipeline baseline    # the healthy service a release falls back to
.\platform.ps1 start              # about 20 seconds
```

Open http://127.0.0.1:8080/operations and sign in with a token that `setup` printed. **The tokens are shown only once.** Without `--demo`, setup creates no project and no tokens.

### Everyday commands

| Command | What it does |
|---|---|
| `.\platform.ps1 status` | Shows what runs and checks the installation; exit code 1 means a problem |
| `.\platform.ps1 logs` | Last lines of every service and the worker |
| `.\platform.ps1 token --role reviewer --subject rita` | Issues a sign-in token |
| `.\platform.ps1 backup` | Writes one backup file and proves that it restores |
| `.\platform.ps1 restore <file> --yes` | Puts a backup in place; the replaced database is kept |
| `.\platform.ps1 stop` | Lets the worker finish its job, then stops; data is kept |

Roles: `reader` looks, `operator` uploads, validates and requests releases, `reviewer` approves or rejects, `admin` registers projects and can also do an operator's work. Nobody can approve their own request.

### What runs where

| Part | Where | Reachable from |
|---|---|---|
| Web server (nginx) | Container, port 8080 | This computer |
| API | Container, no published port | The web server only |
| PostgreSQL 17 | Container, port 15432 | This computer |
| Worker | Process on the host | Nothing connects to it |

The worker runs on the host because it needs Docker. No container has access to Docker.

Passwords, tokens' digests, patches, logs and backups are under `.autoimmune\`, which Git ignores. Keep that folder private.

### Add your own project

1. Put a manifest and its Git checkout under `.autoimmune\installation\`. `orders-demo.json` there is a working example.
2. Add an entry to `targets.json` in the same folder.
3. Run `.\platform.ps1 stop` and `start`, then register the project on the Projects page as an admin.

Only Java/Maven and Python/pytest projects are supported. Releases work only for the order-service lab. The manifest fields are described in [LOCAL_PLATFORM.md](../final_upgrade/LOCAL_PLATFORM.md).

### HTTPS

```powershell
.\platform.ps1 setup --tls-certificate cert.pem --tls-key key.pem --https-port 8443
.\platform.ps1 start
```

Plain HTTP then only redirects. `--address 0.0.0.0` opens the console to the network; do this only with a real certificate. `--no-tls` goes back.

## Settings

`setup` writes all of these for you. They matter only if you install by hand.

| Setting | Meaning |
|---|---|
| `AUTOIMMUNE_DATABASE_URL` | Restricted database login used by the API and worker |
| `AUTOIMMUNE_MIGRATION_URL`, `AUTOIMMUNE_RUNTIME_PASSWORD` | Used only by `admin setup-db` |
| `AUTOIMMUNE_REGISTRY` | The `targets.json` file |
| `AUTOIMMUNE_ARTIFACT_ROOT` | Folder with patches and release records |
| `AUTOIMMUNE_COOKIE_SECURE` | `1` by default. Chrome and Edge accept the cookie on `127.0.0.1` without HTTPS |
| `AUTOIMMUNE_TRUST_PROXY` | `1` only when nothing but the web server can reach the API |
| `AUTOIMMUNE_API_DOCS` | `1` shows the API documentation on the API port; off by default |
| `AUTOIMMUNE_DATABASE_POOL` | Database connections per process, 10 by default |
| `AUTOIMMUNE_RELEASE_PAUSE_FILE` | While this file exists, the worker deploys nothing |
| `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | Only for live AI runs; kept in `.env` |

The first three can come from a file instead: add `_FILE` to the name and give the path.

## Watch it

`.\platform.ps1 status` is the simplest check: schedule it and react to exit code 1. The Overview page and `GET /v1/status` show the same facts.

**No alerting is included.** These are the suggested limits for the monitoring you connect:

| Signal | Alert when | Why this limit |
|---|---|---|
| `problems` in `/v1/status` | Not empty for 2 minutes | No worker, work waiting over 120 s, or an unverified release |
| Answers with status 500 or higher | More than 1 in 100 over 5 minutes | None occurred in the browser tests |
| `ms` in the access log | 95th percentile above 500 ms for 5 minutes | Measured medians are 5 to 32 ms |
| `streams` in `/v1/status` | Above 100 | Tested up to 120 |
| Free disk space | Below 10 GB | Images and builds need room |
| Newest backup | Older than 24 hours | Decides how much work can be lost |

The API writes one JSON line per request with its ID, route, status, time, workspace and role. It never logs tokens, query strings or bodies.

## Update to a new version

```powershell
.\platform.ps1 backup
.\platform.ps1 stop
.\.venv\Scripts\python -m pip install -r requirements-platform.txt
.\platform.ps1 setup        # rebuilds and migrates; keeps ports, passwords and data
.\platform.ps1 start
```

To go back, use the old version of the code with `restore <file> --yes`. A newer database is not converted back.

## What is missing for a public production service

These need decisions or accounts outside this project. None of them was tested.

| Missing | Needed for |
|---|---|
| Server, host name and certificate from a public authority | Any use from another computer |
| PostgreSQL on its own machine, with backups stored elsewhere | Surviving the loss of this computer |
| Alert delivery (mail, chat or pager) | Someone noticing a problem |
| Identity provider (single sign-on) | More than a few users; today every person gets a token by hand |
| A real target environment | Releases go to one local container, not to a live service |
| Separate, dedicated worker machine | Keeping patch builds away from other work |
| Image registry with signed images | Installing the same build on several machines |
| First run of the CI workflows on GitHub | They pass a syntax check only; nothing has been pushed |
