# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Validate independently locked system networking manifests; never contact an API."""

import hashlib
import ipaddress
import json
import os
import re
import stat
import sys
from pathlib import Path
from typing import Any

import yaml

ADDONS = {
    "kube-proxy": {
        ("ServiceAccount", "kube-system", "kube-proxy"),
        ("ClusterRoleBinding", "", "kubeadm:node-proxier"),
        ("Role", "kube-system", "kube-proxy"),
        ("RoleBinding", "kube-system", "kube-proxy"),
        ("ConfigMap", "kube-system", "kube-proxy"),
        ("DaemonSet", "kube-system", "kube-proxy"),
    },
    "coredns": {
        ("ServiceAccount", "kube-system", "coredns"),
        ("ClusterRole", "", "system:coredns"),
        ("ClusterRoleBinding", "", "system:coredns"),
        ("ConfigMap", "kube-system", "coredns"),
        ("Service", "kube-system", "kube-dns"),
        ("Deployment", "kube-system", "coredns"),
    },
    "cilium": {
        ("Namespace", "", "cilium-secrets"),
        ("ServiceAccount", "kube-system", "cilium"),
        ("ServiceAccount", "kube-system", "cilium-operator"),
        ("ConfigMap", "kube-system", "cilium-config"),
        ("ClusterRole", "", "cilium"),
        ("ClusterRole", "", "cilium-operator"),
        ("ClusterRoleBinding", "", "cilium"),
        ("ClusterRoleBinding", "", "cilium-operator"),
        ("Role", "kube-system", "cilium-config-agent"),
        ("Role", "cilium-secrets", "cilium-tlsinterception-secrets"),
        ("Role", "kube-system", "cilium-operator-ztunnel"),
        ("RoleBinding", "kube-system", "cilium-config-agent"),
        ("RoleBinding", "cilium-secrets", "cilium-tlsinterception-secrets"),
        ("RoleBinding", "kube-system", "cilium-operator-ztunnel"),
        ("DaemonSet", "kube-system", "cilium"),
        ("Deployment", "kube-system", "cilium-operator"),
    },
}
IMAGE_REPOS = {
    "kube-proxy": "registry.k8s.io/kube-proxy",
    "coredns": "registry.k8s.io/coredns/coredns",
    "cilium": "quay.io/cilium/cilium",
    "cilium-operator": "quay.io/cilium/operator-generic",
}
ORDER = {
    "Namespace": 0,
    "ServiceAccount": 1,
    "ConfigMap": 2,
    "ClusterRole": 3,
    "Role": 4,
    "ClusterRoleBinding": 5,
    "RoleBinding": 6,
    "Service": 7,
    "DaemonSet": 8,
    "Deployment": 9,
}
API_VERSIONS = {
    "Namespace": "v1",
    "ServiceAccount": "v1",
    "ConfigMap": "v1",
    "Service": "v1",
    "ClusterRole": "rbac.authorization.k8s.io/v1",
    "Role": "rbac.authorization.k8s.io/v1",
    "ClusterRoleBinding": "rbac.authorization.k8s.io/v1",
    "RoleBinding": "rbac.authorization.k8s.io/v1",
    "DaemonSet": "apps/v1",
    "Deployment": "apps/v1",
}
ANNOTATION = "cookscodeinc.com/offline-manifest-sha256"


def require(ok: Any, message: str) -> None:
    if not ok:
        raise ValueError(message)


def read_locked(path: Path, digest: str) -> bytes:
    info = path.lstat()
    require(
        path.resolve() == path
        and stat.S_ISREG(info.st_mode)
        and info.st_uid in (0, os.getuid())
        and not info.st_mode & 0o022
        and info.st_nlink == 1
        and 0 < info.st_size <= 2 * 1024**2,
        "Unsafe manifest file",
    )
    raw = path.read_bytes()
    require(
        re.fullmatch(r"[a-f0-9]{64}", digest)
        and hashlib.sha256(raw).hexdigest() == digest,
        "Manifest lock differs",
    )
    return raw


def workload_images(images: dict[str, str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for name, repo in IMAGE_REPOS.items():
        matches = [
            (tag, digest)
            for tag, digest in images.items()
            if tag.startswith(repo + ":")
        ]
        require(len(matches) == 1, "Missing unique system workload image")
        tag, digest = matches[0]
        require(
            re.fullmatch(re.escape(repo) + r":[A-Za-z0-9._-]+", tag)
            and re.fullmatch(re.escape(repo) + r"@sha256:[a-f0-9]{64}", digest),
            "Invalid system workload image lock",
        )
        result[name] = tag + "@" + digest.split("@")[1]
    return result


def identity(doc: dict[str, Any]) -> tuple[str, str, str]:
    m = doc["metadata"]
    return (doc["kind"], m.get("namespace", ""), m["name"])


def check_workload(doc: dict[str, Any], images: dict[str, str]) -> None:
    name = doc["metadata"]["name"]
    spec = doc["spec"]["template"]["spec"]
    containers = spec.get("initContainers", []) + spec["containers"]
    require(
        bool(containers)
        and not spec.get("ephemeralContainers")
        and spec.get("serviceAccountName") == name,
        "Unexpected workload identity",
    )
    require(
        all(
            c["image"] == images[name] and c["imagePullPolicy"] == "Never"
            for c in containers
        ),
        "Unexpected image or registry pull policy",
    )
    require(
        spec.get("hostNetwork", False) == (name != "coredns"),
        "Unexpected host networking",
    )


def validate_documents(
    group: str, raw: bytes, images: dict[str, str], network: tuple[str, str, str]
) -> list[dict[str, Any]]:
    api, pods, services = network
    docs = [d for d in yaml.safe_load_all(raw) if d is not None]
    ids = [identity(d) for d in docs]
    require(
        set(ids) == ADDONS[group] and len(ids) == len(set(ids)),
        "Unexpected manifest resource inventory",
    )
    by_id = dict(zip(ids, docs, strict=True))
    for doc in docs:
        kind, _, _ = identity(doc)
        require(
            doc["apiVersion"] == API_VERSIONS[kind] and "status" not in doc,
            "Unexpected API version or runtime status",
        )
        require(
            not (
                {
                    "uid",
                    "managedFields",
                    "ownerReferences",
                    "deletionTimestamp",
                    "generateName",
                }
                & set(doc["metadata"])
            ),
            "Unexpected runtime metadata",
        )
        require(
            ANNOTATION not in (doc["metadata"].get("annotations") or {}),
            "Preexisting ownership marker",
        )
        if kind in ("DaemonSet", "Deployment"):
            check_workload(doc, images)
    if group == "kube-proxy":
        config = by_id[("ConfigMap", "kube-system", "kube-proxy")]["data"]
        require(
            yaml.safe_load(config["config.conf"])["clusterCIDR"] == pods,
            "Unexpected kube-proxy Pod network",
        )
        require(
            yaml.safe_load(config["kubeconfig.conf"])["clusters"][0]["cluster"][
                "server"
            ]
            == api,
            "Unexpected kube-proxy API endpoint",
        )
    elif group == "coredns":
        dns = by_id[("Service", "kube-system", "kube-dns")]
        require(
            dns["spec"]["clusterIP"]
            == str(ipaddress.IPv4Network(services).network_address + 10),
            "Unexpected cluster DNS address",
        )
        # kubeadm manifest output includes this create-only sentinel; never
        # pass resourceVersion into an apply request.
        require(
            dns["metadata"].get("resourceVersion", "0") == "0",
            "Unexpected DNS resource version",
        )
        dns["metadata"].pop("resourceVersion", None)
    else:
        cfg = by_id[("ConfigMap", "kube-system", "cilium-config")]["data"]
        expected = {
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
        require(
            all(cfg.get(k) == v for k, v in expected.items())
            and cfg.get("enable-policy-secrets-sync", "false") == "false",
            "Unexpected CNI profile",
        )
        for doc in docs:
            if doc["kind"] == "ClusterRole":
                require(
                    all(
                        "secrets" not in rule["resources"]
                        and "*" not in rule["resources"]
                        for rule in doc["rules"]
                    ),
                    "Unexpected cluster-wide secret access",
                )
    return sorted(docs, key=lambda d: (ORDER[d["kind"]], identity(d)))


def prepare(contract: dict[str, Any]) -> list[dict[str, Any]]:
    require(
        set(contract["manifests"]) == set(ADDONS),
        "Expected three reviewed system manifests",
    )
    images = workload_images(contract["images"])
    api = (
        "https://"
        + str(ipaddress.IPv4Address(contract["api_address"]))
        + ":"
        + str(contract["api_port"])
    )
    pods, services = ipaddress.IPv4Network(contract["pods"]), ipaddress.IPv4Network(
        contract["services"]
    )
    node = ipaddress.IPv4Network(contract["node_cidr"])
    require(
        node.subnet_of(pods)
        and not pods.overlaps(services)
        and 1 <= contract["api_port"] <= 65535,
        "Unexpected network contract",
    )
    result = []
    for group in ("kube-proxy", "coredns", "cilium"):
        item = contract["manifests"][group]
        digest = item["sha256"]
        docs = validate_documents(
            group,
            read_locked(Path(item["path"]), digest),
            images,
            (api, str(pods), str(services)),
        )
        for doc in docs:
            doc["metadata"]["annotations"] = {
                **(doc["metadata"].get("annotations") or {}),
                ANNOTATION: digest,
            }
            result.append(doc)
    return result


if __name__ == "__main__":
    require(
        os.geteuid() != 0 and len(sys.argv) == 2,
        "Unprivileged controller contract required",
    )
    print(json.dumps(prepare(json.loads(sys.argv[1])), sort_keys=True))
