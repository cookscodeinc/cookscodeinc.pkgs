# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Exercise reviewed OCI content and import gating without a runtime."""

import hashlib
import io
import json
import runpy
import tarfile
from pathlib import Path
from typing import Any

import pytest
import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles/kubernetes"
HELPER = runpy.run_path(str(ROLE / "files/kubernetes_offline_images.py"))
REJECTED = HELPER["RejectedError"]
MEDIA = "application/vnd.oci.image.manifest.v1+json"


def raw(data: Any) -> bytes:
    return json.dumps(data, sort_keys=True).encode()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def descriptor(data: bytes, media: str) -> dict[str, Any]:
    return {"size": len(data), "digest": "sha256:" + sha(data), "mediaType": media}


def source_fixture(root: Path) -> tuple[Path, Path, str, str]:
    source = root / "source"
    source.mkdir()
    workspace = root / "workspace"
    workspace.mkdir(mode=0o700)
    blobs = source / "verified-blobs"
    blobs.mkdir()
    rows = []
    receipts = []
    for name in sorted(HELPER["NAMES"]):
        directory = source / name.replace("/", "_")
        directory.mkdir()
        reference = "registry.k8s.io/" + name + ":fixture"
        config = raw({"architecture": "amd64", "os": "linux", "name": name})
        layer = b"synthetic layer bytes; never unpacked"
        cfg_desc = descriptor(config, "application/vnd.oci.image.config.v1+json")
        layer_desc = descriptor(layer, "application/vnd.oci.image.layer.v1.tar+gzip")
        for data in (config, layer):
            (blobs / sha(data)).write_bytes(data)
        manifest = raw(
            {
                "schemaVersion": 2,
                "mediaType": MEDIA,
                "config": cfg_desc,
                "layers": [layer_desc],
            }
        )
        selected = {
            **descriptor(manifest, MEDIA),
            "platform": {"os": "linux", "architecture": "amd64"},
        }
        index = raw({"schemaVersion": 2, "manifests": [selected]})
        (directory / "amd64-manifest.json").write_bytes(manifest)
        (directory / "tag-manifest.json").write_bytes(index)
        rows.append(
            {
                "reference": reference,
                "tag_digest": "sha256:" + sha(index),
                "amd64_digest": "sha256:" + sha(manifest),
                "config": cfg_desc,
                "layers": [layer_desc],
            }
        )
        # Synthetic evidence is only for the local test; never trusted by a guest.
        receipts.append(
            {
                "reference": reference,
                "publisher_verified": True,
                "identity": HELPER["IDENTITY"],
                "issuer": HELPER["ISSUER"],
                "signed_index_digest": "sha256:" + sha(index),
                "platform_digest": "sha256:" + sha(manifest),
            }
        )
    lock = raw({"images": rows})
    evidence = raw({"images": receipts})
    (source / "candidate-image-lock.json").write_bytes(lock)
    (source / "publisher-verification-receipt.json").write_bytes(evidence)
    return source, workspace, sha(lock), sha(evidence)


def test_archive_determinism_and_exact_content(tmp_path: Path) -> None:
    args = source_fixture(tmp_path)
    first = HELPER["prepare"](*args)
    second = HELPER["prepare"](*args)
    assert first["changed"] is True and second["changed"] is False
    assert first["archive_sha256"] == second["archive_sha256"]
    path = Path(first["archive"])
    assert sha(path.read_bytes()) == first["archive_sha256"]
    expected = HELPER["verify_archive"](path, first["image_digests"])
    assert len(expected) == 21  # tag, digest and config alias per image
    with tarfile.open(path, "a") as archive:
        info = tarfile.TarInfo("unexpected")
        info.size = 1
        archive.addfile(info, io.BytesIO(b"x"))
    with pytest.raises(REJECTED):
        HELPER["verify_archive"](path, first["image_digests"])


@pytest.mark.parametrize("mutation", ["lock", "receipt", "blob", "manifest", "issuer"])
def test_archive_preparation_rejects_drift(tmp_path: Path, mutation: str) -> None:
    source, workspace, lock, receipt = source_fixture(tmp_path)
    if mutation == "lock":
        lock = "0" * 64
    elif mutation == "receipt":
        receipt = "0" * 64
    elif mutation == "blob":
        next((source / "verified-blobs").iterdir()).write_bytes(b"bad")
    elif mutation == "manifest":
        (source / "pause/amd64-manifest.json").write_bytes(b"bad")
    else:
        path = source / "publisher-verification-receipt.json"
        evidence = json.loads(path.read_bytes())
        evidence["images"][0]["issuer"] = "https://wrong.example"
        path.write_bytes(raw(evidence))
        receipt = sha(path.read_bytes())
    with pytest.raises(REJECTED):
        HELPER["prepare"](source, workspace, lock, receipt)
    assert list(workspace.iterdir()) == []


def test_import_gate_no_overwrite_and_convergence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    receipt = HELPER["prepare"](*source_fixture(tmp_path))
    path = Path(receipt["archive"])
    images = receipt["image_digests"]
    expected = HELPER["verify_archive"](path, images)
    scope = HELPER["import_images"].__globals__
    state: dict[str, str] = {}
    calls: list[tuple[str, ...]] = []
    unpacked = True

    def run(*argv: str, timeout: int = 60) -> str:
        if "import" in argv:
            calls.append(argv)
            assert "--local" in argv and "linux/amd64" in argv
            state.update(expected)
            return ""
        if "check" in argv:
            assert "--snapshotter" in argv and "overlayfs" in argv
            return "\n".join(state) if unpacked else ""
        if "inspecti" in argv:
            ref = argv[-1]
            return json.dumps(
                {"status": {"repoTags": [ref], "repoDigests": [images[ref]]}}
            )
        raise AssertionError(argv)

    monkeypatch.setitem(scope, "verify_guest_identity", lambda *_: None)
    monkeypatch.setitem(scope, "runtime_refs", lambda: dict(state))
    monkeypatch.setitem(scope, "run", run)
    args = (path, receipt["archive_sha256"], images, "fixture-uuid", "1.36.7")
    assert HELPER["import_images"](*args) is True
    assert HELPER["import_images"](*args) is False
    assert len(calls) == 1
    unpacked = False
    with pytest.raises(REJECTED):
        HELPER["import_images"](*args)
    assert len(calls) == 1
    unpacked = True
    # Do not overwrite a changed or partially imported tag.
    key = next(iter(images))
    state[key] = "sha256:" + "0" * 64
    with pytest.raises(REJECTED):
        HELPER["import_images"](*args)
    assert len(calls) == 1
    state.clear()
    state[key] = expected[key]
    with pytest.raises(REJECTED):
        HELPER["import_images"](*args)
    assert len(calls) == 1


def test_role_entry_points_are_bounded() -> None:
    for entry in ("prepare_offline_images", "offline_images"):
        tasks = yaml.safe_load((ROLE / "tasks" / (entry + ".yml")).read_text())
        assert "approved | bool" in str(tasks[0])
        assert not any("ansible.builtin.apt" in task for task in tasks)
    tasks = yaml.safe_load((ROLE / "tasks/offline_images.yml").read_text())
    assert "kubernetes_offline_guest_uuid" in str(tasks[0])
    assert "kubernetes_offline_images_archive_sha256" in str(tasks[0])
    assert "rescue" in tasks[-1]


def cilium_fixture(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    cilium = runpy.run_path(str(ROLE / "files/kubernetes_cilium_prepare.py"))
    entries = []
    blobs = {}
    refs = {}
    for repo in sorted(cilium["REPOS"]):
        config = raw({"architecture": "amd64", "os": "linux", "repo": repo})
        layer = repo.encode()
        manifest = raw(
            {
                "schemaVersion": 2,
                "mediaType": MEDIA,
                "config": descriptor(
                    config, "application/vnd.oci.image.config.v1+json"
                ),
                "layers": [
                    descriptor(layer, "application/vnd.oci.image.layer.v1.tar+gzip")
                ],
            }
        )
        for data in (config, layer, manifest):
            path = tmp_path / sha(data)
            path.write_bytes(data)
            blobs["blobs/sha256/" + sha(data)] = path
        tag, locked = repo + ":v1.20.5", repo + "@sha256:" + sha(manifest)
        refs[tag] = locked
        for ref in (tag, locked):
            entries.append(
                {
                    **descriptor(manifest, MEDIA),
                    "platform": {"os": "linux", "architecture": "amd64"},
                    "annotations": {HELPER["IMAGE_NAME"]: ref, HELPER["REF_NAME"]: ref},
                }
            )
    archive = tmp_path / "cilium.tar"
    cilium["archive_file"](archive, entries, blobs)
    return archive, refs


@pytest.mark.parametrize(
    "mode", ["fresh", "repeat", "partial", "drift", "missing-baseline", "bad-archive"]
)
def test_cilium_extension_preserves_control_plane(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    baseline = HELPER["prepare"](*source_fixture(tmp_path))
    baseline_path = Path(baseline["archive"])
    original = HELPER["verify_archive"](baseline_path, baseline["image_digests"])
    archive, refs = cilium_fixture(tmp_path)
    checksum = HELPER["sha_file"](archive)
    extra = HELPER["verify_archive"](archive, refs, cilium=True)
    state = dict(original)
    if mode == "repeat":
        state.update(extra)
    elif mode == "partial":
        key = next(iter(refs))
        state[key] = extra[key]
    elif mode == "drift":
        state[next(iter(original))] = "sha256:" + "0" * 64
    elif mode == "missing-baseline":
        state.clear()
    elif mode == "bad-archive":
        checksum = "0" * 64
    all_images = {**baseline["image_digests"], **refs}
    calls: list[tuple[str, ...]] = []

    def run(*argv: str, timeout: int = 60) -> str:
        if "import" in argv:
            calls.append(argv)
            assert argv[-1] == str(archive) and "--local" in argv
            assert state == original
            state.update(extra)
            return ""
        if "check" in argv:
            return "\n".join(state)
        if "inspecti" in argv:
            ref = argv[-1]
            return json.dumps(
                {"status": {"repoTags": [ref], "repoDigests": [all_images[ref]]}}
            )
        raise AssertionError(argv)

    scope = HELPER["import_cilium"].__globals__
    monkeypatch.setitem(scope, "run", run)
    monkeypatch.setitem(scope, "runtime_refs", lambda: dict(state))
    monkeypatch.setitem(scope, "verify_guest_identity", lambda *_: None)
    args = (
        (archive, checksum, refs),
        (baseline_path, baseline["archive_sha256"], baseline["image_digests"]),
        "fixture",
        "1.36.7",
    )
    if mode in ("fresh", "repeat"):
        assert HELPER["import_cilium"](*args) is (mode == "fresh")
        assert HELPER["import_cilium"](*args) is False
        assert state == {**original, **extra}
    else:
        with pytest.raises(REJECTED):
            HELPER["import_cilium"](*args)
    assert len(calls) == int(mode == "fresh")


def test_cilium_import_has_independent_approval_and_baseline() -> None:
    tasks = yaml.safe_load((ROLE / "tasks/offline_cilium_images.yml").read_text())
    assert (
        "kubernetes_offline_cilium_import_approved | bool"
        in tasks[0]["ansible.builtin.assert"]["that"]
    )
    assert "kubernetes_offline_images_archive_sha256" in str(tasks)
    assert "import-cilium" in str(tasks)
