# Pxx — [package] implementation report
- Date/time UTC, human owner, agent/model if used, branch, base HEAD, final HEAD (if committed by human), dirty-state note:
- Dependencies and report paths reviewed:
- Status: VERIFIED_CANDIDATE / PARTIAL / BLOCKED / FAILED (integration reviewer alone promotes to VERIFIED)

## 1. Baseline and findings
Exact file:line, observed defect, reproduction, expected vs actual, severity. Separate existing findings from new changes. No fabricated output.
## 2. Scope and architecture decisions
Files changed and why, interfaces, migrations, security model, assumptions, rejected alternatives. List paths explicitly left untouched.
## 3. Implementation
What genuinely works, compatibility, failure paths, recovery. Link code and artifacts by relative path. List actual data provenance, snapshot/version, hash, config, model and seed where applicable.
## 4. Acceptance matrix
| ID | Criterion | Expected | Actual | PASS/FAIL/NOT_RUN/BLOCKED | Evidence path |
|---|---|---|---|---|---|
## 5. Commands and measurements
Exact command, OS/environment, exit status, stdout/stderr excerpt, elapsed duration, log path. Identify mocked vs integration vs deployed checks. Report all failures and skipped tests. Do not paste secrets or reviewer IDs into public logs.
## 6. Research impact
Affected RQ and claim IDs; findings vs hypotheses; denominator/population; no data leakage; old/new policy version; limitations and whether confirmatory data is untouched.
## 7. Security and privacy
Threats tested, isolation, auth, secrets checks, sensitive files excluded, unresolved risks.
## 8. Handoff
How to run or reproduce; migration/rollback steps; dependencies for next package; remaining blockers; `git diff --stat`, changed file list; human-review needed.
## 9. Reviewer sign-off (human only)
Reviewer, date, result, notes. Leave blank until independently approved.
