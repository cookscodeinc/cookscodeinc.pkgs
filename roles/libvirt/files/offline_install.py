#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Install a reviewed offline package closure on one explicitly identified guest."""

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import uuid
from pathlib import Path
from typing import Any

PackageState = dict[tuple[str, str], str]


class RejectedError(ValueError):
    """A bundle or package-state acceptance condition failed."""


def require(condition: object, message: str) -> None:
    if not condition:
        raise RejectedError(message)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = {}
    for key, value in pairs:
        require(key not in obj, "Duplicate JSON key: " + key)
        obj[key] = value
    return obj


def regular(path: Path) -> Path:
    require(stat.S_ISREG(path.lstat().st_mode), "Not a regular file: " + str(path))
    return path


def directory(path: Path) -> Path:
    require(stat.S_ISDIR(path.lstat().st_mode), "Not a directory: " + str(path))
    return path


def filename(value: Any, suffix: str) -> str:
    require(
        isinstance(value, str)
        and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+%~:-]*", value)
        and value.endswith(suffix),
        "Invalid artifact filename",
    )
    return str(value)


def hex_digest(value: Any) -> str:
    require(
        isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value),
        "Invalid SHA-256",
    )
    return str(value)


def installed_state(text: str) -> PackageState:
    """Compare normalized installed package identities rather than raw dpkg ordering."""
    result: PackageState = {}
    for block in re.split(r"\n\s*\n", text.strip()):
        fields = {}
        for line in block.splitlines():
            if not line or line[0].isspace():
                continue
            require(":" in line, "Malformed dpkg record")
            key, value = line.split(":", 1)
            require(key not in fields, "Duplicate dpkg field: " + key)
            fields[key] = value.strip()
        if not fields:
            continue
        state = fields.get("Status", "").split()
        require(len(state) == 3, "Malformed dpkg status")
        require(state[1] == "ok", "Package database contains an error state")
        require(
            state[2] in ("installed", "not-installed", "config-files"),
            "Package transaction is incomplete",
        )
        if state[2] != "installed":
            continue
        package = fields.get("Package")
        arch = fields.get("Architecture")
        version = fields.get("Version")
        require(
            isinstance(package, str) and re.fullmatch(r"[a-z0-9][a-z0-9+.-]+", package),
            "Malformed installed package name",
        )
        require(arch in ("amd64", "all"), "Unexpected installed package architecture")
        require(isinstance(version, str) and bool(version), "Missing installed version")
        if package is None or arch is None or version is None:
            raise RejectedError("Incomplete package identity")
        key = (package, arch)
        require(key not in result, "Duplicate installed package identity")
        result[key] = version
    require(bool(result), "Empty installed package state")
    return result


def compare_state(actual: PackageState, expected: PackageState) -> None:
    missing = sorted(set(expected) - set(actual))
    extra = sorted(set(actual) - set(expected))
    changed = sorted(
        key for key in expected.keys() & actual.keys() if actual[key] != expected[key]
    )
    require(
        not (missing or extra or changed),
        f"Package state differs: missing={missing}, extra={extra}, version_changed={changed}",
    )


def simulated_installations(output: str) -> PackageState:
    planned: PackageState = {}
    configured: set[tuple[str, str, str]] = set()
    for line in output.splitlines():
        if line.startswith(("Remv ", "Purg ")):
            raise RejectedError("Package removal proposed: " + line)
        if line.startswith("Inst "):
            match = re.fullmatch(
                r"Inst ([a-z0-9][a-z0-9+.-]+)(?::(amd64|all))?"
                r" \((\S+) (.*)\[(amd64|all)\]\)",
                line,
            )
            if match is None:
                raise RejectedError(
                    "Unexpected or upgrading installation operation: " + line
                )
            package, suffix, version, _origin, architecture = match.groups()
            require(
                suffix is None or suffix == architecture, "Architecture suffix mismatch"
            )
            key = (package, architecture)
            require(key not in planned, "Duplicate simulated installation")
            planned[key] = version
        elif line.startswith("Conf "):
            match = re.fullmatch(
                r"Conf ([a-z0-9][a-z0-9+.-]+)(?::(amd64|all))?"
                r" \((\S+) (.*)\[(amd64|all)\]\)",
                line,
            )
            if match is None:
                raise RejectedError("Unexpected configuration operation: " + line)
            package, suffix, version, _origin, architecture = match.groups()
            configured_key = (package, architecture, version)
            require(
                suffix is None or suffix == architecture, "Architecture suffix mismatch"
            )
            require(
                configured_key not in configured, "Duplicate configuration operation"
            )
            configured.add(configured_key)
    require(bool(planned), "No simulated installation operations")
    require(
        configured
        == {(pkg, arch, version) for (pkg, arch), version in planned.items()},
        "Simulated configuration set differs from installation set",
    )
    return planned


def compare_plan(output: str, archives: list[dict[str, Any]]) -> int:
    expected = {}
    for row in archives:
        key = (row["package"], row["architecture"])
        require(key not in expected, "Duplicate expected package")
        expected[key] = row["version"]
    actual = simulated_installations(output)
    require(
        actual == expected,
        "Simulated package closure differs from authenticated bundle",
    )
    return len(expected)


def verify(
    root: Path, trusted_digest: str, packages: list[str]
) -> tuple[PackageState, PackageState, list[dict[str, Any]], list[str]]:
    """Bind local package content and baseline to a separately trusted manifest."""
    directory(root)
    manifest = regular(root / "bundle-manifest.json")
    require(sha256(manifest) == hex_digest(trusted_digest), "Manifest digest mismatch")
    data = json.loads(manifest.read_text(), object_pairs_hook=unique_object)
    require(
        type(data.get("schema")) is int
        and data["schema"] == 1
        and data.get("ubuntu") == "22.04"
        and data.get("architecture") == "amd64",
        "Unexpected bundle identity",
    )
    requested = data.get("requested_packages")
    require(
        isinstance(requested, list) and sorted(requested) == sorted(packages),
        "Bundle does not match the role package contract",
    )
    baseline = regular(root / "baseline")
    require(
        sha256(baseline) == hex_digest(data.get("baseline_sha256")),
        "Baseline hash mismatch",
    )
    before = installed_state(baseline.read_text())
    expected = dict(before)
    archives = data.get("archives")
    require(
        isinstance(archives, list) and 0 < len(archives) <= 1000,
        "Invalid archive count",
    )
    archive_dir = directory(root / "archives")
    names = set()
    paths = []
    for row in archives:
        name = filename(row.get("filename"), ".deb")
        require(name not in names, "Duplicate archive name")
        names.add(name)
        path = regular(archive_dir / name)
        length = row.get("bytes")
        require(
            type(length) is int and length > 0 and path.stat().st_size == length,
            "Archive size mismatch: " + name,
        )
        require(
            sha256(path) == hex_digest(row.get("sha256")),
            "Archive hash mismatch: " + name,
        )
        pkg, arch, version = (
            row.get("package"),
            row.get("architecture"),
            row.get("version"),
        )
        require(
            isinstance(pkg, str)
            and re.fullmatch(r"[a-z0-9][a-z0-9+.-]+", pkg)
            and arch in ("amd64", "all")
            and isinstance(version, str)
            and bool(version),
            "Malformed package identity",
        )
        key = (pkg, arch)
        require(
            not any(p == pkg for p, _ in expected),
            "Unexpected upgrade or duplicate: " + pkg,
        )
        expected[key] = version
        paths.append(str(path))
    require(names == {p.name for p in archive_dir.glob("*.deb")}, "Unlisted archive")
    missing = set(packages) - {p for p, _ in expected}
    # Jammy exposes qemu-kvm as a virtual package supplied by qemu-system-x86.
    # Verify the provider declaration from the authenticated archive below.
    if missing == {"qemu-kvm"} and ("qemu-system-x86", "amd64") in expected:
        missing.clear()
    require(not missing, "Required packages missing")
    return before, expected, archives, paths


def cache_name(row: dict[str, Any]) -> str:
    package, version, arch = row["package"], row["version"], row["architecture"]
    require(
        re.fullmatch(r"[a-z0-9][a-z0-9+.-]+", package), "Invalid cache package name"
    )
    require(
        re.fullmatch(r"[A-Za-z0-9.+:~-]+", version), "Invalid cache package version"
    )
    require(arch in ("amd64", "all"), "Invalid cache architecture")
    return f"{package}_{version.replace(':', '%3a')}_{arch}.deb"


def prepare_cache(
    root: Path,
    archives: list[dict[str, Any]],
    packages: list[str],
    expected: PackageState,
    env: dict[str, str],
) -> None:
    """Populate the private APT cache from authenticated local archives."""
    cache = directory(root / "cache" / "archives")
    provider_required = "qemu-kvm" in packages and not any(
        package == "qemu-kvm" for package, _ in expected
    )
    provider_verified = False
    for row in archives:
        source = regular(root / "archives" / filename(row["filename"], ".deb"))
        for field, value in (
            ("Package", row["package"]),
            ("Version", row["version"]),
            ("Architecture", row["architecture"]),
        ):
            actual = run(
                ["/usr/bin/dpkg-deb", "-f", str(source), field], env, capture=True
            )
            require(actual.strip() == value, "Archive metadata mismatch: " + field)
        if provider_required and row["package"] == "qemu-system-x86":
            provides = run(
                ["/usr/bin/dpkg-deb", "-f", str(source), "Provides"], env, capture=True
            )
            provider_verified = any(
                re.fullmatch(r"qemu-kvm(?:\s*\(=\s*[^)]+\))?", item.strip())
                for item in provides.split(",")
            )
        destination = cache / cache_name(row)
        # Exclusive creation avoids overwriting a pre-existing cache entry.
        with source.open("rb") as src, destination.open("xb") as dst:
            shutil.copyfileobj(src, dst)
        destination.chmod(0o600)
        require(sha256(destination) == row["sha256"], "Cached archive hash mismatch")
    require(
        not provider_required or provider_verified,
        "Required qemu-kvm provider not authenticated",
    )


def run(args: list[str], env: dict[str, str], *, capture: bool = False) -> str:
    result = subprocess.run(
        args,
        env=env,
        check=True,
        text=True,
        stdout=subprocess.PIPE if capture else None,
    )
    return result.stdout if capture else ""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("manifest_sha256")
    parser.add_argument("guest_uuid")
    parser.add_argument("packages", nargs="+")
    args = parser.parse_args()
    require(os.geteuid() == 0, "Offline package installation must run as guest root")
    require(
        uuid.UUID(Path("/sys/class/dmi/id/product_uuid").read_text().strip())
        == uuid.UUID(args.guest_uuid),
        "Guest UUID mismatch",
    )
    release = Path("/etc/os-release").read_text().splitlines()
    require('VERSION_ID="22.04"' in release, "Unexpected guest operating system")
    env = {
        "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
        "HOME": "/root",
        "LC_ALL": "C.UTF-8",
        "LANG": "C.UTF-8",
        "DEBIAN_FRONTEND": "noninteractive",
    }
    require(
        run(["/usr/bin/systemd-detect-virt", "--vm"], env, capture=True).strip()
        == "kvm",
        "Not a KVM guest",
    )
    require(
        run(["/usr/bin/dpkg", "--print-architecture"], env, capture=True).strip()
        == "amd64",
        "Unexpected package architecture",
    )
    require(
        not run(["/usr/bin/dpkg", "--audit"], env, capture=True).strip(),
        "Existing incomplete package transaction",
    )
    info = directory(args.root).stat()
    require(
        info.st_uid == 0 and not info.st_mode & 0o077,
        "Unsafe package staging directory",
    )
    before, expected, archives, paths = verify(
        args.root, args.manifest_sha256, args.packages
    )
    current = installed_state(Path("/var/lib/dpkg/status").read_text())
    if current != expected:
        compare_state(current, before)
    print("PASS: exact guest identity, authenticated archives and baseline", flush=True)

    # Use the real guest dpkg database but no configured package sources or
    # inherited APT hooks. APT may use only the explicit local archive paths.
    for name in (
        "parts",
        "sources",
        "preferences",
        "lists/partial",
        "cache/archives/partial",
    ):
        (args.root / name).mkdir(parents=True, mode=0o700)
    prepare_cache(args.root, archives, args.packages, expected, env)
    print(
        "PASS: exact authenticated archives staged in the private APT cache", flush=True
    )
    if current == expected:
        print("UNCHANGED: exact offline dependency closure already installed")
        return
    conf = args.root / "apt.conf"
    conf.write_text(f"""
Dir::Etc::main "/dev/null";
Dir::Etc::parts "{args.root}/parts";
Dir::Etc::sourcelist "/dev/null";
Dir::Etc::sourceparts "{args.root}/sources";
Dir::Etc::preferences "/dev/null";
Dir::Etc::preferencesparts "{args.root}/preferences";
Dir::State::lists "{args.root}/lists";
Dir::Cache "{args.root}/cache";
Dir::Cache::archives "{args.root}/cache/archives";
APT::Install-Recommends "false";
APT::Install-Suggests "false";
APT::Get::AllowUnauthenticated "false";
APT::Get::Allow-Downgrades "false";
""")
    env["APT_CONFIG"] = str(conf)
    config = run(["/usr/bin/apt-config", "dump"], env, capture=True)
    for line in config.splitlines():
        key = line.split(" ", 1)[0].lower()
        require(
            not any(
                x in key for x in ("pre-invoke", "post-invoke", "pre-install-pkgs")
            ),
            "Unexpected inherited APT hook",
        )
    effective = dict(line.split(" ", 1) for line in config.splitlines() if " " in line)
    for key, path in {
        "Dir::Etc::sourcelist": "/dev/null",
        "Dir::Etc::sourceparts": str(args.root / "sources"),
        "Dir::Etc::parts": str(args.root / "parts"),
        "Dir::State::lists": str(args.root / "lists"),
        "Dir::Cache::archives": str(args.root / "cache/archives"),
    }.items():
        require(
            effective.get(key) == f'"{path}";', "Unexpected effective APT path: " + key
        )
    command = [
        "/usr/bin/apt-get",
        "--no-download",
        "--no-remove",
        "--no-install-recommends",
        "--yes",
    ]
    plan = run([*command, "--simulate", "install", *paths], env, capture=True)
    compare_plan(plan, archives)
    print(
        "PASS: offline APT simulation matches exact authenticated closure", flush=True
    )
    # Refuse package drift between simulation and actual installation.
    compare_state(installed_state(Path("/var/lib/dpkg/status").read_text()), before)
    run([*command, "install", *paths], env)
    require(
        not run(["/usr/bin/dpkg", "--audit"], env, capture=True).strip(),
        "Incomplete package transaction after installation",
    )
    compare_state(installed_state(Path("/var/lib/dpkg/status").read_text()), expected)
    print(
        f"INSTALLED: {len(archives)} verified packages; {len(expected)} exact installed identities"
    )


if __name__ == "__main__":
    try:
        main()
    except (
        RejectedError,
        OSError,
        ValueError,
        TypeError,
        KeyError,
        subprocess.CalledProcessError,
    ) as exc:
        raise SystemExit("REJECTED: " + str(exc)) from exc
