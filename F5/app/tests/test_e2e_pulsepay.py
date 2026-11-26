import time
import httpx
import pytest
import respx
from decimal import Decimal

from app.main import app
from app.core.rate_limiter import rate_limiter
from app.core.security import create_access_token
from app.services.broker import broker
from app.services.store import store
from app.services.webhook_dispatcher import sign_webhook_payload
from app.services.worker import CLEARING_BANK_URL, clearing_breaker, process_transfer_settlement


@pytest.fixture(autouse=True)
def reset_state(monkeypatch):
    rate_limiter.reset()
    store.transfers.clear()
    store.idempotency_records.clear()
    store.webhooks.clear()

    clearing_breaker._state = "CLOSED"
    clearing_breaker._failure_count = 0
    clearing_breaker._success_count = 0
    clearing_breaker._last_failure_time = None

    acc_1 = store.accounts["acc_1"]
    acc_2 = store.accounts["acc_2"]
    acc_1["available_balance"] = Decimal("500000.00")
    acc_1["reserved_balance"] = Decimal("0.00")
    acc_2["available_balance"] = Decimal("100000.00")
    acc_2["reserved_balance"] = Decimal("0.00")

    async def _inline_publish(transfer_id: str) -> None:
        await process_transfer_settlement(transfer_id)

    monkeypatch.setattr(broker, "publish_transfer_event", _inline_publish)


@pytest.mark.asyncio
async def test_e2e_transfer_lifecycle_and_webhook_hmac():
    token = create_access_token("user_101", "USER")
    headers = {"Authorization": f"Bearer {token}", "Idempotency-Key": "e2e-001"}

    store.webhooks["wh_test_1"] = {
        "id": "wh_test_1",
        "owner_id": "user_101",
        "url": "https://merchant.example/hook",
        "secret": "whsec_test_secret_123",
        "events": ["transfer.completed", "transfer.failed"],
    }

    with respx.mock:
        respx.post(CLEARING_BANK_URL).mock(return_value=httpx.Response(200, json={"status": "settled"}))
        webhook_route = respx.post("https://merchant.example/hook").mock(return_value=httpx.Response(200, json={"ok": True}))

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/v1/transfers",
                headers=headers,
                json={
                    "source_account_id": "acc_1",
                    "target_account_id": "acc_2",
                    "amount": "10000.00",
                    "currency": "HUF",
                    "reference": "E2E teszt",
                },
            )

        assert response.status_code == 202
        transfer_id = response.json()["id"]
        assert store.transfers[transfer_id]["status"] == "COMPLETED"
        assert store.accounts["acc_1"]["available_balance"] == Decimal("490000.00")
        assert store.accounts["acc_1"]["reserved_balance"] == Decimal("0.00")
        assert store.accounts["acc_2"]["available_balance"] == Decimal("110000.00")

        assert webhook_route.called is True
        sent_req = webhook_route.calls.last.request
        sent_ts = sent_req.headers["X-PulsePay-Timestamp"]
        sent_raw_body = sent_req.content.decode("utf-8")
        assert sent_req.headers["X-PulsePay-Signature"] == sign_webhook_payload("whsec_test_secret_123", sent_ts, sent_raw_body)


@pytest.mark.asyncio
async def test_idempotency_replay_and_conflict():
    token = create_access_token("user_101", "USER")
    headers = {"Authorization": f"Bearer {token}", "Idempotency-Key": "idem-e2e-01"}
    payload = {
        "source_account_id": "acc_1",
        "target_account_id": "acc_2",
        "amount": "25000.00",
        "currency": "HUF",
    }

    with respx.mock:
        respx.post(CLEARING_BANK_URL).mock(return_value=httpx.Response(200, json={"status": "settled"}))

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            first = await client.post("/api/v1/transfers", headers=headers, json=payload)
            replay = await client.post("/api/v1/transfers", headers=headers, json=payload)
            conflict = await client.post(
                "/api/v1/transfers",
                headers=headers,
                json={**payload, "amount": "99000.00"},
            )

    assert first.status_code == 202
    assert replay.status_code == 202
    assert replay.headers.get("X-Idempotent-Replay") == "true"
    assert store.accounts["acc_1"]["available_balance"] == Decimal("475000.00")
    assert conflict.status_code == 409


@pytest.mark.asyncio
async def test_circuit_breaker_transitions_with_respx_timeouts():
    token = create_access_token("user_101", "USER")

    with respx.mock:
        clearing_route = respx.post(CLEARING_BANK_URL).mock(side_effect=httpx.ReadTimeout("Upstream bank timeout"))

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            # CALL 1-3: timeout -> after 3 errors switches to OPEN status
            for i in range(1, 4):
                resp = await client.post(
                    "/api/v1/transfers",
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Idempotency-Key": f"cb-fail-{i}",
                    },
                    json={
                        "source_account_id": "acc_1",
                        "target_account_id": "acc_2",
                        "amount": "5000.00",
                        "currency": "HUF",
                    },
                )
                assert resp.status_code == 202
                assert store.transfers[resp.json()["id"]]["status"] == "FAILED"

            assert clearing_breaker.current_state == "OPEN"
            assert clearing_route.call_count == 3

            # CALL 4: In OPEN status instantly declines, does not even reach external bank
            fast_fail = await client.post(
                "/api/v1/transfers",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Idempotency-Key": "cb-fail-4",
                },
                json={
                    "source_account_id": "acc_1",
                    "target_account_id": "acc_2",
                    "amount": "5000.00",
                    "currency": "HUF",
                },
            )
            assert fast_fail.status_code == 202
            assert store.transfers[fast_fail.json()["id"]]["status"] == "FAILED"
            assert clearing_route.call_count == 3
            assert store.accounts["acc_1"]["available_balance"] == Decimal("500000.00")

            # Recovery timeout simulation -> HALF_OPEN -> succesful call -> CLOSED
            clearing_breaker._last_failure_time = time.monotonic() - 20.0
            assert clearing_breaker.current_state == "HALF_OPEN"

            clearing_route.mock(
                return_value=httpx.Response(200, json={"status": "settled"})
            )
            recovered = await client.post(
                "/api/v1/transfers",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Idempotency-Key": "cb-recover-1",
                },
                json={
                    "source_account_id": "acc_1",
                    "target_account_id": "acc_2",
                    "amount": "5000.00",
                    "currency": "HUF",
                },
            )
            assert recovered.status_code == 202
            assert store.transfers[recovered.json()["id"]]["status"] == "COMPLETED"
            assert clearing_breaker.current_state == "CLOSED"


@pytest.mark.asyncio
async def test_rate_limiter_returns_429_and_retry_after():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for _ in range(rate_limiter.anon_limit):
            ok_resp = await client.get("/api/v1/accounts/rates")
            assert ok_resp.status_code == 200

        blocked_resp = await client.get("/api/v1/accounts/rates")
        assert blocked_resp.status_code == 429
        assert "Retry-After" in blocked_resp.headers
        assert blocked_resp.json()["title"] == "Too Many Requests"