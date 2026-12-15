# Phase 4 — Product and publication

**Status: PARTIAL.** The private API and built browser console ran with a real PostgreSQL database. The browser exercised sign-in, onboarding, queueing, cancellation and committed events. Compose configuration parsed. The manuscript draft records the pilot evidence and remains NOT_READY.

On 2026-12-15 the API gained authenticated release, approval, abort and status endpoints backed by PostgreSQL. The console gained a release section with a confirmation step that shows the binding hash. The CI workflow now provisions PostgreSQL with a restricted role. The browser walkthrough and hosted CI status are recorded in [verification evidence](../evidence/FINAL_VERIFICATION.md#2026-12-15-final-verification). The manuscript remains NOT_READY.

A real Docker worker validation passed during remediation. The lab adapter independently verified promotion and rollback. The single authenticated workflow from validation through release, full infrastructure acceptance and independent publication review remain outstanding. [P16](P16.md) · [P17](P17.md) · [P18](P18.md) · [P19](P19.md)
