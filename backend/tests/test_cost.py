"""Tests for Phase 6 CostService, versioned pricing, historical cost integrity, audit logs, and analytics."""

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.llm_request import LLMRequest
from app.models.model import LLMModel
from app.models.provider import Provider
from app.services.cost_service import CostService


async def test_cost_calculation_formula_and_persistence_on_completion(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    # Configure pricing for mock:mock-gpt-4o -> $2.50 / 1M input, $10.00 / 1M output
    price_resp = await client.post(
        "/api/v1/cost/pricing",
        json={
            "provider": "mock",
            "model": "mock-gpt-4o",
            "input_price_per_million": "2.500000",
            "output_price_per_million": "10.000000",
            "currency": "USD",
            "actor": "finance-admin",
        },
    )
    assert price_resp.status_code == 201

    comp_resp = await client.post(
        "/api/v1/completions",
        json={
            "prompt": "One two three four",  # 4 input tokens in MockProvider
            "provider": "mock",
            "model": "mock-gpt-4o",
        },
    )
    assert comp_resp.status_code == 200
    body = comp_resp.json()

    in_tok = body["usage"]["input_tokens"]
    out_tok = body["usage"]["output_tokens"]
    expected_in = ((Decimal(in_tok) / Decimal("1000000")) * Decimal("2.5")).quantize(
        Decimal("0.00000001")
    )
    expected_out = ((Decimal(out_tok) / Decimal("1000000")) * Decimal("10.0")).quantize(
        Decimal("0.00000001")
    )
    expected_tot = expected_in + expected_out

    assert body["cost"]["label"] == "Estimated Cost"
    assert body["cost"]["status"] == "available"
    assert body["cost"]["currency"] == "USD"
    assert Decimal(body["cost"]["input_cost"]) == expected_in
    assert Decimal(body["cost"]["output_cost"]) == expected_out
    assert Decimal(body["cost"]["estimated_cost"]) == expected_tot

    row = await db_session.scalar(
        select(LLMRequest).where(LLMRequest.request_id == body["request_id"])
    )
    assert row is not None
    assert row.input_cost == expected_in
    assert row.output_cost == expected_out
    assert row.estimated_cost == expected_tot
    assert row.currency == "USD"


async def test_historical_cost_integrity_across_pricing_updates_and_audit_log(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    # Version 1 pricing
    v1_resp = await client.post(
        "/api/v1/cost/pricing",
        json={
            "provider": "mock",
            "model": "mock-gpt-4o",
            "input_price_per_million": "10.0",
            "output_price_per_million": "20.0",
            "currency": "USD",
            "actor": "admin-v1",
        },
    )
    assert v1_resp.status_code == 201

    r1 = await client.post(
        "/api/v1/completions",
        json={"prompt": "alpha beta", "provider": "mock", "model": "mock-gpt-4o"},
    )
    assert r1.status_code == 200
    r1_id = r1.json()["request_id"]
    r1_cost_before = Decimal(r1.json()["cost"]["estimated_cost"])

    # Version 2 pricing (5x higher), effective immediately
    v2_resp = await client.post(
        "/api/v1/cost/pricing",
        json={
            "provider": "mock",
            "model": "mock-gpt-4o",
            "input_price_per_million": "50.0",
            "output_price_per_million": "100.0",
            "currency": "USD",
            "actor": "admin-v2",
        },
    )
    assert v2_resp.status_code == 201

    # Future Version 3 pricing (effective tomorrow) must NOT apply today
    future_date = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    v3_resp = await client.post(
        "/api/v1/cost/pricing",
        json={
            "provider": "mock",
            "model": "mock-gpt-4o",
            "input_price_per_million": "999.0",
            "output_price_per_million": "999.0",
            "currency": "USD",
            "effective_date": future_date,
            "actor": "admin-v3",
        },
    )
    assert v3_resp.status_code == 201

    r2 = await client.post(
        "/api/v1/completions",
        json={"prompt": "alpha beta", "provider": "mock", "model": "mock-gpt-4o"},
    )
    assert r2.status_code == 200
    r2_cost = Decimal(r2.json()["cost"]["estimated_cost"])
    assert r2_cost == r1_cost_before * Decimal("5")

    # Verify Request 1 historical cost in DB did NOT change after v2/v3 updates
    r1_row = await db_session.scalar(select(LLMRequest).where(LLMRequest.request_id == r1_id))
    assert r1_row is not None
    assert r1_row.estimated_cost == r1_cost_before

    # Verify automatic AuditLog entries were created for pricing changes
    audit_resp = await client.get(
        "/api/v1/audit-logs",
        params={"entity_type": "pricing", "entity_id": "mock:mock-gpt-4o"},
    )
    assert audit_resp.status_code == 200
    audit_data = audit_resp.json()
    assert audit_data["total"] == 3
    latest_audit = audit_data["items"][0]
    assert latest_audit["change_type"] == "update"
    assert latest_audit["actor"] == "admin-v3"
    assert latest_audit["previous_value"]["input_price_per_million"] == "50.000000"
    assert latest_audit["new_value"]["input_price_per_million"] == "999.000000"


async def test_missing_token_usage_and_unpriced_models_keep_cost_null(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    # 1. Missing token usage -> cost fields remain NULL
    resp_no_usage = await client.post(
        "/api/v1/completions",
        json={
            "prompt": "No tokens reported",
            "provider": "mock",
            "model": "mock-gpt-4o-mini",
            "simulate_no_usage": True,
        },
    )
    assert resp_no_usage.status_code == 200
    body = resp_no_usage.json()
    assert body["usage"]["status"] == "unavailable"
    assert body["cost"]["status"] == "unavailable"
    assert body["cost"]["input_cost"] is None
    assert body["cost"]["output_cost"] is None
    assert body["cost"]["estimated_cost"] is None
    assert body["cost"]["currency"] is None

    db_row = await db_session.scalar(
        select(LLMRequest).where(LLMRequest.request_id == body["request_id"])
    )
    assert db_row is not None
    assert db_row.input_cost is None
    assert db_row.output_cost is None
    assert db_row.estimated_cost is None

    # 2. Unpriced model -> cost fields remain NULL
    oai_model = await db_session.scalar(select(LLMModel).where(LLMModel.name == "gpt-4o-mini"))
    assert oai_model is not None
    unpriced_calc = await CostService().calculate_request_cost(
        db_session,
        model_id=oai_model.id,
        input_tokens=100,
        output_tokens=50,
    )
    assert unpriced_calc.status == "unpriced"
    assert unpriced_calc.input_cost is None
    assert unpriced_calc.output_cost is None
    assert unpriced_calc.estimated_cost is None


async def test_cost_analytics_endpoints_overview_daily_monthly_provider_model(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    mock_prov = await db_session.scalar(select(Provider).where(Provider.name == "mock"))
    oai_prov = await db_session.scalar(select(Provider).where(Provider.name == "openai-compatible"))
    m_mini = await db_session.scalar(select(LLMModel).where(LLMModel.name == "mock-gpt-4o-mini"))
    m_oai = await db_session.scalar(select(LLMModel).where(LLMModel.name == "gpt-4o-mini"))
    assert mock_prov and oai_prov and m_mini and m_oai

    jan_10 = datetime(2026, 1, 10, 12, 0, tzinfo=timezone.utc)
    jan_11 = datetime(2026, 1, 11, 14, 0, tzinfo=timezone.utc)
    feb_01 = datetime(2026, 2, 1, 8, 0, tzinfo=timezone.utc)

    db_session.add_all(
        [
            LLMRequest(
                request_id=str(uuid.uuid4()),
                trace_id="1" * 32,
                provider_id=mock_prov.id,
                model_id=m_mini.id,
                provider_name="mock",
                model_name="mock-gpt-4o-mini",
                prompt="p1",
                response="r1",
                input_tokens=100,
                output_tokens=200,
                total_tokens=300,
                latency_ms=10.0,
                status="success",
                response_source="provider",
                input_cost=Decimal("0.00100000"),
                output_cost=Decimal("0.00400000"),
                estimated_cost=Decimal("0.00500000"),
                currency="USD",
                created_at=jan_10,
            ),
            LLMRequest(
                request_id=str(uuid.uuid4()),
                trace_id="2" * 32,
                provider_id=oai_prov.id,
                model_id=m_oai.id,
                provider_name="openai-compatible",
                model_name="gpt-4o-mini",
                prompt="p2",
                response="r2",
                input_tokens=500,
                output_tokens=500,
                total_tokens=1000,
                latency_ms=25.0,
                status="success",
                response_source="provider",
                input_cost=Decimal("0.01000000"),
                output_cost=Decimal("0.02000000"),
                estimated_cost=Decimal("0.03000000"),
                currency="USD",
                created_at=jan_11,
            ),
            LLMRequest(
                request_id=str(uuid.uuid4()),
                trace_id="3" * 32,
                provider_id=oai_prov.id,
                model_id=m_oai.id,
                provider_name="openai-compatible",
                model_name="gpt-4o-mini",
                prompt="p3",
                response="r3",
                input_tokens=None,
                output_tokens=None,
                total_tokens=None,
                latency_ms=30.0,
                status="success",
                response_source="provider",
                input_cost=None,
                output_cost=None,
                estimated_cost=None,
                currency=None,
                created_at=feb_01,
            ),
        ]
    )
    await db_session.commit()

    overview = (await client.get("/api/v1/cost/overview")).json()
    assert overview["label"] == "Estimated Cost"
    assert overview["total_requests"] == 3
    assert overview["priced_requests"] == 2
    assert overview["unpriced_or_unavailable_requests"] == 1
    assert Decimal(overview["total_input_cost"]) == Decimal("0.01100000")
    assert Decimal(overview["total_output_cost"]) == Decimal("0.02400000")
    assert Decimal(overview["total_estimated_cost"]) == Decimal("0.03500000")
    assert Decimal(overview["avg_cost_per_request"]) == Decimal("0.01750000")

    daily = (await client.get("/api/v1/cost/daily")).json()
    assert [d["date"] for d in daily] == ["2026-01-10", "2026-01-11", "2026-02-01"]
    assert Decimal(daily[1]["estimated_cost"]) == Decimal("0.03000000")
    assert Decimal(daily[2]["estimated_cost"]) == Decimal("0.00000000")

    monthly = (await client.get("/api/v1/cost/monthly")).json()
    assert [m["month"] for m in monthly] == ["2026-01", "2026-02"]
    assert Decimal(monthly[0]["estimated_cost"]) == Decimal("0.03500000")

    by_provider = {p["provider"]: p for p in (await client.get("/api/v1/cost/providers")).json()}
    assert Decimal(by_provider["mock"]["estimated_cost"]) == Decimal("0.00500000")
    assert Decimal(by_provider["openai-compatible"]["estimated_cost"]) == Decimal("0.03000000")

    by_model = {m["model"]: m for m in (await client.get("/api/v1/cost/models")).json()}
    assert Decimal(by_model["gpt-4o-mini"]["estimated_cost"]) == Decimal("0.03000000")
    assert by_model["gpt-4o-mini"]["request_count"] == 2
    assert by_model["gpt-4o-mini"]["priced_requests"] == 1

    pricing_list = (await client.get("/api/v1/cost/pricing")).json()
    assert len(pricing_list) >= 2


async def test_create_pricing_for_unknown_model_returns_404(client: httpx.AsyncClient) -> None:
    resp = await client.post(
        "/api/v1/cost/pricing",
        json={
            "provider": "mock",
            "model": "does-not-exist",
            "input_price_per_million": "1.0",
            "output_price_per_million": "2.0",
        },
    )
    assert resp.status_code == 404
