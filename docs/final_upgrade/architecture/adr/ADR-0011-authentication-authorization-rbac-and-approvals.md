# ADR-0011: Authentication, authorisation (RBAC with separation of duties) and content-bound approvals

| Field | Value |
|---|---|
| Status | Proposed — pending integration sign-off |
| Date | 2026-11-19 |
| Package | P02 |
| Deciders | Integration owner and team. **Not signed.** Drafted by an AI agent. |
| Implementation | **PROPOSED.** No authentication exists today. Owner packages: P16 (authn, sessions, RBAC, verdict endpoints), P08 (preflight recheck and consumption), P17 (approval UI showing the binding hash). |
| Defects addressed | D7; supports D10 (single-use approvals) and D12 (no evaluator access from the API) |
| Kernel references | `approval.schema.json` (`Approval`, `ApprovalBinding`, `Reviewer`, `Authn`); `common.schema.json` (`Principal`, `UserPrincipal`); `project_spec.schema.json#/$defs/ReleasePolicy` (`approval_ttl_s`, `auth_freshness_s`); [03 §5 approval machine A1–A9](../03_state_machines.md), §8.9 |
| Replaces | `pipeline/deploy.py` `approve_cli()` (line 482), `APPROVAL_SOURCES` (line 479), `may_deploy()` (line 409); `runs/<id>/approval.json` |

## Context

How approval works today:

- `approve_cli()` prints the diff, then reads `approve` / `reject` from `input()`.
- It records `user = getpass.getuser()` and a **caller-declared** `approval_source` (`human_cli`, `human_relayed` or `scripted_test`).
- The answer can be piped through stdin. PowerShell even adds a BOM, which the code strips. Nothing proves a human decided, or which human (D7).
- `approval.json` holds only decision, tier and reasons. It is not bound to the candidate bytes, the policy version, the source revision or the environment.
- `may_deploy()` accepts any `approval` dict whose `answer` is `approve`.

The four legacy approvals are therefore imported as `approval_unauthenticated` and are never counted as authenticated ([02 §7](../02_domain_model.md)). There is no API authentication or role model, and no session handling for the planned UI.

## Decision

### 1. Authentication

Concrete security schemes are in the sibling draft [`contracts/v1/openapi.yaml`](../../../../contracts/v1/openapi.yaml) (PROPOSED): `sessionCookie` (`__Host-ai_session`), `csrfHeader` (`X-CSRF-Token`) and `serviceToken`, plus the operations `POST /v1/auth/login`, `/v1/auth/logout`, `/v1/auth/reauth` and the admin user operations (M7). This ADR fixes the policy behind them.

- **One method in v1 (M7).**
  - `Authn.method = local_password`: reviewed local accounts with Argon2id hashing, through the contracted `/v1/auth/*` operations. This is the **only v1 method**, because no campus IdP has been confirmed.
  - `Authn.method = oidc` stays in the kernel enum but is **reserved for contracts/v2** together with the device-authorization flow; v1 has no `oidcBearer` scheme.
  - Login successes and failures, role changes, user disabling and bootstrap use are security Events (`auth.*`, security retention).
- **No default or embedded admin credentials.**
  - The first admin is created by a one-time host command (PROPOSED admin-bootstrap command under `api/`, name owned by P16), which needs console access to the API container.
  - The command prints a single-use enrollment token that expires in 15 minutes (proposed).
- **Sessions.**
  - Server-side session rows in PostgreSQL.
  - The cookie is `__Host-ai_session`, `HttpOnly`, `Secure` and `SameSite=Strict`, always: the Compose install serves TLS through `edge_proxy` with a local certificate even on localhost, and development mode stays on loopback, which browsers treat as a secure context (m5; 06 §10.1 now says the same).
  - Idle timeout 30 min and absolute timeout 8 h (proposed).
  - Every mutating request needs a CSRF token header.
  - CORS allows the exact UI origin only.
- **Verdict freshness.**
  - A verdict needs `decided_at - reviewer.authn.auth_time <= ReleasePolicy.auth_freshness_s`. If the login is older, the UI asks the reviewer to re-enter the password (`POST /v1/auth/reauth`).
  - `Authn.session_ref_sha256` stores a hash of the session id, never the id.
- **Verdict channel (I-16b).** In v1 `approveCandidate`/`rejectCandidate` accept **only** the browser session plus CSRF header (`Authn.channel = web_ui`). No bearer token of any kind can submit a verdict, so a script holding a user token cannot GET the binding hash, echo it and approve (the P00 D7 piped-stdin class). `cli_authenticated` is reserved for v2 (with per-verdict step-up). Nothing **ever** accepts a verdict from piped stdin.
- **Rate limits** apply to login and to all mutating endpoints. Failed-login throttling is per account and per source address.

### 2. Principals

- **Users:** `user:<uuid>` (`UserPrincipal`).
- **Services:** `service:worker` (including the release job kinds, M4), `service:detector`, `service:reaper`, `service:api`. Services authenticate to PostgreSQL with their own DB role. They can never issue a verdict.
- **Service tokens** (`serviceToken` in the OpenAPI draft) are opaque and stored hashed. They are for `service:benchmark-harness` and `service:ci` only, and are scoped to `operator` or `viewer`. They never carry `reviewer` or `admin`, and are never a verdict channel.

### 3. RBAC per (tenant, project)

There is one lab tenant in v1, but `tenant_id` is mandatory everywhere.

| Capability | viewer | operator | reviewer | admin |
|---|---|---|---|---|
| Read projects, runs, candidates, gates, decisions, releases, Events (`project_members` visibility) | yes | yes | yes | yes |
| Download allowlisted artifacts (diffs, test reports) | no | yes | yes | yes |
| Download `raw_restricted` artifacts (prompts, raw model output) | no | no | no | yes |
| Register incident / manual or failed-test trigger; start a run; cancel a run (no own-run rule in v1) | no | yes | no | yes |
| Approve / reject a pending Approval | no | no | yes (not on runs they requested) | no, unless also granted `reviewer`; separation of duties still applies |
| Submit an onboarding request (ProjectSpec draft; `createOnboardingRequest`) | no | no | no | yes |
| Approve registration (new `spec_version` after a passed capability check); create or configure environments; `release_mode`; manual reconcile | no | no | no | yes |
| Turn an environment kill switch **on** (fail-safe direction) | no | yes | no | yes |
| Turn a kill switch **off** | no | no | no | yes |
| Freeze or retire a `PolicyVersion`; sign off B4/B5 for runtime | no | no | no | yes. A human-only admin procedure, **not an API operation in v1** (as in the OpenAPI draft); recorded `frozen_by` |
| Read research snapshots `team_private` | yes | yes | yes | yes |
| Anything in the evaluator plane | no | no | no | no (offline evaluator role only) |

**Separation of duties** (enforced in code, plus DB checks where expressible):

- `Approval.reviewer.principal != Approval.run_requested_by`.
- A ProjectSpec registration and its `capability_check` need a human `approved_by`.
- Protocol approvals are humans only (`ProtocolVersion.approved_by`).
- One reviewer per approval in v1. Two-person approval was removed from the kernel.

### 4. Approvals bound to content (D7)

- **Creation.** The worker creates an `Approval` (A1) when the selected candidate is `ESCALATE`, or is `AUTO_APPLY` under `release_mode = approval_required`.
- **Binding.** The `ApprovalBinding` pins:
  - the candidate (`PinnedRef`) and `candidate_diff_sha256`;
  - the decision (`PinnedRef`) and `decision_input_sha256`;
  - `policy_label` and `policy_version_id`;
  - `run_context_sha256` and `source_manifest_sha256`;
  - `environment_id` and `expected_baseline_digest`;
  - `build_input_sha256` and `approval_nonce`.

  `binding_sha256 = sha256(canonical_json_v1(binding))` is computed in Python.
- **Display.** The UI shows the diff, the gate evidence, the decision reasons and the binding hash.
- **Verdict request.** The client echoes `binding_sha256` (`binding_sha256_seen`). A mismatch returns `409 binding_mismatch` and writes a security Event.
- **What the server re-derives.** The browser never supplies the decision, tier, risk or policy. The API re-derives everything from stored objects.
- **Lifetime.** Default TTL 4 h (`approval_ttl_s`, max 24 h; value needs sign-off). Staleness invalidates the approval (A6): new spec version, baseline changed, environment quarantined, or policy retired.
- **Single use.** At release preflight (L1) the approval is consumed exactly once: `UPDATE ... WHERE status='APPROVED' AND expires_at > now()`, `UNIQUE(consumed_by_release_id)`. A failed preflight recheck invalidates it (A9).
- **Rejection.** A rejection is recorded (Run outcome `REVIEW_REJECTED`). Auto-approval is never simulated. `scripted_test` approvals exist only in synthetic contract tests (`origin = synthetic_fixture`) and are never counted.

### 5. Tenancy enforcement

- Every repository query is scoped by `tenant_id` and project membership in the query layer.
- Cross-tenant read and write tests are mandatory (P16).
- PostgreSQL row-level security was considered and deferred: one tenant in v1, and query-layer scoping is testable. Revisit if a second tenant is ever onboarded.

### 6. Transport and the public console

- TLS is terminated at `edge_proxy` with a local certificate in every Compose install, localhost included; a non-loopback bind without TLS is refused at startup (development mode stays on loopback HTTP).
- The public read-only console has **no API, no login and no runner**. It is static hosting of a `public_ok` snapshot (ADR-0013).

### 7. Audit

- Verdicts, approval consumption and invalidation, kill-switch changes, quarantine and reconcile are kernel `Event`s. Binding mismatches and integrity failures use category `security`.
- Authentication and user-management events (login success and failure, role grants, session revocation) have **no kernel `event_type`**. This is reported as a kernel issue. Until v2, P16 writes them to a separate append-only auth audit table (PROPOSED) with the same retention as `security` Events.

## Alternatives considered

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| No authentication on localhost (status quo) | Zero effort | D7: anyone or any script can approve | Rejected |
| HTTP basic auth at the proxy | Very simple | No session freshness, CSRF protection or verdict-time re-auth; credentials sent on every request | Rejected |
| JWT bearer tokens in browser storage | Stateless | XSS can steal tokens; revocation is hard; no gain at single-host scale | Rejected for the browser. OIDC bearer tokens and the CLI device flow are deferred to v2 (M7). |
| Mandatory external IdP (Keycloak container) | Full OIDC features | Heavy extra service and admin work on laptops; 3-week budget | Optional OIDC only |
| Two-person approval | Stronger control | Removed from the kernel for v1; reviewer availability | Rejected for v1 |
| **Local Argon2id accounts (OIDC in v2), server sessions, RBAC with SoD, content-bound single-use approvals** | Closes D7; testable; no extra service | Password management falls on the team; no MFA in v1 | **Chosen** |

## Consequences

**Positive**
- An approval can no longer be spoofed by piping stdin, reused for a different patch, or applied to a different environment or baseline.
- Every verdict names an authenticated human whose login is fresh.

**Negative**
- Demos need real reviewer accounts. The jury walkthrough must use a second human account for approval: separation of duties forbids self-approval.
- MFA is not in v1. This is a documented limitation for any internet-exposed private lab (P18).

## AGENTS.md impact (needs owner approval)

The approval path of *Deploy and rollback* changes. Add: "approvals come only from an authenticated reviewer through the API or the authenticated CLI; caller-declared approval sources are legacy-only".

## Verification (planned; not executed)

| Check | Owner |
|---|---|
| Unauthenticated or wrong-role verdict gives 401/403; self-approval gives 403 | P16 |
| Wrong echoed binding hash gives 409 and a security Event | P16 |
| Expired or stale approval cannot be consumed; the second consumption affects 0 rows | P08 |
| CSRF-less mutation is rejected; a cross-tenant read gives 404 | P16 |
| No default credentials in images or the repository (secret scan) | P18 |
