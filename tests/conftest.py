"""Fixtures comunes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Permite cargar custom_components en los tests de Home Assistant."""
    return


@pytest.fixture
def hlc7_spec_dict() -> dict:
    return json.loads((FIXTURES / "spec_isa_camera_hlc7.json").read_text())
