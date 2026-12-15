"""Worker for registered local, validation-only jobs."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import UUID

from pipeline.artifacts import ArtifactStore
from pipeline.jobs import Queue, work_once
from pipeline.persistence import Persistence
from pipeline.targets import Target, validate_target


@dataclass(frozen=True)
class RegisteredTarget:
    spec: Target
    root: Path


def manifest_digest(spec: Target) -> str:
    return hashlib.sha256(json.dumps(asdict(spec), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def read_registry(path: Path) -> dict[str, RegisteredTarget]:
    data = json.loads(path.read_bytes())
    if not isinstance(data, list):
        raise ValueError("worker registry must be a list of operator-managed local targets")
    targets = {}
    for entry in data:
        if not isinstance(entry, dict) or set(entry) != {"manifest", "approved_root"}:
            raise ValueError("worker registry entries require manifest and approved_root")
        manifest = (path.parent / entry["manifest"]).resolve(strict=True)
        spec = Target.from_json(manifest.read_bytes())
        if spec.slug in targets:
            raise ValueError(f"worker registry has duplicate target slug {spec.slug}")
        targets[spec.slug] = RegisteredTarget(spec, (path.parent / entry["approved_root"]).resolve(strict=True))
    return targets


def validation_handler(registry: dict[str, RegisteredTarget], store: ArtifactStore):
    def validate(payload: dict) -> dict:
        if set(payload) != {"project", "revision", "manifest_sha256", "patch_sha256"}:
            raise ValueError("invalid target validation payload")
        registered = registry[payload["project"]]
        if (payload["revision"] != registered.spec.revision
                or payload["manifest_sha256"] != manifest_digest(registered.spec)):
            raise ValueError("target configuration changed after enqueue")
        patch = store.read(payload["patch_sha256"]).decode("utf-8")
        return validate_target(registered.spec, registered.root, patch)
    return validate


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant", type=UUID, required=True)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--artifact-root", type=Path, required=True)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    queue = Queue(Persistence.from_environment())
    registry = read_registry(args.registry)
    store = ArtifactStore(args.artifact_root / str(args.tenant) / "runtime")
    handlers = {"target.validate": validation_handler(registry, store)}
    try:
        while True:
            worked = work_once(queue, args.tenant, handlers)
            if args.once:
                return 0
            if not worked:
                time.sleep(1)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
