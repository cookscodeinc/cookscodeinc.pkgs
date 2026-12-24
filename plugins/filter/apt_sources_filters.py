# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finds the entries of one repository in apt's files of sources."""

import re
from base64 import b64decode
from collections.abc import Callable, Iterator
from typing import Any

DOCUMENTATION = """
    name: apt_repository_entries
    author: Jared W. Cook (jcook3701)
    version_added: "1.0.0"
    short_description: Find the apt entries of one repository.
    description:
        - Reads files of apt sources, one line for each entry (.list) or deb822 (.sources).
        - Returns the files that hold nothing but entries of the repository (files), and the places of its entries in
          files that hold entries of others too, or in the main file (beside_others), such as "/etc/apt/all.list, line 3".
        - Comments and deb822 entries with "Enabled no" are not read by apt and are no entries of the repository.
          An entry with "Enabled no" of another repository counts as an entry of others.
    positional_arguments_description:
        - texts: The results of ansible.builtin.slurp in a loop over the files. One without content is passed over.
        - uri: The repository's URI; a slash at its end makes no difference.
        - main: The path of apt's main file, which is never a file of one repository.
"""

ONE_LINE = re.compile(r"^\s*deb(?:-src)?\s+(?:\[[^\]]*\]\s*)?(\S+)")
OFF = {"no", "false", "without", "off", "disable", "0"}  # apt's own words


def _one_line(lines: list[str]) -> Iterator[tuple[int, list[str], bool]]:
    for number, line in enumerate(lines, 1):
        if match := ONE_LINE.match(line):
            yield number, [match.group(1)], True


def _deb822(lines: list[str]) -> Iterator[tuple[int, list[str], bool]]:
    fields: dict[str, str] = {}
    name, at = "", 0
    for number, line in enumerate([*lines, ""], 1):
        if line.startswith("#"):
            continue
        if not line.strip():
            if "uris" in fields:
                yield at, fields["uris"].split(), fields.get("enabled", "yes").strip().lower() not in OFF
            fields, name = {}, ""
        elif line[0] in " \t":
            fields[name] = fields.get(name, "") + " " + line.strip()
        else:
            name, _, value = line.partition(":")
            name = name.strip().lower()
            fields[name] = value
            at = number if name == "uris" else at


def apt_repository_entries(texts: list[dict[str, Any]], uri: str, main: str) -> dict[str, list[str]]:
    """Sort the files with entries of the repository into those of its own and those it shares with others."""
    found: dict[str, list[str]] = {"files": [], "beside_others": []}
    for path, content in ((text["source"], text["content"]) for text in texts if "content" in text):
        entries = _deb822 if path.endswith(".sources") else _one_line
        lines: list[str] = []
        others = path == main
        for number, uris, enabled in entries(b64decode(content).decode(errors="replace").splitlines()):
            same = [address.rstrip("/") == uri.rstrip("/") for address in uris]
            if any(same) and enabled:
                lines.append(str(number))
            others = others or not all(same)
        if lines and others:
            found["beside_others"].append(f"{path}, line {' and '.join(lines)}")
        elif lines:
            found["files"].append(path)
    return found


class FilterModule:
    """Ansible FilterModule interface for registration within Jinja2 engines."""

    def filters(self) -> dict[str, Callable[..., Any]]:
        return {"apt_repository_entries": apt_repository_entries}
