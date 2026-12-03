# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Prepare the reviewed, minimal offline Cilium chart and AMD64 image closure."""

import hashlib
import io
import json
import os
import re
import stat
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any

import yaml

REPOS = {"quay.io/cilium/cilium", "quay.io/cilium/operator-generic"}
ALLOWED_KINDS = {
    "Namespace",
    "ConfigMap",
    "ServiceAccount",
    "ClusterRole",
    "ClusterRoleBinding",
    "Role",
    "RoleBinding",
    "DaemonSet",
    "Deployment",
}
MAX_ARCHIVE = 512 * 1024**2
MAX_JSON = 2 * 1024**2


def require(ok: Any, message: str) -> None:
    if not ok:
        raise ValueError(message)


def hash_stream(stream: Any) -> str:
    value = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        value.update(block)
    return value.hexdigest()


def sha_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hash_stream(stream)


def trusted_file(path: Path, maximum: int, expected: str = "") -> None:
    info = path.lstat()
    require(
        path.resolve() == path
        and stat.S_ISREG(info.st_mode)
        and info.st_uid in (0, os.getuid())
        and not info.st_mode & 0o022
        and info.st_nlink == 1
        and 0 < info.st_size <= maximum,
        "Unsafe input file",
    )
    if expected:
        require(
            re.fullmatch(r"[a-f0-9]{64}", expected) and sha_file(path) == expected,
            "Reviewed file digest mismatch",
        )


def read_json(path: Path, expected: str = "") -> Any:
    trusted_file(path, MAX_JSON, expected)
    return json.loads(path.read_bytes())


def blob_key(digest: str) -> str:
    require(
        isinstance(digest, str) and re.fullmatch(r"sha256:[a-f0-9]{64}", digest),
        "Invalid content digest",
    )
    return "blobs/sha256/" + digest[7:]


def verify_content(path: Path, descriptor: dict[str, Any]) -> None:
    trusted_file(path, MAX_ARCHIVE)
    require(
        path.stat().st_size == descriptor["size"]
        and sha_file(path) == descriptor["digest"][7:],
        "Image content differs from verified descriptor",
    )


def collect(
    source: Path, lock_sha: str, version: str
) -> tuple[dict[str, str], list[dict[str, Any]], dict[str, Path]]:
    lock = read_json(source / "candidate-images.json", lock_sha)
    rows = lock["images"]
    require(
        isinstance(rows, list) and len(rows) in (2, 3),
        "Unexpected image lock cardinality",
    )
    selected = [r for r in rows if r["repository"] in REPOS]
    require(
        len(selected) == 2 and {r["repository"] for r in selected} == REPOS,
        "Expected exact minimal Cilium image set",
    )
    require(
        len({r["repository"] for r in rows}) == len(rows), "Duplicate image repository"
    )
    require(
        {r["repository"] for r in rows} <= REPOS | {"quay.io/cilium/cilium-envoy"},
        "Unexpected image repository",
    )
    refs: dict[str, str] = {}
    entries = []
    blobs: dict[str, Path] = {}
    for row in sorted(selected, key=lambda r: r["repository"]):
        repo = row["repository"]
        tag = row["tag"]
        require(
            tag == "v" + version
            and row["signature_verified"] is True
            and row["identity"]
            == "https://github.com/cilium/cilium/.github/workflows/build-images-releases.yaml@refs/tags/"
            + tag
            and re.fullmatch(r"[a-f0-9]{64}", row["signature_sha256"]),
            "Missing independently verified Cilium publisher evidence",
        )
        folder = source / repo.rsplit("/", 1)[1]
        index = read_json(folder / "index.json", row["index_digest"][7:])
        manifest_path = folder / "amd64-manifest.json"
        manifest = read_json(manifest_path, row["platform_digest"][7:])
        choices = [
            x
            for x in index["manifests"]
            if x.get("platform", {}).get("os") == "linux"
            and x["platform"].get("architecture") == "amd64"
            and not x["platform"].get("variant")
        ]
        require(
            len(choices) == 1
            and choices[0]["digest"] == row["platform_digest"]
            and choices[0]["size"] == manifest_path.stat().st_size,
            "Signed index does not bind exact platform manifest",
        )
        require(
            manifest["schemaVersion"] == 2
            and manifest["config"] == row["config"]
            and manifest["layers"] == row["layers"]
            and bool(manifest["layers"]),
            "Manifest closure differs",
        )
        blobs[blob_key(row["platform_digest"])] = manifest_path
        for descriptor in [manifest["config"], *manifest["layers"]]:
            key = blob_key(descriptor["digest"])
            path = source / "verified-blobs" / key.rsplit("/", 1)[1]
            verify_content(path, descriptor)
            blobs[key] = path
        config = read_json(blobs[blob_key(manifest["config"]["digest"])])
        require(
            config["architecture"] == "amd64" and config["os"] == "linux",
            "Wrong image platform",
        )
        tag_ref = repo + ":" + tag
        digest_ref = repo + "@" + row["platform_digest"]
        refs[tag_ref] = digest_ref
        for name, annotation in ((tag_ref, tag), (digest_ref, row["platform_digest"])):
            entries.append(
                {
                    "mediaType": choices[0]["mediaType"],
                    "digest": row["platform_digest"],
                    "size": manifest_path.stat().st_size,
                    "platform": {"os": "linux", "architecture": "amd64"},
                    "annotations": {
                        "io.containerd.image.name": name,
                        "org.opencontainers.image.ref.name": annotation,
                    },
                }
            )
    require(
        sum(p.stat().st_size for p in blobs.values()) < MAX_ARCHIVE,
        "Image closure exceeds size limit",
    )
    return refs, entries, blobs


def verify_render(raw: bytes, refs: dict[str, str]) -> None:
    require(0 < len(raw) <= MAX_JSON, "Unexpected manifest length")
    docs = [x for x in yaml.safe_load_all(raw) if x]
    expected_images = {tag + "@" + digest.split("@")[1] for tag, digest in refs.items()}
    images: set[str] = set()
    workloads = set()
    config = None
    identities = set()
    for doc in docs:
        kind, metadata = doc["kind"], doc["metadata"]
        identity = (kind, metadata.get("namespace", ""), metadata["name"])
        require(
            kind in ALLOWED_KINDS and identity not in identities,
            "Unexpected or duplicate resource",
        )
        identities.add(identity)
        require(
            metadata.get("namespace", "") in ("", "kube-system", "cilium-secrets"),
            "Unexpected resource namespace",
        )
        if kind == "Namespace":
            require(metadata["name"] == "cilium-secrets", "Unexpected namespace")
        if kind == "ConfigMap" and metadata["name"] == "cilium-config":
            require(config is None, "Duplicate Cilium config")
            config = doc["data"]
        if kind not in ("DaemonSet", "Deployment"):
            continue
        workloads.add((kind, metadata["name"]))
        require(
            metadata.get("namespace") == "kube-system", "Unexpected workload namespace"
        )
        spec = doc["spec"]["template"]["spec"]
        require(spec.get("hostNetwork") is True, "Unexpected CNI network mode")
        for container in spec.get("initContainers", []) + spec["containers"]:
            require(
                container["image"] in expected_images
                and container["imagePullPolicy"] == "Never",
                "Unexpected image or enabled registry pull",
            )
            images.add(container["image"])
    require(
        workloads == {("DaemonSet", "cilium"), ("Deployment", "cilium-operator")}
        and images == expected_images,
        "Unexpected workload/image closure",
    )
    required_config = {
        "enable-ipv4": "true",
        "enable-ipv6": "false",
        "routing-mode": "tunnel",
        "tunnel-protocol": "vxlan",
        "enable-l7-proxy": "false",
        "enable-ipv4-masquerade": "false",
        "enable-ipv6-masquerade": "false",
        "kube-proxy-replacement": "false",
        "enable-hubble": "false",
        "ipam": "kubernetes",
    }
    require(
        config is not None
        and all(config.get(k) == v for k, v in required_config.items()),
        "Rendered Cilium network policy differs",
    )


def archive_file(
    path: Path, entries: list[dict[str, Any]], blobs: dict[str, Path]
) -> None:
    expected: dict[str, str] = {}
    with tarfile.open(path, "w", format=tarfile.USTAR_FORMAT) as archive:
        for name, raw in (
            ("oci-layout", b'{"imageLayoutVersion":"1.0.0"}'),
            (
                "index.json",
                json.dumps(
                    {"schemaVersion": 2, "manifests": entries},
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode(),
            ),
        ):
            item = tarfile.TarInfo(name)
            item.size, item.mode = len(raw), 0o600
            archive.addfile(item, io.BytesIO(raw))
            expected[name] = hashlib.sha256(raw).hexdigest()
        for name, source in sorted(blobs.items()):
            item = tarfile.TarInfo(name)
            item.size, item.mode = source.stat().st_size, 0o600
            with source.open("rb") as stream:
                archive.addfile(item, stream)
            expected[name] = name.rsplit("/", 1)[1]
    require(path.stat().st_size < MAX_ARCHIVE, "Archive exceeds size bound")
    with tarfile.open(path, "r:") as archive:
        members = archive.getmembers()
        require(
            len(members) == len(expected)
            and {m.name for m in members} == set(expected),
            "Archive member set differs",
        )
        for member in members:
            require(member.isfile(), "Unexpected nonregular archive member")
            member_stream = archive.extractfile(member)
            assert member_stream is not None
            with member_stream:
                require(
                    hash_stream(member_stream) == expected[member.name],
                    "Archive bytes changed",
                )


def publish(path: Path, workspace: Path, name: str) -> tuple[str, bool]:
    digest = sha_file(path)
    dest = workspace / (name + "-" + digest)
    if dest.exists():
        trusted_file(dest, MAX_ARCHIVE, digest)
        return str(dest), False
    os.link(path, dest)
    return str(dest), True


def prepare(contract: dict[str, str]) -> dict[str, Any]:
    require(os.geteuid() != 0, "Controller preparation must be unprivileged")
    source, workspace = Path(contract["source"]), Path(contract["workspace"])
    info = workspace.lstat()
    require(
        workspace.resolve() == workspace
        and stat.S_ISDIR(info.st_mode)
        and info.st_uid == os.getuid()
        and not info.st_mode & 0o077,
        "Unsafe private workspace",
    )
    for key in ("lock_sha", "chart_sha", "helm_sha", "values_sha", "render_sha"):
        require(
            re.fullmatch(r"[a-f0-9]{64}", contract[key]),
            "Independent reviewed digest required",
        )
    for key in ("cilium_version", "kubernetes_version"):
        require(
            re.fullmatch(r"1[.][0-9]+[.][0-9]+", contract[key]),
            "Exact release required",
        )
    helm = Path(contract["helm"])
    chart = source / ("cilium-" + contract["cilium_version"] + ".tgz")
    values = Path(contract["values"])
    trusted_file(helm, 200 * 1024**2, contract["helm_sha"])
    trusted_file(chart, 10 * 1024**2, contract["chart_sha"])
    trusted_file(values, MAX_JSON, contract["values_sha"])
    refs, entries, blobs = collect(
        source, contract["lock_sha"], contract["cilium_version"]
    )
    with tempfile.TemporaryDirectory(prefix=".cilium-", dir=workspace) as tmp:
        temp = Path(tmp)
        raw = subprocess.check_output(
            [
                str(helm),
                "template",
                "cilium",
                str(chart),
                "--namespace",
                "kube-system",
                "--kube-version",
                contract["kubernetes_version"],
                "-f",
                str(values),
            ],
            env={"PATH": "/usr/bin:/bin", "HOME": str(temp), "LANG": "C.UTF-8"},
            timeout=60,
        )
        require(
            hashlib.sha256(raw).hexdigest() == contract["render_sha"],
            "Rendered manifest differs from reviewed bytes",
        )
        verify_render(raw, refs)
        manifest = temp / "manifest"
        manifest.write_bytes(raw)
        archive = temp / "images.tar"
        archive_file(archive, entries, blobs)
        manifest_path, manifest_changed = publish(
            manifest, workspace, "cilium-manifest.yaml"
        )
        archive_path, archive_changed = publish(archive, workspace, "cilium-images.tar")
        return {
            "manifest": manifest_path,
            "manifest_sha256": contract["render_sha"],
            "archive": archive_path,
            "archive_sha256": sha_file(archive),
            "image_digests": refs,
            "changed": manifest_changed or archive_changed,
        }


if __name__ == "__main__":
    os.umask(0o077)
    require(len(sys.argv) == 2, "Exact reviewed preparation contract required")
    print(json.dumps(prepare(json.loads(sys.argv[1])), sort_keys=True))
