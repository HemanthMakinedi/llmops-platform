"""Phase 8 end-to-end integration tests verifying cross-page consistency and correlation IDs."""

from decimal import Decimal

import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.application_error import ApplicationError
from app.models.llm_request import LLMRequest
from app.models.provider import Provider


async def test_e2e_cross_page_consistency_and_correlation_ids(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    # Configure deterministic pricing on mock:mock-gpt-4o
    price_resp = await client.post(
        "/api/v1/cost/pricing",
        json={
            "provider": "mock",
            "model": "mock-gpt-4o",
            "input_price_per_million": "10.000000",
            "output_price_per_million": "20.000000",
            "currency": "USD",
            "actor": "e2e-test",
        },
    )
    assert price_resp.status_code == 201

    # Disable retries so fault scenarios terminate deterministically
    await db_session.execute(update(Provider).where(Provider.name == "mock").values(max_retries=0))
    await db_session.commit()

    # 1. Submit successful completion
    ok_resp = await client.post(
        "/api/v1/completions",
        json={
            "prompt": "End to end smoke prompt",
            "provider": "mock",
            "model": "mock-gpt-4o",
        },
    )
    assert ok_resp.status_code == 200
    ok_body = ok_resp.json()
    req_id = ok_body["request_id"]
    trace_id = ok_body["trace_id"]
    prov_req_id = ok_body["provider_request_id"]

    assert ok_resp.headers["X-Request-ID"] == req_id
    assert ok_resp.headers["X-Trace-ID"] == trace_id
    assert prov_req_id is not None

    # Verify DB record matches API response
    db_ok = await db_session.scalar(select(LLMRequest).where(LLMRequest.request_id == req_id))
    assert db_ok is not None
    assert db_ok.trace_id == trace_id
    assert db_ok.provider_request_id == prov_req_id
    assert db_ok.total_tokens == ok_body["usage"]["total_tokens"]
    assert db_ok.latency_ms == ok_body["latency_ms"]
    assert db_ok.estimated_cost == Decimal(ok_body["cost"]["estimated_cost"])
    assert db_ok.status == "success"

    # Verify Logs API matches DB & completion response
    log_detail = (await client.get(f"/api/v1/logs/{req_id}")).json()
    assert log_detail["request_id"] == req_id
    assert log_detail["trace_id"] == trace_id
    assert log_detail["provider_request_id"] == prov_req_id
    assert log_detail["total_tokens"] == ok_body["usage"]["total_tokens"]
    assert log_detail["latency_ms"] == ok_body["latency_ms"]
    assert Decimal(log_detail["estimated_cost"]) == Decimal(ok_body["cost"]["estimated_cost"])

    # 2. Submit all 4 error scenarios and verify consistent correlation IDs
    fault_cases = [
        ("timeout", 504, "TIMEOUT", "timeout"),
        ("rate_limit", 429, "RATE_LIMIT", "error"),
        ("provider_error", 502, "PROVIDER_ERROR", "error"),
        ("network_error", 502, "NETWORK_ERROR", "error"),
    ]
    for fault, expected_http, expected_code, expected_status in fault_cases:
        err_resp = await client.post(
            "/api/v1/completions",
            json={
                "prompt": f"Fault {fault}",
                "provider": "mock",
                "model": "mock-gpt-4o",
                "simulate_fault": fault,
            },
        )
        assert err_resp.status_code == expected_http
        err_body = err_resp.json()
        assert err_body["error_code"] == expected_code
        assert err_resp.headers["X-Request-ID"] == err_body["request_id"]
        assert err_resp.headers["X-Trace-ID"] == err_body["trace_id"]

        db_req = await db_session.scalar(
            select(LLMRequest).where(LLMRequest.request_id == err_body["request_id"])
        )
        db_err = await db_session.scalar(
            select(ApplicationError).where(ApplicationError.request_id == err_body["request_id"])
        )
        assert db_req is not None and db_err is not None
        assert db_req.trace_id == err_body["trace_id"] == db_err.trace_id
        assert db_req.status == expected_status
        assert db_req.error_code == expected_code == db_err.error_code

        err_log = (await client.get(f"/api/v1/logs/{err_body['request_id']}")).json()
        assert err_log["status"] == expected_status
        assert err_log["error_code"] == expected_code
        assert err_log["errors"][0]["error_code"] == expected_code

    # 3. Verify Logs -> Monitoring -> Cost cross-page consistency
    logs_list = (await client.get("/api/v1/logs")).json()
    assert logs_list["total"] == 5

    mon_overview = (await client.get("/api/v1/monitoring/overview")).json()
    assert mon_overview["total_requests"] == 5
    assert mon_overview["successful_requests"] == 1
    assert mon_overview["failed_requests"] == 4
    assert mon_overview["timeout_count"] == 1
    assert mon_overview["total_tokens"] == ok_body["usage"]["total_tokens"]
    assert mon_overview["errors_by_code"] == {
        "TIMEOUT": 1,
        "RATE_LIMIT": 1,
        "PROVIDER_ERROR": 1,
        "NETWORK_ERROR": 1,
    }

    prov_health = {p["provider"]: p for p in (await client.get("/api/v1/monitoring/providers")).json()}
    assert prov_health["mock"]["total_requests"] == 5
    assert prov_health["mock"]["availability_percent"] == 20.0

    cost_overview = (await client.get("/api/v1/cost/overview")).json()
    assert cost_overview["total_requests"] == 5
    assert cost_overview["priced_requests"] == 1
    assert Decimal(cost_overview["total_estimated_cost"]) == Decimal(ok_body["cost"]["estimated_cost"])
    assert cost_overview["total_tokens"] == ok_body["usage"]["total_tokens"]

    # 4. Verify dashboard freshness immediately after one more completion
    second_ok = (
        await client.post(
            "/api/v1/completions",
            json={"prompt": "Freshness check", "provider": "mock", "model": "mock-gpt-4o"},
        )
    ).json()

    mon_after = (await client.get("/api/v1/monitoring/overview")).json()
    cost_after = (await client.get("/api/v1/cost/overview")).json()
    assert mon_after["total_requests"] == 6
    assert mon_after["successful_requests"] == 2
    assert mon_after["total_tokens"] == (
        ok_body["usage"]["total_tokens"] + second_ok["usage"]["total_tokens"]
    )
    assert Decimal(cost_after["total_estimated_cost"]) == (
        Decimal(ok_body["cost"]["estimated_cost"])
        + Decimal(second_ok["cost"]["estimated_cost"])
    )
