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

The runs of the other 11 faults were made with faults-v3 and are in `post_freeze/faults-v3/`. For these faults the two versions
are the same method. F11's run and the runs with AI-written patches were made with faults-v4.
