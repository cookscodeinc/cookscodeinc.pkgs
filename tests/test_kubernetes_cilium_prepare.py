# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Validate the offline Cilium preparation trust and manifest contracts."""

import hashlib
import json
import runpy
from pathlib import Path
from typing import Any

import pytest
import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles/kubernetes"
HELPER = runpy.run_path(str(ROLE / "files/kubernetes_cilium_prepare.py"))
CONFIG = {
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
REFS = {
    "quay.io/cilium/cilium:v1.20.5": "quay.io/cilium/cilium@sha256:" + "a" * 64,
    "quay.io/cilium/operator-generic:v1.20.5": "quay.io/cilium/operator-generic@sha256:"
    + "b" * 64,
}


def manifests() -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = [
        {
            "kind": "ConfigMap",
            "metadata": {"name": "cilium-config", "namespace": "kube-system"},
            "data": dict(CONFIG),
        }
    ]
    for (kind, name), (tag, digest) in zip(
        (("DaemonSet", "cilium"), ("Deployment", "cilium-operator")),
        REFS.items(),
        strict=True,
    ):
        docs.append(
            {
                "kind": kind,
                "metadata": {"name": name, "namespace": "kube-system"},
                "spec": {
                    "template": {
                        "spec": {
                            "hostNetwork": True,
                            "containers": [
                                {
                                    "image": tag + "@" + digest.split("@")[1],
                                    "imagePullPolicy": "Never",
                                }
                            ],
                        }
                    }
                },
            }
        )
    return docs


def test_exact_render() -> None:
    HELPER["verify_render"](yaml.safe_dump_all(manifests()).encode(), REFS)


@pytest.mark.parametrize(
    "mutation",
    ["ipv6", "masquerade", "wrong-image", "pull", "extra", "duplicate", "namespace"],
)
def test_reject_render_drift(mutation: str) -> None:
    docs = manifests()
    container = docs[1]["spec"]["template"]["spec"]["containers"][0]
    if mutation == "ipv6":
        docs[0]["data"]["enable-ipv6"] = "true"
    elif mutation == "masquerade":
        docs[0]["data"]["enable-ipv4-masquerade"] = "true"
    elif mutation == "wrong-image":
        container["image"] = "example.invalid/unreviewed:latest"
    elif mutation == "pull":
        container["imagePullPolicy"] = "IfNotPresent"
    elif mutation == "extra":
        docs.append({"kind": "Secret", "metadata": {"name": "unexpected"}})
    elif mutation == "duplicate":
        docs.append(docs[0])
    else:
        docs[1]["metadata"]["namespace"] = "default"
    with pytest.raises(ValueError):
        HELPER["verify_render"](yaml.safe_dump_all(docs).encode(), REFS)


def raw(data: Any) -> bytes:
    return json.dumps(data, sort_keys=True).encode()


def descriptor(data: bytes, media: str) -> dict[str, Any]:
    return {
        "size": len(data),
        "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
        "mediaType": media,
    }


def make_source(root: Path) -> tuple[Path, str]:
    source = root / "source"
    source.mkdir()
    blobs = source / "verified-blobs"
    blobs.mkdir()
    rows = []
    for repo in sorted(HELPER["REPOS"]):
        folder = source / repo.rsplit("/", 1)[1]
        folder.mkdir()
        cfg = raw({"architecture": "amd64", "os": "linux", "fixture": repo})
        layer = b"synthetic content, not executed"
        config = descriptor(cfg, "application/vnd.oci.image.config.v1+json")
        layer_desc = descriptor(layer, "application/vnd.oci.image.layer.v1.tar+gzip")
        for data in (cfg, layer):
            (blobs / hashlib.sha256(data).hexdigest()).write_bytes(data)
        manifest = raw({"schemaVersion": 2, "config": config, "layers": [layer_desc]})
        child = descriptor(manifest, "application/vnd.oci.image.manifest.v1+json")
        index = raw(
            {
                "manifests": [
                    {**child, "platform": {"os": "linux", "architecture": "amd64"}}
                ]
            }
        )
        (folder / "index.json").write_bytes(index)
        (folder / "amd64-manifest.json").write_bytes(manifest)
        rows.append(
            {
                "repository": repo,
                "tag": "v1.20.5",
                "index_digest": "sha256:" + hashlib.sha256(index).hexdigest(),
                "platform_digest": child["digest"],
                "config": config,
                "layers": [layer_desc],
                "signature_verified": True,
                "signature_sha256": "a" * 64,
                "identity": "https://github.com/cilium/cilium/.github/workflows/build-images-releases.yaml@refs/tags/v1.20.5",
            }
        )
    lock = raw({"images": rows})
    (source / "candidate-images.json").write_bytes(lock)
    return source, hashlib.sha256(lock).hexdigest()


def test_archive_reproducibility(tmp_path: Path) -> None:
    source, lock = make_source(tmp_path)
    refs, entries, blobs = HELPER["collect"](source, lock, "1.20.5")
    assert len(refs) == 2 and len(entries) == 4
    for name in ("a.tar", "b.tar"):
        HELPER["archive_file"](tmp_path / name, entries, blobs)
    assert HELPER["sha_file"](tmp_path / "a.tar") == HELPER["sha_file"](
        tmp_path / "b.tar"
    )


@pytest.mark.parametrize("mutation", ["lock", "blob", "manifest", "signature", "index"])
def test_reject_artifact_drift(tmp_path: Path, mutation: str) -> None:
    source, lock = make_source(tmp_path)
    if mutation == "lock":
        lock = "0" * 64
    elif mutation == "blob":
        next((source / "verified-blobs").iterdir()).write_bytes(b"bad")
    elif mutation == "manifest":
        (source / "cilium/amd64-manifest.json").write_bytes(b"bad")
    elif mutation == "index":
        (source / "cilium/index.json").write_bytes(b"bad")
    else:
        path = source / "candidate-images.json"
        value = json.loads(path.read_bytes())
        value["images"][0]["signature_verified"] = False
        path.write_bytes(raw(value))
        lock = HELPER["sha_file"](path)
    with pytest.raises(ValueError):
        HELPER["collect"](source, lock, "1.20.5")


def test_entry_is_explicit() -> None:
    tasks = yaml.safe_load((ROLE / "tasks/prepare_offline_cilium.yml").read_text())
    assert (
        "kubernetes_offline_cilium_prepare_approved | bool"
        in tasks[0]["ansible.builtin.assert"]["that"]
    )
    assert tasks[1]["become"] is False
    assert (
        "{{ ansible_playbook_python }}"
        == tasks[1]["ansible.builtin.command"]["argv"][0]
    )
