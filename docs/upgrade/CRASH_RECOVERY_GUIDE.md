# Recovering after a crash

For whoever runs AutoImmune on their own computer. Commands are for Windows PowerShell, from the project folder.

## A research run was interrupted

A power cut, a closed terminal or a killed process can leave the faulty or patched app running and the run open.

```powershell
.\.venv\Scripts\python -m pipeline status            # what is running and what was left open; changes nothing
.\.venv\Scripts\python -m pipeline recover           # the plan; changes nothing
.\.venv\Scripts\python -m pipeline recover --apply   # carries it out
```

Both commands find open runs in `lab\`, `runs\` and every `post_freeze\` folder. `status` ends with the next step to take. After a recovery it says `none, the lab is ready`.

To recover and start a run in one go:

```powershell
.\.venv\Scripts\python -m pipeline run --fault F06 --diag-mode rule --patch-mode scripted --recover
```

### What recovery does

1. It takes the lab lock. The operating system frees that lock when a process ends, so holding it proves that no other run is active.
2. It checks who owns each lab container.
3. It writes `recovery.json` into the interrupted run and closes the run as `interrupted`, never as completed.
4. It starts the healthy baseline and waits until its health check says UP.

Running it twice does no harm.

### What it never touches

- Containers it can't identify, containers of another project copy, and platform releases.
- Published evidence: runs from before this version keep their files byte for byte.

If `status` says a container is `foreign`, look at it yourself (`docker inspect autoimmune-app`) before you remove it.

## The platform was interrupted

| What stopped | What happens | What to do |
|---|---|---|
| The worker during a validation | Its 60-second lease ends and the job starts again, up to 3 attempts | `.\platform.ps1 start` |
| The worker during a release | The next worker reads the recorded cutover, compares it with the running container and finishes the rollback or records the real state | `.\platform.ps1 start` |
| The database | The API answers 503; the worker waits and reconnects | `.\platform.ps1 start` |
| The whole computer | Docker restarts the services; the worker does not start by itself | `.\platform.ps1 start`. `.\platform.ps1 autostart on` does it at every sign-in to Windows, if Docker Desktop starts at sign-in too |
| The deployed service `autoimmune-app`, for example with the computer | It stays stopped, so the next release would be refused. `status` and `watch` report it as `lab` | `docker rm -f autoimmune-app`, then `.\.venv\Scripts\python -m pipeline baseline`. The healthy version runs again; request the last release once more if you want its patch back |

`.\platform.ps1 status` shows every part. Any exit code other than 0 means a problem. `.\platform.ps1 logs` shows the last lines of each service. To be told when something stops, see [alerts](DEPLOYMENT_GUIDE.md#watch-it-and-get-alerts).

A release that ends as `unverified` needs a person: the system could not prove which image is running. Compare the container with the two image IDs on the release page.

## Docker problems

```powershell
.\.venv\Scripts\python -m pipeline preflight          # Docker, images, Maven cache, ports, disk
.\.venv\Scripts\python -m pipeline preflight --pull   # also downloads missing images, with retries
```

| Message | Meaning | What to do |
|---|---|---|
| `FAIL  docker: …` | Docker Desktop is not running | Start it and wait until it says it is running |
| `pull failed …` with `network` or `rate_limited` | The registry can't be reached or refuses more downloads | Try `--pull` again later; nothing was changed |
| `pull failed …` with `authentication` | The registry wants a login | `docker login` |
| `pull failed …` with `disk_full`, or `WARN  disk space` | Little or no space left. A warning alone doesn't stop a run | `.\.venv\Scripts\python -m pipeline cleanup` lists what is safe to remove |
| `volume autoimmune-m2: …` | The Java libraries for the gates are missing | Run the `docker run` command in the [README](../../README.md#setup) |
| `port 18080: used by another program`, or 18081 | The lab needs both ports | Close the program that uses them |

`run` makes the same checks before it starts. TLS checks are never switched off.

## Free disk space

```powershell
.\.venv\Scripts\python -m pipeline cleanup            # lists old release images and scratch folders
.\.venv\Scripts\python -m pipeline cleanup --apply    # removes exactly that list
```

If you use the platform, let it run meanwhile: `cleanup` asks its database which images a release still needs, and lists no image when it can't ask. It never removes containers, volumes, other images, runs, results or the cache.

## Restore a backup

```powershell
.\platform.ps1 restore .autoimmune\backups\<file>.tar         # checks the backup, changes nothing
.\platform.ps1 restore .autoimmune\backups\<file>.tar --yes   # puts it in place
.\platform.ps1 start
```

The backup is prepared in a second database next to the current one. Only when that is complete do the two change names, in one step. If something fails or you press Ctrl+C before that, the platform keeps its current data, and the command says so.

The replaced database is kept under another name. Tokens that were revoked after the backup are revoked again, all browser sessions end, and missing files under `installation\` are brought back. Files that are there aren't overwritten. If the database is stopped, `restore` starts it.

**On a new computer** do the [setup in the README](../../README.md#setup) first. The backup holds no passwords and no settings, so `platform.ps1 setup` makes new ones:

```powershell
.\platform.ps1 setup
Remove-Item .autoimmune\installation\targets.json     # the new, empty list; restore brings yours back
.\platform.ps1 restore <file> --yes
.\platform.ps1 setup --workspace <name>               # the name from the old computer, usually local
.\platform.ps1 start
```

Without the second `setup`, `start` stops: it looks for the workspace of the empty installation. It then lists the names in the backup. Write the name exactly like that, because `setup` creates a workspace that doesn't exist. These steps follow from the code; they have not been tried on a second computer yet.

## How this was tested

| Test | Result on 21 December 2026 |
|---|---|
| Real run killed while the patched app was live, then `recover --apply` | Run recorded as interrupted; baseline UP after 7.5 s |
| Experiment run killed while it checked patches, then `recover --apply` | Run recorded as interrupted; healthy app back and UP after 13.7 s, 30 s in total. A second `recover` found nothing to do |
| Two recoveries at the same moment | One worked; the other was refused because the lab was in use |
| Container of another owner on the lab's name | Refused and left running |
| Lab port in use | Reported before anything changed |
| Worker killed during a real release | The next worker reconciled it (`tests/test_release_e2e.py`) |
| Automatic tests | `tests/test_recovery.py` and `tests/test_cleanup.py`, 33 passed |
