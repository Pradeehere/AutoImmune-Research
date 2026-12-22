# Cleanup plan

For the project team. Inventory of 21 December 2026 on the development computer. **This is a plan: nothing in it has been removed.** Each step says what goes, why it is safe and how to undo it. Only step 3 changes the repository; the others affect only this computer.

## Summary

| Step | What | Frees | Can it be undone? |
|---|---|---|---|
| 1 | Old demo images and scratch folders | 0.4 GB | Yes: the next run builds what it needs |
| 2 | Docker build cache | about 2 GB | Yes: the next build takes longer once and needs the internet |
| 3 | Duplicate and unused files in Git | 0.6 MB | Yes: they stay in the Git history |
| 4 | Leftover local folders | 48 MB | Only partly, see below |
| 5 | Entries of old Git work folders | – | Yes, no commit is lost |

## Step 1: old demo images and scratch folders

The project has its own command. It lists first and removes only when asked. Let the platform run meanwhile: the command asks its database which images a release still needs, and lists no image when it can't ask.

```powershell
.\.venv\Scripts\python -m pipeline cleanup            # shows what would go, and why; changes nothing
.\.venv\Scripts\python -m pipeline cleanup --apply    # removes exactly that list
```

- **Goes:** images named `order-service:…` that no container uses, at least one day old, and the pipeline's own scratch folders in the temporary directory (`autoimmune-run-`, `-sbx-`, `-release-`, `-apply-` and `-orders-death-…`).
- **Stays:** `order-service:baseline`, every image that a waiting, running or unverified release needs for a rollback, all containers, volumes and other images, `runs/`, `results/`, `cache/` and `post_freeze/`.
- **Why it is safe:** each image is built from a recorded patch and can be built again. The records themselves aren't touched.
- Docker lists every image with 478 MB, but the 44 images share almost everything. Removing all of them frees about 0.4 GB.

## Step 2: Docker build cache

```powershell
docker system df              # look first
docker builder prune          # asks before it removes the unused cache
```

This can also remove the Java libraries that the image builds keep in the cache. The next build then downloads them again, so don't do this shortly before a demonstration without internet.

Don't use `docker system prune --volumes` or `docker volume prune`: the volume `autoimmune-m2` holds the Java libraries, and the gates can't run without it.

## Step 3: files in the repository

| File | Why it can go | Used by |
|---|---|---|
| `AutoImmune_Final_Implementation_Phase_Reports.zip` | Byte-identical to `artifacts/reports/archive/…_2026-12-14.zip` | nothing |
| `AutoImmune_20_Prompt_Phase_Audit_Reports.zip` | Its five reports are identical to the ones in `docs/final_upgrade/audit_reports/20261208T180000/` | nothing |

```powershell
git rm AutoImmune_Final_Implementation_Phase_Reports.zip AutoImmune_20_Prompt_Phase_Audit_Reports.zip
```

**Keep these, although they look like duplicates:**

| File | Why it stays |
|---|---|
| `AutoImmune_research_paper.pdf`, `final_review.pdf` in the main folder | The same as in `docs/research/`, but `tools/generate_pdf.py` writes both and `tests/test_pdf_generation.py` checks both |
| `AutoImmune_Final_Upgrade_Prompts/REPORT_TEMPLATE.md` | The same as in `docs/final_upgrade/`, but the prompts beside it link to it |
| `artifacts/reports/archive/` (18 ZIP files, 9 MB) | Dated handovers; reports refer to them |
| `docs/PHASE*.md`, `docs/PLAN.md`, `docs/masterPlan.md`, `docs/final_upgrade/` | History of the work. The README marks them as a record |
| `runs/`, `results/`, `cache/`, `post_freeze/`, `experiments/` | Research evidence |

## Step 4: leftover local folders

Git ignores all of them.

| Folder | Size | What it is | Removing it |
|---|---|---|---|
| `app/target/` | 26 MB | Java build output | Safe; Maven makes it again |
| `.edge_temp/` | 1.3 MB | Profile of an old browser check | Safe |
| `.agents/` | 21 MB | Skill files of an AI assistant, from 15 December | Ask whoever installed it |

## Step 5: old Git work folders

Git still lists seven work folders on another computer (`C:/Users/nehal/…`). They don't exist here.

```powershell
git worktree prune --dry-run --verbose    # look first
git worktree prune
```

The branches `p01/…` and `worktree-agent-…` stay. Delete a branch only after its owner agrees.

## Not ours to remove

| Item | Reason |
|---|---|
| Container `autoimmune-pgtest` (stopped) and its volume without a name | Not made by the pipeline or the platform. Whoever started the test database should decide |
| Images `maven`, `eclipse-temurin`, `semgrep`, `postgres`, `python`, `node`, `nginx-unprivileged` | The gates and the platform need them |
| Image `autoimmune-python-runner:pytest-8.3.4` | The Python target of the platform needs it |

## Order

1. Finish running releases, then make a backup: `.\platform.ps1 backup`.
2. Do steps 1 and 2, then check with `.\.venv\Scripts\python -m pipeline preflight`.
3. Do step 3 in one commit, after the team has agreed. Steps 4 and 5 change only this computer, so there is nothing to commit.
