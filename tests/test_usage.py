"""The `client.usage` family: consumption, limits and the activity log."""

from __future__ import annotations

import json

import pytest

from conftest import RecordedResponse, RecordingServer
from veriko import ConfigurationError, UsageSummary, Veriko


def test_the_quota_of_the_current_plan(client: Veriko, server: RecordingServer) -> None:
    server.enqueue_recording("usage-summary")

    summary = client.usage.summary()

    assert server.requests[0].path == "/v1/usage/summary"
    assert summary.plan_slug == "basic"
    assert summary.limit == 1000
    assert summary.used == 420
    assert summary.remaining == 580
    assert summary.used_percent == 42
    assert summary.tone == "ok"
    assert summary.percentage == 42
    assert summary.threshold == "ok"


def test_the_trial_quota_is_not_replenished() -> None:
    summary = UsageSummary.from_response(
        {
            "data": {
                "type": "usage_summary",
                "attributes": {
                    "plan_slug": "guest",
                    "limit": 5,
                    "used": 3,
                    "remaining": 2,
                    "quota_kind": "trial",
                    "renews": False,
                },
            }
        }
    )

    assert summary.quota_kind == "trial"
    assert summary.renews is False
    assert summary.remaining == 2


def test_without_quota_kind_the_fields_stay_none(client: Veriko, server: RecordingServer) -> None:
    response = RecordedResponse.from_recording("usage-summary")
    body = json.loads(response.body)
    del body["data"]["attributes"]["quota_kind"], body["data"]["attributes"]["renews"]
    response.body = json.dumps(body).encode("utf-8")
    server.enqueue(response)

    summary = client.usage.summary()

    assert summary.quota_kind is None
    assert summary.renews is None


def test_the_monthly_history(client: Veriko, server: RecordingServer) -> None:
    server.enqueue_recording("usage-history")

    history = client.usage.history(months=6)

    assert "months=6" in server.requests[0].path
    assert history["months"] == 6
    assert history["history"][0]["period"] == "2026-04"
    assert history["history"][0]["used"] == 420


def test_the_breakdown_by_operation(client: Veriko, server: RecordingServer) -> None:
    server.enqueue_recording("usage-breakdown")

    breakdown = client.usage.breakdown(period="2026-04")

    assert "period=2026-04" in server.requests[0].path
    assert breakdown["period"] == "2026-04"
    assert [op["operation"] for op in breakdown["operations"]] == ["validation", "sms_2fa"]


def test_the_rate_limits(client: Veriko, server: RecordingServer) -> None:
    server.enqueue_recording("usage-limits")

    limits = client.usage.limits()

    assert server.requests[0].path == "/v1/usage/limits"
    assert limits["rate_limits"]["api"]["ip_per_minute"] == 60
    assert isinstance(limits["notes"], list)


def test_the_heatmap(client: Veriko, server: RecordingServer) -> None:
    server.enqueue_recording("usage-heatmap")

    mapping = client.usage.heatmap(days=30)

    assert "days=30" in server.requests[0].path
    assert mapping["days"] == 30
    assert mapping["max_count"] == 48
    assert mapping["buckets"][0]["count"] == 48


def test_the_api_usage_metrics(client: Veriko, server: RecordingServer) -> None:
    server.enqueue_recording("api-usage")

    metrics = client.usage.api_usage()

    assert server.requests[0].path == "/v1/api/usage"
    assert metrics["requests_today"] == 42
    assert metrics["quota"]["remaining"] == 580


def test_the_api_usage_reads_the_attributes_of_the_resource(
    client: Veriko, server: RecordingServer
) -> None:
    server.enqueue_recording("api-usage")

    metrics = client.usage.api_usage()

    assert metrics.type == "api_usage"
    assert metrics.banxico_status == "operational"
    assert metrics.quota.percentage == 42
    assert metrics.quota.threshold == "ok"
    assert metrics.quota.quota_kind == "cycle"
    assert metrics.quota.renews is True
    assert metrics.usage_history[0] == {"period": "2026-12", "used": 420}


def test_the_requests_made_with_an_api_key(client: Veriko, server: RecordingServer) -> None:
    server.enqueue_recording("api-requests", times=2)

    page = client.usage.api_requests(per_page=25)

    assert server.requests[0].path == "/v1/api/requests?per_page=25"
    assert (page.page, page.per_page, page.total, page.total_pages) == (1, 25, 125, 5)
    assert [item.endpoint for item in page] == ["/v1/validate", "/v1/validations"]
    assert page[0].method == "POST"
    assert page[0].response_status == 200
    assert page[0].processing_time_ms == 1250
    assert page[1].is_playground is True
    assert page[0].created_at == "2026-12-01T11:30:00Z"
    assert page.response_info is not None

    assert page.next_page() is not None
    assert server.requests[1].path == "/v1/api/requests?page=2&per_page=25"


def test_walk_the_api_requests(client: Veriko, server: RecordingServer) -> None:
    server.enqueue_recording("api-requests")

    items = list(client.usage.iter_api_requests(max_pages=1))

    assert len(items) == 2
    assert server.requests[0].path == "/v1/api/requests?page=1&per_page=100"


def test_without_api_requests(client: Veriko, server: RecordingServer) -> None:
    server.enqueue_recording("api-requests-empty")

    page = client.usage.api_requests()

    assert list(page) == []
    assert page.total == 0
    assert page.next_page() is None


def test_export_the_activity_log(client: Veriko, server: RecordingServer) -> None:
    server.enqueue_recording("api-usage-export-csv")

    export = client.usage.export(format="csv", from_="2026-05-01", to="2026-05-17")

    route = server.requests[0].path
    assert "format=csv" in route
    assert "from=2026-05-01" in route
    assert "to=2026-05-17" in route
    assert export.filename == "actividad_api_2026-05-16.csv"
    assert export.content.startswith(b"fecha,hora,metodo")


def test_an_export_format_outside_the_list(client: Veriko, server: RecordingServer) -> None:
    with pytest.raises(ConfigurationError):
        client.usage.export(format="pdf")

    assert server.requests == []
