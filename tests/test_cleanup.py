"""The cleanup command: a dry run by default, and it only ever offers what the pipeline itself created."""

import os
import subprocess
import time

import pytest

from pipeline import cleanup, deploy

OLD, NEW = "2026-01-01T00:00:00.000000000Z", "2999-01-01T00:00:00Z"
IMAGES = {"order-service:baseline": ("sha256:base", OLD), "order-service:release-old": ("sha256:old", OLD),
          "order-service:release-used": ("sha256:used", OLD), "order-service:release-new": ("sha256:new", NEW),
          "order-service:same-as-baseline": ("sha256:base", OLD)}


@pytest.fixture
def docker(monkeypatch, tmp_path):
    calls = []

    def fake(args, timeout=120):
        calls.append(args)
        out, code = "", 0
        if args[:2] == ["image", "ls"]:
            assert args[-1] == "order-service"                              # never lists other repositories
            out = "".join(f"{tag}\t{image}\n" for tag, (image, _) in IMAGES.items())
        elif args[0] == "ps":
            out = "c1\n"
        elif args[0] == "inspect":
            out = "sha256:used\n"
        elif args[:2] == ["image", "inspect"]:
            out = IMAGES[args[-1]][1 if "Created" in args[3] else 0] + "\n"
        elif args[:2] != ["image", "rm"]:
            code = 1
        return subprocess.CompletedProcess(args, code, out, "")
    monkeypatch.setattr(deploy, "_docker", fake)
    monkeypatch.setattr(deploy, "LAB_LOCK_PATH", tmp_path / "lab.lock")
    return calls


def folders(root):
    for name, age_days in (("autoimmune-sbx-old", 5), ("autoimmune-run-new", 0), ("autoimmune-notes", 5),
                           ("other", 5)):
        (root / name).mkdir(parents=True)
        (root / name / "f.txt").write_text("x")
        stamp = time.time() - age_days * 86400
        os.utime(root / name, (stamp, stamp))
    return root


def test_the_dry_run_offers_only_old_unused_release_images_and_own_folders(docker, tmp_path):
    root = folders(tmp_path / "temp")
    result = cleanup.cleanup(temp_root=root)
    assert [i["name"] for i in result["remove"]] == ["order-service:release-old", str(root / "autoimmune-sbx-old")]
    assert {i["name"] for i in result["keep"]} == set(IMAGES) - {"order-service:release-old"}
    assert not [c for c in docker if c[:2] == ["image", "rm"]] and (root / "autoimmune-sbx-old").exists()
    assert "Dry run" in cleanup.format_report(result)


def test_apply_removes_exactly_the_listed_items(docker, tmp_path):
    root = folders(tmp_path / "temp")
    result = cleanup.cleanup(apply=True, temp_root=root)
    assert [c for c in docker if c[:2] == ["image", "rm"]] == [["image", "rm", "order-service:release-old"]]
    assert sorted(p.name for p in root.iterdir()) == ["autoimmune-notes", "autoimmune-run-new", "other"]
    assert len(result["removed"]) == 2 and not result["failed"]


def test_cleanup_is_refused_while_a_run_holds_the_lab(docker, tmp_path):
    with deploy.LabLock("a-run"), pytest.raises(deploy.LabBusy):
        cleanup.cleanup(apply=True, temp_root=tmp_path)
