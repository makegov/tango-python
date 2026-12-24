"""Tests for the DIBBS, exclusions, and SBIR/STTR endpoint families.

Covers the request contract for each new method — correct path, filters passed
through under the API's own param names, the documented default shape — plus the
shape schemas that back them. Requests are mocked; live behavior is exercised by
the production smoke tests.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from unittest.mock import Mock, patch

import pytest

from tango import TangoClient
from tango.models import (
    DibbsAward,
    DibbsRfp,
    DibbsRfq,
    Exclusion,
    SbirSolicitation,
    SbirTopic,
    ShapeConfig,
)
from tango.shapes.parser import ShapeParser


def _mock(mock_request, payload=None):
    response = Mock()
    response.is_success = True
    body = (
        payload
        if payload is not None
        else {"count": 0, "next": None, "previous": None, "results": []}
    )
    response.json.return_value = body
    response.content = b"{}"
    mock_request.return_value = response
    return response


def _call_params(mock_request) -> dict:
    """The query params the client actually sent."""
    return mock_request.call_args.kwargs.get("params") or {}


def _call_url(mock_request) -> str:
    args = mock_request.call_args.args
    return str(args[1]) if len(args) > 1 else str(mock_request.call_args.kwargs.get("url", ""))


class TestDibbs:
    @patch("tango.client.httpx.Client.request")
    def test_list_dibbs_rfqs_path_and_filters(self, mock_request):
        _mock(mock_request)
        client = TangoClient(api_key="k")
        client.list_dibbs_rfqs(nsn="5310-00-000-0000", open=True, quantity_min=5, limit=10)

        params = _call_params(mock_request)
        assert "/api/dibbs/rfqs/" in _call_url(mock_request)
        assert params["nsn"] == "5310-00-000-0000"
        # `open` is the filter; `is_open` is query-time derived and not filterable
        assert params["open"] is True
        assert "is_open" not in params
        assert params["quantity_min"] == 5
        assert params["shape"] == ShapeConfig.DIBBS_RFQS_MINIMAL

    @patch("tango.client.httpx.Client.request")
    def test_get_dibbs_rfq_uses_uuid_route(self, mock_request):
        _mock(mock_request, {"uuid": "abc"})
        TangoClient(api_key="k").get_dibbs_rfq("abc")
        assert "/api/dibbs/rfqs/abc/" in _call_url(mock_request)

    @patch("tango.client.httpx.Client.request")
    def test_list_dibbs_rfps_filters(self, mock_request):
        _mock(mock_request)
        TangoClient(api_key="k").list_dibbs_rfps(buyer_code="ABC", closes_date_after="2026-01-01")
        params = _call_params(mock_request)
        assert "/api/dibbs/rfps/" in _call_url(mock_request)
        assert params["buyer_code"] == "ABC"
        assert params["closes_date_after"] == "2026-01-01"

    @patch("tango.client.httpx.Client.request")
    def test_list_dibbs_awards_price_bounds(self, mock_request):
        _mock(mock_request)
        TangoClient(api_key="k").list_dibbs_awards(
            total_contract_price_min=100, total_contract_price_max=5000, awardee_cage="1ABC2"
        )
        params = _call_params(mock_request)
        assert "/api/dibbs/awards/" in _call_url(mock_request)
        assert params["total_contract_price_min"] == 100
        assert params["total_contract_price_max"] == 5000
        assert params["awardee_cage"] == "1ABC2"

    @pytest.mark.parametrize(
        ("method", "path"),
        [
            ("list_dibbs_rfqs", "/api/dibbs/rfqs/"),
            ("list_dibbs_rfps", "/api/dibbs/rfps/"),
            ("list_dibbs_awards", "/api/dibbs/awards/"),
        ],
    )
    @patch("tango.client.httpx.Client.request")
    def test_list_dibbs_fsc_filter(self, mock_request, method, path):
        _mock(mock_request)
        getattr(TangoClient(api_key="k"), method)(fsc="6515|6530")
        params = _call_params(mock_request)
        assert path in _call_url(mock_request)
        assert params["fsc"] == "6515|6530"

    @patch("tango.client.httpx.Client.request")
    def test_dibbs_award_results_are_parsed(self, mock_request):
        _mock(
            mock_request,
            {
                "count": 1,
                "next": None,
                "previous": None,
                "results": [
                    {"uuid": "u1", "award_number": "SPE123", "total_contract_price": "42.00"}
                ],
            },
        )
        page = TangoClient(api_key="k").list_dibbs_awards()
        assert page.count == 1
        assert len(page.results) == 1


class TestDibbsRfqParsedDocument:
    @patch("tango.client.httpx.Client.request")
    def test_parsed_document_filters_pipe_join(self, mock_request):
        _mock(mock_request)
        TangoClient(api_key="k").list_dibbs_rfqs(
            approved_source_cage_code=["1ABC2", "3XYZ4"],
            approved_part_number="PN-1",
            reference_cage_code=("5DEF6",),
            prior_awardee_cage_code="7GHI8|9JKL0",
        )
        params = _call_params(mock_request)
        assert params["approved_source_cage_code"] == "1ABC2|3XYZ4"
        assert params["approved_part_number"] == "PN-1"
        assert params["reference_cage_code"] == "5DEF6"
        assert params["prior_awardee_cage_code"] == "7GHI8|9JKL0"

    @pytest.mark.parametrize(
        "shape",
        [
            "uuid,details(acceptance_point,buyer_code,buyer_email,buyer_name,buyer_phone,clause_codes,clin,delivery_days,dpas_rating,excerpt,first_article_required,fob,form_type,has_drawings,inspection_point,pack_code,packaging,packaging_standard,qup,special_marking_code)",
            "uuid,approved_sources(cage_code,company_name,part_number)",
            "uuid,reference_drawings(cage_code,drawing_kind,drawing_number)",
            "uuid,procurement_history(award_date,cage_code,contract_number,quantity,surplus,unit_cost)",
            "uuid,text(char_count,page_count,extraction_status,extracted_at,extracted_text)",
        ],
    )
    def test_parsed_document_expands_validate(self, shape):
        parser = ShapeParser(cache_enabled=True)
        parser.validate(parser.parse(shape), DibbsRfq)

    @patch("tango.client.httpx.Client.request")
    def test_parsed_document_expands_parse_to_typed_values(self, mock_request):
        row = {
            "uuid": "u1",
            "details": {
                "delivery_days": 30,
                "first_article_required": False,
                "clause_codes": ["RA001", "RQ011"],
                "packaging": {"PRES MTHD": "10"},
            },
            "approved_sources": [
                {"cage_code": "1ABC2", "company_name": "Acme", "part_number": "PN-1"}
            ],
            "reference_drawings": [
                {"cage_code": "5DEF6", "drawing_kind": "basic", "drawing_number": "D-100"}
            ],
            "procurement_history": [
                {
                    "award_date": "2025-03-01",
                    "cage_code": "1ABC2",
                    "contract_number": "SPE4A125P0001",
                    "quantity": "10.000",
                    "surplus": None,
                    "unit_cost": "12.50000",
                }
            ],
            "text": {
                "char_count": 68000,
                "page_count": 4,
                "extraction_status": "ok",
                "extracted_at": "2026-12-01T10:00:00Z",
            },
        }
        _mock(mock_request, {"count": 1, "next": None, "previous": None, "results": [row]})
        rfq = (
            TangoClient(api_key="k")
            .list_dibbs_rfqs(
                shape="uuid,details(delivery_days,first_article_required,clause_codes,packaging),approved_sources(*),reference_drawings(*),procurement_history(*),text(*)"
            )
            .results[0]
        )

        assert rfq["details"]["delivery_days"] == 30
        assert rfq["details"]["first_article_required"] is False
        assert rfq["details"]["clause_codes"] == ["RA001", "RQ011"]
        assert rfq["details"]["packaging"] == {"PRES MTHD": "10"}
        assert rfq["approved_sources"][0]["company_name"] == "Acme"
        assert rfq["reference_drawings"][0]["drawing_number"] == "D-100"
        prior = rfq["procurement_history"][0]
        assert prior["award_date"] == date(2025, 3, 1)
        assert prior["unit_cost"] == Decimal("12.5")
        assert prior["quantity"] == Decimal("10")
        assert rfq["text"]["char_count"] == 68000
        assert rfq["text"]["extracted_at"] == datetime(2026, 12, 1, 10, tzinfo=UTC)

    @patch("tango.client.httpx.Client.request")
    def test_get_returns_extracted_text(self, mock_request):
        _mock(
            mock_request,
            {"uuid": "u1", "text": {"extracted_text": "SOLICITATION", "page_count": 2}},
        )
        rfq = TangoClient(api_key="k").get_dibbs_rfq(
            "u1", shape="uuid,text(extracted_text,page_count)"
        )
        assert _call_params(mock_request)["shape"] == "uuid,text(extracted_text,page_count)"
        assert rfq["text"]["extracted_text"] == "SOLICITATION"


class TestExclusions:
    @patch("tango.client.httpx.Client.request")
    def test_list_exclusions_filters(self, mock_request):
        _mock(mock_request)
        TangoClient(api_key="k").list_exclusions(
            uei="ABC123", active=True, classification_type="Firm"
        )
        params = _call_params(mock_request)
        assert "/api/exclusions/" in _call_url(mock_request)
        assert params["uei"] == "ABC123"
        # `active` is the filter; is_currently_excluded is query-time derived
        assert params["active"] is True
        assert "is_currently_excluded" not in params
        assert params["classification_type"] == "Firm"

    @patch("tango.client.httpx.Client.request")
    def test_get_exclusion_uses_exclusion_key_route(self, mock_request):
        _mock(mock_request, {"exclusion_key": "k1"})
        TangoClient(api_key="k").get_exclusion("k1")
        assert "/api/exclusions/k1/" in _call_url(mock_request)


class TestSbir:
    @patch("tango.client.httpx.Client.request")
    def test_list_sbir_topics_filters(self, mock_request):
        _mock(mock_request)
        TangoClient(api_key="k").list_sbir_topics(agency="DOD", year=2026, topic_number="A26-001")
        params = _call_params(mock_request)
        assert "/api/sbir/topics/" in _call_url(mock_request)
        assert params["agency"] == "DOD"
        assert params["year"] == 2026
        assert params["topic_number"] == "A26-001"

    @patch("tango.client.httpx.Client.request")
    def test_list_sbir_topics_cycle_name(self, mock_request):
        _mock(mock_request)
        TangoClient(api_key="k").list_sbir_topics(cycle_name="DOD_SBIR_2026_P1_CBZ")
        assert _call_params(mock_request)["cycle_name"] == "DOD_SBIR_2026_P1_CBZ"

    @patch("tango.client.httpx.Client.request")
    def test_get_sbir_topic_uses_topic_id_route(self, mock_request):
        _mock(mock_request, {"topic_id": "t1"})
        TangoClient(api_key="k").get_sbir_topic("t1")
        assert "/api/sbir/topics/t1/" in _call_url(mock_request)

    @patch("tango.client.httpx.Client.request")
    def test_list_sbir_solicitations_filters(self, mock_request):
        _mock(mock_request)
        TangoClient(api_key="k").list_sbir_solicitations(program="SBIR", out_of_cycle=False)
        params = _call_params(mock_request)
        assert "/api/sbir/solicitations/" in _call_url(mock_request)
        assert params["program"] == "SBIR"
        assert params["out_of_cycle"] is False

    @patch("tango.client.httpx.Client.request")
    def test_get_sbir_solicitation_uses_solicitation_id_route(self, mock_request):
        _mock(mock_request, {"solicitation_id": "s1"})
        TangoClient(api_key="k").get_sbir_solicitation("s1")
        assert "/api/sbir/solicitations/s1/" in _call_url(mock_request)


class TestNewFamilyShapes:
    """The default shapes must validate against the generated schemas."""

    @pytest.mark.parametrize(
        ("shape", "model"),
        [
            (ShapeConfig.DIBBS_RFQS_MINIMAL, DibbsRfq),
            (ShapeConfig.DIBBS_RFPS_MINIMAL, DibbsRfp),
            (ShapeConfig.DIBBS_AWARDS_MINIMAL, DibbsAward),
            (ShapeConfig.EXCLUSIONS_MINIMAL, Exclusion),
            (ShapeConfig.SBIR_TOPICS_MINIMAL, SbirTopic),
            (ShapeConfig.SBIR_SOLICITATIONS_MINIMAL, SbirSolicitation),
        ],
    )
    def test_default_shape_validates(self, shape, model):
        parser = ShapeParser(cache_enabled=True)
        parser.validate(parser.parse(shape), model)

    @pytest.mark.parametrize(
        ("shape", "model"),
        [
            # nested expands the API exposes on these families
            ("uuid,organization(agency_code,office_name)", DibbsRfq),
            ("uuid,awardee(uei,legal_business_name),organization(agency_name)", DibbsAward),
            ("topic_id,solicitation(solicitation_number,program),opportunity(title)", SbirTopic),
            ("solicitation_id,topics(topic_id,title),documents(filename)", SbirSolicitation),
        ],
    )
    def test_nested_expands_validate(self, shape, model):
        parser = ShapeParser(cache_enabled=True)
        parser.validate(parser.parse(shape), model)

    def test_unknown_field_still_rejected(self):
        from tango.exceptions import ShapeValidationError

        parser = ShapeParser(cache_enabled=True)
        with pytest.raises(ShapeValidationError):
            parser.validate(parser.parse("uuid,definitely_not_a_field"), DibbsRfq)
