#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stage authenticated Kubernetes package closure; never install packages."""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

KEYRING = Path("/usr/share/keyrings/ubuntu-archive-keyring.gpg")


@dataclass(frozen=True)
class RepositoryLock:
    release: str
    key: bytes
    index_sha256: str
    rows: list[dict[str, str]]
    versions: dict[str, str]

    @property
    def series(self) -> str:
        return "v" + ".".join(self.release.split(".")[:2])

    @property
    def packages(self) -> list[str]:
        # Keep the authenticated manifest contract used by the installer.
        return ["containerd"] + [r["Package"] + "=" + r["Version"] for r in self.rows]


def load_lock(
    lock_file: tuple[Path, str],
    key_file: tuple[Path, str],
    versions: dict[str, str],
    release: str,
) -> RepositoryLock:
    path, expected_digest = lock_file
    key, key_digest = key_file
    require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", release), "Invalid release")
    for item, expected in ((path, expected_digest), (key, key_digest)):
        info = item.lstat()
        require(
            stat.S_ISREG(info.st_mode)
            and item.resolve() == item
            and not info.st_mode & 0o022
            and info.st_uid in (0, os.getuid())
            and info.st_nlink == 1,
            "Unsafe lock or key",
        )
        require(
            re.fullmatch(r"[a-f0-9]{64}", expected) and digest(item) == expected,
            "Lock or key digest mismatch",
        )
    raw = path.read_bytes()
    require(
        hashlib.sha256(raw).hexdigest() == expected_digest,
        "Repository lock changed during read",
    )
    data = json.loads(raw)
    series = "v" + ".".join(release.split(".")[:2])
    require(
        data["schema"] == 1
        and data["repository"]
        == "https://pkgs.k8s.io/core:/stable:/" + series + "/deb/",
        "Wrong repository lock",
    )
    require(
        re.fullmatch(r"[a-f0-9]{64}", data["inrelease_sha256"]), "Invalid index digest"
    )
    rows = data["selected_packages"]
    expected_names = {"kubeadm", "kubelet", "kubectl", "cri-tools", "kubernetes-cni"}
    require(
        len(rows) == 5 and {r["Package"] for r in rows} == expected_names,
        "Wrong locked package set",
    )
    require(
        set(versions) == expected_names | {"containerd", "runc"},
        "Wrong closure contract",
    )
    require(
        all(
            isinstance(v, str) and re.fullmatch(r"[0-9][A-Za-z0-9.+:~-]*", v)
            for v in versions.values()
        ),
        "Invalid package version",
    )
    require(
        all(
            versions[p].startswith(release + "-")
            for p in ("kubeadm", "kubelet", "kubectl")
        ),
        "Wrong release versions",
    )
    for row in rows:
        require(
            row["Version"] == versions[row["Package"]]
            and row["Architecture"] == "amd64"
            and re.fullmatch(r"[a-f0-9]{64}", row["SHA256"])
            and re.fullmatch(r"[1-9][0-9]*", row["Size"]),
            "Invalid locked package identity",
        )
    key_bytes = key.read_bytes()
    require(
        hashlib.sha256(key_bytes).hexdigest() == key_digest, "Key changed during review"
    )
    require(digest(path) == expected_digest, "Repository lock changed during review")
    return RepositoryLock(release, key_bytes, data["inrelease_sha256"], rows, versions)


def require(condition: object, message: str) -> None:
    if not condition:
        raise SystemExit("ERROR: " + message)


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def records(text: str) -> Iterator[dict[str, str]]:
    for block in text.strip().split("\n\n"):
        result = {}
        for line in block.splitlines():
            if line and not line[0].isspace() and ":" in line:
                key, value = line.split(":", 1)
                result[key] = value.strip()
        if result:
            yield result


def plan_entries(output: str) -> set[tuple[str, str, str]]:
    # Refuse upgrades, removals and malformed plans before downloading.
    entries: set[tuple[str, str, str]] = set()
    for line in output.splitlines():
        if line.startswith(("Remv ", "Purg ")):
            raise SystemExit("ERROR: Package removal in proposed plan: " + line)
        if not line.startswith("Inst "):
            continue
        match = re.fullmatch(
            r"Inst ([a-z0-9][a-z0-9+.-]+)(?::(?:amd64|all))? \((\S+).+\[(amd64|all)\]\)",
            line,
        )
        if match is None:
            raise SystemExit("ERROR: Unexpected or upgrading APT plan: " + line)
        key = (match.group(1), match.group(2), match.group(3))
        require(key not in entries, "Duplicate plan entry")
        entries.add(key)
    return entries


def run(args: list[str], env: dict[str, str], *, capture: bool = False) -> str:
    result = subprocess.run(
        args,
        env=env,
        check=True,
        text=True,
        timeout=300,
        stdout=subprocess.PIPE if capture else None,
    )
    return result.stdout if capture else ""


def validate_inputs(
    base: Path, baseline: Path, trusted: str, lock: RepositoryLock
) -> list[dict[str, str]]:
    require(os.geteuid() != 0, "Run as normal controller user, never root")
    require(
        base.is_absolute()
        and baseline.is_absolute()
        and re.fullmatch(r"/[A-Za-z0-9_./-]+", str(base)),
        "Require absolute safe controller paths",
    )
    require(
        base.resolve() == base and baseline.resolve() == baseline,
        "Require canonical controller paths",
    )
    require(
        base.is_dir()
        and base.stat().st_uid == os.getuid()
        and stat.S_IMODE(base.stat().st_mode) == 0o700,
        "Require private workspace",
    )
    info = baseline.lstat()
    require(
        stat.S_ISREG(info.st_mode)
        and info.st_uid == os.getuid()
        and info.st_nlink == 1
        and not info.st_mode & 0o077,
        "Unsafe baseline file",
    )
    require(
        re.fullmatch(r"[0-9a-f]{64}", trusted) and digest(baseline) == trusted,
        "Baseline differs from trusted digest",
    )
    require(
        len(lock.packages) == len(set(lock.packages)),
        "Invalid package contract",
    )
    installed = [
        r
        for r in records(baseline.read_text())
        if r.get("Status") == "install ok installed"
    ]
    require(
        bool(installed)
        and all(r.get("Architecture") in ("amd64", "all") for r in installed),
        "Baseline package architecture mismatch",
    )
    require(
        KEYRING.is_file()
        and not KEYRING.is_symlink()
        and KEYRING.stat().st_uid == 0
        and not KEYRING.stat().st_mode & 0o022,
        "Unsafe Ubuntu archive keyring",
    )
    return installed


def prepare_workspace(
    base: Path, baseline: Path, trusted: str, lock: RepositoryLock
) -> tuple[Path, dict[str, str]]:
    root = Path(tempfile.mkdtemp(prefix="offline-apt-", dir=base))
    print("Offline package staging directory:", root, flush=True)
    for directory in (
        "etc/parts",
        "etc/sources.list.d",
        "etc/preferences.d",
        "etc/trusted.gpg.d",
        "etc/auth.conf.d",
        "state/lists/partial",
        "cache/archives/partial",
        "log",
        "home",
    ):
        (root / directory).mkdir(parents=True, mode=0o700)
    (root / "state/status").write_bytes(baseline.read_bytes())
    require(digest(root / "state/status") == trusted, "Baseline changed during staging")
    (root / "state/extended_states").touch()
    for name in ("preferences", "auth.conf"):
        (root / "etc" / name).touch()
    (root / "etc/kubernetes.gpg").write_bytes(lock.key)
    sources = (
        f"deb [arch=amd64 signed-by={KEYRING}] https://archive.ubuntu.com/ubuntu jammy main universe\n"
        f"deb [arch=amd64 signed-by={KEYRING}] https://archive.ubuntu.com/ubuntu jammy-updates main universe\n"
        f"deb [arch=amd64 signed-by={KEYRING}] https://security.ubuntu.com/ubuntu jammy-security main universe\n"
        f"deb [arch=amd64 signed-by={root}/etc/kubernetes.gpg] https://pkgs.k8s.io/core:/stable:/{lock.series}/deb/ /\n"
    )
    (root / "etc/sources.list").write_text(sources)
    (root / "etc/preferences").write_text(
        "Package: kubeadm kubelet kubectl cri-tools kubernetes-cni\n"
        f"Pin: release o=obs://build.opensuse.org/isv:kubernetes:core:stable:{lock.series}/deb\n"
        "Pin-Priority: 700\n\n"
        "Package: *\n"
        f"Pin: release o=obs://build.opensuse.org/isv:kubernetes:core:stable:{lock.series}/deb\n"
        "Pin-Priority: -1\n"
    )
    conf = root / "apt.conf"
    conf.write_text(f"""
Dir::Etc "{root}/etc";
Dir::Etc::main "/dev/null";
Dir::Etc::parts "{root}/etc/parts";
Dir::Etc::sourcelist "{root}/etc/sources.list";
Dir::Etc::sourceparts "{root}/etc/sources.list.d";
Dir::Etc::preferences "{root}/etc/preferences";
Dir::Etc::preferencesparts "{root}/etc/preferences.d";
Dir::Etc::trusted "/dev/null";
Dir::Etc::trustedparts "{root}/etc/trusted.gpg.d";
Dir::Etc::netrc "{root}/etc/auth.conf";
Dir::Etc::netrcparts "{root}/etc/auth.conf.d";
Dir::State "{root}/state";
Dir::State::status "{root}/state/status";
Dir::State::lists "{root}/state/lists";
Dir::State::extended_states "{root}/state/extended_states";
Dir::Cache "{root}/cache";
Dir::Cache::archives "{root}/cache/archives";
Dir::Cache::pkgcache "{root}/cache/pkgcache.bin";
Dir::Cache::srcpkgcache "{root}/cache/srcpkgcache.bin";
Dir::Log "{root}/log";
APT::Architecture "amd64";
APT::Architectures {{ "amd64"; }};
APT::Install-Recommends "false";
APT::Install-Suggests "false";
APT::Get::AllowUnauthenticated "false";
APT::Get::Allow-Downgrades "false";
APT::Update::Error-Mode "any";
Acquire::AllowInsecureRepositories "false";
Acquire::AllowDowngradeToInsecureRepositories "false";
Acquire::Check-Valid-Until "true";
Acquire::Check-Date "true";
Acquire::https::Verify-Peer "true";
Acquire::https::Verify-Host "true";
Acquire::https::Proxy "DIRECT";
Acquire::http::Proxy "DIRECT";
Acquire::Retries "2";
""")
    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(root / "home"),
        "LC_ALL": "C.UTF-8",
        "LANG": "C.UTF-8",
        "APT_CONFIG": str(conf),
    }
    dump = run(["/usr/bin/apt-config", "dump"], env, capture=True)
    (root / "effective-config.txt").write_text(dump)
    for line in dump.splitlines():
        key = line.split(" ", 1)[0].lower()
        require(
            not any(
                part in key
                for part in ("pre-invoke", "post-invoke", "pre-install-pkgs")
            ),
            "Unexpected APT hook: " + key,
        )
    for name in (
        "Dir::State::status",
        "Dir::Etc::sourcelist",
        "Dir::Etc::parts",
        "Dir::Cache::archives",
        "Dir::State::lists",
        "Dir::Etc::netrc",
    ):
        line = next((x for x in dump.splitlines() if x.startswith(name + " ")), "")
        require(str(root) in line, "APT directory escaped staging: " + name)
    print(
        "PASS: Isolated APT paths and no inherited package-manager hooks.", flush=True
    )
    return root, env


def download_plan(
    root: Path,
    env: dict[str, str],
    lock: RepositoryLock,
    installed: list[dict[str, str]],
) -> tuple[list[Path], list[str], set[tuple[str, str, str]]]:
    run(["/usr/bin/apt-get", "update"], env)
    signed_lists = sorted((root / "state/lists").glob("*_InRelease"))
    require(
        len(signed_lists) == 4, "Expected three Ubuntu indexes and one Kubernetes index"
    )
    k8s = [p for p in signed_lists if digest(p) == lock.index_sha256]
    require(
        len(k8s) == 1,
        "Kubernetes signed metadata changed; review the new index before staging",
    )
    for path in signed_lists:
        keyring = root / "etc/kubernetes.gpg" if path in k8s else KEYRING
        run(["/usr/bin/gpgv", "--keyring", str(keyring), str(path)], env)
    print(
        "PASS: Three Ubuntu and one exact reviewed Kubernetes InRelease signatures verified.",
        flush=True,
    )
    args = [
        "--no-remove",
        "--no-install-recommends",
        "install",
        *[p + "=" + v for p, v in sorted(lock.versions.items())],
    ]
    simulation = run(["/usr/bin/apt-get", "-s", *args], env, capture=True)
    (root / "install-plan.txt").write_text(simulation)
    wanted = plan_entries(simulation)
    require(
        bool(wanted),
        "Empty installation plan; use the already accepted original bundle for repeat installation",
    )
    require(
        not {p for p, _, _ in wanted} & {r["Package"] for r in installed},
        "Installation would upgrade an existing package",
    )
    required = {(x["Package"], x["Version"], "amd64") for x in lock.rows}
    require(
        {(p, v, "amd64") for p, v in lock.versions.items()} == wanted
        and required <= wanted,
        "Plan differs from exact reviewed seven-package closure",
    )
    runtime = [x for x in wanted if x[0] == "containerd"]
    require(
        len(runtime) == 1
        and re.fullmatch(r"(?:[0-9]+:)?(?:1\.7|2\.[0-9]+)\..+", runtime[0][1]),
        "Containerd version requires compatibility review",
    )
    print("Candidate runtime:", runtime[0][1], flush=True)
    print("Packages requiring download:", len(wanted), flush=True)
    run(["/usr/bin/apt-get", "--download-only", "--yes", *args], env)
    return signed_lists, args, wanted


def verify_archives(
    root: Path,
    env: dict[str, str],
    wanted: set[tuple[str, str, str]],
    lock: RepositoryLock,
) -> list[dict[str, Any]]:
    archives = sorted((root / "cache/archives").glob("*.deb"))
    seen: set[tuple[str, str, str]] = set()
    manifest: list[dict[str, Any]] = []
    for path in archives:
        fields = []
        for field in ("Package", "Version", "Architecture"):
            fields.append(
                run(
                    ["/usr/bin/dpkg-deb", "-f", str(path), field], env, capture=True
                ).strip()
            )
        package, version, architecture = fields
        key = (package, version, architecture)
        require(
            key in wanted and key not in seen,
            "Unplanned or duplicate archive: " + path.name,
        )
        sha = digest(path)
        metadata = list(
            records(
                run(
                    ["/usr/bin/apt-cache", "show", f"{package}={version}"],
                    env,
                    capture=True,
                )
            )
        )
        require(
            any(
                r.get("Package") == package
                and r.get("Version") == version
                and r.get("Architecture") == architecture
                and r.get("SHA256") == sha
                and r.get("Size") == str(path.stat().st_size)
                for r in metadata
            ),
            "Archive hash not present in authenticated package index: " + path.name,
        )
        seen.add(key)
        manifest.append(
            {
                "filename": path.name,
                "package": package,
                "version": version,
                "architecture": architecture,
                "sha256": sha,
                "bytes": path.stat().st_size,
            }
        )
    require(seen == wanted, "Downloaded archives do not equal exact dependency plan")
    for row in lock.rows:
        exact = [x for x in manifest if x["package"] == row["Package"]]
        require(
            len(exact) == 1
            and exact[0]["version"] == row["Version"]
            and exact[0]["sha256"] == row["SHA256"]
            and exact[0]["bytes"] == int(row["Size"]),
            "Reviewed Kubernetes archive identity mismatch: " + row["Package"],
        )
    return manifest


def stage(
    base: Path, baseline: Path, trusted: str, lock: RepositoryLock
) -> dict[str, str]:
    os.umask(0o077)
    installed = validate_inputs(base, baseline, trusted, lock)
    root, env = prepare_workspace(base, baseline, trusted, lock)
    signed_lists, args, wanted = download_plan(root, env, lock, installed)
    manifest = verify_archives(root, env, wanted, lock)
    require(
        digest(baseline) == digest(root / "state/status") == trusted,
        "Baseline status changed",
    )
    repeated = run(["/usr/bin/apt-get", "-s", *args], env, capture=True)
    require(plan_entries(repeated) == wanted, "Dependency plan changed after download")
    (root / "bundle-manifest.json").write_text(
        json.dumps(
            {
                "schema": 1,
                "profile": "kubernetes-" + lock.release,
                "ubuntu": "22.04",
                "architecture": "amd64",
                "baseline_sha256": digest(baseline),
                "requested_packages": lock.packages,
                "signed_indexes": [
                    {"filename": x.name, "sha256": digest(x)} for x in signed_lists
                ],
                "archives": manifest,
            },
            indent=2,
        )
        + "\n"
    )
    print("PASS: Every planned archive matches authenticated repository metadata.")
    print(
        "PASS: Dependency closure matches exact image baseline; no host packages installed."
    )
    print("Package archives:", len(manifest))
    print("Archive bytes:", sum(x["bytes"] for x in manifest))
    print("Offline package staging directory:", root)
    print("SUCCESS: Authenticated Kubernetes offline package bundle staged.")
    return {
        "bundle": str(root),
        "baseline": str(baseline),
        "manifest_sha256": digest(root / "bundle-manifest.json"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("baseline_sha256")
    parser.add_argument("repository_lock", type=Path)
    parser.add_argument("repository_lock_sha256")
    parser.add_argument("keyring", type=Path)
    parser.add_argument("keyring_sha256")
    parser.add_argument("release")
    parser.add_argument("versions_json")
    args = parser.parse_args()
    lock = load_lock(
        (args.repository_lock, args.repository_lock_sha256),
        (args.keyring, args.keyring_sha256),
        json.loads(args.versions_json),
        args.release,
    )
    result = stage(args.workspace, args.baseline, args.baseline_sha256, lock)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
