"""Inspect historical JSONL without modifying original bytes or promoting old rows."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from pipeline import record

MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
_MODES = {"scripted", "rule", "replay", "live"}
_GATE_STATUSES = {"pass", "fail", "error", "timeout", "not_run"}


@dataclass(frozen=True)
class ArchivedRow:
    line: int
    sha256: str
    run_id: str
    candidate_id: str


@dataclass(frozen=True)
class EvidenceArchive:
    payload: bytes
    sha256: str
    rows: tuple[ArchivedRow, ...]
    rejected_lines: tuple[int, ...]


def _unique_keys(values):
    result = dict(values)
    if len(result) != len(values):
        raise ValueError("duplicate JSON key")
    return result


def _invalid_constant(_):
    raise ValueError("non-finite JSON value")


def _valid_row(row) -> bool:
    if not isinstance(row, dict):
        return False
    version = row.get("schema_version")
    if version == record.SCHEMA_VERSION:
        record.validate_row(row)
    elif version not in record.LEGACY_SCHEMA_VERSIONS:
        return False
    return all(isinstance(row.get(key), str) and 0 < len(row[key]) <= 255 and "\0" not in row[key]
               for key in ("run_id", "candidate_id", "fault_id")) and all(
        isinstance(row.get(key), str) and row[key] in _MODES for key in ("diag_mode", "patch_mode")
    ) and all(
        isinstance(row.get(gate), dict) and isinstance(row[gate].get("status"), str)
        and row[gate]["status"] in _GATE_STATUSES for gate in ("v0", "v1", "v2", "v3")
    )


def inspect_evidence(path: Path) -> EvidenceArchive:
    with Path(path).open("rb") as file:
        payload = file.read(MAX_ARCHIVE_BYTES + 1)
    if len(payload) > MAX_ARCHIVE_BYTES:
        raise ValueError("evidence archive exceeds 64 MiB")
    rows, rejected = [], []
    for index, raw in enumerate(payload.splitlines(keepends=True), 1):
        if not raw.strip():
            continue
        try:
            obj = json.loads(raw.decode("utf-8-sig" if index == 1 else "utf-8"),
                             object_pairs_hook=_unique_keys, parse_constant=_invalid_constant)
            if not _valid_row(obj):
                raise ValueError("invalid evidence structure")
        except (ValueError, record.InvalidEvidenceRow, RecursionError):
            rejected.append(index)
            continue
        rows.append(ArchivedRow(index, hashlib.sha256(raw).hexdigest(), obj["run_id"], obj["candidate_id"]))
    return EvidenceArchive(payload, hashlib.sha256(payload).hexdigest(), tuple(rows), tuple(rejected))
