# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finds the entries of one repository in apt's files of sources."""

import re
from collections.abc import Callable, Iterator
from typing import Any

DOCUMENTATION = """
    name: apt_repository_entries
    author: Jared W. Cook (jcook3701)
    version_added: "1.0.0"
    short_description: Find the apt entries of one repository.
    description:
        - Reads the text of a file of apt sources, one line for each entry (.list) or deb822 (.sources).
        - Returns the line numbers of the repository's entries, and whether the file has entries of others too.
        - Comments and deb822 entries with "Enabled no" are not read by apt and are no entries of the repository.
          An entry with "Enabled no" of another repository counts as an entry of others.
    positional_arguments_description:
        - text: The text of the file.
        - uri: The repository's URI; a slash at its end makes no difference.
        - path: The file's name, whose ending says how it is written.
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


def apt_repository_entries(text: str, uri: str, path: str) -> dict[str, Any]:
    """Return {"lines": [line numbers of the repository's entries], "others": entries of other repositories?}."""
    entries = _deb822 if path.endswith(".sources") else _one_line
    lines: list[int] = []
    others = False
    for number, uris, enabled in entries(text.splitlines()):
        same = [found.rstrip("/") == uri.rstrip("/") for found in uris]
        if any(same) and enabled:
            lines.append(number)
        others = others or not all(same)
    return {"lines": lines, "others": others}


class FilterModule:
    """Ansible FilterModule interface for registration within Jinja2 engines."""

    def filters(self) -> dict[str, Callable[..., Any]]:
        return {"apt_repository_entries": apt_repository_entries}
