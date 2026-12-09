# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build a signed mock of NVIDIA's flat CUDA apt repository for targets that cannot reach NVIDIA.

The repository uses NVIDIA's layout (a flat repository, ``deb <url>/ /``, with the keyring published next to
the index as ``cuda-archive-keyring.gpg``) and holds stand-in packages: ``cuda-drivers`` (which ships no
kernel module, only the nvidia-suspend, nvidia-resume and nvidia-hibernate units), ``nvidia-open`` and the
branch locking package ``nvidia-driver-pinning-580``. It is signed with a throwaway key made for this run;
the fingerprint is printed as JSON with the paths and passed to the role as nvidia_repo_key_fingerprints.
Needs gpg, dpkg-deb and dpkg-scanpackages on the controller.
"""

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

VERSION = "580.0.0~mock"
UNIT = """[Unit]
Description=Mock NVIDIA {action} actions (role tests)
Before=systemd-{target}.service

[Service]
Type=oneshot
ExecStart=/bin/true

[Install]
WantedBy=systemd-{target}.service
"""
UNITS = {
    "nvidia-suspend.service": ("suspend", "suspend"),
    "nvidia-resume.service": ("resume", "suspend"),
    "nvidia-hibernate.service": ("hibernate", "hibernate"),
}
PACKAGES: dict[str, dict[str, str]] = {
    "cuda-drivers": {"Description": "Mock NVIDIA driver meta package for role tests"},
    "nvidia-open": {
        "Description": "Mock NVIDIA open kernel module package for role tests"
    },
    "nvidia-driver-pinning-580": {
        "Description": "Mock NVIDIA branch locking package for role tests"
    },
}


def run(argv: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(argv, check=True, capture_output=True, text=True, **kwargs)


def build_deb(repo: Path, scratch: Path, name: str, fields: dict[str, str]) -> None:
    root = scratch / name
    (root / "DEBIAN").mkdir(parents=True)
    doc = root / "usr/share/doc" / name
    doc.mkdir(parents=True)
    (doc / "README").write_text(
        "Mock package for cookscodeinc.pkgs.nvidia tests.\n", encoding="utf-8"
    )
    if name == "cuda-drivers":
        units = root / "lib/systemd/system"
        units.mkdir(parents=True)
        for unit, (action, target) in UNITS.items():
            (units / unit).write_text(
                UNIT.format(action=action, target=target), encoding="utf-8"
            )
    control = [
        f"Package: {name}",
        f"Version: {VERSION}",
        "Architecture: all",
        "Maintainer: Role tests <tests@example.invalid>",
        "Section: NVIDIA",
        "Priority: optional",
    ]
    control += [f"{key}: {value}" for key, value in fields.items()]
    (root / "DEBIAN/control").write_text("\n".join(control) + "\n", encoding="utf-8")
    # dpkg-deb refuses a 0700 DEBIAN directory and records the modes it finds: set them under any umask.
    for path in (root, *root.rglob("*")):
        path.chmod(0o755 if path.is_dir() else 0o644)
    run(
        [
            "dpkg-deb",
            "--root-owner-group",
            "--build",
            str(root),
            str(repo / f"{name}_{VERSION}_all.deb"),
        ]
    )


def release(repo: Path) -> str:
    lines = [
        "Origin: MockNVIDIA",
        "Label: Mock NVIDIA CUDA",
        "Architecture: x86_64",
        "Date: Thu, 01 Jan 2026 00:00:00 UTC",
        "SHA256:",
    ]
    for name in ("Packages",):
        data = (repo / name).read_bytes()
        lines.append(f" {hashlib.sha256(data).hexdigest()} {len(data)} {name}")
    return "\n".join(lines) + "\n"


def build(out: Path) -> dict[str, str]:
    out.mkdir(parents=True, exist_ok=False)
    repo = out / "repo"
    repo.mkdir()
    with tempfile.TemporaryDirectory() as scratch_name:
        scratch = Path(scratch_name)
        for name, fields in PACKAGES.items():
            build_deb(repo, scratch, name, fields)
        (repo / "Packages").write_text(
            run(["dpkg-scanpackages", "--multiversion", "."], cwd=repo).stdout
        )
        (repo / "Release").write_text(release(repo), encoding="utf-8")
        home = scratch / "gnupg"
        home.mkdir(mode=0o700)
        env = {**os.environ, "GNUPGHOME": str(home)}
        run(
            [
                "gpg",
                "--batch",
                "--passphrase",
                "",
                "--quick-gen-key",
                "Mock NVIDIA CUDA Signing <tests@example.invalid>",
                "rsa3072",
                "sign",
                "never",
            ],
            env=env,
        )
        colons = run(["gpg", "--batch", "--with-colons", "--list-keys"], env=env).stdout
        fingerprint = next(
            line.split(":")[9]
            for line in colons.splitlines()
            if line.startswith("fpr:")
        )
        run(
            [
                "gpg",
                "--batch",
                "--yes",
                "--clearsign",
                "--output",
                str(repo / "InRelease"),
                str(repo / "Release"),
            ],
            env=env,
        )
        # NVIDIA publishes a binary keyring next to the index.
        run(
            [
                "gpg",
                "--batch",
                "--yes",
                "--output",
                str(repo / "cuda-archive-keyring.gpg"),
                "--export",
                fingerprint,
            ],
            env=env,
        )
        run(
            ["gpgconf", "--kill", "all"], env=env
        )  # stop the agent before its home is deleted
    return {
        "fingerprint": fingerprint,
        "repo": str(repo),
        "key": str(repo / "cuda-archive-keyring.gpg"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", required=True, type=Path, help="new directory to create"
    )
    args = parser.parse_args()
    print(json.dumps(build(args.out.resolve())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
