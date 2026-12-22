# Security audit after the upgrade

21 December 2026. Tested on a local installation on one Windows computer. This is a review by the author of the changes with automated tests, **not an independent penetration test**.

**Result:** no Critical or High finding that applies to this project is open. The 64 known problems in the Java libraries are down to 3. **Two of these three are rated Critical** and one Moderate; they have no fix for this Spring line, and the service doesn't use the affected parts. A second, separate review of the platform code found 20 more problems. All are fixed, each with a test that fails on the old code.

## Changes and how each was tested

| Area | Now | Tested by |
|---|---|---|
| Tokens | Random 48 bytes, stored as SHA-256 only, end after 30 days with `platform.ps1`, 90 days with `admin token-create` (`--days` changes it) | `tests/test_platform_api.py` |
| Revoking | `admin token-revoke` works at once and ends the browser sessions; no restart | same, and the running platform |
| Failed sign-ins | From the 10th within a minute a client gets 429 with a waiting time | running platform over HTTPS |
| Browser session | Cookie `HttpOnly`, `Secure`, `SameSite=Strict`; ends after 1 hour without use and after 8 hours at the latest; nothing secret in browser storage | browser test reads cookies and storage |
| Request forgery | Changes need the session's `X-CSRF-Token`, else 403 | running platform |
| Sign-out | The session ends on the server; the old cookie gets 401 | running platform |
| Who may do what | Four roles; the requester can't approve; a reviewer can't upload | API and browser tests |
| Workspaces | PostgreSQL row-level security, forced; the login can't bypass it and the app refuses to start if it could | `tests/test_persistence.py`, `tests/test_platform_api.py` |
| Approvals | Bound to the SHA-256 of patch, source, gate results and policy; a wrong or old digest gets 409 | `tests/test_releases.py` |
| Bad input | NUL characters, wrong types, unknown fields and oversized bodies get 4xx in one error format | `tests/test_platform_api.py` |
| Browser protections | CSP without inline scripts, frame denial, `nosniff`, referrer and permissions policies | response headers of the running container |
| HTTPS | TLS 1.2 and 1.3 only, HTTP/2, HSTS, redirect from HTTP | running platform with a test certificate |
| API documentation | Off unless `AUTOIMMUNE_API_DOCS=1` | `/docs` gives 404 |

### Found by the second review on 21 December

The 14 of the 20 that concern security or availability:

| Problem | Now | Tested by |
|---|---|---|
| Every workspace could use every registered project | Each project names its workspaces. The API, the admin command and the worker check it for every job | `test_platform_api.py`, `test_releases.py`, `test_worker_loop.py` |
| After a restore, revoked tokens and old sessions worked again | Tokens are revoked again and all sessions end | `test_platform_ctl.py`, and a real restore |
| A patch could fill the disk or the memory with its output | A gate container stops at 64 MB of output or 1 GB of files, and the result is an error, never a pass | `test_targets.py`, real containers |
| One client with wrong tokens could lock out everybody behind the same gateway | A valid token is never refused because of other people's attempts | `test_platform_api.py` |
| A release job could be cancelled behind the back of its release | Only checks can be cancelled; releases have their own abort | `test_releases.py`, `test_persistence.py` |
| A job could take the key of a release and block it | Such keys are refused | `test_releases.py` |
| Two release requests at once could end in a database deadlock | One fixed order of locks, and one retry | `test_releases.py` |
| A report that can't be stored stopped the worker | Only that job fails | `test_jobs_heartbeat.py`, `test_persistence.py` |
| Broken Unicode in a request gave an internal error | Answered with 422 | `test_platform_api.py` |
| On Linux, other users could read the installation's passwords | Files are private to the operator; containers read them through a group | `test_platform_ctl.py`, on Linux |
| The API container could reach the internet | Its networks are internal; only the web server has a way out | `test_platform_ctl.py`, real containers |
| The redirect to HTTPS lost the port | The port is kept | real web server |
| Cleanup could offer an image that a release still needed for a rollback | It asks the database, and offers nothing when that fails | `test_cleanup.py`, `test_releases.py` |
| Recovery took a process that it may not inspect for a dead one | It counts as unknown, and nothing is taken over | `test_recovery.py` |

### Found by the review of the research pipeline on 21 December

| Problem | Now | Tested by |
|---|---|---|
| A security problem written in a slightly different way passed gate V3: `java.lang.Runtime.getRuntime().exec(…)` instead of `Runtime.getRuntime().exec(…)` | `config/semgrep-v2.yml` finds the same problems however the call is written. The platform and `faults-v4` use it; the pilot keeps its old rules. On the 61 prepared patches it finds 10 of 12 insecure ones instead of 9, and reports nothing on the other 49 | `tests/test_security_rules.py` |
| A patch could hide a special case for the tested value behind a constant, a list, a map or a difference | The overfitting check of `faults-v4` follows these forms, and a flagged patch goes to a person. Other forms still pass, see [Known limitations](KNOWN_LIMITATIONS.md#what-the-system-cant-promise). On the platform every patch goes to a person anyway | `tests/test_overfit_v3.py` |
| A measurement that wasn't there counted as "no leak" | It counts as not measured, never as passed | `tests/test_monitor.py` |
| Run records contained the name of the computer and private folders | New runs store only a hash of the name, and private folders as `.` or `~`. **Three run records of 21 December (`post_freeze/faults-v2/`) still contain them.** Approval records still name the Windows user who ran the command | `tests/test_record.py`, `tests/test_recovery.py` |

### Found by the final review on 21 December

A third review, made after those fixes, found ten more problems. These seven concern security or availability. All are fixed:

| Problem | Now | Tested by |
|---|---|---|
| An open browser tab kept its session alive by itself, so "1 hour without use" never came | Only what a person does counts as use; the event stream and automatic reloads don't | `test_platform_api.py`, `checks-operations.mjs` |
| A project that was taken away from a workspace stayed open for the running worker | `start` says that the list of projects changed and asks for a restart of the worker | `test_platform_ctl.py` |
| A restore that was interrupted could leave the platform between two states | The backup is prepared beside the current database and put in place in one step | `test_platform_ctl.py` |
| A backup file existed under its final name before it had been checked | It is called `.partial` until then | `test_platform_ctl.py` |
| With two workspaces, `status` and `watch` could judge the wrong worker | They use the workspace that the worker serves | `test_platform_ctl.py` |
| When the API container got another address, the web server kept using the old one | The address is looked up again every 5 seconds | `test_platform_ctl.py`, real containers |
| Sending a validation again after a lost answer could queue it twice | It keeps its key, so it stays one job | `checks-operations.mjs` |

## Containers

| Container | User | Files | Privileges | Network |
|---|---|---|---|---|
| Gates V0 to V3 | normal user | source copy only; no hidden tests, no secrets | none, no Docker socket | **none** |
| Deployed service (lab) | 10001 | read-only, 64 MB `/tmp` | all capabilities dropped | port on this computer only; **no way out**: its route is removed right after the start |
| API | 10001 | read-only; registry and artifacts read-only | all dropped | internal, no published port |
| Web server | 101 | read-only | all dropped | port on this computer only |
| PostgreSQL | starts as root, then switches to `postgres` | own volume | no new privileges | port on this computer only |

No container gets the Docker socket. Only the worker, a normal program on the computer, uses Docker.

## Scans

| Scan | Result |
|---|---|
| Python packages (`pip-audit`) | 0 known vulnerabilities |
| npm packages (`npm audit`) | 0 |
| Secrets in the whole Git history (gitleaks 8.30.1) | 0. The default rules flagged 195 values: 193 are SHA-256 cache keys, one is a made-up test value, one is a run ID. The exceptions are in `.gitleaks.toml` and `.gitleaksignore`. |
| Secrets in the files of this upgrade | 0 |
| CI workflows (actionlint) | 0 |
| Java libraries (OSV-Scanner 2.8.0) | 64 advisories before, **3** now, two rated Critical and one Moderate. None applies; the reasons are in `config/osv-scanner.toml`, and CI fails on any other |

## Java advisories

The libraries in `app/pom.xml` were updated on 21 December 2026: Spring Boot 3.5.16, Tomcat 10.1.63, Jackson 2.21.10 and Log4j API 2.25.6. All 11 tests of the service pass with them. The published experiment used the old ones, which stay in [experiments/pilot-v1](../../experiments/pilot-v1/README.md) so that it can be repeated.

- **Before:** 64 advisories (9 critical, 22 high, 24 moderate, 9 low). Two could matter for this service: a denial of service in Micrometer and request smuggling in Tomcat. Both are gone.
- **Left:** 3, with no fix for this Spring line: two rated Critical (event streams, GHSA-j9f9-w8pj-32f8, and XSLT pages, GHSA-pc63-qcmh-9cmg) and one Moderate (form errors, GHSA-549f-4rpc-3rw9). The service has none of these parts today. Adding one would make the advisory apply. A fix needs Spring Boot 4.
- "Reachable" in the table at the end is judged from the service's code and settings. No attack was tried.

## Open risks

| Severity | Risk | Why it is open |
|---|---|---|
| Medium | All workspaces share one lab | Releases run one at a time and only replace what they own; they aren't isolated from each other |
| Medium | The research console's data contains the offline correctness labels | Deliberate for the project's own copy (decision of 17 December 2026). Don't host it publicly without deciding this again. The pipeline never reads this file. |
| Low | Sign-in is by token; no single sign-on or second factor | Needs an identity provider |
| Low | A deployed patch has network access for a moment, until a helper container has removed its route | Docker can't publish a port without a route. The patch has passed the gates by then |
| Low | Failed sign-ins are counted per API process | Enough for the single process used here |
| Low | Styles may be inline (`style-src 'unsafe-inline'`) | The pages set bar widths and positions this way; scripts may not |

## The 64 Java advisories of the old libraries

| Severity | Advisory | Library | What | Reachable here? | Fixed in | Gone now |
|---|---|---|---|---|---|---|
| Critical | [GHSA-j9f9-w8pj-32f8](https://osv.dev/GHSA-j9f9-w8pj-32f8) CVE-2026-47890 | spring-webmvc 6.2.11 | Spring Framework Server Sent Event stream corruption while rendering fragments | No: no event streams | no fix in 6.2 | no |
| Critical | [GHSA-pc63-qcmh-9cmg](https://osv.dev/GHSA-pc63-qcmh-9cmg) CVE-2026-47884 | spring-webmvc 6.2.11 | Spring Framework Improper Path Limitation in XsltView | No: no XSLT views | no fix in 6.2 | no |
| Critical | [GHSA-5m62-pw8w-7w9f](https://osv.dev/GHSA-5m62-pw8w-7w9f) CVE-2026-43515 | tomcat-embed-core 10.1.46 | Apache Tomcat - Security constraints not correctly applied | No: no security constraints | 10.1.55 | yes |
| Critical | [GHSA-9xv2-5v5q-p794](https://osv.dev/GHSA-9xv2-5v5q-p794) CVE-2026-65905 | tomcat-embed-core 10.1.46 | Apache Tomcat's DIGEST authenticator has an Authentication Bypass by Capture-replay vulnerabili | No: no authentication in the service | 10.1.58 | yes |
| Critical | [GHSA-gcx9-497g-6cp6](https://osv.dev/GHSA-gcx9-497g-6cp6) CVE-2026-65182 | tomcat-embed-core 10.1.46 | Apache Tomcat has an Improper Access Control, Incorrect Authorization vulnerability | No: no security constraints | 10.1.58 | yes |
| Critical | [GHSA-h3x4-894j-xpx5](https://osv.dev/GHSA-h3x4-894j-xpx5) CVE-2026-68525 | tomcat-embed-core 10.1.46 | Apache Tomcat's FORM authentication process has an Incorrect Authorization vulnerability | No: no authentication in the service | 10.1.58 | yes |
| Critical | [GHSA-h6fc-48rj-7qqh](https://osv.dev/GHSA-h6fc-48rj-7qqh) CVE-2026-43512 | tomcat-embed-core 10.1.46 | Apache Tomcat - Digest authenticator will authenticate any unknown user | No: no authentication in the service | 10.1.55 | yes |
| Critical | [GHSA-mqg3-r7h5-24x4](https://osv.dev/GHSA-mqg3-r7h5-24x4) CVE-2026-55276 | tomcat-embed-core 10.1.46 | Apache Tomcat has an Always-Incorrect Control Flow Implementation vulnerability | No: only the logging of web.xml, and there is none | 10.1.56 | yes |
| Critical | [GHSA-r29c-68gh-xp6x](https://osv.dev/GHSA-r29c-68gh-xp6x) CVE-2026-41293 | tomcat-embed-core 10.1.46 | Apache Tomcat - HTTP/2 request headers not validated | No: HTTP/2 is off | 10.1.55 | yes |
| High | [GHSA-7hhh-6rmp-j9qf](https://osv.dev/GHSA-7hhh-6rmp-j9qf) CVE-2026-89425 | jackson-core 2.19.2 | jackson-core: UTF8DataInputJsonParser._reportInvalidToken() missing maxErrorTokenLength limit - | No: the service reads no JSON; it only writes it | 2.21.7 | yes |
| High | [GHSA-p6pp-m3f8-5c89](https://osv.dev/GHSA-p6pp-m3f8-5c89) CVE-2026-89407 | jackson-core 2.19.2 | jackson-core: ReDoS: quadratic backtracking in NumberInput.PATTERN_FLOAT via looksLikeValidNum | No: the service reads no JSON; it only writes it | 2.18.11 | yes |
| High | [GHSA-r7wm-3cxj-wff9](https://osv.dev/GHSA-r7wm-3cxj-wff9) CVE-2026-68494 | jackson-core 2.19.2 | jackson-core: Async parser maxNumberLength bypass via chunked digit accumulation (incomplete fi | No: the service reads no JSON; it only writes it | 2.18.8 | yes |
| High | [GHSA-cxp5-3px4-pw24](https://osv.dev/GHSA-cxp5-3px4-pw24) CVE-2026-91777 | jackson-databind 2.19.2 | jackson-databind quadratic forward-reference completion | No: the service reads no JSON; it only writes it | 2.21.7 | yes |
| High | [GHSA-j3rv-43j4-c7qm](https://osv.dev/GHSA-j3rv-43j4-c7qm) CVE-2026-54512 | jackson-databind 2.19.2 | jackson-databind has a PolymorphicTypeValidator bypass via generic type parameters that allows | No: the service reads no JSON; it only writes it | 2.18.8 | yes |
| High | [GHSA-q4xh-88c3-wmh7](https://osv.dev/GHSA-q4xh-88c3-wmh7) CVE-2026-68497 | jackson-databind 2.19.2 | jackson-databind: Duration XMLGregorianCalendar Unbounded Number Parse DoS | No: the service reads no JSON; it only writes it | 2.18.10 | yes |
| High | [GHSA-rmj7-2vxq-3g9f](https://osv.dev/GHSA-rmj7-2vxq-3g9f) CVE-2026-54513 | jackson-databind 2.19.2 | jackson-databind has an array subtype allowlist bypass in BasicPolymorphicTypeValidator (allowI | No: the service reads no JSON; it only writes it | 2.18.8 | yes |
| High | [GHSA-wv8q-qhhj-9h54](https://osv.dev/GHSA-wv8q-qhhj-9h54) CVE-2026-91776 | jackson-databind 2.19.2 | jackson-databind retains every unknown raw type ID | No: the service reads no JSON; it only writes it | 2.18.11 | yes |
| High | [GHSA-g3pr-3p32-fp23](https://osv.dev/GHSA-g3pr-3p32-fp23) CVE-2026-40984 | micrometer-core 1.15.4 | Micrometer HTTP server instrumentations DoS | Possible: HTTP request metrics are on | 1.15.12 | yes |
| High | [GHSA-w737-wx49-qj23](https://osv.dev/GHSA-w737-wx49-qj23) CVE-2026-40983 | micrometer-core 1.15.4 | Micrometer gRPC server instrumentation DoS | No: gRPC is not used | 1.15.12 | yes |
| High | [GHSA-wwpq-f5c3-7hvx](https://osv.dev/GHSA-wwpq-f5c3-7hvx) CVE-2026-40973 | spring-boot 3.5.6 | Spring Boot accepts predictable temp directory without ownership verification | No: needs a local attacker in the temporary directory; the container's is private | 3.5.14 | yes |
| High | [GHSA-r5w3-xv2f-j59q](https://osv.dev/GHSA-r5w3-xv2f-j59q) CVE-2026-41850 | spring-expression 6.2.11 | Spring Framework Algorithmic Denial of Service via SpEL Expressions | No: no expression is built from a request | 6.2.19 | yes |
| High | [GHSA-3chg-m5w7-qfv5](https://osv.dev/GHSA-3chg-m5w7-qfv5) CVE-2026-41845 | spring-webmvc 6.2.11 | Spring Framework Cross-site Scripting via JavaScriptUtils | No: not used | 6.2.19 | yes |
| High | [GHSA-x23c-287f-qqv5](https://osv.dev/GHSA-x23c-287f-qqv5) CVE-2026-41842 | spring-webmvc 6.2.11 | Spring Framework Denial of Service via Versioned Resources in Spring MVC and WebFlux | No: no versioned resources | 6.2.19 | yes |
| High | [GHSA-563x-q5rq-57qp](https://osv.dev/GHSA-563x-q5rq-57qp) CVE-2026-24880 | tomcat-embed-core 10.1.46 | Apache Tomcat has an HTTP Request/Response Smuggling vulnerability | Possible: HTTP/1.1 is parsed; no proxy stands in front | 10.1.52 | yes |
| High | [GHSA-5mp6-jrq3-r938](https://osv.dev/GHSA-5mp6-jrq3-r938) CVE-2026-43513 | tomcat-embed-core 10.1.46 | Apache Tomcat: LockOutRealm treats user names as case-sensitive | No: no authentication in the service | 10.1.55 | yes |
| High | [GHSA-fv25-8xcx-gqjc](https://osv.dev/GHSA-fv25-8xcx-gqjc) CVE-2026-42498 | tomcat-embed-core 10.1.46 | Apache Tomcat - WebSocket authentication header exposure | No: no WebSockets | 10.1.55 | yes |
| High | [GHSA-gx5v-xp9w-j4cg](https://osv.dev/GHSA-gx5v-xp9w-j4cg) CVE-2026-41284 | tomcat-embed-core 10.1.46 | Apache Tomcat: Unbounded read in WebDAV LOCK and  PROPFIND handling | No: WebDAV is off | 10.1.55 | yes |
| High | [GHSA-h792-v28v-ppgr](https://osv.dev/GHSA-h792-v28v-ppgr) CVE-2026-53404 | tomcat-embed-core 10.1.46 | Apache Tomcat's rewrite valve has an Always-Incorrect Control Flow Implementation vulnerability | No: no rewrite valve | 10.1.56 | yes |
| High | [GHSA-mgp5-rv84-w37q](https://osv.dev/GHSA-mgp5-rv84-w37q) CVE-2026-24734 | tomcat-embed-core 10.1.46 | Apache Tomcat has an Improper Input Validation vulnerability | No: OCSP checks; no TLS in the service | 10.1.52 | yes |
| High | [GHSA-rv64-5gf8-9qq8](https://osv.dev/GHSA-rv64-5gf8-9qq8) CVE-2026-34483 | tomcat-embed-core 10.1.46 | Apache Tomcat has an Improper Encoding or Escaping of Output vulnerability in the JsonAccessLog | No: access log is off | 10.1.54 | yes |
| High | [GHSA-x4m4-345f-5h5g](https://osv.dev/GHSA-x4m4-345f-5h5g) CVE-2026-34487 | tomcat-embed-core 10.1.46 | Apache Tomcat vulnerable to Insertion of Sensitive Information into Log File | No: no clustering | 10.1.54 | yes |
| Moderate | [GHSA-72hv-8253-57qq](https://osv.dev/GHSA-72hv-8253-57qq) CVE-2026-18401 | jackson-core 2.19.2 | jackson-core: Number Length Constraint Bypass in Async Parser Leads to Potential DoS Condition | No: the service reads no JSON; it only writes it | 2.21.1 | yes |
| Moderate | [GHSA-3pjw-73gf-8qr5](https://osv.dev/GHSA-3pjw-73gf-8qr5) CVE-2026-59888 | jackson-databind 2.19.2 | jackson-databind: @JsonIgnore on a Record property is bypassed with a PropertyNamingStrategy | No: the service reads no JSON; it only writes it | 2.18.8 | yes |
| Moderate | [GHSA-5gvw-p9qm-jgwh](https://osv.dev/GHSA-5gvw-p9qm-jgwh) CVE-2026-59889 | jackson-databind 2.19.2 | jackson-databind: @JsonView bypassed for @JsonUnwrapped container properties on deserialization | No: the service reads no JSON; it only writes it | 2.21.5 | yes |
| Moderate | [GHSA-5jmj-h7xm-6q6v](https://osv.dev/GHSA-5jmj-h7xm-6q6v) CVE-2026-54515 | jackson-databind 2.19.2 | jackson-databind has case-insensitive deserialization bypasses per-property @JsonIgnoreProperti | No: the service reads no JSON; it only writes it | 2.18.9 | yes |
| Moderate | [GHSA-gx83-3vf8-gh7j](https://osv.dev/GHSA-gx83-3vf8-gh7j) CVE-2026-83557 | jackson-databind 2.19.2 | jackson-databind: Comparable missing from DefaultBaseTypeLimitingValidator's unsafe base types | No: the service reads no JSON; it only writes it | 2.18.10 | yes |
| Moderate | [GHSA-hgj6-7826-r7m5](https://osv.dev/GHSA-hgj6-7826-r7m5) CVE-2026-54514 | jackson-databind 2.19.2 | jackson-databind: InetSocketAddress deserialization triggers eager DNS resolution (SSRF) | No: the service reads no JSON; it only writes it | 2.18.8 | yes |
| Moderate | [GHSA-vvgp-rfg2-7rr6](https://osv.dev/GHSA-vvgp-rfg2-7rr6) CVE-2026-77310 | jackson-databind 2.19.2 | jackson-databind: Incomplete fix for CVE-2026-54514: eager DNS resolution (SSRF) still present | No: the service reads no JSON; it only writes it | 2.18.9 | yes |
| Moderate | [GHSA-wjgm-6hv5-3cvf](https://osv.dev/GHSA-wjgm-6hv5-3cvf) CVE-2026-19032 | jackson-databind 2.19.2 | jackson-databind: Path Deserialization Missing Scheme Allowlist for FileSystemProvider Resoluti | No: the service reads no JSON; it only writes it | 2.18.10 | yes |
| Moderate | [GHSA-qv9r-c865-cp47](https://osv.dev/GHSA-qv9r-c865-cp47) CVE-2026-49844 | log4j-api 2.24.3 | Apache Log4j API: Improper encoding of non-finite floating-point values during MapMessage JSON | No: MapMessage is not used | 2.25.5 | yes |
| Moderate | [GHSA-25qh-j22f-pwp8](https://osv.dev/GHSA-25qh-j22f-pwp8) CVE-2025-11226 | logback-core 1.5.18 | QOS.CH logback-core is vulnerable to Arbitrary Code Execution through file processing | No: no log receiver; the logging configuration is fixed in the image | 1.5.19 | yes |
| Moderate | [GHSA-ggg2-9786-hwc8](https://osv.dev/GHSA-ggg2-9786-hwc8) CVE-2026-41001 | spring-boot-autoconfigure 3.5.6 | Spring Boot: Predictable Temp Directory in Artemis Auto-configuration | No: Artemis is not used | 3.5.15 | yes |
| Moderate | [GHSA-wxpp-56q6-5pcg](https://osv.dev/GHSA-wxpp-56q6-5pcg) CVE-2026-41851 | spring-expression 6.2.11 | Spring Framework Denial of Service via Unbounded Cache in SpEL | No: no expression is built from a request | 6.2.19 | yes |
| Moderate | [GHSA-549f-4rpc-3rw9](https://osv.dev/GHSA-549f-4rpc-3rw9) CVE-2026-59281 | spring-web 6.2.11 | Spring Framework Cross-site Scripting via EscapedErrors | No: no forms or validation error pages | no fix in 6.2 | no |
| Moderate | [GHSA-7m2p-62gw-p8qq](https://osv.dev/GHSA-7m2p-62gw-p8qq) CVE-2026-41854 | spring-web 6.2.11 | Spring Framework Server-Side Request Forgery via UriComponentsBuilder | No: no URL is built from a request | 6.2.19 | yes |
| Moderate | [GHSA-4773-3jfm-qmx3](https://osv.dev/GHSA-4773-3jfm-qmx3) CVE-2026-22737 | spring-webmvc 6.2.11 | Spring Framework Improper Path Limitation with Script View Templates | No: no script templates | 6.2.17 | yes |
| Moderate | [GHSA-6p4f-wcwh-5vvm](https://osv.dev/GHSA-6p4f-wcwh-5vvm) CVE-2026-22745 | spring-webmvc 6.2.11 | Spring MVC and WebFlux applications are vulnerable to Denial of Service attacks when resolving | No: needs Windows and static files on disk | 6.2.18 | yes |
| Moderate | [GHSA-72pg-x5f8-j25j](https://osv.dev/GHSA-72pg-x5f8-j25j) CVE-2026-41843 | spring-webmvc 6.2.11 | Spring Framework Path Traversal via Versioned Static Resources in Spring MVC and WebFlux | No: no versioned resources | 6.2.19 | yes |
| Moderate | [GHSA-957g-f97v-vppc](https://osv.dev/GHSA-957g-f97v-vppc) CVE-2026-41846 | spring-webmvc 6.2.11 | Spring Framework Cross-site Scripting via JSP Form Tags | No: no JSP | 6.2.19 | yes |
| Moderate | [GHSA-cjpg-rgq5-fr37](https://osv.dev/GHSA-cjpg-rgq5-fr37) CVE-2026-41853 | spring-webmvc 6.2.11 | Spring Framework Multipart Request Smuggling in Spring MVC and WebFlux | No: no uploads | 6.2.19 | yes |
| Moderate | [GHSA-h3qp-gqrc-q736](https://osv.dev/GHSA-h3qp-gqrc-q736) CVE-2026-41844 | spring-webmvc 6.2.11 | Spring Framework Open Redirect in Spring MVC and WebFlux | No: no redirects | 6.2.19 | yes |
| Moderate | [GHSA-mq64-j8f9-9gcj](https://osv.dev/GHSA-mq64-j8f9-9gcj) CVE-2026-41841 | spring-webmvc 6.2.11 | Spring Framework Information Disclosure via Static Resource Cache in Spring MVC and WebFlux | No: no resource cache or encoded-resource resolver | 6.2.19 | yes |
| Moderate | [GHSA-5v3h-fjv2-54fg](https://osv.dev/GHSA-5v3h-fjv2-54fg) CVE-2026-55956 | tomcat-embed-core 10.1.46 | Apache Tomcat has an Improper Authorization vulnerability | No: no security constraints | 10.1.56 | yes |
| Moderate | [GHSA-9m3c-qcxr-9x87](https://osv.dev/GHSA-9m3c-qcxr-9x87) CVE-2026-25854 | tomcat-embed-core 10.1.46 | Apache Tomcat has an Open Redirect vulnerability | No: no draining valve | 10.1.53 | yes |
| Moderate | [GHSA-fpj8-gq4v-p354](https://osv.dev/GHSA-fpj8-gq4v-p354) CVE-2025-66614 | tomcat-embed-core 10.1.46 | Apache Tomcat - Client certificate verification bypass | No: no TLS in the service | 10.1.50 | yes |
| Low | [GHSA-jhq6-gfmj-v8fx](https://osv.dev/GHSA-jhq6-gfmj-v8fx) CVE-2026-10532 | logback-core 1.5.18 | Logback vulnerable to Object Injection through HardenedObjectInputStream modules | No: no log receiver; the logging configuration is fixed in the image | 1.5.34 | yes |
| Low | [GHSA-p47f-322f-whfh](https://osv.dev/GHSA-p47f-322f-whfh) CVE-2026-9828 | logback-core 1.5.18 | QOS.CH Sarl logback logback-core has a deserialization of untrusted data vulnerability | No: no log receiver; the logging configuration is fixed in the image | 1.5.33 | yes |
| Low | [GHSA-qqpg-mvqg-649v](https://osv.dev/GHSA-qqpg-mvqg-649v) CVE-2026-1225 | logback-core 1.5.18 | Logback allows an attacker to instantiate classes already present on the class path | No: no log receiver; the logging configuration is fixed in the image | 1.5.25 | yes |
| Low | [GHSA-659m-px2c-25wj](https://osv.dev/GHSA-659m-px2c-25wj) CVE-2026-41848 | spring-core 6.2.11 | Spring Framework Denial of Service via AntPathMatcher | No: no path pattern is built from a request | 6.2.19 | yes |
| Low | [GHSA-9f52-rjqv-25qv](https://osv.dev/GHSA-9f52-rjqv-25qv) CVE-2026-41852 | spring-expression 6.2.11 | Spring Framework Arbitrary Method Invocation in SpEL Expressions | No: no expression is built from a request | 6.2.19 | yes |
| Low | [GHSA-6hcq-hmm3-jj3c](https://osv.dev/GHSA-6hcq-hmm3-jj3c) CVE-2026-22735 | spring-webmvc 6.2.11 | Spring MVC and WebFlux has Server Sent Event stream corruption | No: no event streams | 6.2.17 | yes |
| Low | [GHSA-wg35-8jpf-2xv3](https://osv.dev/GHSA-wg35-8jpf-2xv3) CVE-2026-22741 | spring-webmvc 6.2.11 | Spring MVC and WebFlux applications are vulnerable to cache poisoning when resolving static res | No: no resource cache or encoded-resource resolver | 6.2.18 | yes |
| Low | [GHSA-9m89-8frq-c98c](https://osv.dev/GHSA-9m89-8frq-c98c) CVE-2026-43514 | tomcat-embed-core 10.1.46 | Apache Tomcat - AJP secret compared in non-constant time | No: AJP is off | 10.1.55 | yes |
| Low | [GHSA-hgrr-935x-pq79](https://osv.dev/GHSA-hgrr-935x-pq79) CVE-2025-61795 | tomcat-embed-core 10.1.46 | Apache Tomcat Vulnerable to Improper Resource Shutdown or Release | No: no uploads | 10.1.47 | yes |
