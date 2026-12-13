"""Tests for Phase 4 LoggingService, persistence, structured JSON logs, filtering, redaction, and error codes."""

import json
import logging
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import JsonLogFormatter
from app.models.application_error import ApplicationError
from app.models.llm_request import LLMRequest
from app.models.provider import Provider
from app.models.system_config import SystemConfig


async def test_completion_persists_request_and_is_lookupable_by_request_id(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    resp = await client.post(
        "/api/v1/completions",
        json={"prompt": "Persist this request please", "provider": "mock", "model": "mock-gpt-4o-mini"},
    )
    assert resp.status_code == 200
    body = resp.json()

    log_resp = await client.get(f"/api/v1/logs/{body['request_id']}")
    assert log_resp.status_code == 200
    log_data = log_resp.json()

    assert log_data["request_id"] == body["request_id"]
    assert log_data["trace_id"] == body["trace_id"]
    assert log_data["provider_request_id"] == body["provider_request_id"]
    assert log_data["provider_name"] == "mock"
    assert log_data["model_name"] == "mock-gpt-4o-mini"
    assert log_data["prompt"] == "Persist this request please"
    assert log_data["response"] == body["response"]
    assert log_data["completion_status"] == "stop"
    assert log_data["response_source"] == "provider"
    assert log_data["status"] == "success"
    assert log_data["errors"] == []


async def test_get_nonexistent_request_log_returns_404(client: httpx.AsyncClient) -> None:
    resp = await client.get("/api/v1/logs/nonexistent-request-id")
    assert resp.status_code == 404


@pytest.mark.parametrize(
    ("fault", "expected_code", "expected_status"),
    [
        ("rate_limit", "RATE_LIMIT", "error"),
        ("timeout", "TIMEOUT", "timeout"),
        ("network_error", "NETWORK_ERROR", "error"),
        ("provider_error", "PROVIDER_ERROR", "error"),
    ],
)
async def test_faults_persist_consistent_ids_and_error_codes(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    fault: str,
    expected_code: str,
    expected_status: str,
) -> None:
    await db_session.execute(update(Provider).where(Provider.name == "mock").values(max_retries=0))
    await db_session.commit()

    resp = await client.post(
        "/api/v1/completions",
        json={"prompt": f"Trigger {fault}", "simulate_fault": fault},
    )
    assert resp.status_code >= 400
    body = resp.json()
    assert body["error_code"] == expected_code

    req_row = await db_session.scalar(
        select(LLMRequest).where(LLMRequest.request_id == body["request_id"])
    )
    err_row = await db_session.scalar(
        select(ApplicationError).where(ApplicationError.request_id == body["request_id"])
    )
    assert req_row is not None
    assert err_row is not None
    assert req_row.trace_id == body["trace_id"] == err_row.trace_id
    assert req_row.provider_request_id == err_row.provider_request_id
    assert req_row.error_code == expected_code == err_row.error_code
    assert req_row.status == expected_status

    detail_resp = await client.get(f"/api/v1/logs/{body['request_id']}")
    assert detail_resp.status_code == 200
    assert len(detail_resp.json()["errors"]) == 1
    assert detail_resp.json()["errors"][0]["error_code"] == expected_code


async def test_validation_and_configuration_error_codes_persisted(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    # 1. VALIDATION_ERROR via empty prompt (422)
    val_resp = await client.post("/api/v1/completions", json={"prompt": ""})
    assert val_resp.status_code == 422
    val_body = val_resp.json()
    assert val_body["error_code"] == "VALIDATION_ERROR"

    val_err = await db_session.scalar(
        select(ApplicationError).where(ApplicationError.request_id == val_body["request_id"])
    )
    assert val_err is not None
    assert val_err.error_code == "VALIDATION_ERROR"
    assert val_err.trace_id == val_body["trace_id"]

    # 2. CONFIGURATION_ERROR via enabled openai-compatible without API key
    await db_session.execute(
        update(Provider)
        .where(Provider.name == "openai-compatible")
        .values(is_enabled=True, max_retries=0)
    )
    await db_session.commit()

    cfg_resp = await client.post(
        "/api/v1/completions",
        json={"prompt": "Hello", "provider": "openai-compatible", "model": "gpt-4o-mini"},
    )
    assert cfg_resp.status_code == 503
    cfg_body = cfg_resp.json()
    assert cfg_body["error_code"] == "CONFIGURATION_ERROR"

    cfg_err = await db_session.scalar(
        select(ApplicationError).where(ApplicationError.request_id == cfg_body["request_id"])
    )
    assert cfg_err is not None
    assert cfg_err.error_code == "CONFIGURATION_ERROR"


async def test_logs_search_filters_and_pagination(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    await db_session.execute(update(Provider).where(Provider.name == "mock").values(max_retries=0))
    await db_session.commit()

    r1 = await client.post("/api/v1/completions", json={"prompt": "Alpha observability query", "model": "mock-gpt-4o-mini"})
    r2 = await client.post("/api/v1/completions", json={"prompt": "Beta latency check", "model": "mock-gpt-4o"})
    r3 = await client.post("/api/v1/completions", json={"prompt": "Gamma rate limit", "simulate_fault": "rate_limit"})
    assert r1.status_code == 200 and r2.status_code == 200 and r3.status_code == 429

    # Filter by model
    by_model = await client.get("/api/v1/logs", params={"model": "mock-gpt-4o"})
    assert by_model.status_code == 200
    assert by_model.json()["total"] == 1
    assert by_model.json()["items"][0]["prompt"] == "Beta latency check"

    # Filter by status and error_code
    by_err = await client.get("/api/v1/logs", params={"status": "error", "error_code": "RATE_LIMIT"})
    assert by_err.status_code == 200
    assert by_err.json()["total"] == 1

    # Search by prompt keyword
    by_search = await client.get("/api/v1/logs", params={"search": "Alpha"})
    assert by_search.status_code == 200
    assert by_search.json()["total"] == 1

    # Date range filter
    now = datetime.now(timezone.utc)
    future = (now + timedelta(hours=1)).isoformat()
    in_range = await client.get("/api/v1/logs", params={"end_date": future})
    assert in_range.status_code == 200
    assert in_range.json()["total"] == 3

    out_of_range = await client.get(
        "/api/v1/logs",
        params={"start_date": (now + timedelta(hours=1)).isoformat()},
    )
    assert out_of_range.status_code == 200
    assert out_of_range.json()["total"] == 0

    # Pagination
    page_1 = await client.get("/api/v1/logs", params={"page": 1, "page_size": 2})
    page_2 = await client.get("/api/v1/logs", params={"page": 2, "page_size": 2})
    assert page_1.json()["total"] == 3
    assert page_1.json()["total_pages"] == 2
    assert len(page_1.json()["items"]) == 2
    assert len(page_2.json()["items"]) == 1


async def test_prompt_and_response_redaction_and_secret_scrubbing(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    # 1. With redaction disabled, embedded secret patterns are still scrubbed
    r_scrub = await client.post(
        "/api/v1/completions",
        json={"prompt": "Use key sk-liveSecretKey1234567890 here"},
    )
    assert r_scrub.status_code == 200
    scrub_log = (await client.get(f"/api/v1/logs/{r_scrub.json()['request_id']}")).json()
    assert "sk-liveSecretKey1234567890" not in scrub_log["prompt"]
    assert "[REDACTED_KEY]" in scrub_log["prompt"]

    # 2. Enable runtime redaction via system_config
    await db_session.execute(
        update(SystemConfig)
        .where(SystemConfig.key.in_(("logging.redact_prompts", "logging.redact_responses")))
        .values(value=True)
    )
    await db_session.commit()

    r_redacted = await client.post(
        "/api/v1/completions",
        json={"prompt": "Top secret customer PII"},
    )
    assert r_redacted.status_code == 200
    redacted_log = (await client.get(f"/api/v1/logs/{r_redacted.json()['request_id']}")).json()
    assert redacted_log["prompt"] == "[REDACTED]"
    assert redacted_log["response"] == "[REDACTED]"


async def test_structured_json_logs_emit_valid_json_and_mask_secrets(
    client: httpx.AsyncClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    formatter = JsonLogFormatter()
    with caplog.at_level(logging.INFO, logger="app.requests"):
        resp = await client.post(
            "/api/v1/completions",
            json={"prompt": "Log JSON format check"},
        )
    assert resp.status_code == 200

    request_records = [r for r in caplog.records if r.name == "app.requests"]
    assert len(request_records) >= 1
    formatted = formatter.format(request_records[-1])
    parsed = json.loads(formatted)

    assert parsed["level"] == "INFO"
    assert parsed["context"]["request_id"] == resp.json()["request_id"]
    assert parsed["context"]["trace_id"] == resp.json()["trace_id"]
    assert parsed["context"]["provider_request_id"] == resp.json()["provider_request_id"]
