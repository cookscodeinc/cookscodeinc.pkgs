# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Test the system-only manifest closure and independent artifact locks."""

import hashlib
import runpy
from pathlib import Path
from typing import Any

import pytest
import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles/kubernetes"
HELPER = runpy.run_path(str(ROLE / "files/kubernetes_offline_network.py"))
API = "https://192.168.253.18:6443"
PODS = "10.240.0.0/16"
SERVICES = "10.241.0.0/20"
IMAGES = {
    repo + ":v1.2.3": repo + "@sha256:" + str(i) * 64
    for i, repo in enumerate(HELPER["IMAGE_REPOS"].values(), 1)
}
CILIUM_CONFIG = {
    "enable-ipv4": "true",
    "enable-ipv6": "false",
    "enable-ipv4-masquerade": "false",
    "enable-ipv6-masquerade": "false",
    "enable-l7-proxy": "false",
    "enable-hubble": "false",
    "ipam": "kubernetes",
    "routing-mode": "tunnel",
    "tunnel-protocol": "vxlan",
    "kube-proxy-replacement": "false",
    "enable-lb-ipam": "false",
    "policy-secrets-only-from-secrets-namespace": "true",
    "k8s-require-ipv4-pod-cidr": "true",
}


def documents(group: str) -> list[dict[str, Any]]:
    result = []
    images = HELPER["workload_images"](IMAGES)
    for kind, namespace, name in sorted(HELPER["ADDONS"][group]):
        doc: dict[str, Any] = {
            "apiVersion": HELPER["API_VERSIONS"][kind],
            "kind": kind,
            "metadata": {"name": name, "annotations": None},
        }
        if namespace:
            doc["metadata"]["namespace"] = namespace
        if kind in ("DaemonSet", "Deployment"):
            doc["spec"] = {
                "template": {
                    "spec": {
                        "serviceAccountName": name,
                        "hostNetwork": name != "coredns",
                        "containers": [
                            {"image": images[name], "imagePullPolicy": "Never"}
                        ],
                    }
                }
            }
        if kind == "ClusterRole":
            doc["rules"] = [{"resources": ["pods"], "verbs": ["get"]}]
        if kind == "ConfigMap":
            if name == "kube-proxy":
                doc["data"] = {
                    "config.conf": yaml.safe_dump({"clusterCIDR": PODS}),
                    "kubeconfig.conf": yaml.safe_dump(
                        {"clusters": [{"cluster": {"server": API}}]}
                    ),
                }
            elif name == "cilium-config":
                doc["data"] = dict(CILIUM_CONFIG)
        if kind == "Service":
            doc["spec"] = {"clusterIP": "10.241.0.10"}
            doc["metadata"]["resourceVersion"] = "0"
        result.append(doc)
    return result


def make_contract(root: Path) -> dict[str, Any]:
    manifests = {}
    for group in HELPER["ADDONS"]:
        path = root / (group + ".yaml")
        raw = yaml.safe_dump_all(documents(group)).encode()
        path.write_bytes(raw)
        manifests[group] = {
            "path": str(path),
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
    return {
        "manifests": manifests,
        "images": IMAGES,
        "api_address": "192.168.253.18",
        "api_port": 6443,
        "pods": PODS,
        "services": SERVICES,
        "node_cidr": "10.240.0.0/24",
    }


def test_prepare_all_documents(tmp_path: Path) -> None:
    contract = make_contract(tmp_path)
    docs = HELPER["prepare"](contract)
    assert len(docs) == 28
    assert len({HELPER["identity"](d) for d in docs}) == 28
    assert all(HELPER["ANNOTATION"] in d["metadata"]["annotations"] for d in docs)
    assert all("resourceVersion" not in d["metadata"] for d in docs)
    assert docs == HELPER["prepare"](contract)
    namespace = next(i for i, d in enumerate(docs) if d["kind"] == "Namespace")
    assert all(
        i > namespace
        for i, d in enumerate(docs)
        if d["metadata"].get("namespace") == "cilium-secrets"
    )


@pytest.mark.parametrize(
    "mutation", ["extra", "pull", "image", "secrets", "ipv6", "duplicate", "annotation"]
)
def test_reject_manifest_drift(mutation: str) -> None:
    docs = documents("cilium")
    workload = next(d for d in docs if d["kind"] == "DaemonSet")
    if mutation == "extra":
        docs.append({"kind": "Secret", "metadata": {"name": "unexpected"}})
    elif mutation == "pull":
        workload["spec"]["template"]["spec"]["containers"][0][
            "imagePullPolicy"
        ] = "Always"
    elif mutation == "image":
        workload["spec"]["template"]["spec"]["containers"][0][
            "image"
        ] = "unreviewed:latest"
    elif mutation == "secrets":
        next(d for d in docs if d["kind"] == "ClusterRole")["rules"][0]["resources"] = [
            "secrets"
        ]
    elif mutation == "ipv6":
        next(d for d in docs if d["kind"] == "ConfigMap")["data"][
            "enable-ipv6"
        ] = "true"
    elif mutation == "duplicate":
        docs.append(docs[0])
    else:
        docs[0]["metadata"]["annotations"] = {HELPER["ANNOTATION"]: "fake"}
    with pytest.raises(ValueError):
        HELPER["validate_documents"](
            "cilium",
            yaml.safe_dump_all(docs).encode(),
            HELPER["workload_images"](IMAGES),
            (API, PODS, SERVICES),
        )


@pytest.mark.parametrize("mutation", ["hash", "node", "api", "dns", "proxy"])
def test_reject_contract_drift(tmp_path: Path, mutation: str) -> None:
    contract = make_contract(tmp_path)
    if mutation == "hash":
        contract["manifests"]["cilium"]["sha256"] = "0" * 64
    elif mutation == "node":
        contract["node_cidr"] = "192.168.253.16/28"
    elif mutation == "api":
        contract["api_address"] = "192.168.253.19"
    elif mutation == "dns":
        contract["services"] = "10.242.0.0/20"
    else:
        contract["pods"] = "10.240.0.0/17"
    with pytest.raises(ValueError):
        HELPER["prepare"](contract)


def test_no_apply_or_overwrite() -> None:
    tasks = yaml.safe_load((ROLE / "tasks/offline_system_network.yml").read_text())
    assert (
        "kubernetes_offline_system_network_approved | bool"
        in tasks[0]["ansible.builtin.assert"]["that"]
    )
    creation = next(
        i for i, t in enumerate(tasks) if t["name"].startswith("Create only missing")
    )
    assert "create" in tasks[creation]["ansible.builtin.command"]["argv"]
    assert "apply" not in tasks[creation]["ansible.builtin.command"]["argv"]
    assert "Refuse adoption" in tasks[creation - 2]["name"]
    assert "no managed drift" in tasks[creation - 1]["name"]
