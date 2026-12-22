# Live demo script (about 10–13 minutes, depending on gate speed and how long the approval takes)

## A. One hour before: checklist

> **Phase 1 notice (2026-11-19).** `analyse.py --check` currently reports STALE on purpose: the analysis code is
> now `analyse-v2` and the published `results/` were built by v1 from older evidence. Regenerating replaces
> published tables, which needs the integration owner's approval first (see
> `docs/final_upgrade/reports/PHASE_01_REPORT.md`, section P01.5). Until then do not run `analyse.py` without
> `--out <scratch folder>`. Lab runs should use `--data-dir <scratch folder>` so they do not append to the
> evidence file.
>
> **Update, 2026-12-17:** the STALE status above no longer holds. `results/` has since been regenerated
> (`results/pilot_report.md` reports analysis version `analyse-v3`), and on 2026-12-17 `python analyse.py --check`
> on commit `05eda2c` printed "OK: results/ matches the current inputs" (exit 0).
>
> **Update, 2026-12-21:** `python -m pipeline run` now stores its runs in `lab/` by default, so demonstrations no longer
> add rows to the published evidence. `--data-dir` is only needed for another folder.

Run these in the project folder (PowerShell). Every step must succeed before the demo, except step 2 on a computer without
those containers. Steps 4 and 5 need the team's private `results/` and `runs/` folders, which aren't in Git.

```
# 1. Docker Desktop open and "Engine running"; the second command must end with "Ready."
docker version
.\.venv\Scripts\python -m pipeline preflight --pull

# 2. Stop other projects' containers (they share the laptop's CPU and memory with the gate containers;
#    the audit treats gate timings taken with them running as not clean). These names exist only on the computer where
#    the recorded runs were made; elsewhere, close what `docker ps` shows and you don't need
docker stop observability-grafana observability-promtail observability-loki observability-prometheus observability-backend observability-frontend observability-postgres

# 3. Python environment works and the tests without Docker pass (several minutes; do this the day before)
.\.venv\Scripts\python -m pytest -m "not docker" -q

# 4. Check the reports are current (must print "OK: results/ matches the current inputs";
#    if it prints STALE, don't run analyse.py without an option: that replaces the published tables. Ask the team first),
#    then rebuild the dashboard
.\.venv\Scripts\python analyse.py --check
.\.venv\Scripts\python tools\make_dashboard.py

# 5. Open the dashboard in the browser and leave the tab open
start results\dashboard.html
```

Also: plug in the charger, turn off sleep and notifications, make the terminal font large (Ctrl + mouse wheel),
and open two terminal windows in the project folder.

## B. The demo

| Time | You do | You say |
|---|---|---|
| 0:00 | Terminal 1: start the live run (command below) | "AutoImmune is a self-healing pipeline prototype for a Java microservice. I'm injecting a seeded configuration fault now: one flag flipped in application.properties makes the health check report DOWN. Detection, the four gates, the decision, deployment and the health window run automatically. This fix edits a sensitive config file, so the policy will stop once and ask me to approve. In this demo the diagnosis is rule-based and the candidate patches are hand-built, so no AI is used." |
| 0:30 | Switch to the **dashboard**, **System Overview** tab (the first tab, open by default) | "While it runs, here is the candidate-level evidence from every run that produced patch candidates. Runs that failed before that are listed in the run ledger, results\runs.csv. The counts, gate statistics and policy tables are regenerated from the raw run records by analyse.py. The test status and limitations panels come from our audit file, docs\audit\acceptance.json." |
| 1:30 | Dashboard: **Validation Gates** tab | "Four gates in an isolated Docker sandbox with no network: V0 the patch applies and compiles, V1 target test, V2 full test suite, V3 Semgrep security scan. Each catches a different bad patch: ineffective at V1, regressive at V2, insecure at V3." |
| 3:00 | Dashboard: **Evidence & Analytics** tab, "Policy Comparison (B0 – B3)" section, scripted cohort | "Same hand-built patches, different policies. We have 38 unsafe candidate units: hand-built unsafe patches for six faults, with F01, F04 and F06 each run under two diagnosis modes. With compile plus the target test only, 29 of 38 would be auto-applied. Adding the full suite, 20. Our full policy, 11. No correct patch was rejected: 0 of 9." |
| 4:00 | Back to terminal 1: point at the stage lines | "It detected the fault within seconds. F04 has no stack trace, so in this rule-mode demo the faulty file is taken from the fault definition. That is oracle localisation, not a real diagnosis: the terminal shows oracle_localisation=True, and these runs are left out of our diagnosis accuracy numbers. Now it is gating 5 candidate patches." |
| ~5:30–8:30 (when the gates finish) | **HUMAN APPROVAL REQUIRED** appears | "This patch edits a sensitive config file, so the policy will not auto-apply it. It asks a human." Let the examiner read the diff. Type **approve**. |
| approve + about 30 s | Run continues: deploy and health window | "It builds a new image, smoke-tests it side by side, swaps it in, and watches health and latency for 30 s. If anything breaches, it swaps back automatically." |
| approve + about 1 min | Final summary: **PROMOTED** | "Promoted. Note the wording: the health window passed. The pipeline does not claim the patch is correct." |
| next | Dashboard: **Deployment & Rollback** tab (the approvals are on the separate **Human Approval** tab) | "We also demonstrated automatic rollback: a planted slow patch passed all four gates, then breached the 2-second latency limit and was rolled back in about 5 seconds, and we verified the old image was really restored. It was a staged test, not a real catch." |
| +1 min | Dashboard: **Evidence & Analytics** tab, scroll to the "Known Limitations" section | "Our key finding: wrong patches can pass every gate. Five of our six hand-built overfitting patches passed V0 to V3; only F02's was stopped, at V2. Our independent oracle, with hidden tests the pipeline never sees, found two AI patches that passed every gate and were auto-deployed but are incorrect. Tests alone cannot prove a fix is correct." |

Timings from the recorded F04 runs: the prompt appeared 5 min 34 s into `f04-rule-scripted-20261108t175754z` and
8 min 20 s into `f04-rule-scripted-20261108t205508z`. After approve, PROMOTED came 46 s later in the first run and
61 s later in the second, which also ran the side-by-side smoke test (build, smoke test, swap, then the 30 s window).

The dashboard cells that used to be typed in by hand (approvals subtext, model list, unit total, survivor decisions) are now
computed from the evidence. `results\pilot_report.md` has the same numbers in table form.

**Live run command (F04, human approval in the middle; about 5.5–8.5 min to the prompt, then about 1 min after you
approve; the two recorded runs took 9.9 min and 17.9 min in total, the difference being time spent at the prompt
and slower gates):**
```
.\.venv\Scripts\python -m pipeline run --fault F04 --diag-mode rule --patch-mode scripted
```
At the prompt, type only `approve` and press Enter. **Do not paste anything else.**

**If you have less than 10 minutes, use F01 instead (about 6 min, no prompt):**
```
.\.venv\Scripts\python -m pipeline run --fault F01 --diag-mode rule --patch-mode scripted
```

**Optional second live run, rollback (the recorded run took about 22 min, because it still gates all 6 F06
candidates before deploying the slow one; do not start it live unless you have that time):**
```
.\.venv\Scripts\python -m pipeline run --fault F06 --diag-mode rule --patch-mode scripted --candidate F06-scripted-7509cb64
```

## C. If something fails live
Stay calm and say: *"A failed run is recorded too: if a step raises an error, the pipeline writes error.json and
marks the run as 'error'. A run stopped with Ctrl+C is recorded as interrupted, and `python -m pipeline recover --apply` closes one whose process was killed."* Then show
the recorded runs:

| Show | Where |
|---|---|
| Human approval, then deploy | `runs\f04-rule-scripted-20261108t175754z\F04-scripted-835a25e8\approval.json` and `deploy.json` |
| Rollback | `runs\f06-rule-scripted-20261108t201808z\F06-scripted-7509cb64\rollback.json` |
| Full run summary | `runs\f01-rule-scripted-20261108t174806z\summary.json` |
| All tables | `results\pilot_report.md` |

Open a file quickly: `notepad runs\f06-rule-scripted-20261108t201808z\F06-scripted-7509cb64\rollback.json`

Common fixes:
- `failed to connect to the docker API`: Docker Desktop isn't running. Start it and wait for "Engine running".
- `No Python at ...`: run `py -3.12 -m venv .venv` then `.\.venv\Scripts\pip install -r requirements-dev.txt`.
- The run stops at step 2 or 3: open `lab\runs\<run_id>\error.json` for the real cause. The recorded step 2 stops were
  Docker build errors: restart Docker Desktop, wait for "Engine running", then rerun. The pipeline replaces
  the healthy `autoimmune-app` by itself. If an earlier run was cut off, add `--recover` to the command. A container of a
  platform release or of somebody else is left alone and the run is refused: see `docs/upgrade/CRASH_RECOVERY_GUIDE.md`.

## D. Likely viva questions, with honest answers

**Is the AI fixing the bugs?**
The AI is used only for diagnosis and drafting patches. Small local models (qwen2.5-coder 7b and 1.5b) produced no
patch that passed the target test. With gpt-oss-120b, 7 patches passed all four gates and 5 were auto-applied under our
policy. The oracle labels 4 of those 7 correct, including all three auto-applied F06 patches; one of them was deployed
and promoted. Two were wrong yet still auto-deployed and promoted: a null-only guard on F01, and a health check forced
to "UP" on F04 after a misdiagnosis. So the AI can fix bugs, but passing the tests does not prove a fix is correct.
The live demo uses no AI: hand-built candidates, so every gate and decision branch shows up in a controlled way, and
rule-mode diagnosis. In rule mode F01 is located from its stack trace. F04 and F06 have no stack trace, so the faulty
file is copied from `faults/<id>/fault.json`. That is oracle localisation, not a diagnosis: it is flagged
oracle_localisation=true and left out of our diagnosis accuracy numbers.

**Why not let the AI decide too (an agent)?**
For safety and auditability: every decision is deterministic code with written reasons, so it can be checked and
reproduced.

**How do you know the sandbox is isolated?**
A test runs inside the sandbox and tries DNS, TCP and HTTPS: all are blocked. A control run on a normal network
succeeds, which proves the test can detect access (`docs/audit/isolation_test.txt`).

**How do you know a patch is really correct?**
An independent oracle (`tools/oracle.py`) runs hidden tests the pipeline never sees, plus a performance test and a
security check. It labelled 32 of the 52 AI patches; the others were never tested by it. The hand-built patches of F02,
F05 and F07 carry labels without a record of such a run. All are machine labels; a two-person human review is still pending.

**How do you know rollback works?**
In `f06-rule-scripted-20261108t201808z` a planted slow patch passed every gate and a side-by-side smoke test, was
deployed, breached the 2000 ms limit (3015 ms) and was rolled back in 5.1 s. The restored image ID matched the previous
one. It is a staged test, not a real incident.

**What's novel?**
Not repair or rollback by themselves. We measure what each layer of evidence catches on the same patches, and we show
honestly where tests fail (overfitting).

**What are the limitations?**
Six seeded faults evaluated on one service (12 fault packages exist; AI patches only on F01, F04 and F06), no held-out
faults, oracle labels not yet reviewed by two people, small samples (differences are not statistically established),
laptop deployment rather than a production canary, and only four human approval decisions, all on the same F04 config
patch (one reject, three approve, per each run's approval.json; `results\approvals.csv` lists the answer as unknown),
made by two team members rather than independent reviewers.
Every model missed F04's configuration root cause, and in rule mode the F04 and F06 diagnosis comes from the fault
definition (oracle localisation), not from the pipeline.

**What would you do next?**
Blind two-person label review, about 10 more held-out faults, escalate when gate-passing patches disagree, treat
health-check code as sensitive, and repeat trials with more models.
