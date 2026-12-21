# pilot-v1: the libraries of the published experiment

`pom.xml` is, byte for byte, the `app/pom.xml` every published result was made with (SHA-256
`a5d914e4d3f6dfc8e484fe68b953d7f27ecc4b233520df5455eae000fb4266a5`; `tests/test_java_dependencies.py` checks it).
The results themselves (`results/`, `runs/`, `cache/`) don't change and don't need a rebuild to be analysed.

`app/pom.xml` was updated on 21 December 2026 because of known security problems in the old libraries:

| | pilot-v1 | `app/pom.xml` now |
|---|---|---|
| Spring Boot | 3.5.6 | 3.5.16 |
| Tomcat | 10.1.46 | 10.1.63 |
| Jackson | 2.19.2 | 2.21.10 |
| Log4j API | 2.24.3 | 2.25.6 |
| Known advisories (OSV-Scanner 2.8.0, 21 December 2026) | 64 | 3, none of which applies (`config/osv-scanner.toml` says why) |
| Service tests | 11 of 11 | 11 of 11 |

The service's Java code, the faults, the tests, the gates and the thresholds are the same. New runs record which file they
used as `service_pom_sha256` in `run.json`; a run without that field is older and used this one.

## Run the pipeline with the published libraries

In a separate copy of the project, so that neither version touches the other. The copy uses the same Docker names, so
don't run both at once.

```powershell
git worktree add ..\AutoImmune-pilot a011e6a
cd ..\AutoImmune-pilot
```

Commit `a011e6a` still has the old `app/pom.xml`. To fill the Maven cache on a new computer, use the command in the
README of that copy.
