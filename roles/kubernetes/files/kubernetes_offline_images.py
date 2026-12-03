# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build and verify a bounded offline OCI archive from reviewed publisher evidence."""

import argparse
import hashlib
import io
import json
import os
import re
import stat
import subprocess
import tarfile
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

PREFIX = "registry.k8s.io/"
NAMES = {
    "kube-apiserver",
    "kube-controller-manager",
    "kube-scheduler",
    "kube-proxy",
    "coredns/coredns",
    "pause",
    "etcd",
}
IDENTITY = "krel-trust@k8s-releng-prod.iam.gserviceaccount.com"
ISSUER = "https://accounts.google.com"
IMAGE_NAME = "io.containerd.image.name"
REF_NAME = "org.opencontainers.image.ref.name"
MAX_ARCHIVE = 512 * 1024**2
MAX_JSON = 2 * 1024**2
CTR = [
    "/usr/bin/ctr",
    "--address",
    "/run/containerd/containerd.sock",
    "--namespace",
    "k8s.io",
]
CRI = [
    "/usr/bin/crictl",
    "--runtime-endpoint=unix:///run/containerd/containerd.sock",
    "--image-endpoint=unix:///run/containerd/containerd.sock",
]


class RejectedError(ValueError):
    """A trust or lifecycle contract was violated."""


def require(ok: Any, message: str) -> None:
    if not ok:
        raise RejectedError(message)


def digest(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def sha_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hash_stream(stream)


def hash_stream(stream: Any) -> str:
    value = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        value.update(block)
    return value.hexdigest()


def trusted_file(path: Path, maximum: int) -> None:
    info = path.lstat()
    require(
        path.resolve() == path
        and stat.S_ISREG(info.st_mode)
        and info.st_uid in (0, os.getuid())
        and not info.st_mode & 0o022
        and info.st_nlink == 1
        and 0 < info.st_size <= maximum,
        "Unsafe or oversized file: " + str(path),
    )


def read_json(path: Path, expected: str = "") -> Any:
    trusted_file(path, MAX_JSON)
    raw = path.read_bytes()
    require(
        not expected or digest(raw) == "sha256:" + expected,
        "Reviewed JSON hash mismatch",
    )
    return json.loads(raw)


def validate_map(images: dict[str, str], cilium: bool = False) -> None:
    if cilium:
        require(
            isinstance(images, dict) and len(images) == 2, "Expected two Cilium images"
        )
        repos = set()
        for ref, locked in images.items():
            require(
                isinstance(ref, str)
                and isinstance(locked, str)
                and re.fullmatch(
                    r"quay[.]io/cilium/(cilium|operator-generic):v1[.][0-9]+[.][0-9]+",
                    ref,
                ),
                "Unexpected Cilium image reference",
            )
            repo = ref.rsplit(":", 1)[0]
            repos.add(repo)
            require(
                re.fullmatch(re.escape(repo) + r"@sha256:[a-f0-9]{64}", locked),
                "Invalid Cilium digest reference",
            )
        require(
            repos == {"quay.io/cilium/cilium", "quay.io/cilium/operator-generic"}
            and len({ref.rsplit(":", 1)[1] for ref in images}) == 1,
            "Unexpected Cilium repository or release closure",
        )
        return
    require(
        isinstance(images, dict) and len(images) == 7,
        "Expected exactly seven image references",
    )
    names = set()
    for ref, locked in images.items():
        require(
            isinstance(ref, str)
            and isinstance(locked, str)
            and re.fullmatch(r"registry[.]k8s[.]io/[a-z0-9/-]+:[A-Za-z0-9._-]+", ref),
            "Unexpected image reference",
        )
        repo = ref.rsplit(":", 1)[0]
        names.add(repo.removeprefix(PREFIX))
        require(
            re.fullmatch(re.escape(repo) + r"@sha256:[a-f0-9]{64}", locked),
            "Invalid image digest reference",
        )
    require(names == NAMES, "Unexpected control-plane image repositories")


def blob_name(value: str) -> str:
    require(
        isinstance(value, str) and re.fullmatch(r"sha256:[a-f0-9]{64}", value),
        "Invalid blob digest",
    )
    return "blobs/sha256/" + value.split(":")[1]


def checked_blob(path: Path, descriptor: dict[str, Any]) -> None:
    trusted_file(path, MAX_ARCHIVE)
    require(
        path.stat().st_size == descriptor["size"]
        and "sha256:" + sha_file(path) == descriptor["digest"],
        "Blob size or digest mismatch",
    )


def verify_receipt(row: dict[str, Any], receipt: dict[str, Any]) -> None:
    require(
        receipt["reference"] == row["reference"]
        and receipt["publisher_verified"] is True
        and receipt["identity"] == IDENTITY
        and receipt["issuer"] == ISSUER
        and receipt["signed_index_digest"] == row["tag_digest"]
        and receipt["platform_digest"] == row["amd64_digest"],
        "Publisher evidence does not bind exact image",
    )


def collect(
    source: Path, lock_sha: str, receipt_sha: str
) -> tuple[dict[str, str], list[dict[str, Any]], dict[str, Path]]:
    lock = read_json(source / "candidate-image-lock.json", lock_sha)
    evidence = read_json(source / "publisher-verification-receipt.json", receipt_sha)
    rows = lock["images"]
    receipts = {r["reference"]: r for r in evidence["images"]}
    images = {
        r["reference"]: r["reference"].rsplit(":", 1)[0] + "@" + r["amd64_digest"]
        for r in rows
    }
    validate_map(images)
    require(
        len(rows) == len(receipts) == len(evidence["images"]) == 7
        and set(receipts) == set(images),
        "Unexpected image or evidence count",
    )
    descriptors = []
    blobs: dict[str, Path] = {}
    for row in sorted(rows, key=lambda r: r["reference"]):
        ref = row["reference"]
        repo, tag = ref.rsplit(":", 1)
        verify_receipt(row, receipts[ref])
        directory = source / repo.removeprefix(PREFIX).replace("/", "_")
        index_path = directory / "tag-manifest.json"
        platform_path = directory / "amd64-manifest.json"
        for p in (index_path, platform_path):
            trusted_file(p, MAX_JSON)
        index_raw, platform_raw = index_path.read_bytes(), platform_path.read_bytes()
        require(
            digest(index_raw) == row["tag_digest"]
            and digest(platform_raw) == row["amd64_digest"],
            "Reviewed manifest bytes changed",
        )
        index, manifest = json.loads(index_raw), json.loads(platform_raw)
        selected = [
            m
            for m in index["manifests"]
            if m.get("platform", {}).get("os") == "linux"
            and m["platform"].get("architecture") == "amd64"
            and not m["platform"].get("variant")
        ]
        require(
            len(selected) == 1
            and selected[0]["digest"] == row["amd64_digest"]
            and selected[0]["size"] == len(platform_raw),
            "Signed index does not cover selected platform",
        )
        require(
            manifest["schemaVersion"] == 2
            and manifest["config"] == row["config"]
            and manifest["layers"] == row["layers"]
            and bool(manifest["layers"]),
            "Manifest closure differs from reviewed lock",
        )
        blobs[blob_name(row["amd64_digest"])] = platform_path
        for desc in [manifest["config"], *manifest["layers"]]:
            name = blob_name(desc["digest"])
            p = source / "verified-blobs" / name.rsplit("/", 1)[1]
            checked_blob(p, desc)
            blobs[name] = p
        config = read_json(blobs[blob_name(manifest["config"]["digest"])])
        require(
            config["architecture"] == "amd64" and config["os"] == "linux",
            "Wrong image platform",
        )
        for name, annotation in ((ref, tag), (images[ref], row["amd64_digest"])):
            descriptors.append(
                {
                    "mediaType": selected[0]["mediaType"],
                    "digest": row["amd64_digest"],
                    "size": len(platform_raw),
                    "platform": {"os": "linux", "architecture": "amd64"},
                    "annotations": {IMAGE_NAME: name, REF_NAME: annotation},
                }
            )
    require(
        sum(p.stat().st_size for p in blobs.values()) < MAX_ARCHIVE,
        "Image closure exceeds limit",
    )
    return images, descriptors, blobs


def add_bytes(archive: tarfile.TarFile, name: str, raw: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(raw)
    info.mode = 0o600
    archive.addfile(info, io.BytesIO(raw))


def prepare(
    source: Path, workspace: Path, lock_sha: str, receipt_sha: str
) -> dict[str, Any]:
    require(os.geteuid() != 0, "Controller preparation must be unprivileged")
    info = workspace.lstat()
    require(
        workspace.resolve() == workspace
        and stat.S_ISDIR(info.st_mode)
        and info.st_uid == os.getuid()
        and not info.st_mode & 0o077,
        "Unsafe private workspace",
    )
    for value in (lock_sha, receipt_sha):
        require(
            re.fullmatch(r"[a-f0-9]{64}", value), "Independent SHA256 lock required"
        )
    images, descriptors, blobs = collect(source, lock_sha, receipt_sha)
    fd, tmp = tempfile.mkstemp(prefix=".oci-", dir=workspace)
    path = Path(tmp)
    try:
        with (
            os.fdopen(fd, "wb") as stream,
            tarfile.open(
                fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT
            ) as archive,
        ):
            add_bytes(archive, "oci-layout", b'{"imageLayoutVersion":"1.0.0"}')
            add_bytes(
                archive,
                "index.json",
                json.dumps(
                    {"schemaVersion": 2, "manifests": descriptors},
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode(),
            )
            for name, blob in sorted(blobs.items()):
                entry = tarfile.TarInfo(name)
                entry.size = blob.stat().st_size
                entry.mode = 0o600
                with blob.open("rb") as content:
                    archive.addfile(entry, content)
        verify_archive(path, images)
        sha = sha_file(path)
        dest = workspace / ("control-plane-" + sha + ".tar")
        changed = not dest.exists()
        if changed:
            os.link(path, dest)
        else:
            trusted_file(dest, MAX_ARCHIVE)
            require(sha_file(dest) == sha, "Existing archive content differs")
        return {
            "archive": str(dest),
            "archive_sha256": sha,
            "image_digests": images,
            "changed": changed,
        }
    finally:
        path.unlink()


def member_json(archive: tarfile.TarFile, name: str) -> Any:
    member = archive.getmember(name)
    require(member.isfile() and 0 < member.size <= MAX_JSON, "Invalid JSON member")
    stream = archive.extractfile(member)
    require(stream is not None, "Missing JSON member")
    assert stream is not None
    with stream:
        return json.load(stream)


def verify_archive(
    path: Path, images: dict[str, str], cilium: bool = False
) -> dict[str, str]:
    validate_map(images, cilium)
    trusted_file(path, MAX_ARCHIVE)
    expected_refs = {
        **{k: v.split("@")[1] for k, v in images.items()},
        **{v: v.split("@")[1] for v in images.values()},
    }
    configs: dict[str, str] = {}
    with tarfile.open(path, "r:") as archive:
        members = archive.getmembers()
        require(
            0 < len(members) <= 512 and len({m.name for m in members}) == len(members),
            "Duplicate or excessive archive members",
        )
        sizes = {m.name: m.size for m in members}
        for m in members:
            require(
                m.isfile() and 0 < m.size <= MAX_ARCHIVE,
                "Nonregular or oversized archive member",
            )
            if m.name in ("oci-layout", "index.json"):
                continue
            require(
                re.fullmatch(r"blobs/sha256/[a-f0-9]{64}", m.name),
                "Unexpected archive member",
            )
            stream = archive.extractfile(m)
            require(stream is not None, "Unreadable archive blob")
            assert stream is not None
            with stream:
                require(
                    hash_stream(stream) == m.name.rsplit("/", 1)[1],
                    "Archive blob digest mismatch",
                )
        require(
            member_json(archive, "oci-layout") == {"imageLayoutVersion": "1.0.0"},
            "Wrong OCI layout",
        )
        idx = member_json(archive, "index.json")
        require(
            idx["schemaVersion"] == 2 and len(idx["manifests"]) == 2 * len(images),
            "Wrong archive index",
        )
        seen: dict[str, str] = {}
        closure = {"oci-layout", "index.json"}
        for entry in idx["manifests"]:
            ref = entry["annotations"][IMAGE_NAME]
            require(
                ref in expected_refs
                and ref not in seen
                and entry["digest"] == expected_refs[ref]
                and entry["platform"] == {"os": "linux", "architecture": "amd64"},
                "Unexpected OCI reference",
            )
            require(
                set(entry["annotations"]) == {IMAGE_NAME, REF_NAME},
                "Unexpected reference annotations",
            )
            seen[ref] = entry["digest"]
            name = blob_name(entry["digest"])
            require(sizes.get(name) == entry["size"], "Manifest member length mismatch")
            closure.add(name)
            manifest = member_json(archive, name)
            require(
                manifest["schemaVersion"] == 2
                and manifest["mediaType"] == entry["mediaType"]
                and bool(manifest["layers"]),
                "Unexpected image manifest",
            )
            for desc in [manifest["config"], *manifest["layers"]]:
                name = blob_name(desc["digest"])
                require(
                    sizes.get(name) == desc["size"], "Missing or incorrect content blob"
                )
                closure.add(name)
            config = member_json(archive, blob_name(manifest["config"]["digest"]))
            require(
                config["os"] == "linux" and config["architecture"] == "amd64",
                "Invalid config platform",
            )
            config_id = manifest["config"]["digest"]
            require(
                config_id not in configs or configs[config_id] == entry["digest"],
                "Ambiguous config identifier",
            )
            configs[config_id] = entry["digest"]
        require(
            seen == expected_refs and set(sizes) == closure,
            "Archive contains unexpected refs or content",
        )
    return {**expected_refs, **configs}


def run(*argv: str, timeout: int = 60) -> str:
    return subprocess.check_output(argv, text=True, timeout=timeout)


def runtime_refs() -> dict[str, str]:
    lines = run(*CTR, "images", "list").splitlines()
    require(
        bool(lines) and lines[0].split()[:3] == ["REF", "TYPE", "DIGEST"],
        "Unexpected ctr image listing",
    )
    refs: dict[str, str] = {}
    for line in lines[1:]:
        cols = line.split()
        require(
            len(cols) >= 3
            and cols[0] not in refs
            and re.fullmatch(r"sha256:[a-f0-9]{64}", cols[2]),
            "Unexpected runtime image row",
        )
        refs[cols[0]] = cols[2]
    return refs


def verify_runtime(images: dict[str, str], expected: dict[str, str]) -> None:
    refs = runtime_refs()
    require(
        all(expected.get(k) == v for k, v in refs.items()),
        "Unexpected runtime image reference or digest",
    )
    ready = set(
        run(
            *CTR, "images", "check", "--quiet", "--snapshotter", "overlayfs"
        ).splitlines()
    )
    require(
        set(images) | set(images.values()) <= ready <= set(refs),
        "Required image content is missing or not unpacked",
    )
    for ref, locked in images.items():
        require(
            refs.get(ref) == refs.get(locked) == expected[ref],
            "Missing exact local reference",
        )
        status = json.loads(run(*CRI, "inspecti", ref))["status"]
        require(
            ref in status["repoTags"] and locked in status["repoDigests"],
            "CRI does not expose exact image identity",
        )


def verify_guest_identity(
    guest_uuid: str, release: str, images: dict[str, str]
) -> None:
    require(os.geteuid() == 0, "Guest root required")
    require(
        uuid.UUID(Path("/sys/class/dmi/id/product_uuid").read_text().strip())
        == uuid.UUID(guest_uuid)
        and run("/usr/bin/systemd-detect-virt", "--vm").strip() == "kvm",
        "Wrong guest",
    )
    require(
        run("/usr/bin/kubeadm", "version", "-o", "short").strip() == "v" + release,
        "Wrong kubeadm release",
    )
    require(
        set(
            run(
                "/usr/bin/kubeadm",
                "config",
                "images",
                "list",
                "--kubernetes-version=v" + release,
            ).splitlines()
        )
        == set(images),
        "Image lock differs from actual kubeadm requirements",
    )
    for unit, active in (
        ("containerd.service", "active"),
        ("kubelet.service", "inactive"),
    ):
        require(
            run(
                "/usr/bin/systemctl", "show", unit, "-p", "ActiveState", "--value"
            ).strip()
            == active
            and run(
                "/usr/bin/systemctl", "show", unit, "-p", "UnitFileState", "--value"
            ).strip()
            == "disabled",
            "Unexpected service state: " + unit,
        )
    version = run("/usr/bin/containerd", "--version")
    require(
        re.search(r"(?<![0-9])v?2[.]2[.][0-9]+", version),
        "Unsupported containerd runtime version",
    )
    info = json.loads(run(*CRI, "info"))
    ready = [c for c in info["status"]["conditions"] if c["type"] == "RuntimeReady"]
    runtime = info["config"]["containerd"]
    runc = runtime["runtimes"]["runc"]
    require(
        len(ready) == 1
        and ready[0]["status"] is True
        and runtime["defaultRuntimeName"] == "runc"
        and runc["runtimeType"] == "io.containerd.runc.v2"
        and runc["options"]["SystemdCgroup"] is True,
        "Containerd runtime readiness or systemd cgroups differ",
    )
    require(
        not Path("/etc/kubernetes/admin.conf").exists()
        and not run(*CTR, "containers", "list", "--quiet").strip()
        and not run(*CTR, "tasks", "list", "--quiet").strip(),
        "Existing Kubernetes or runtime workload",
    )


def import_images(
    path: Path, archive_sha: str, images: dict[str, str], guest_uuid: str, release: str
) -> bool:
    require(
        re.fullmatch(r"[a-f0-9]{64}", archive_sha),
        "Independent archive SHA256 required",
    )
    trusted_file(path, MAX_ARCHIVE)
    require(sha_file(path) == archive_sha, "Offline archive digest mismatch")
    expected = verify_archive(path, images)
    verify_guest_identity(guest_uuid, release, images)
    refs = runtime_refs()
    if refs:
        verify_runtime(images, expected)
        return False
    run(
        *CTR,
        "images",
        "import",
        "--local",
        "--platform",
        "linux/amd64",
        "--snapshotter",
        "overlayfs",
        str(path),
        timeout=600,
    )
    # CRI consumes containerd image events asynchronously. Retry only verification,
    # never a failed or partial import.
    for _ in range(20):
        try:
            verify_runtime(images, expected)
        except (RejectedError, subprocess.CalledProcessError):
            time.sleep(1)
        else:
            return True
    verify_runtime(images, expected)
    return True


def import_cilium(
    cilium_archive: tuple[Path, str, dict[str, str]],
    baseline_archive: tuple[Path, str, dict[str, str]],
    guest_uuid: str,
    release: str,
) -> bool:
    """Extend the exact accepted pre-bootstrap image set without replacing it."""
    path, archive_sha, images = cilium_archive
    baseline_path, baseline_sha, baseline_images = baseline_archive
    for candidate, checksum in ((path, archive_sha), (baseline_path, baseline_sha)):
        require(
            re.fullmatch(r"[a-f0-9]{64}", checksum),
            "Independent archive SHA256 required",
        )
        trusted_file(candidate, MAX_ARCHIVE)
        require(sha_file(candidate) == checksum, "Offline archive digest mismatch")
    baseline = verify_archive(baseline_path, baseline_images)
    added = verify_archive(path, images, cilium=True)
    require(not (set(baseline) & set(added)), "Image identity collision")
    combined = {**baseline, **added}
    verify_guest_identity(guest_uuid, release, baseline_images)
    refs = runtime_refs()
    if set(refs) & set(added):
        verify_runtime({**baseline_images, **images}, combined)
        return False
    verify_runtime(baseline_images, baseline)
    run(
        *CTR,
        "images",
        "import",
        "--local",
        "--platform",
        "linux/amd64",
        "--snapshotter",
        "overlayfs",
        str(path),
        timeout=600,
    )
    for _ in range(20):
        try:
            verify_runtime({**baseline_images, **images}, combined)
        except (RejectedError, subprocess.CalledProcessError):
            time.sleep(1)
        else:
            return True
    verify_runtime({**baseline_images, **images}, combined)
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("prepare")
    for name in ("source", "workspace"):
        build.add_argument(name, type=Path)
    build.add_argument("lock_sha")
    build.add_argument("receipt_sha")
    load = sub.add_parser("import")
    load.add_argument("archive", type=Path)
    for name in ("archive_sha", "images_json", "guest_uuid", "release"):
        load.add_argument(name)
    cilium = sub.add_parser("import-cilium")
    cilium.add_argument("archive", type=Path)
    cilium.add_argument("archive_sha")
    cilium.add_argument("images_json")
    cilium.add_argument("baseline_archive", type=Path)
    for name in ("baseline_sha", "baseline_images_json", "guest_uuid", "release"):
        cilium.add_argument(name)
    args = parser.parse_args()
    if args.command == "prepare":
        print(
            json.dumps(
                prepare(args.source, args.workspace, args.lock_sha, args.receipt_sha),
                sort_keys=True,
            )
        )
    elif args.command == "import-cilium":
        changed = import_cilium(
            (args.archive, args.archive_sha, json.loads(args.images_json)),
            (
                args.baseline_archive,
                args.baseline_sha,
                json.loads(args.baseline_images_json),
            ),
            args.guest_uuid,
            args.release,
        )
        print(
            "IMPORTED: exact reviewed Cilium images"
            if changed
            else "UNCHANGED: exact reviewed Cilium images"
        )
    else:
        changed = import_images(
            args.archive,
            args.archive_sha,
            json.loads(args.images_json),
            args.guest_uuid,
            args.release,
        )
        print(
            "IMPORTED: exact reviewed image set"
            if changed
            else "UNCHANGED: exact reviewed image set"
        )


if __name__ == "__main__":
    os.umask(0o077)
    main()
