# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""samba_filters: to_ntlm gives the published NT hashes."""

import importlib.util
from pathlib import Path
from typing import Any

import pytest

FILTER = Path(__file__).resolve().parents[1] / "plugins" / "filter" / "samba_filters.py"


def samba() -> Any:
    spec = importlib.util.spec_from_file_location("samba_filters", FILTER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("password", "nt_hash"),
    [
        # [MS-NLMP] section 4.2.1 (the password) and 4.2.2.1.2 (NTOWFv1 of it).
        ("Password", "A4F49C406510BDCAB6824EE7C30FD852"),
    ],
)
def test_published_vector(password: str, nt_hash: str) -> None:
    assert samba().to_ntlm(password) == nt_hash


def test_md4_of_nothing_is_the_rfc_1320_value() -> None:
    # RFC 1320, appendix A.5: MD4 ("") = 31d6cfe0d16ae931b73c59d7e0c089c0
    assert samba()._md4_pure_python(b"") == "31D6CFE0D16AE931B73C59D7E0C089C0"


def test_no_password_gives_no_hash() -> None:
    assert samba().to_ntlm("") == ""
    assert samba().FilterModule().filters()["to_ntlm"]("Password") == samba().to_ntlm("Password")
