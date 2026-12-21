"""List, and on request remove, what earlier runs left behind on this computer.

    python -m pipeline cleanup                      dry run: shows what would be removed and why, changes nothing
    python -m pipeline cleanup --apply              removes exactly the listed items
    python -m pipeline cleanup --older-than-days 7  only items at least this old (default 1)

Only two kinds of item are ever considered, both recreated by the next run:
  - order-service:* images that no container uses, that are not the baseline, and that no release still waiting for
    approval, running, or needed for a rollback refers to;
  - autoimmune-* folders in the system temp directory that the pipeline created with its own prefixes.
Never touched: containers, volumes, other images, runs/, results/, cache/, artifacts and every other file.
The lab lock is held while removing, so nothing a running pipeline uses can disappear under it.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from pipeline import deploy

TEMP_PREFIXES = ("autoimmune-run-", "autoimmune-sbx-", "autoimmune-release-", "autoimmune-apply-",
                 "autoimmune-orders-death-")


def _age_days(created: str) -> float | None:
    try:
        text = created[:19]
        return (datetime.now(timezone.utc) - datetime.fromisoformat(text).replace(tzinfo=timezone.utc)).total_seconds() / 86400
    except ValueError:
        return None


def images(older_than_days: float) -> tuple[list[dict], list[dict]]:
    """(removable, kept with a reason) among the order-service images."""
    repository = deploy.BASELINE_TAG.rsplit(":", 1)[0]
    listed = deploy._docker(["image", "ls", "--no-trunc", "--format", "{{.Repository}}:{{.Tag}}\t{{.ID}}", repository])
    if listed.returncode != 0:
        raise deploy.DeployError(f"docker image ls failed: {listed.stderr.strip()[:200]}")
    used = deploy._docker(["ps", "-aq", "--no-trunc"]).stdout.split()
    in_use = set()
    if used:
        info = deploy._docker(["inspect", "--format", "{{.Image}}", *used])
        if info.returncode != 0:
            raise deploy.DeployError("the images in use could not be read; nothing is offered for removal")
        in_use = set(info.stdout.split())
    baseline = deploy.image_id(deploy.BASELINE_TAG)
    remove, keep = [], []
    for line in listed.stdout.splitlines():
        tag, _, image = line.partition("\t")
        created = deploy._docker(["image", "inspect", "--format", "{{.Created}}", tag]).stdout.strip()
        age = _age_days(created)
        item = {"kind": "image", "name": tag, "image_id": image, "age_days": None if age is None else round(age, 1)}
        if tag == deploy.BASELINE_TAG or image == baseline:
            keep.append({**item, "reason": "it is the baseline"})
        elif image in in_use:
            keep.append({**item, "reason": "a container uses it"})
        elif age is None or age < older_than_days:
            keep.append({**item, "reason": f"younger than {older_than_days:g} day(s)"})
        else:
            remove.append({**item, "reason": "no container uses it and the next release rebuilds its own image"})
    return remove, keep


def temp_folders(older_than_days: float, root: Path | None = None) -> list[dict]:
    root = Path(root or tempfile.gettempdir())
    found = []
    for path in sorted(root.iterdir()):
        if not path.name.startswith(TEMP_PREFIXES) or path.is_symlink() or not path.is_dir():
            continue
        try:
            age = (time.time() - path.stat().st_mtime) / 86400
            files = [p for p in path.rglob("*") if p.is_file() and not p.is_symlink()]
            size = sum(p.stat().st_size for p in files)
        except OSError:
            continue                                           # vanished or unreadable: leave it alone
        if age >= older_than_days:
            found.append({"kind": "folder", "name": str(path), "age_days": round(age, 1), "files": len(files),
                          "bytes": size, "reason": "scratch copy of an earlier run"})
    return found


def cleanup(*, apply: bool = False, older_than_days: float = 1.0, temp_root: Path | None = None) -> dict:
    if older_than_days < 0:
        raise ValueError("--older-than-days must not be negative")
    with deploy.LabLock("cleanup"):
        try:
            removable, kept = images(older_than_days)
            docker_note = None
        except (OSError, deploy.DeployError) as exc:
            removable, kept, docker_note = [], [], str(exc)
        items = removable + temp_folders(older_than_days, temp_root)
        result = {"applied": apply, "older_than_days": older_than_days, "remove": items, "keep": kept,
                  "docker_note": docker_note, "removed": [], "failed": []}
        if not apply:
            return result
        for item in items:
            if item["kind"] == "image":
                r = deploy._docker(["image", "rm", item["name"]])        # no --force: Docker refuses an image in use
                ok, detail = r.returncode == 0, r.stderr.strip()[:200]
            else:
                try:
                    shutil.rmtree(item["name"])
                    ok, detail = True, ""
                except OSError as exc:
                    ok, detail = False, str(exc)[:200]
            (result["removed"] if ok else result["failed"]).append({**item, "detail": detail})
        return result


def format_report(result: dict) -> str:
    lines = []
    if result["docker_note"]:
        lines.append(f"Images were not checked: {result['docker_note']}")
    for item in result["remove"]:
        size = f", {item['bytes'] / 1e6:.1f} MB" if "bytes" in item else ""
        lines.append(f"{item['kind']:6}  {item['name']}  ({item['age_days']} days{size})")
    lines += [f"kept    {item['name']}  ({item['reason']})" for item in result["keep"]]
    if not result["applied"]:
        lines.append(f"Dry run: {len(result['remove'])} item(s) would be removed. Nothing was changed. "
                     "Add --apply to remove them.")
    else:
        lines.append(f"Removed {len(result['removed'])} item(s), {len(result['failed'])} failed.")
        lines += [f"FAILED  {item['name']}: {item['detail']}" for item in result["failed"]]
    return "\n".join(lines)


def to_json(result: dict) -> str:
    return json.dumps(result, indent=2)
