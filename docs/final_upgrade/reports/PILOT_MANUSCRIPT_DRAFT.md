# AutoImmune: An Empirical Study of Validation-Gated Deployment Strategies for LLM-Generated Software Patches

**NOT_READY for submission**

## Abstract

AutoImmune records execution evidence for candidate repair decisions. A controlled benchmark compares compilation, a targeted reproducer, regression tests and static analysis. A retrospective pilot supports descriptive policy, risk and cost comparisons. The dataset has no held-out faults, so confirmatory safety and probability claims remain open.

## Related work and scope

Automated patch correctness studies show why the tests used to select a patch cannot by themselves establish correctness. Prior work also covers abstention, in-loop assessment, code-model calibration and telemetry-grounded repair. The proposed contribution is a paired comparison of evidence and review costs under a specified deployment workflow and workload. [P10 literature record](P10.md)

## Methods and results

The pilot contains 222 raw rows. Eligibility and deduplication produce 100 candidate-unit rows, of which one is a separately identifiable replay. B0–B3 are comparisons on recorded evidence. Decisions, deployment attempts, promotions and rollbacks have different denominators. The risk report uses judged patches and reports group estimates. Validation cost reports actual stage reach and elapsed durations. A held-out evaluation and independent adjudication are still required. [P13](P13.md) · [P14](P14.md) · [P15](P15.md)

## Threats to validity

Development faults informed gate and policy design. Some machine labels overlap with the validation evidence used as features. Repeated patches and shared fault classes create dependencies. The low number of distinct judged patches limits uncertainty estimates. Broader repository support, probability calibration and review savings require prospective evaluation.

## Reproducibility and conclusion

Regenerate descriptive pilot outputs from the hashed original evidence in a private working directory. The staged results and the engineering prototype support a reproducible local demonstration. The study requires sealed held-out inputs, independent human labels and a replication review before submission. [Setup guide](../LOCAL_PLATFORM.md)
