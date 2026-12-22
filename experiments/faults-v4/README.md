# faults-v4: faults-v3 with a visible test for F11 that a patch can pass

**The current version for new runs.** It has the same signals, limits, gates, overfitting check and health window as
[faults-v3](../faults-v3/README.md), which explains them. A test compares the two (`tests/test_experiments.py`).

```powershell
.\.venv\Scripts\python -m pipeline run --fault F08 --diag-mode rule --patch-mode scripted --experiment faults-v4
```

Results go to `post_freeze/faults-v4/`. For demonstrations add `--data-dir lab\faults-v4`.

## The one difference

F11 stores a wrong quantity. Its published target test checks the total and then asks for `GET /api/orders/1`. The service has
never had that address, so it answers 404 and the test fails on every patch, the correct one too. faults-v3 used the
published test, so with it F11 is found but can't be repaired. Its proof that the test fails on the faulty code did not
show this: a test that can never pass meets it as well.

The test of this version checks the total and reads the quantities from `GET /api/orders`. Another check now makes sure that
every address a visible test asks for exists.

## Which results belong to which version

Made with this version on 22 December 2026 (21 December UTC), method `8982ac8a` and code `b3cfa208`:

- F11 with hand-built patches (`f11-v4-20261221t202553z`): detected; the patch labelled correct passed every gate and was
  promoted, and the other 4 were rejected at V1, V2 or V3. So F11 is repaired with this version. The hidden tests confirm
  the promoted patch correct.
- A watch of the healthy service, 300 s under 20 requests per second: 60 checks, none fired, every signal measured. One
  5-minute watch says little about rare false alarms.
  Both are in `post_freeze/faults-v4/` ([report](../../post_freeze/faults-v4/SUMMARY.md)).
- Three live AI runs with `openai/gpt-oss-120b` and no approval by anyone, in `post_freeze/faults-v4-live/`
  ([report](../../post_freeze/faults-v4-live/SUMMARY.md)). A patch written by the model was promoted for F13 and F01.
  F06's only patch had the right change in a malformed diff and was rejected at V0. By the hidden-test check of
  22 December, F01's promoted patch is correct, and F01's second patch, escalated and never deployed, is incorrect.
  F13's promoted patch can't be judged, because F13's hidden tests don't compile. Three runs give no success rate.

A run of F05 with `--deploy-each` deployed every AUTO_APPLY patch in turn: the overfitting one was rolled back after 5.7 s, the correct and the insecure one were promoted.

All 12 faults have one finished run with faults-v3 and hand-built patches, in `post_freeze/faults-v3/`
([summary](../../post_freeze/faults-v3/SUMMARY.md)). For the 11 faults other than F11 the two definitions are the same, so
those runs count for this version too. F11's faults-v3 run shows the problem above: the fault was found, and all 5 patches
failed gate V1. The program code is not part of the definition; `run.json` records the code of each run.
