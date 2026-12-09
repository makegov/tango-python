"""How the filter conformance check reads the client's method signatures."""

import importlib.util
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def methods():
    spec = importlib.util.spec_from_file_location(
        "check_filter_shape_conformance",
        REPO_ROOT / "scripts" / "check_filter_shape_conformance.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.parse_client_methods()


def test_a_path_argument_is_not_read_as_a_filter(methods):
    assert "uei" not in methods["list_entity_subgrants"]["args"]
    assert "key" not in methods["list_idv_awards"]["args"]
    assert "key" in methods["list_subgrants"]["args"]


def test_an_argument_handed_to_a_helper_maps_to_the_helpers_keyword(methods):
    mapping = methods["list_assistance_grant_subgrants"]["api_param_mapping"]

    assert mapping["subgrant_key"] == "key"
