# java-deps-v2: the demo service with current libraries

**Status: built and tested, not in use.** The published experiment used `app/pom.xml` and that file is unchanged.

| | Published (`app/pom.xml`) | java-deps-v2 |
|---|---|---|
| Spring Boot | 3.5.6 | 3.5.16 |
| Tomcat | 10.1.46 | 10.1.63 |
| Jackson | 2.19.2 | 2.21.10 |
| Log4j API | 2.24.3 | 2.25.6 |
| Known advisories (OSV, 21 December 2026) | 64 | 3, none with a fix in this Spring line |
| Service tests | 11 of 11 | 11 of 11 |

## Build it

Uses its own Maven cache volume, so the cache of the published experiment stays as it is.

```powershell
$w = "$env:TEMP\java-deps-v2"; New-Item -ItemType Directory -Force $w | Out-Null
Copy-Item -Recurse app\src, app\Dockerfile $w; Copy-Item experiments\java-deps-v2\pom.xml $w
docker run --rm -v autoimmune-m2-deps-v2:/m2 -v "${w}:/src:ro" maven:3.9-eclipse-temurin-17 sh -c "cp -r /src /tmp/app && cd /tmp/app && mvn -B -q -Dmaven.repo.local=/m2/repository package"
```

## Before it can replace the published version

1. Approve it as a new experiment version. Gate V2 and the measured times depend on the libraries.
2. Run every fault's scripted candidates with it and compare the decisions with the published ones. **Not done yet.**
3. Report its results separately from the pilot.
