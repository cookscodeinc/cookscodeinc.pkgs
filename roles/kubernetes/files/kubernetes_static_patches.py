# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Prepare exact static Pod patches and refuse unknown existing contents."""

import json
import os
import re
import stat
import sys
from pathlib import Path

COMPONENTS = ("etcd", "kube-apiserver", "kube-controller-manager", "kube-scheduler")
DIRECTORY = Path("/etc/kubernetes/cookscodeinc-offline-patches")


def locked_images(images: dict[str, str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for component in COMPONENTS:
        matches = [
            (tag, digest)
            for tag, digest in images.items()
            if tag.startswith("registry.k8s.io/" + component + ":")
        ]
        if len(matches) != 1:
            raise ValueError("Missing unique static Pod image lock")
        tag, digest = matches[0]
        if not re.fullmatch(
            re.escape("registry.k8s.io/" + component) + r":[A-Za-z0-9._-]+", tag
        ) or not re.fullmatch(
            re.escape(tag.rsplit(":", 1)[0]) + r"@sha256:[a-f0-9]{64}", digest
        ):
            raise ValueError("Invalid static Pod image identity")
        result[component] = tag + "@" + digest.split("@")[1]
    return result


def patch_bytes(component: str, image: str) -> bytes:
    return (
        json.dumps(
            {
                "spec": {
                    "containers": [
                        {"name": component, "image": image, "imagePullPolicy": "Never"}
                    ]
                }
            },
            sort_keys=True,
        )
        + "\n"
    ).encode()


def safe_info(path: Path, directory: bool = False) -> os.stat_result:
    info = path.lstat()
    if (
        path.resolve() != path
        or info.st_uid != os.geteuid()
        or info.st_mode & 0o077
        or not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))
        or (not directory and info.st_nlink != 1)
    ):
        raise ValueError("Unsafe patch directory or file")
    return info


def prepare(directory: Path, images: dict[str, str]) -> bool:
    patches = {
        component + "+strategic.json": patch_bytes(component, image)
        for component, image in locked_images(images).items()
    }
    if directory.exists() or directory.is_symlink():
        safe_info(directory, True)
        if {x.name for x in directory.iterdir()} != set(patches):
            raise ValueError(
                "Unexpected or partial patch directory; no automatic repair"
            )
        for name, expected in patches.items():
            path = directory / name
            info = safe_info(path)
            if info.st_size != len(expected) or path.read_bytes() != expected:
                raise ValueError("Existing patch content differs from reviewed lock")
        return False
    if directory.parent.resolve() != directory.parent:
        raise ValueError("Unexpected patch parent")
    directory.mkdir(mode=0o700)
    for name, raw in patches.items():
        with (directory / name).open("xb") as stream:
            stream.write(raw)
    return True


if __name__ == "__main__":
    os.umask(0o077)
    if os.geteuid() != 0 or len(sys.argv) != 2:
        raise SystemExit("Exact root-only guest image lock required")
    print(json.dumps({"changed": prepare(DIRECTORY, json.loads(sys.argv[1]))}))
