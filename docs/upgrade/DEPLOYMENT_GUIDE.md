# Installing and running AutoImmune

There are three ways to run it. Pick the smallest one that does what you need.

| You want to | Use | Needs |
|---|---|---|
| Look at the recorded research | [1. Research console](#1-research-console-only) | Node 24 |
| Watch a fault being repaired | [2. Local demonstration](#2-local-demonstration-of-a-repair) | Python 3.12, Docker Desktop, Git |
| Sign in, upload, approve and release patches | [3. Full platform](#3-full-platform) | Python 3.12, Docker Desktop, Git |

All commands are for PowerShell, run in the project folder. Windows blocks scripts such as `platform.ps1` until you allow them, once for your Windows account:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

## 1. Research console only

```powershell
cd frontend
npm.cmd ci
npm.cmd run build
npx.cmd vite preview --port 4174 --strictPort
```

Open http://localhost:4174. Everything on these pages is recorded evidence; nothing is live. The Operations page needs way 3. Ctrl+C ends the console, and `cd ..` brings you back to the project folder.

## 2. Local demonstration of a repair

Prepare once:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-platform.txt
.\.venv\Scripts\python -m pipeline preflight --pull
```

`preflight` names everything that is missing. If it reports the Maven cache, fill it with the `docker run` command in the [README](../../README.md#setup). Run that command again if it was cut off or if `app/pom.xml` changed: `preflight` notices an empty cache, not an incomplete one.

Run a repair. The run is stored in `lab\`, apart from the research evidence:

```powershell
.\.venv\Scripts\python -m pipeline run --fault F06 --diag-mode rule --patch-mode scripted
```

This uses rule-based diagnosis and hand-built patches. **It isn't an AI repair, and should not be presented as one.** The demonstrations are in the [demo guide](FINAL_DEMO_GUIDE.md).

F01, F04 and F06 work this way. For any of the 12 faults, add `--experiment faults-v4`; see [Fault coverage](FAULT_EXPANSION_PLAN.md).

## 3. Full platform

### Start it

First do "Prepare once" from [way 2](#2-local-demonstration-of-a-repair), including the Maven cache. `check` names what is missing. `setup` stops while the platform itself lacks something; what only Java projects need is a note, except that `--demo` needs the Maven image. Use a `git clone` of the project, not a ZIP file. Then:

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
| `.\platform.ps1 status` | Shows what runs and checks the installation. Any exit code other than 0 means a problem |
| `.\platform.ps1 watch --restart-worker` | Keeps checking, reports every change and restarts a worker that ended by itself |
| `.\platform.ps1 autostart on` | Starts the platform and `watch` whenever you sign in to Windows. It writes one file into your Startup folder; `autostart off` deletes it. Docker Desktop must start at sign-in too |
| `.\platform.ps1 logs` | Last lines of every service and the worker |
| `.\platform.ps1 token --role reviewer --subject rita` | Issues a sign-in token and prints its ID |
| `.\platform.ps1 token-list` | Shows every token's ID, role, person, end date and whether it is revoked, never the token itself |
| `.\platform.ps1 token-revoke <ID>` | Ends a token and the browser sessions made with it at once. Use it when a token was lost or seen by somebody else |
| `.\platform.ps1 backup` | Writes one backup file and proves that it restores. Until then its name ends in `.partial`; such a file is not a backup. A stopped database is started for it |
| `.\platform.ps1 restore <file> --yes` | Puts a backup in place; the replaced database is kept. If anything fails before the last step, nothing has changed. Tokens revoked since then stay revoked, and everybody has to sign in again. A stopped database is started for it. [More](CRASH_RECOVERY_GUIDE.md#restore-a-backup) |
| `.\platform.ps1 stop` | Stops the services and the worker; data is kept. If the worker is still busy after 30 seconds, it says so and everything else stays up: run it again later, or wait longer with `--wait 600` |

Roles: `reader` looks, `operator` uploads, validates and requests releases, `reviewer` approves or rejects, `admin` registers projects and can also do an operator's work. Nobody can approve their own request.

**More than one workspace:** `setup`, `start` and the `token` commands use the workspace that the last `setup` recorded: `setup --workspace <name>` creates one and makes it the usual one. Add `--workspace <name>` to `start` or a `token` command to use another one. One worker serves one workspace.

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

1. Put a manifest and its Git checkout under `.autoimmune\installation\`. After `setup --demo`, `orders-demo.json` there is a working example.
2. Add an entry to the list in `targets.json` in the same folder, for example `{"manifest": "my-app.json", "approved_root": "my-app", "tenants": ["local"]}`. `approved_root` is the folder of the checkout. An order-service project that may be released also needs `"release": {"environment": "order-service-lab"}`. As soon as there are two workspaces, every entry must name the ones that may use it: `"tenants": ["local"]`. An entry without a name is then refused.
3. Run `.\platform.ps1 stop` and `start`, then register the project on the Projects page as an admin.

Only Java/Maven and Python/pytest projects are supported. Releases work only for the order-service lab. The manifest fields are described in [LOCAL_PLATFORM.md](../final_upgrade/LOCAL_PLATFORM.md).

### HTTPS

Put the certificate and its key into a new folder `.autoimmune\tls\`. Git ignores it, so the key can't be committed by accident.

```powershell
.\platform.ps1 setup --tls-certificate .autoimmune\tls\cert.pem --tls-key .autoimmune\tls\key.pem --https-port 8443
.\platform.ps1 start
```

Plain HTTP then only redirects. `--address 0.0.0.0` opens the console to the network; do this only with a real certificate. `--no-tls` goes back.

## Settings

`setup` writes the ones that are needed: the database addresses and passwords, the folders, the ports and the group. The optional ones you set yourself in the window before `start` or `watch`; the table says so. A window that Windows opens itself, for `autostart` or a scheduled task, doesn't know them: see [alerts](#watch-it-and-get-alerts).

| Setting | Meaning |
|---|---|
| `AUTOIMMUNE_DATABASE_URL` | Restricted database login used by the API and worker |
| `AUTOIMMUNE_MIGRATION_URL`, `AUTOIMMUNE_RUNTIME_PASSWORD` | Used only by `admin setup-db` |
| `AUTOIMMUNE_REGISTRY` | The `targets.json` file |
| `AUTOIMMUNE_ARTIFACT_ROOT` | Folder with patches and release records |
| `AUTOIMMUNE_COOKIE_SECURE` | `1` by default. Chrome and Edge accept the cookie on `127.0.0.1` without HTTPS. Only for an API started without Compose |
| `AUTOIMMUNE_TRUST_PROXY` | `1` only when nothing but the web server can reach the API |
| `AUTOIMMUNE_API_DOCS` | Optional. `1` shows the API documentation on the API port; off by default. Only for an API started without Compose: here that port can't be reached |
| `AUTOIMMUNE_DATABASE_POOL` | Database connections per process, 10 by default. In Compose only for the worker |
| `AUTOIMMUNE_RELEASE_PAUSE_FILE` | Optional. While the file with this path exists, the worker deploys nothing |
| `AUTOIMMUNE_GID` | Linux only: the group through which the containers read the private files |
| `AUTOIMMUNE_ALERT_URL` | Optional. Where `watch` sends alerts. Whoever knows the address can post there, so keep it private |
| `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | Only for live AI runs; kept in `.env` |

The first three can come from a file instead: add `_FILE` to the name and give the path.

## Watch it and get alerts

```powershell
$env:AUTOIMMUNE_ALERT_URL = "https://…"            # optional: an incoming webhook of Slack, Teams or Mattermost
.\platform.ps1 watch --restart-worker              # leave this window open; Ctrl+C ends it
```

The first line counts only for that window. For `autostart` and the Windows Task Scheduler, store the address in your Windows account, then sign out and in again:

```powershell
[Environment]::SetEnvironmentVariable("AUTOIMMUNE_ALERT_URL", "https://…", "User")
```

`watch` says in its first line whether alerts go to that address.

Every minute `watch` checks the containers, the console, the database, the worker, the deployed service (`lab`), the free disk space and the age of the newest backup. It asks each part separately and not through the API, so it also notices when the API itself is down.

- A problem is reported when two checks in a row find it, and once more when it is solved. Reports go to the screen, to `.autoimmune\logs\alerts.log` and to the webhook.
- A new installation reports `backup: there is none yet`. Run `.\platform.ps1 backup` once, or add `--backup-days 0` to leave this check out.
- An alert that didn't arrive is sent again with the next check.
- `--restart-worker` starts a worker that ended by itself, at most three times an hour.
- `--once` checks once, reports a problem at the first check and returns exit code 1 for it. Use it with the Windows Task Scheduler or cron. It remembers what it reported, so the same problem isn't sent every time.
- **The computer itself:** if it is off, nobody is told. Only a check from another machine can notice that.

These are suggested limits for a monitoring system you may connect in addition:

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
.\platform.ps1 stop         # go on only when it says "stopped"
# now get the new version of the code, for example with git pull
.\.venv\Scripts\python -m pip install -r requirements-platform.txt
.\platform.ps1 setup        # rebuilds and migrates; keeps ports, passwords and data
.\platform.ps1 start
```

`setup` uses the base images that are already on this computer. To get their security updates too, run this before `setup`:

```powershell
docker pull postgres:17
docker pull python:3.12-bookworm
docker pull node:24-bookworm-slim
docker pull nginxinc/nginx-unprivileged:stable-alpine
```

### Go back to the old version

**These steps follow from the code. They have not been tried with a real change of version yet.** You need the backup from before the update: a newer database is not converted back.

1. Run `.\platform.ps1 stop`.
2. Get the old version of the code, and install its `requirements-platform.txt` as above.
3. Run `.\platform.ps1 setup`. It builds the services from the old code; `restore` and `start` don't do that. If the new version changed the database, `setup` stops with "the migration failed". That is expected here, because the services are already built by then.
4. Run `.\platform.ps1 restore <file> --yes` with the backup from before the update.
5. Run `.\platform.ps1 start`, then `.\platform.ps1 status`.

## What is missing for a public production service

These need decisions or accounts outside this project. None of them was tested.

| Missing | Needed for |
|---|---|
| Server, host name and certificate from a public authority | Any use from another computer |
| PostgreSQL on its own machine, with backups stored elsewhere | Surviving the loss of this computer |
| A check from a second machine, and a person on call | Noticing that the whole computer is down, and acting on alerts |
| Identity provider (single sign-on) | More than a few users; today every person gets a token by hand |
| A real target environment | Releases go to one local container, not to a live service |
| Separate, dedicated worker machine | Keeping patch builds away from other work |
| Image registry with signed images | Installing the same build on several machines |
| A release process | The GitHub checks test every push to `main`, but nothing is built and published from them |
