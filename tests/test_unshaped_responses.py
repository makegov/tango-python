"""The routes the API doesn't shape return typed records, nested objects included, with every key the API sent."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from unittest.mock import Mock, patch

import pytest

from tango import (
    AwardTransaction,
    BudgetAccountPage,
    BudgetAccountQuarter,
    BudgetAccountRecipient,
    BudgetFlowContract,
    EntityBudgetFlow,
    EntityBudgetFlowPage,
    MetricsResponse,
    MetricsRow,
    SledCoverage,
    SledStateCoverage,
    TangoClient,
    VersionInfo,
)

CONTRACT = {
    "key": "CONT_AWD_1",
    "piid": "47QTCA21D001",
    "award_date": "2024-03-01",
    "naics_code": 541511,
    "psc_code": "D302",
    "obligated": 125000.5,
    "period_of_performance": {
        "start_date": "2024-03-01",
        "current_end_date": "2025-02-28",
        "ultimate_completion_date": "2029-02-28",
    },
}
OFFICE = {
    "organization_id": "0b8f6a52-1111-4c3e-9d3e-1a2b3c4d5e6f",
    "office_code": "47QTCA",
    "office_name": "GSA FAS",
    "agency_code": "4732",
    "agency_name": "FEDERAL ACQUISITION SERVICE",
    "department_code": "047",
    "department_name": "GENERAL SERVICES ADMINISTRATION",
}


def _page(rows: list[dict[str, Any]], **beside: Any) -> dict[str, Any]:
    return {"count": len(rows), "next": None, "previous": None, "results": rows, **beside}


def _respond(mock_request: Mock, payload: Any) -> None:
    response = Mock()
    response.is_success = True
    response.status_code = 200
    response.json.return_value = payload
    response.content = b"{}"
    response.headers = {}
    mock_request.return_value = response


@patch("tango.client.httpx.Client.request")
class TestUnshapedRoutes:
    @pytest.mark.parametrize(
        ("method", "key"), [("get_contract_transactions", "C-1"), ("list_idv_transactions", "I-1")]
    )
    def test_transactions_are_award_transactions(self, mock_request, method, key):
        _respond(
            mock_request,
            _page(
                [
                    {
                        "modification_number": "0",
                        "transaction_date": "2024-03-01",
                        "obligated": 125000.5,
                        "description": "NEW AWARD",
                        "action_type": {"code": "A", "description": "ADDITIONAL WORK"},
                    }
                ]
            ),
        )

        row = getattr(TangoClient(api_key="k"), method)(key).results[0]

        assert isinstance(row, AwardTransaction)
        assert row.transaction_date == date(2024, 3, 1)
        assert row.obligated == Decimal("125000.5")
        assert row.action_type.code == "A"

    def test_budget_quarters_are_typed(self, mock_request):
        _respond(
            mock_request,
            _page(
                [
                    {
                        "tas": "047-X-4534-000",
                        "quarter": 2,
                        "period": "FY2025Q2",
                        "obligated_quarterly": 1500.25,
                        "outlayed_quarterly": 900,
                        "obligated_cumulative": 3000.5,
                        "outlayed_cumulative": 1800,
                        "quarterly_source": "sf133",
                    }
                ],
                federal_account_symbol="047-4534",
                fiscal_year=2025,
            ),
        )

        page = TangoClient(api_key="k").get_budget_account_quarters(12)
        row = page.results[0]

        assert isinstance(page, BudgetAccountPage)
        assert (page.federal_account_symbol, page.fiscal_year) == ("047-4534", 2025)
        assert isinstance(row, BudgetAccountQuarter)
        assert (row.quarter, row.outlayed_quarterly) == (2, Decimal("900"))

    def test_budget_recipients_decode_their_nested_contracts(self, mock_request):
        _respond(
            mock_request,
            _page(
                [
                    {
                        "funding_organization_id": OFFICE["organization_id"],
                        "recipient_id": "ABCDEF123456",
                        "contract_obligated": 125000.5,
                        "contract_outlayed": 0,
                        "n_contracts": 1,
                        "funding_office": OFFICE,
                        "recipient": {
                            "uei": "ABCDEF123456",
                            "legal_business_name": "Acme",
                            "dba_name": None,
                        },
                        "contracts": [CONTRACT],
                        "contracts_truncated": False,
                    }
                ],
                federal_account_symbol="047-4534",
                fiscal_year=2025,
            ),
        )

        page = TangoClient(api_key="k").get_budget_account_recipients(12)
        row = page.results[0]

        assert (page.federal_account_symbol, page.fiscal_year) == ("047-4534", 2025)
        assert isinstance(row, BudgetAccountRecipient)
        assert isinstance(row.contracts[0], BudgetFlowContract)
        assert row.contracts[0].naics_code == "541511"
        assert row.contracts[0].period_of_performance.ultimate_completion_date == date(2029, 2, 28)
        assert row.funding_office.department_code == "047"
        assert row.recipient.uei == "ABCDEF123456"

    def test_entity_budget_flows_are_typed(self, mock_request):
        _respond(
            mock_request,
            _page(
                [
                    {
                        "federal_account_symbol": "047-4534",
                        "fiscal_year": 2025,
                        "funding_organization_id": OFFICE["organization_id"],
                        "contract_obligated": 125000.5,
                        "contract_outlayed": 0,
                        "n_contracts": 1,
                        "account": {
                            "account_title": "Acquisition Services Fund",
                            "agency_code": "047",
                            "agency_name": "General Services Administration",
                            "bureau_name": "Federal Acquisition Service",
                            "bea_category": "mandatory",
                            "enacted_ba": 1000000,
                            "obligated_total": 750000.25,
                            "contract_share_of_obligated_capped": 0.42,
                        },
                        "funding_office": OFFICE,
                        "contracts": [CONTRACT],
                        "contracts_truncated": False,
                    }
                ],
                uei="ABCDEF123456",
                fiscal_year=None,
            ),
        )

        page = TangoClient(api_key="k").get_entity_budget_flows("ABCDEF123456")
        row = page.results[0]

        assert isinstance(page, EntityBudgetFlowPage)
        assert (page.uei, page.fiscal_year) == ("ABCDEF123456", None)
        assert isinstance(row, EntityBudgetFlow)
        assert row.account.contract_share_of_obligated_capped == Decimal("0.42")
        assert row.contracts[0].obligated == Decimal("125000.5")

    def test_metrics_decode_their_rows(self, mock_request):
        _respond(
            mock_request,
            {
                "count": 1,
                "naics_code": {"code": 541511, "description": "Custom Computer Programming"},
                "description": "Metrics for NAICS 541511",
                "results": [
                    {
                        "year": 2025,
                        "month": 3,
                        "department": 97,
                        "awards_count": 12,
                        "awards_obligated": 1500000.25,
                    }
                ],
            },
        )

        metrics = TangoClient(api_key="k").get_naics_metrics(
            "541511", 12, "month", group_by="department"
        )

        assert isinstance(metrics, MetricsResponse)
        assert metrics.naics_code.code == "541511"
        assert isinstance(metrics.results[0], MetricsRow)
        assert metrics.results[0].department == "97"
        assert metrics.results[0].awards_obligated == Decimal("1500000.25")

    def test_version_is_typed(self, mock_request):
        _respond(mock_request, {"version": "5.20.0", "date": "2026-12-08"})

        version = TangoClient(api_key="k").get_version()

        assert isinstance(version, VersionInfo)
        assert version.version == "5.20.0"

    def test_sled_coverage_reads_its_naive_times_as_utc(self, mock_request):
        _respond(
            mock_request,
            {
                "generated_at": "2026-12-09T12:00:00+00:00",
                "totals": {
                    "opportunities": 47000,
                    "forecasts": 1200,
                    "jurisdictions_covered": 50,
                    "by_status": {"open": 900, "closed": 46100},
                },
                "states": [
                    {
                        "state": "SC",
                        "total_count": 400,
                        "by_status": {"open": 20, "closed": 380},
                        "jurisdictions": ["state"],
                        "last_change_observed_at": "2026-12-08T09:30:00",
                    }
                ],
            },
        )

        coverage = TangoClient(api_key="k").get_sled_coverage()

        assert isinstance(coverage, SledCoverage)
        assert coverage.totals.by_status == {"open": 900, "closed": 46100}
        assert isinstance(coverage.states[0], SledStateCoverage)
        assert coverage.states[0].last_change_observed_at == datetime(
            2026, 12, 8, 9, 30, tzinfo=UTC
        )
