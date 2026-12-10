"""`meta(notice_type(code,type))` on opportunities, notices, and a vehicle's embedded opportunity (Tango API 5.20.2 or later)."""

from unittest.mock import Mock, patch

import pytest

from tango import TangoClient
from tango.models import Notice, Opportunity, Vehicle
from tango.shapes.parser import ShapeParser

NOTICE_TYPE_META = "meta(notice_type(code,type))"
OPPORTUNITY_SHAPE = f"opportunity_id,{NOTICE_TYPE_META}"
NOTICE_SHAPE = f"notice_id,{NOTICE_TYPE_META}"


def _mock(mock_request, payload):
    response = Mock()
    response.is_success = True
    response.json.return_value = payload
    response.content = b"{}"
    mock_request.return_value = response


class TestNoticeTypeMetaShape:
    @pytest.mark.parametrize(
        ("shape", "model"),
        [
            (OPPORTUNITY_SHAPE, Opportunity),
            (NOTICE_SHAPE, Notice),
            (f"uuid,opportunity(opportunity_id,{NOTICE_TYPE_META})", Vehicle),
        ],
    )
    def test_shape_validates(self, shape, model):
        parser = ShapeParser(cache_enabled=False)
        parser.validate(parser.parse(shape), model)


class TestNoticeTypeMetaRows:
    @patch("tango.client.httpx.Client.request")
    def test_get_opportunity_returns_the_notice_type(self, mock_request):
        notice_type = {"code": "k", "type": "Combined Synopsis/Solicitation"}
        _mock(mock_request, {"opportunity_id": "abc", "meta": {"notice_type": notice_type}})
        row = TangoClient(api_key="k").get_opportunity("abc", shape=OPPORTUNITY_SHAPE)
        assert mock_request.call_args.kwargs["params"]["shape"] == OPPORTUNITY_SHAPE
        assert row["meta"]["notice_type"] == notice_type

    @patch("tango.client.httpx.Client.request")
    def test_list_notices_keeps_a_null_code_and_type(self, mock_request):
        _mock(
            mock_request,
            {
                "count": 1,
                "next": None,
                "previous": None,
                "results": [
                    {"notice_id": "n1", "meta": {"notice_type": {"code": None, "type": None}}}
                ],
            },
        )
        page = TangoClient(api_key="k").list_notices(shape=NOTICE_SHAPE)
        assert mock_request.call_args.kwargs["params"]["shape"] == NOTICE_SHAPE
        assert page.results[0]["meta"]["notice_type"] == {"code": None, "type": None}
