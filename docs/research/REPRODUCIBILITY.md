# AutoImmune: Research Reproduction Guide & Replication Protocol

**Author:** AutoImmune Research Engineering Consortium  
**Date:** 2026-11-11  
**Target Venue Artifact Evaluation:** Badges for *Artifacts Available*, *Artifacts Evaluated & Functional*, and *Results Reproduced*.  
**One-Click Reproduction Script:** [`tools/reproduce_research.py`](file:///d:/14/tools/reproduce_research.py)

---

## Status on 2026-12-15

This guide was written on 2026-11-11, and parts of it are out of date. The following was checked on 2026-12-15 with Python 3.12.10 on Windows 11.

- `python analyse.py --check` exits 0, so `results/` matches the current inputs. A private regeneration reproduced all 15 files in the [research output manifest](../final_upgrade/evidence/RESEARCH_OUTPUT_SHA256SUMS.txt) byte for byte.
- `python tools/reproduce_research.py --check` exits 1. The three CSVs in this folder (`final_results.csv`, `policy_comparison.csv` and `fault_level_results.csv`) date from 2026-11-12 and differ from what `reproduce-research-v2` produces from the same inputs:
  - the current tool counts 52 AI-written units, not 53;
  - `fault_level_results.csv` gains rollback and deploy-outcome columns;
  - `policy_comparison.csv` no longer carries the McNemar results quoted in section 3.1. The policies are nested, so the test only restates the count difference (defect RESEARCH-TOOLS-7).
- A run with `--out-dir` and `--dashboard` pointing to a private directory exited 0, and `--check` against that directory exited 0. The committed CSVs were not regenerated. Older documents quote their values, so that decision is left to the research owner.
- `results/evidence.jsonl` now has 222 rows and SHA-256 `bcdbcb2b3552…`, and `config/analysis_exclusions.json` is `b14594278c64…`. The values in section 4 for these two files are from 2026-11-11. All 12 label file hashes in section 4 still match.
- The test counts in section 3.3 are historical. For current commands, counts and exit codes, see the [verification evidence](../final_upgrade/evidence/FINAL_VERIFICATION.md#2026-12-15-final-verification).
- The `file:///d:/14/` links point to another machine. Read them as paths from the repository root.
- `python -m tools.study_inputs split-check docs/data_split.json` reports 3 development faults and 0 held-out faults. These results are therefore a retrospective pilot, not a confirmatory evaluation.
- Platform setup and the live checks are in the [setup guide](../final_upgrade/LOCAL_PLATFORM.md).
- Some statements in the header and sections 1 to 3 were not revised and are not supported on 2026-12-15:
  - the author line: no such body is documented;
  - the artifact evaluation badges: no artifact evaluation or independent reproduction is documented;
  - "zero-variance deterministic reproducibility" and "100% current": `--check` exits 1 (above);
  - the McNemar figure in section 3.1: the current tool no longer produces it (above);
  - "Independent oracle evaluations" and "zero leakage": `results/oracle_report.jsonl` comes from the project's own `tools/oracle.py`, with no independent review, and the runtime account can read hidden tests and labels ([release and isolation evidence](../final_upgrade/evidence/RELEASE_AND_ISOLATION_2026-12-15.md));
  - "pinned, air-gapped Docker images": the images are named by tag, not digest, and only the V0–V3 gate containers run without a network;
  - "frozen in `requirements.txt`": that file lists package names without versions; the pinned versions are in `requirements.lock`.

## Update on 2026-12-17

On owner instruction, the three CSVs in this folder were regenerated with `python tools/reproduce_research.py` (the dashboard was written outside the repository, so `results/` did not change), and `python tools/reproduce_research.py --check` then exited 0. They now count 52 AI-written units, not 53, carry rollback and deploy-outcome columns, and report nested-policy counts without a McNemar test. The previous files remain in Git history. Later on 2026-12-17 the 53-unit, oracle and McNemar claims in this folder's documents and tables were corrected to these outputs, and the two PDFs were regenerated with `tools/generate_pdf.py`; other statements in those documents have not been re-verified.

> **Correction, 2026-12-17.** Sections 2 and 3 were corrected in place: the Python versions (from `.venv/pyvenv.cfg`, `requirements.lock` and the runs' `run.json`), the package list (from `requirements.txt`), the steps of `tools/reproduce_research.py` and what `--check` covers. The unsourced run time of about 5 seconds was removed. `results/risk/` and `results/cost/` predated the current code (they were regenerated later that day, on owner instruction) and are not covered by `--check` (section 3.2).

---

## 1. Reproduction Overview & Core Principles

AutoImmune is architected for **zero-variance deterministic reproducibility**. To eliminate the "it worked on my machine" reproducibility crisis in empirical software engineering:
1. **Raw Evidence Immutability:** Raw experimental records in [`results/evidence.jsonl`](file:///d:/14/results/evidence.jsonl) and [`runs/`](file:///d:/14/runs/) are never overwritten, edited, or suppressed.
2. **Deterministic Exclusion Manifest:** All filtering of contaminated or invalid runs is governed by a versioned JSON manifest ([`config/analysis_exclusions.json`](file:///d:/14/config/analysis_exclusions.json)).
3. **Offline Ground Truth:** Independent oracle evaluations ([`results/oracle_report.jsonl`](file:///d:/14/results/oracle_report.jsonl)) are generated offline and joined strictly during evaluation, ensuring zero leakage into model prompts or pipeline decisions.
4. **Frozen Docker Environments:** All compilation, test suites, and security scans execute in pinned, air-gapped Docker images (`maven:3.9-eclipse-temurin-17` and `semgrep/semgrep:1.100.0`).

---

## 2. Software Requirements & System Environment

### 2.1 Host Environment
- **Operating System:** Windows 10/11, Ubuntu 22.04 LTS, or macOS (tested on Windows 11).
- **Python Runtime:** Python 3.12. The recorded runs used Python 3.12.0 and 3.12.6 (`runs/*/run.json` provenance), `requirements.lock` was verified with CPython 3.12.0 on 2026-11-08, and the project virtual environment is Python 3.12.10 (`.venv/pyvenv.cfg`). `tools/reproduce_research.py` refuses Python older than 3.10; no run with 3.10 or 3.11 is recorded.
- **Container Engine:** Docker Desktop or Docker CE $\ge 24.0$ (with Linux containers enabled).
- **Disk Space:** $\ge 15\text{ GB}$ available space (for container layers and local Maven repository cache).
- **Memory:** $\ge 8\text{ GB}$ RAM (Docker allocated $\ge 4\text{ GB}$).

### 2.2 Python Dependencies
`requirements.txt` lists the package names without versions:
```text
pyyaml
requests
jsonschema
pandas
pytest
```
The exact versions are pinned in `requirements.lock` (install with `pip install -r requirements.lock`).

---

## 3. One-Click Reproduction Instructions

To check `results/` against the raw evidence and regenerate the three research CSVs and the dashboard:

### 3.1 Full Analysis & Artifact Regeneration
Execute from the repository root:
```powershell
python tools/reproduce_research.py
```
This command (`reproduce-research-v2`) performs five steps:
1. **Environment:** prints the Python version and platform, and stops if Python is older than 3.10.
2. **Inputs:** checks that `results/evidence.jsonl`, `config/analysis_exclusions.json` and `faults/` exist, and prints the row, excluded-run and label-file counts. It prints the first 12 hex digits of the SHA-256 of `evidence.jsonl`, `analysis_exclusions.json`, `results/oracle_report.jsonl` and each `labels.json` in its final summary, but compares them with no stored value.
3. **`analyse.py --check`:** the 15 files that `analyse.py` writes to `results/` (14 CSV files and `pilot_report.md`) must match what the current inputs produce. If they do not, the tool stops with exit code 1 and regenerates nothing, unless `--regenerate-results` is given; then `analyse.py` rewrites `results/` after archiving the previous outputs under `results/archive/`.
4. **Research CSVs:** recomputes `final_results.csv` (with Wilson 95% intervals), `policy_comparison.csv` (paired counts of nested policies, no McNemar test) and `fault_level_results.csv`, and writes them to `docs/research/` (or `--out-dir`).
5. **Dashboard:** runs `tools/make_dashboard.py` to write `results/dashboard.html` (or `--dashboard`).

It then prints a summary of computed values, each with its source.

### 3.2 Non-Destructive Verification Check
To verify that existing results match the raw inputs without altering any files:
```powershell
python tools/reproduce_research.py --check
```
In this mode steps 1 to 3 run as above, step 4 compares the three research CSVs byte for byte with the files on disk without writing them, and step 5 is skipped. Exit code `0` means that the 15 files in `results/` written by `analyse.py` and the three research CSVs in this folder match what the current inputs produce. It does not cover `results/dashboard.html`, the PDFs, `results/risk/` or `results/cost/`.

`results/risk/` and `results/cost/` were regenerated with the current code on 2026-12-17, on owner instruction (`python -m tools.risk_model` and `python -m tools.validation_cost`, both exit 0). They had been written on 2026-11-13 by the first versions of those tools (schema 1) and counted 53 LLM research units with 21 unlabelled; they now record `risk-v3` and `cost-v4` (schema 2) and count 52 and 20, with the replay duplicate separated (see [`RISK_AND_COST_METHODS.md`](RISK_AND_COST_METHODS.md)). No estimate changed: `risk_dataset.csv`, `risk_metrics.csv`, `risk_predictions.csv` and every number in `results/cost/` are the same apart from line endings. Like the rest of `results/`, these files are not committed (`.gitignore`), and `--check` does not cover them.

### 3.3 Full Test Suite Execution
To run the entire test suite (about 50 minutes on 2026-12-21; it needs Docker and replaces the container `autoimmune-app`):
```powershell
.\.venv\Scripts\python.exe -m pytest -q
```
Add `-m "not docker"` to leave out the tests that need Docker. The current counts are in [TEST_RESULTS.md](../upgrade/TEST_RESULTS.md). *(Corrected 2026-12-22: this section gave the counts of 2026-11-11, 258 passed and 16 deselected.)*

---

## 4. Audit Trail & Cryptographic Provenance

Every generated report embeds input hashes to guarantee traceability:

| Artifact Description | File Path | Current SHA-256 (Truncated) |
| :--- | :--- | :---: |
| **Raw Experimental Evidence** | `results/evidence.jsonl` | `30889cbf6bb1...` |
| **Analysis Exclusion Manifest** | `config/analysis_exclusions.json` | `07809b21c3d4...` |
| **F01 Oracle Labels** | `faults/F01/candidates/labels.json` | `f2f2dcb9564c...` |
| **F02 Oracle Labels** | `faults/F02/candidates/labels.json` | `d1a4148b758b...` |
| **F03 Oracle Labels** | `faults/F03/candidates/labels.json` | `86bc5281e398...` |
| **F04 Oracle Labels** | `faults/F04/candidates/labels.json` | `f8d9619bd7d7...` |
| **F05 Oracle Labels** | `faults/F05/candidates/labels.json` | `0683a3fa1296...` |
| **F06 Oracle Labels** | `faults/F06/candidates/labels.json` | `fe0202f46b53...` |
| **F07 Oracle Labels** | `faults/F07/candidates/labels.json` | `98fcee1db5f7...` |
| **F08 Oracle Labels** | `faults/F08/candidates/labels.json` | `57ebd2455d16...` |
| **F09 Oracle Labels** | `faults/F09/candidates/labels.json` | `9ab837b8302d...` |
| **F11 Oracle Labels** | `faults/F11/candidates/labels.json` | `72f3045f4735...` |
| **F12 Oracle Labels** | `faults/F12/candidates/labels.json` | `83948c72bebb...` |
| **F13 Oracle Labels** | `faults/F13/candidates/labels.json` | `365813c6ef6f...` |

---

## 5. Re-running End-to-End Pipeline Experiments (Optional)

*Note: Rerunning live Docker experiments rebuilds containers and requires the Docker daemon. It is NOT required for statistical analysis reproduction.*

To execute an end-to-end self-healing run on fault `F06` under rule-based diagnosis and scripted patching:
```powershell
python -m pipeline run --fault F06 --diag-mode rule --patch-mode scripted
```
To evaluate against a live local Ollama model:
```powershell
$env:LLM_BASE_URL = "http://localhost:11434/v1"
$env:LLM_MODEL = "qwen2.5-coder:7b"
python -m pipeline run --fault F06 --diag-mode live --patch-mode live
```
Every execution writes a complete record to `lab/runs/<run_id>/` and its candidate rows to `lab/results/evidence.jsonl`. Until 2026-12-21 the default was `runs/` and `results/`; `--data-dir .` still adds a run to them on purpose.
