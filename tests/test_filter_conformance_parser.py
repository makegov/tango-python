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


def _module():
    spec = importlib.util.spec_from_file_location(
        "check_filter_shape_conformance",
        REPO_ROOT / "scripts" / "check_filter_shape_conformance.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_typed_filter_encodes_as_the_pinned_or_set_says():
    module = _module()

    errors, _ = module.run_encoding_check(module.OR_FILTERS_PATH, module.DEFAULT_MANIFEST_PATH)

    assert errors == []
    assert module.parse_client_methods()["list_subgrants"]["encoders"]["key"] == {"_pipe"}


@pytest.mark.parametrize(
    ("before", "after", "error"),
    [
        (
            "key=_pipe(key),\n            prime_assistance_group=_pipe(prime_assistance_group),\n            prime_uei=prime_uei,",
            "key=key,\n            prime_assistance_group=_pipe(prime_assistance_group),\n            prime_uei=prime_uei,",
            "`list_subgrants(key)` sends `key` as single and takes a list; the API reads it as or_pipe",
        ),
        (
            '("fiscal_year_gte", fiscal_year_gte),',
            '("fiscal_year_gte", _pipe(fiscal_year_gte)),',
            "`list_contracts(fiscal_year_gte)` sends `fiscal_year_gte` as or_pipe; the API reads it as single",
        ),
    ],
)
def test_the_encoding_check_fails_on_drift(tmp_path, before, after, error):
    module = _module()
    source = module.CLIENT_PATH.read_text(encoding="utf-8")
    assert before in source
    drifted = tmp_path / "client.py"
    drifted.write_text(source.replace(before, after, 1), encoding="utf-8")
    module.CLIENT_PATH = drifted

    errors, _ = module.run_encoding_check(module.OR_FILTERS_PATH, module.DEFAULT_MANIFEST_PATH)

    assert any(error in message for message in errors)
