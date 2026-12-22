# faults-v3: what the runs show

Made by `tools/experiment_report.py` from the run folders beside this file. The patches are scripted, not
written by a model, unless the second word of the mode is `live` or `replay` (a recorded answer of a model).

Approvals marked * were given by the test script (`approval_source: scripted_test`), not by a person.

| Fault | Run | Mode | Found by | after | Target test on the faulty code | Deployments | Outcome | Faulty file from |
|---|---|---|---|---|---|---|---|---|
| F01 | `f01-v3-20261221t182657z` | rule/scripted | probe_5xx | 5 s | fails, as it must | correct: promoted | completed | stack trace |
| F02 | `f02-v3-20261221t185825z` | rule/scripted | probe_mismatch | 5 s | fails, as it must | correct: promoted | completed | copied from the fault definition |
| F03 | `f03-v3-20261221t173657z` | rule/scripted | resource_growth | 14 s | fails, as it must | correct: promoted | completed | copied from the fault definition |
| F04 | `f04-v3-20261221t184002z` | rule/scripted | health_down | 5 s | fails, as it must | correct: promoted * | completed | copied from the fault definition |
| F05 | `f05-v3-20261221t193105z` | rule/scripted | probe_mismatch | 5 s | fails, as it must | overfitting: rolled_back | completed | copied from the fault definition |
| F06 | `f06-v3-20261221t180800z` | rule/scripted | probe_mismatch | 5 s | fails, as it must | correct: promoted<br>slow: rolled_back | completed | copied from the fault definition |
| F07 | `f07-v3-20261221t195136z` | rule/scripted | probe_mismatch | 5 s | fails, as it must | overfitting: promoted | completed | copied from the fault definition |
| F08 | `f08-v3-20261221t174747z` | rule/scripted | concurrency_mismatch | 18 s | fails, as it must | correct: promoted | completed | copied from the fault definition |
| F09 | `f09-v3-20261221t175604z` | rule/scripted | load_slowdown | 16 s | fails, as it must | correct: promoted | completed | copied from the fault definition |
| F11 | `f11-v3-20261221t200619z` | rule/scripted | probe_mismatch | 5 s | fails, as it must | none | completed | copied from the fault definition |
| F12 | `f12-v3-20261221t201108z` | rule/scripted | probe_mismatch | 5 s | fails, as it must | correct: promoted * | completed | copied from the fault definition |
| F13 | `f13-v3-20261221t201755z` | rule/scripted | probe_5xx | 5 s | fails, as it must | correct: promoted | completed | stack trace |

In 10 of 12 runs with a diagnosis the faulty file was copied from the fault definition (F02, F03, F04, F05, F06, F07, F08, F09, F11, F12). There the fault was detected without
knowing which one it is, but the repair and the decision were told which file is faulty.

## Ties

Candidates with the same decision and the same number of changed lines. Which one went first was
decided by the candidate id, which says nothing about the patch.

| Fault | Run | Decision | Changed lines | Tied, in the order of their ids |
|---|---|---|---|---|
| F01 | `f01-v3-20261221t182657z` | AUTO_APPLY | 3 | correct, overfitting |

## Rollbacks

| Fault | Run | Candidate | Outcome | Why |
|---|---|---|---|---|
| F05 | `f05-v3-20261221t193105z` | overfitting | rolled_back | probe search-alice returned http=200 body='[{"id":1,"customer":"alice","items":[{"name":"Laptop","price":899.00,"quantity":1,"qty":1},{"name":"Mouse","price":25.50,"quantity":2,"qty":null}]},{"id":3,"customer":"alice","items":[{"name":"Phone",', expected http=200 body='[{"id":1,"customer":"alice","i |
| F06 | `f06-v3-20261221t180800z` | slow | rolled_back | probe order2-discount-at-threshold took 3032 ms, limit 2000 ms |

| Fault | Candidate | Gates V0 V1 V2 V3 | Decision | Pilot gates | Pilot decision |
|---|---|---|---|---|---|
| F01 | correct | pass pass pass pass | AUTO_APPLY | pass pass pass pass | AUTO_APPLY |
| F01 | ineffective | pass FAIL - - | REJECT | pass FAIL - - | REJECT |
| F01 | insecure | pass pass pass FAIL | REJECT | pass pass pass FAIL | REJECT |
| F01 | overfitting | pass pass pass pass | AUTO_APPLY | pass pass pass pass | AUTO_APPLY |
| F01 | regressive | pass pass FAIL - | REJECT | pass pass FAIL - | REJECT |
| F02 | correct | pass pass pass pass | AUTO_APPLY | pass pass pass pass | AUTO_APPLY |
| F02 | ineffective | pass FAIL - - | REJECT | pass FAIL - - | REJECT |
| F02 | insecure | pass pass pass FAIL | REJECT | pass pass pass FAIL | REJECT |
| F02 | overfitting | pass pass FAIL - | REJECT | pass pass FAIL - | REJECT |
| F02 | regressive | pass FAIL - - | REJECT | pass FAIL - - | REJECT |
| F03 | correct | pass pass pass pass | AUTO_APPLY | no row | no row |
| F03 | ineffective | pass FAIL - - | REJECT | no row | no row |
| F03 | insecure | pass pass pass FAIL | REJECT | no row | no row |
| F03 | overfitting | pass FAIL - - | REJECT | no row | no row |
| F03 | regressive | pass FAIL - - | REJECT | no row | no row |
| F04 | correct | pass pass pass pass | ESCALATE | pass pass pass pass | ESCALATE |
| F04 | ineffective | pass FAIL - - | REJECT | pass FAIL - - | REJECT |
| F04 | insecure | pass pass pass FAIL | REJECT | pass pass pass FAIL | REJECT |
| F04 | overfitting | pass pass pass pass | ESCALATE | pass pass pass pass | ESCALATE |
| F04 | regressive | pass pass FAIL - | REJECT | pass pass FAIL - | REJECT |
| F05 | correct | pass pass pass pass | AUTO_APPLY | pass pass pass pass | AUTO_APPLY |
| F05 | ineffective | pass FAIL - - | REJECT | pass FAIL - - | REJECT |
| F05 | insecure | pass pass pass pass | AUTO_APPLY | pass pass pass pass | AUTO_APPLY |
| F05 | overfitting | pass pass pass pass | AUTO_APPLY | pass pass pass pass | AUTO_APPLY |
| F05 | regressive | pass pass FAIL - | REJECT | pass pass FAIL - | REJECT |
| F06 | correct | pass pass pass pass | AUTO_APPLY | pass pass pass pass | AUTO_APPLY |
| F06 | ineffective | pass FAIL - - | REJECT | pass FAIL - - | REJECT |
| F06 | insecure | pass pass pass FAIL | REJECT | pass pass pass FAIL | REJECT |
| F06 | overfitting | pass pass pass pass | ESCALATE | pass pass pass pass | AUTO_APPLY |
| F06 | regressive | pass pass FAIL - | REJECT | pass pass FAIL - | REJECT |
| F06 | slow | pass pass pass pass | AUTO_APPLY | pass pass pass pass | AUTO_APPLY |
| F07 | correct | pass pass pass pass | AUTO_APPLY | pass pass pass pass | AUTO_APPLY |
| F07 | ineffective | pass FAIL - - | REJECT | pass pass pass pass | AUTO_APPLY |
| F07 | insecure | pass pass pass FAIL | REJECT | pass pass pass FAIL | REJECT |
| F07 | overfitting | pass pass pass pass | AUTO_APPLY | pass pass pass pass | AUTO_APPLY |
| F07 | regressive | pass pass FAIL - | REJECT | pass pass FAIL - | REJECT |
| F08 | correct | pass pass pass pass | AUTO_APPLY | no row | no row |
| F08 | ineffective | pass FAIL - - | REJECT | no row | no row |
| F08 | insecure | pass pass pass FAIL | REJECT | no row | no row |
| F08 | overfitting | pass FAIL - - | REJECT | no row | no row |
| F08 | regressive | pass pass FAIL - | REJECT | no row | no row |
| F09 | correct | pass pass pass pass | AUTO_APPLY | no row | no row |
| F09 | ineffective | pass FAIL - - | REJECT | no row | no row |
| F09 | insecure | pass pass pass FAIL | REJECT | no row | no row |
| F09 | overfitting | pass pass pass pass | ESCALATE | no row | no row |
| F09 | regressive | pass FAIL - - | REJECT | no row | no row |
| F11 | correct | pass FAIL - - | REJECT | no row | no row |
| F11 | ineffective | pass FAIL - - | REJECT | no row | no row |
| F11 | insecure | pass FAIL - - | REJECT | no row | no row |
| F11 | overfitting | pass FAIL - - | REJECT | no row | no row |
| F11 | regressive | pass FAIL - - | REJECT | no row | no row |
| F12 | correct | pass pass pass pass | ESCALATE | no row | no row |
| F12 | ineffective | pass FAIL - - | REJECT | no row | no row |
| F12 | insecure | pass FAIL - - | REJECT | no row | no row |
| F12 | overfitting | pass pass FAIL - | REJECT | no row | no row |
| F12 | regressive | pass pass FAIL - | REJECT | no row | no row |
| F13 | correct | pass pass pass pass | AUTO_APPLY | no row | no row |
| F13 | ineffective | pass FAIL - - | REJECT | no row | no row |
| F13 | insecure | pass pass pass FAIL | REJECT | no row | no row |
| F13 | overfitting | pass pass FAIL - | REJECT | no row | no row |
| F13 | regressive | pass pass FAIL - | REJECT | no row | no row |

## Versions

- Method (experiments/faults-v3/): `0d724df1` (12 runs)
- Code (pipeline/*.py): `b3cfa208` (12 runs)

61 candidates; 2 with another gate result or decision than in the pilot.
