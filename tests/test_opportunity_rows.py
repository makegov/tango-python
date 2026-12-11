"""How `list_opportunities()` returns each row: shape-parsed SAM.gov rows, typed eBuy rows, the combined listing's unshaped SAM.gov rows, and the page's `upstream_warnings`."""

from datetime import UTC, datetime
from typing import Any
from unittest.mock import Mock, patch

import pytest

from tango import EbuyOpportunity, TangoClient
from tango.exceptions import ModelInstantiationError
from tango.shapes.factory import ShapedModel


def _mock(mock_request, payload: dict[str, Any]) -> None:
    response = Mock()
    response.status_code = 200
    response.is_success = True
    response.headers = {}
    response.json.return_value = payload
    response.content = b"{}"
    mock_request.return_value = response


def _page(results: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    return {"count": len(results), "next": None, "previous": None, "results": results, **extra}


def _ebuy_row(**overrides: Any) -> dict[str, Any]:
    row = {
        "domain": "ebuy",
        "request_id": "RFQ1835158",
        "request_type": "RFQ",
        "title": "Cybersecurity assessment support",
        "description": "Assess and report on the security posture of three systems.",
        "set_aside_type": "Small Business",
        "contract_type": "Firm Fixed Price",
        "award_method": "Best Value",
        "reference_number": "W912DY-26-Q-0012",
        "buyer_name": "Jane Buyer",
        "buyer_department": "Department of Defense",
        "buyer_agency": "Department of the Army",
        "posted_at": "2026-09-01T14:30:00Z",
        "closes_at": "2026-09-30T21:00:00Z",
    }
    row.update(overrides)
    return row


SAM_NOTICE_ROW = {
    "domain": "sam",
    "notice_id": "9f2c41d0a7b84e1c8d5e6f7a8b9c0d1e",
    "title": "Runway lighting replacement",
    "office": {"office_code": "FA4890", "office_name": "Air Combat Command"},
    "response_deadline": "2026-10-15T17:00:00Z",
    "sam_url": "https://sam.gov/opp/9f2c41d0a7b84e1c8d5e6f7a8b9c0d1e/view",
}


class TestEbuyRows:
    @patch("tango.client.httpx.Client.request")
    def test_ebuy_row_is_typed_with_every_named_field(self, mock_request):
        _mock(mock_request, _page([_ebuy_row(new_field="later")]))

        row = TangoClient(api_key="k").list_opportunities().results[0]

        assert row == EbuyOpportunity(
            domain="ebuy",
            request_id="RFQ1835158",
            request_type="RFQ",
            title="Cybersecurity assessment support",
            description="Assess and report on the security posture of three systems.",
            set_aside_type="Small Business",
            contract_type="Firm Fixed Price",
            award_method="Best Value",
            reference_number="W912DY-26-Q-0012",
            buyer_name="Jane Buyer",
            buyer_department="Department of Defense",
            buyer_agency="Department of the Army",
            posted_at=datetime(2026, 9, 1, 14, 30, tzinfo=UTC),
            closes_at=datetime(2026, 9, 30, 21, 0, tzinfo=UTC),
            extra={"new_field": "later"},
        )

    def test_from_api_reads_null_fields_as_none(self):
        nulls = {key: None for key in _ebuy_row() if key != "domain"}

        row = EbuyOpportunity.from_api({"domain": "ebuy", **nulls})

        assert row == EbuyOpportunity(domain="ebuy")

    @pytest.mark.parametrize("value", ["next Tuesday", 1757001600])
    def test_from_api_refuses_a_timestamp_it_cant_read(self, value):
        with pytest.raises(
            ModelInstantiationError, match="`closes_at` is not an ISO 8601 timestamp"
        ):
            EbuyOpportunity.from_api(_ebuy_row(closes_at=value))


class TestCombinedRows:
    @patch("tango.client.httpx.Client.request")
    def test_sam_row_stays_raw_and_ebuy_row_is_typed_in_order(self, mock_request):
        ebuy_row = _ebuy_row(set_aside_type=None, buyer_department=None)
        _mock(mock_request, _page([dict(SAM_NOTICE_ROW), ebuy_row]))

        sam, ebuy = TangoClient(api_key="k").list_opportunities().results

        assert type(sam) is dict
        assert sam == SAM_NOTICE_ROW
        assert isinstance(ebuy, EbuyOpportunity)
        assert ebuy.request_id == "RFQ1835158"
        assert ebuy.set_aside_type is None
        assert ebuy.extra == {}


class TestPlainRows:
    @patch("tango.client.httpx.Client.request")
    def test_row_without_domain_is_still_shape_parsed(self, mock_request):
        _mock(
            mock_request,
            _page(
                [
                    {
                        "opportunity_id": "OPP-123",
                        "title": "Test Opportunity",
                        "solicitation_number": "SOL-123",
                        "response_deadline": "2026-06-01T12:00:00Z",
                        "active": True,
                        "notice_id": "outside-the-shape",
                    }
                ]
            ),
        )

        row = TangoClient(api_key="k").list_opportunities().results[0]

        assert isinstance(row, ShapedModel)
        assert dict(row) == {
            "opportunity_id": "OPP-123",
            "title": "Test Opportunity",
            "solicitation_number": "SOL-123",
            "response_deadline": datetime(2026, 6, 1, 12, 0, tzinfo=UTC),
            "active": True,
        }


class TestUpstreamWarnings:
    @patch("tango.client.httpx.Client.request")
    def test_upstream_warnings_are_surfaced(self, mock_request):
        _mock(
            mock_request,
            _page([dict(SAM_NOTICE_ROW)], upstream_warnings=["ebuy: unavailable"]),
        )

        page = TangoClient(api_key="k").list_opportunities()

        assert page.upstream_warnings == ["ebuy: unavailable"]

    @patch("tango.client.httpx.Client.request")
    def test_absent_or_empty_upstream_warnings_read_as_none(self, mock_request):
        client = TangoClient(api_key="k")

        _mock(mock_request, _page([]))
        absent = client.list_opportunities()
        _mock(mock_request, _page([], upstream_warnings=[]))
        empty = client.list_opportunities()

        assert absent.upstream_warnings is None
        assert empty.upstream_warnings is None
