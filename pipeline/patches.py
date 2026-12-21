"""Uploaded candidate patches: checked before they are stored, stored by SHA-256, and never run by the API.

An upload is only a candidate. It still goes through the baseline test, gates V0-V3, the decision and the human
approval like any other. The bytes are kept in PostgreSQL under the tenant's row-level security, so the API needs no
write access to the artifact directory; every reader checks the SHA-256 again.
"""

from __future__ import annotations

import hashlib
import re
import tempfile
from pathlib import Path
from uuid import UUID

from pipeline import decide, sandbox
from pipeline.artifacts import ArtifactError, ArtifactStore
from pipeline.persistence import Persistence, append_event
from pipeline.targets import ADAPTERS, Target, TargetError, materialize, source_entries

MAX_PATCH = 256 * 1024
FILENAME = r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,110}\.(diff|patch)$"


class PatchRefused(ValueError):
    """An upload that will not be stored. problems is safe to show to the uploader."""

    def __init__(self, *problems: str):
        super().__init__("; ".join(problems))
        self.problems = list(problems)


class PatchSource:
    """Patch bytes of one tenant by SHA-256: the operator-staged artifact store first, then the uploads."""

    def __init__(self, database: Persistence, tenant: UUID, store: ArtifactStore):
        self.database, self.tenant, self.store = database, tenant, store

    def read(self, sha256: str) -> bytes:
        try:
            return self.store.read(sha256)
        except (ArtifactError, OSError):
            with self.database.transaction(self.tenant) as conn:
                row = conn.execute("SELECT content FROM patch WHERE tenant_id=%s AND sha256=%s LIMIT 1",
                                   (self.tenant, sha256)).fetchone()
            if row is None:
                raise
        content = bytes(row["content"])
        if hashlib.sha256(content).hexdigest() != sha256:
            raise ArtifactError("uploaded patch does not match its digest")
        return content


def summary(diff: str) -> dict:
    """What the diff says it changes. Counts come from parsing the text, not from the uploader."""
    parsed = decide.parse_diff(diff)["files"]
    touched = {f["path"]: f["op"] for f in sandbox.touched_files(diff)}
    counts: dict[str, list[int]] = {}
    for section in parsed:
        path = next((p for p in sandbox._section_files(section)[0]), None)
        if path:
            total = counts.setdefault(path, [0, 0])
            total[0], total[1] = total[0] + section["added"], total[1] + section["removed"]
    files = [{"path": path, "op": touched.get(path, "modify"), "added": a, "removed": r}
             for path, (a, r) in counts.items()]
    return {"files": files, "added": sum(f["added"] for f in files), "removed": sum(f["removed"] for f in files)}


def check(target: Target, root: Path, content: bytes) -> dict:
    """Refuse a patch that could not pass V0's apply step or that leaves the target's production files."""
    if not 0 < len(content) <= MAX_PATCH:
        raise PatchRefused(f"the patch must have 1 to {MAX_PATCH} bytes")
    try:
        diff = content.decode("utf-8")
    except UnicodeDecodeError:
        raise PatchRefused("the patch is not UTF-8 text") from None
    if "\0" in diff:
        raise PatchRefused("the patch contains NUL bytes")
    adapter = ADAPTERS[target.adapter]
    policy = sandbox.patch_policy(diff, target.production_roots)
    problems = list(policy["violations"])
    problems += [f"{path}: only {adapter.extension} files may be patched" for path in policy["paths"]
                 if not path.endswith(adapter.extension)]
    if problems:
        raise PatchRefused(*problems[:10])
    with tempfile.TemporaryDirectory(prefix=f"autoimmune-{target.slug}-") as tmp:
        materialize(root, source_entries(target, root, root), Path(tmp))
        applied = sandbox._git_apply(Path(tmp), diff, check=True)
    if applied.returncode:
        hint = " (the file uses Windows line endings; save it with LF)" if "\r\n" in diff else ""
        reason = re.sub(r"\s+", " ", applied.stderr).strip()[:300] or "git apply --check failed"
        raise PatchRefused(f"the patch does not apply to the registered revision{hint}: {reason}")
    return summary(diff)


def upload(database: Persistence, tenant: UUID, subject: str | None, project: dict, target: Target, root: Path,
           filename: str, content: bytes, sha256: str) -> dict:
    if hashlib.sha256(content).hexdigest() != sha256:
        raise PatchRefused("the received bytes do not match the SHA-256 sent with them")
    try:
        found = check(target, root, content)
    except TargetError as exc:
        raise PatchRefused("the registered source could not be read") from exc
    with database.transaction(tenant) as conn:
        created = conn.execute(
            """INSERT INTO patch (tenant_id,sha256,project_id,revision,filename,uploaded_by,content)
               VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
            (tenant, sha256, project["id"], target.revision, filename, subject, content)).rowcount == 1
        if created:
            append_event(conn, tenant, "patch.uploaded", project["id"],
                         {"sha256": sha256, "filename": filename, "by": subject, "project": target.slug})
    return {"sha256": sha256, "created": created, **found}
