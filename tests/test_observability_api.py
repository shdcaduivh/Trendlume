from datetime import UTC, datetime

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.prompt_observation import PromptCallObservationModel


@pytest.mark.asyncio
async def test_model_call_log_api_returns_safe_persisted_metadata(client, test_session: AsyncSession):
    test_session.add(PromptCallObservationModel(
        id="obs-log-api-1",
        prompt_id="drama.episode",
        prompt_version="1",
        template_hash="a" * 64,
        provider="test-llm",
        model="test-model",
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
        latency_ms=42,
        status="failure",
        failure_category="provider",
        mode="structured",
        native_json_schema=True,
        repair_count=1,
        fallback_count=0,
        input_sha256="b" * 64,
        input_chars=120,
        output_sha256=None,
        output_chars=None,
        token_usage={"total_tokens": 12},
        error_summary="request failed; api_key=[REDACTED]",
    ))
    await test_session.commit()

    response = await client.get("/api/v1/observability/model-calls?status=failure")

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["total"] == 1
    row = payload["items"][0]
    assert row["prompt_id"] == "drama.episode"
    assert row["error_summary"] == "request failed; api_key=[REDACTED]"
    assert "prompt" not in row and "response" not in row


@pytest.mark.asyncio
async def test_workflow_step_log_api_accepts_empty_result(client):
    response = await client.get("/api/v1/observability/workflow-steps?status=failed")

    assert response.status_code == 200
    assert response.json()["data"]["items"] == []
