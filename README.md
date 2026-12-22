# AutoImmune

AutoImmune is a B.Tech research prototype that repairs a running Java service by itself, up to a point. It notices a fault, finds the likely file, tries several patches, tests each one in an isolated container and then decides: reject it, ask a person, or deploy it. A deployed patch is watched, and the previous version comes back if anything gets worse.

**The research question:** how much test evidence is enough to deploy an AI-written patch without a person looking at it, and what does each check catch?

**The short answer from the pilot:** passing every check was not enough. Seven AI-written patches passed every gate, and three of them were wrong. The rules would have deployed five of the seven automatically, and two of those were wrong.

## Start here

| You want to | Command (PowerShell, project folder) |
|---|---|
| Look at the recorded research (Node only) | `cd frontend; npm.cmd ci; npm.cmd run build; npx.cmd vite preview --port 4174 --strictPort` |
| Watch a fault being repaired | `.\.venv\Scripts\python -m pipeline preflight --pull`, then the run in the [demo guide](docs/upgrade/FINAL_DEMO_GUIDE.md) |
| Use the platform with sign-in, approvals and releases | `.\platform.ps1 setup --demo`, then `.\.venv\Scripts\python -m pipeline baseline`, then `.\platform.ps1 start` |

The second and third need the [setup](#setup) first. The first one changes to the folder `frontend`; `cd ..` brings you back.

The [deployment guide](docs/upgrade/DEPLOYMENT_GUIDE.md) explains all three. If a run was cut off, see the [crash recovery guide](docs/upgrade/CRASH_RECOVERY_GUIDE.md). Read the [known limitations](docs/upgrade/KNOWN_LIMITATIONS.md) before you present results. This is a research prototype and not ready for public production use.

## How it works

| Step | What happens |
|---|---|
| 1. Observe and detect | Fixed rules check health, answers, response time and metrics |
| 2. Diagnose | An AI model names the likely file and cause. Without a model, the top line of the error is used |
| 3. Propose patches | The model writes three patches, or prepared ones are used |
| 4. Check | Each patch goes through the four gates below, in Docker without a network |
| 5. Decide | Fixed rules: `REJECT`, `ESCALATE` (a person decides) or `AUTO_APPLY` |
| 6. Deploy | The chosen patch replaces the running version and is watched for 30 seconds |
| 7. Promote or roll back | If a check fails, the previous version is restored and verified |
| 8. Record | Every run writes its evidence as JSON |

| Gate | Passes when |
|---|---|
| V0 | The patch applies and compiles |
| V1 | The test for this fault passes |
| V2 | All existing tests pass |
| V3 | The security scan finds nothing new |

A separate check looks for patches that only fit the test, for example by asking for the exact order number the test uses. It never rejects a patch; it sends it to a person.

The AI model is used in steps 2 and 3 only. Everything else is ordinary code that gives the same answer every time. When a fault leaves no error trace (F04 and F06 in the pilot, most faults in the newer experiment), the mode without a model takes the file from the fault's description. Such runs are marked `oracle_localisation` and never counted as a correct diagnosis.

## Faults

There are 12 prepared faults. The published pilot repairs three of them from start to end: F01, F04 and F06. The separate experiment version `faults-v4` has signals for all 12. With its forerunner `faults-v3` and hand-built patches, one run per fault detected all 12, and for 9 the patch labelled correct was promoted. F11 followed with `faults-v4`, and its patch labelled correct was promoted. In three live AI runs with `faults-v4`, the model's patch was promoted for F13 and F01, and F06's was rejected at gate V0. New runs use `faults-v4`:

```powershell
.\.venv\Scripts\python -m pipeline run --fault F08 --diag-mode rule --patch-mode scripted --experiment faults-v4
```

Its results go to `post_freeze/faults-v4/` ([report](post_freeze/faults-v4/SUMMARY.md)), its live AI runs are in `post_freeze/faults-v4-live/` ([report](post_freeze/faults-v4-live/SUMMARY.md)), those of `faults-v3` to `post_freeze/faults-v3/` ([report](post_freeze/faults-v3/SUMMARY.md)), and neither is mixed with the pilot's. [Fault coverage](docs/upgrade/FAULT_EXPANSION_PLAN.md#results) shows how each fault is found and what each run gave.

## Results of the pilot

The figures come from `results/pilot_report.md`, which `python analyse.py` builds from the raw records. `results/` and `runs/` aren't in Git; the [research console](frontend/) shows the same data.

| | AI-written patches | Hand-built patches |
|---|---|---|
| Patches evaluated | 52 | 47 |
| Rejected | 45 | 26 |
| Sent to a person | 2 | 3 |
| Would be deployed automatically | 5 | 18 |
| ... and were wrong | **2 of 5** | **11 of 18** |

- The hand-built patches test the checks. Most are wrong on purpose, so the two columns are never added together.
- "Wrong" is decided afterwards by hidden tests that the pipeline never sees. No person has checked these labels yet. For F02, F05 and F07 (15 of the hand-built patches, 4 of the 11 wrong ones) no record of such a test run exists; [the integrity report](docs/upgrade/RESEARCH_INTEGRITY_REPORT.md#labels-without-a-record) explains it.
- The 5 patches came from `openai/gpt-oss-120b` (15 attempts). None of the 37 attempts by two small local models passed gate V1.
- Three AI-written repairs were deployed and promoted without a person. The hidden tests confirm the one for F06 and reject the ones for F01 and F04.
- Three rollbacks are recorded. All were planned demonstrations with a slow patch, not real incidents.
- Four times a person decided about a patch, always about the same hand-built one for F04.
- The sample is small: six faults in one service. It shows that the problem exists, not how often it happens.

The [project report](docs/PROJECT_REPORT.md) and the [paper](docs/research/AutoImmune_research_paper.md) have the details, and the [integrity report](docs/upgrade/RESEARCH_INTEGRITY_REPORT.md) says which conclusions the data supports.

## Setup

You need Windows with Docker Desktop, Python 3.12, Node 24 or later, and Git. Get the project with `git clone`, not as a ZIP file: `setup --demo` asks Git which files belong to it.

Windows blocks PowerShell scripts such as `platform.ps1` until you allow them. Do this once for your Windows account:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Create the Python environment new on each computer:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-platform.txt
.\.venv\Scripts\python -m pipeline preflight --pull      # downloads the images and says what is missing
```

The gates run without a network, so the Java libraries must be downloaded once into the Docker volume `autoimmune-m2` (1 to 2 minutes). Repeat this when `app/pom.xml` changes, and when the download was cut off: `preflight` notices an empty volume, not an incomplete one.

```powershell
docker run --rm -v autoimmune-m2:/m2 -v "${PWD}\app:/src:ro" maven:3.9-eclipse-temurin-17 sh -c "cp -r /src /tmp/app && cd /tmp/app && mvn -B -q -Dmaven.repo.local=/m2/repository clean test"
```

For live AI runs, copy `.env.example` to `.env` and enter your provider's address, model and key. Never commit `.env`.

## Tests

```powershell
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest -m "not docker" -q      # no Docker needed
.\.venv\Scripts\python -m pytest -m docker -q            # real containers; replaces autoimmune-app
.\.venv\Scripts\ruff check .
.\.venv\Scripts\python -m mypy
cd frontend; npm.cmd ci; npm.cmd run typecheck; npm.cmd run lint; npm.cmd test; npm.cmd run build; cd ..
```

The database tests need `AUTOIMMUNE_TEST_DATABASE_URL` and are skipped without it. [TEST_RESULTS.md](docs/upgrade/TEST_RESULTS.md) has the last results and the browser checks. GitHub runs the checks without Docker for every push to `main` and every pull request. The Docker checks and a fresh installation of the platform run for pushes to `main`.

## Checking and rebuilding the published tables

This needs the team's private `results/` and `runs/` folders. They aren't in Git, so on a fresh clone these commands stop with an error.

```powershell
.\.venv\Scripts\python analyse.py --check                # says whether results/ fits the recorded evidence
.\.venv\Scripts\python analyse.py --out <new folder>     # builds the tables somewhere else, to compare
```

`python analyse.py` without `--out` replaces the published tables and archives the old ones. Do that only when the team agreed to it. Never write to `docs/audit/baseline_manifest.json`; it is the frozen starting point of the first audit.

The pilot used an older version of the service's libraries. [experiments/pilot-v1](experiments/pilot-v1/README.md) says how to run it with exactly those.

## Documents

| Folder | Content |
|---|---|
| [docs/upgrade/](docs/upgrade/) | **Current** (December 2026): guides, tests, security, performance, limits, audit and scorecard |
| [docs/PROJECT_REPORT.md](docs/PROJECT_REPORT.md), [docs/research/](docs/research/) | The report and the research documents |
| [experiments/](experiments/) | Experiment versions, one folder each |
| `docs/PHASE*.md`, `docs/PLAN.md`, `docs/RUNBOOK.md`, `docs/READINESS_MATRIX.md`, `docs/TRACEABILITY.md`, `docs/audit/`, `docs/final_upgrade/` | A record of earlier work. Commands, counts and status in them are out of date |
| `docs/production/` | A design for a Kubernetes installation that was never built. The notes at the top say what differs from the real system |

## Team

Agni M N, Pradeep S and S Nehal. **Guide:** Mrs. M. Shona
