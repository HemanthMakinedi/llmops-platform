"""Security-focused tests verifying API keys are never logged, secrets are redacted, and config is masked."""

import json
import logging
from collections.abc import AsyncGenerator

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_settings
from app.api.v1.gateway import get_provider_registry
from app.core.config import Settings
from app.core.logging import JsonLogFormatter
from app.core.security import sanitize_mapping, scrub_secrets
from app.main import create_app
from app.models.application_error import ApplicationError
from app.models.audit_log import AuditLog
from app.models.llm_request import LLMRequest
from app.models.provider import Provider
from app.providers.registry import ProviderRegistry


async def test_api_keys_are_never_logged_on_success_or_upstream_error(
    db_session: AsyncSession,
    test_settings: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_api_key = "sk-verySecretProviderKey9988776655"
    bearer_token = "Bearer tok-sensitiveBearerSecret12345"

    await db_session.execute(
        update(Provider)
        .where(Provider.name == "openai-compatible")
        .values(is_enabled=True, max_retries=0)
    )
    await db_session.commit()

    call_count = {"n": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        call_count["n"] += 1
        if call_count["n"] == 1:
            return httpx.Response(
                200,
                json={
                    "id": "chatcmpl-sec-1",
                    "model": "gpt-4o-mini",
                    "choices": [{"message": {"role": "assistant", "content": f"Echo {secret_api_key}"}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10},
                },
            )
        return httpx.Response(
            401,
            json={"error": {"message": f"Invalid auth {bearer_token} or key {secret_api_key}"}},
        )

    cfg = test_settings.model_copy(
        update={
            "openai_compatible_enabled": True,
            "openai_compatible_api_key": secret_api_key,
        }
    )

    formatter = JsonLogFormatter()
    with caplog.at_level(logging.INFO):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_http:
            app = create_app()

            async def _override_db() -> AsyncGenerator[AsyncSession, None]:
                yield db_session

            app.dependency_overrides[get_db] = _override_db
            app.dependency_overrides[get_settings] = lambda: cfg
            app.dependency_overrides[get_provider_registry] = lambda: ProviderRegistry(
                cfg, http_client=mock_http
            )

            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as ac:
                ok_resp = await ac.post(
                    "/api/v1/completions",
                    json={
                        "prompt": f"Test {bearer_token}",
                        "provider": "openai-compatible",
                        "model": "gpt-4o-mini",
                    },
                )
                err_resp = await ac.post(
                    "/api/v1/completions",
                    json={
                        "prompt": f"Fail with {secret_api_key}",
                        "provider": "openai-compatible",
                        "model": "gpt-4o-mini",
                    },
                )

    assert ok_resp.status_code == 200
    assert err_resp.status_code == 401

    # Verify formatted JSON logs contain zero occurrences of raw API keys or Bearer tokens
    formatted_logs = [formatter.format(rec) for rec in caplog.records]
    for line in formatted_logs:
        json.loads(line)
        assert secret_api_key not in line
        assert "tok-sensitiveBearerSecret12345" not in line

    # Verify persisted DB rows also scrubbed the leaked credentials
    req_rows = (await db_session.scalars(select(LLMRequest))).all()
    err_rows = (await db_session.scalars(select(ApplicationError))).all()
    for row in req_rows:
        assert secret_api_key not in (row.prompt or "")
        assert secret_api_key not in (row.response or "")
        assert secret_api_key not in (row.error_message or "")
        assert "tok-sensitiveBearerSecret12345" not in (row.prompt or "")
        assert "tok-sensitiveBearerSecret12345" not in (row.error_message or "")
    for err in err_rows:
        assert secret_api_key not in err.error_message
        assert "tok-sensitiveBearerSecret12345" not in err.error_message


def test_secrets_redaction_covers_all_sensitive_keys_and_patterns() -> None:
    payload = {
        "api_key": "sk-secret999999999999",
        "authorization": "Bearer abc.def.ghi",
        "password": "my-db-password",
        "client_secret": "secret-xyz",
        "access_token": "tok-123",
        "private_key": "-----BEGIN PRIVATE KEY-----",
        "nested": {"refresh_token": "ref-999", "note": "Uses sk-nestedSecret123456"},
        "safe_field": "mock",
    }
    cleaned = sanitize_mapping(payload)
    assert cleaned["api_key"] == "[REDACTED]"
    assert cleaned["authorization"] == "[REDACTED]"
    assert cleaned["password"] == "[REDACTED]"
    assert cleaned["client_secret"] == "[REDACTED]"
    assert cleaned["access_token"] == "[REDACTED]"
    assert cleaned["private_key"] == "[REDACTED]"
    assert cleaned["nested"]["refresh_token"] == "[REDACTED]"
    assert cleaned["nested"]["note"] == "Uses [REDACTED_KEY]"
    assert cleaned["safe_field"] == "mock"
    assert "[REDACTED]" in scrub_secrets("Authorization: Bearer abcdef123456")


async def test_sensitive_configuration_is_masked_across_apis_and_audit_logs(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    secret_val = "sk-sensitiveRuntimeSecretValue123456"

    put_resp = await client.put(
        "/api/v1/admin/config/provider.webhook_token",
        json={
            "value": secret_val,
            "value_type": "string",
            "is_sensitive": True,
            "actor": "sec-officer",
        },
    )
    assert put_resp.status_code == 200
    assert put_resp.json()["value"] == "[REDACTED]"

    list_resp = await client.get("/api/v1/admin/config")
    assert list_resp.status_code == 200
    assert secret_val not in list_resp.text

    audit_resp = await client.get("/api/v1/audit-logs")
    assert audit_resp.status_code == 200
    assert secret_val not in audit_resp.text

    audit_rows = (await db_session.scalars(select(AuditLog))).all()
    assert len(audit_rows) >= 1
    for entry in audit_rows:
        assert secret_val not in json.dumps(entry.new_value)
        assert secret_val not in json.dumps(entry.previous_value)

    # Also verify /ready and /api/v1/providers never leak configured API keys
    ready_resp = await client.get("/ready")
    providers_resp = await client.get("/api/v1/providers")
    assert "api_key" not in ready_resp.text
    assert "api_key" not in providers_resp.text


async def test_optional_api_key_middleware_protects_routes_and_keeps_liveness_public(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx
    from app.core.config import Settings
    import app.main as main_module

    configured = Settings(
        api_auth_enabled=True,
        api_auth_api_key="test-api-key-that-is-long-enough",
    )
    monkeypatch.setattr(main_module, "get_settings", lambda: configured)
    app = main_module.create_app()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        assert (await client.get("/health")).status_code == 200
        assert (await client.get("/metrics")).status_code == 401
        assert (
            await client.get(
                "/metrics",
                headers={"X-API-Key": "incorrect-key"},
            )
        ).status_code == 401
        assert (
            await client.get(
                "/metrics",
                headers={"X-API-Key": configured.api_auth_api_key},
            )
        ).status_code == 200


async def test_enabled_api_auth_without_configured_key_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx
    from app.core.config import Settings
    import app.main as main_module

    monkeypatch.setattr(
        main_module,
        "get_settings",
        lambda: Settings(api_auth_enabled=True, api_auth_api_key=""),
    )
    app = main_module.create_app()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        response = await client.get("/metrics")
    assert response.status_code == 503


async def test_api_key_auth_allows_cors_preflight_and_health_trailing_slash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx
    import app.main as main_module

    configured = Settings(
        api_auth_enabled=True,
        api_auth_api_key="test-api-key-that-is-long-enough",
        cors_origins=["https://frontend.example"],
    )
    monkeypatch.setattr(main_module, "get_settings", lambda: configured)
    app = main_module.create_app()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        follow_redirects=True,
    ) as client:
        preflight = await client.options(
            "/api/v1/completions",
            headers={
                "Origin": "https://frontend.example",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,x-api-key",
            },
        )
        health = await client.get("/health/")

    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "https://frontend.example"
    assert health.status_code == 200


def test_production_settings_require_enabled_api_authentication():
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="API_AUTH_ENABLED"):
        Settings(app_env="production")

    with pytest.raises(ValidationError, match="API_AUTH_API_KEY"):
        Settings(app_env="production", api_auth_enabled=True, api_auth_api_key="")

    configured = Settings(
        app_env="production",
        api_auth_enabled=True,
        api_auth_api_key="production-shared-secret",
    )
    assert configured.api_auth_enabled is True
