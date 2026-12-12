# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build a signed mock Claude Desktop apt repository for targets without access to downloads.claude.ai.

The repository holds a stand-in claude-desktop package that recommends a second stand-in package, so the
role's dependency bookkeeping is exercised too. It is signed with a throwaway key made for this run; the
fingerprint is printed as JSON together with the paths, and passed to the role as
claude_desktop_key_fingerprint. Needs gpg, dpkg-deb and dpkg-scanpackages on the controller.
"""

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

SUITE = "stable"
COMPONENT = "main"
ARCHITECTURES = ("amd64", "arm64")
PACKAGES = {
    "claude-desktop": {
        "Recommends": "claude-desktop-mock-recommended",
        "Description": "Mock Claude Desktop package for role tests",
    },
    "claude-desktop-mock-recommended": {
        "Description": "Mock recommended package for role tests",
    },
}
VERSION = "0.0.1~mock"


def run(argv: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(argv, check=True, capture_output=True, text=True, **kwargs)


def build_deb(pool: Path, scratch: Path, name: str, fields: dict[str, str]) -> None:
    root = scratch / name
    (root / "DEBIAN").mkdir(parents=True)
    doc = root / "usr/share/doc" / name
    doc.mkdir(parents=True)
    (doc / "README").write_text(
        "Mock package for cookscodeinc.pkgs.claude_desktop tests.\n", encoding="utf-8"
    )
    control = [
        f"Package: {name}",
        f"Version: {VERSION}",
        "Architecture: all",
        "Maintainer: Role tests <tests@example.invalid>",
        "Section: utils",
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
            str(pool / f"{name}_{VERSION}_all.deb"),
        ]
    )


def release(repo: Path) -> str:
    dist = repo / "dists" / SUITE
    files = sorted(
        p
        for p in dist.rglob("*")
        if p.is_file() and p.name not in ("Release", "InRelease")
    )
    lines = [
        "Origin: MockClaudeDesktop",
        "Label: MockClaudeDesktop",
        f"Suite: {SUITE}",
        f"Codename: {SUITE}",
        f"Architectures: {' '.join(ARCHITECTURES)}",
        f"Components: {COMPONENT}",
        "Date: Thu, 01 Jan 2026 00:00:00 UTC",
        "SHA256:",
    ]
    for path in files:
        data = path.read_bytes()
        lines.append(
            f" {hashlib.sha256(data).hexdigest()} {len(data)} {path.relative_to(dist).as_posix()}"
        )
    return "\n".join(lines) + "\n"


def build(out: Path) -> dict[str, str]:
    out.mkdir(parents=True, exist_ok=False)
    repo = out / "repo"
    pool = repo / "pool/main/c/claude-desktop"
    pool.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as scratch_name:
        scratch = Path(scratch_name)
        for name, fields in PACKAGES.items():
            build_deb(pool, scratch, name, fields)
        packages = run(["dpkg-scanpackages", "--multiversion", "pool"], cwd=repo).stdout
        for arch in ARCHITECTURES:
            binary = repo / "dists" / SUITE / COMPONENT / f"binary-{arch}"
            binary.mkdir(parents=True)
            (binary / "Packages").write_text(packages, encoding="utf-8")
        (repo / "dists" / SUITE / "Release").write_text(release(repo), encoding="utf-8")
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
                "Mock Claude Desktop Signing <tests@example.invalid>",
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
                str(repo / "dists" / SUITE / "InRelease"),
                str(repo / "dists" / SUITE / "Release"),
            ],
            env=env,
        )
        (out / "key.asc").write_text(
            run(["gpg", "--batch", "--armor", "--export", fingerprint], env=env).stdout,
            encoding="utf-8",
        )
        run(
            ["gpgconf", "--kill", "all"], env=env
        )  # stop the agent before its home is deleted
    return {"fingerprint": fingerprint, "repo": str(repo), "key": str(out / "key.asc")}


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
