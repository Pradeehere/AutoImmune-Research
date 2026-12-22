# Demonstration guide

For the person presenting AutoImmune. Commands are for PowerShell, in the project folder. Scenarios A to E were run on 21 December 2026 in a separate copy of the project, and the times are from those runs.

## One hour before

On a computer that never ran AutoImmune, do the [setup in the README](../../README.md#setup) first.

```powershell
.\.venv\Scripts\python -m pip install -r requirements-platform.txt
.\.venv\Scripts\python -m pipeline preflight --pull     # must end without a problem
.\.venv\Scripts\python -m pipeline status               # must end with "none, the lab is ready"
.\platform.ps1 setup --demo                             # write down the tokens; they are shown once
.\.venv\Scripts\python -m pipeline baseline
.\platform.ps1 start
.\platform.ps1 status                                   # must show no line with PROBLEM
```

Plug in the charger, switch off sleep, and close other programs that use Docker. Run one demonstration at a time: the lab runs one app, and a second run is refused.

**Show A to D and H before E.** They put the healthy app back at the end. E leaves its release running, and a pipeline run refuses to replace it. To show them after E, run `docker rm -f autoimmune-app` and `.\.venv\Scripts\python -m pipeline baseline` first.

Always say this: **the diagnosis is rule-based and the patches are hand-built. No AI model runs in these demonstrations.**

Demonstration runs are stored in `lab\`, which isn't part of the research evidence and isn't in Git.

## A. A fault is repaired automatically (7 minutes)

```powershell
.\.venv\Scripts\python -m pipeline run --fault F01 --diag-mode rule --patch-mode scripted
```

- Five candidate patches are checked. Three are rejected; two pass.
- The smallest passing patch (3 lines) is deployed, watched and **promoted**.
- Say: "Promoted means it stayed healthy for the whole health window. It does not prove that the patch is correct."

## B. A person has to decide (9 minutes plus your answer)

```powershell
.\.venv\Scripts\python -m pipeline run --fault F04 --diag-mode rule --patch-mode scripted
```

- The fix changes `application.properties`, a sensitive file, so the result is ESCALATE.
- The program stops and waits. Read the patch and type `approve`.
- The patch is deployed and promoted.

In the recorded test run the answer came from a test script and is stored as `scripted_test`. It isn't counted as a human approval.

## C. A bad patch is rolled back (8 minutes)

```powershell
.\.venv\Scripts\python -m pipeline run --fault F06 --diag-mode rule --patch-mode scripted --candidate F06-scripted-7509cb64
```

- This patch passes every check but is planted to be slow.
- One request took 3,015 ms; the limit is 2,000 ms.
- The version from before the patch was back and verified after **8.8 seconds**. That is the faulty version, not a repaired one: a rollback undoes a release, it doesn't fix the fault. The run then puts the healthy app back.
- Say: "This rollback was staged."

## D. The program is killed in the middle (7 minutes, or 1 minute for the short form)

Start scenario A. Close its window when it says that it is deploying. For the short form, close it as soon as the faulty app runs. Then:

```powershell
.\.venv\Scripts\python -m pipeline status            # the open run and what was left behind
.\.venv\Scripts\python -m pipeline recover           # the plan; changes nothing
.\.venv\Scripts\python -m pipeline recover --apply
```

The run is recorded as interrupted and the healthy app is back in about 8 seconds.

## E. The console with two people (5 to 8 minutes)

1. Open http://127.0.0.1:8080/operations and sign in as the operator.
2. Patches → Upload a patch → `.autoimmune\demo-patches\correct.diff`.
3. Validate it for `orders-demo`. The job page shows each gate as it finishes; the whole validation took 3.5 to 5.5 minutes.
4. Reload the page and open it in a second tab: both show the same job.
5. Request a release. The operator can't approve it.
6. Sign out, sign in as the reviewer, open Approvals, read the evidence and approve.
7. The release is promoted about a minute later. With `slow.diff` it is rolled back instead.

From upload to result it took 283 and 444 seconds in two runs of `correct.diff`, and 325 seconds for `slow.diff`.

To show the alerts as well, run `.\platform.ps1 watch --backup-days 0` in a second window and stop the API with Docker Desktop. The second check after that reports it. Run `.\platform.ps1 start` to bring the API back; the next good check reports that it is solved. Without `--backup-days 0`, a computer without a backup reports that too.

## F. Security (3 minutes)

| Do | Result |
|---|---|
| Try to sign in with a wrong token eleven times within a minute | The last tries are refused for a while (HTTP 429) |
| Approve your own release request | Refused |
| Open http://127.0.0.1:8080/docs | Not found: the API documentation isn't public |
| `docker inspect autoimmune-app` during a release | Not root, read-only files, no extra rights |

## G. On a phone

Use the browser's device view at 390 px, for example Ctrl+Shift+M in Chrome's developer tools. Show the menu, a list, one record and an approval. No real phone was tested.

## H. A fault that only parallel requests show (11 minutes)

```powershell
.\.venv\Scripts\python -m pipeline run --fault F08 --diag-mode rule --patch-mode scripted --experiment faults-v4 --data-dir lab\faults-v4
```

- F08 is a race: single requests look healthy, and the published pilot never noticed it.
- The new method calls the lookup from three threads in an isolated copy and finds it. Then it repairs it like any other fault.
- Each of the 12 faults was detected this way with the forerunner `faults-v3`; F11 was repaired with `faults-v4`, see [Fault coverage](FAULT_EXPANSION_PLAN.md#results). `--data-dir` keeps the demonstration apart from the recorded experiment in `post_freeze\faults-v4\`.

## If something goes wrong

- `.\platform.ps1 logs` shows the last lines of every part.
- `.\.venv\Scripts\python -m pipeline preflight` explains Docker problems.
- [CRASH_RECOVERY_GUIDE.md](CRASH_RECOVERY_GUIDE.md) covers the rest.
- As a fallback, show the recorded results in `docs\upgrade\evidence\scenarios\` and the screenshots next to it.

## Afterwards

```powershell
.\.venv\Scripts\python -m pipeline cleanup --older-than-days 0     # lists the demo images; add --apply to remove them
.\platform.ps1 stop
```

Keep this order: `cleanup` asks the platform's database which images a release still needs, so the platform must be running. Start it only when no run, check or release is in progress. Without `--older-than-days 0` it leaves out everything from the last 24 hours.
