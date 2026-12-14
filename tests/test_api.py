"""Tests for api.py helpers. Skipped when aiohttp is not installed."""

from __future__ import annotations

import base64
from pathlib import Path
import sys

import pytest

pytest.importorskip("aiohttp")
sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "custom_components" / "homevolt_extra")
)

from api import _basic_auth_header


def test_basic_auth_header() -> None:
    header = _basic_auth_header("admin", "secret")
    assert (
        header["Authorization"] == "Basic " + base64.b64encode(b"admin:secret").decode()
    )
    assert _basic_auth_header("admin", None) == {}
    assert _basic_auth_header("admin", "") == {}
