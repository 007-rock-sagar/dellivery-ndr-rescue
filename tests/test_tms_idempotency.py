import json
import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import Base, TmsWriteIntent
from app.tms_client import TmsClient


@pytest.mark.asyncio
async def test_tms_lost_response_reconciliation_prevents_double_write():
    """
    Simulates a TMS server where:
    1. First POST /reattempt succeeds server-side, but drops the HTTP response (ReadTimeout).
    2. Before retrying, TmsClient queries GET /v1/shipments/{awb}.
    3. Seeing the reattempt already applied, TmsClient reconciles without sending a 2nd POST!
    """
    post_calls = 0
    get_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal post_calls, get_calls
        if request.method == "POST" and request.url.path == "/v1/shipments/AWB123/reattempt":
            post_calls += 1
            if post_calls == 1:
                raise httpx.ReadTimeout("Simulated dropped response after write")
            return httpx.Response(200, json={"ok": True})
        if request.method == "GET" and request.url.path == "/v1/shipments/AWB123":
            get_calls += 1
            return httpx.Response(
                200,
                json={
                    "awb": "AWB123",
                    "status": "reattempt_scheduled",
                    "reattempt": {"date": "2026-12-28", "slot": "morning"},
                },
            )
        return httpx.Response(404, json={"error": "not found"})

    transport = httpx.MockTransport(handler)
    client = TmsClient(base_url="https://mock.tms", transport=transport, base_backoff=0.01)

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with Session() as db:
        resp, reconciled = await client.write_with_idempotency(
            db,
            "AWB123",
            "/v1/shipments/AWB123/reattempt",
            {"date": "2026-12-28", "slot": "morning", "note": "test"},
            tms_api_key="tenant-key-1",
        )
        await db.commit()

        assert reconciled is True
        assert resp["ok"] is True
        assert post_calls == 1  # Never double-posted!
        assert get_calls == 1

        # Second call with same payload hits local TmsWriteIntent cache (0 more HTTP calls)
        resp2, reconciled2 = await client.write_with_idempotency(
            db,
            "AWB123",
            "/v1/shipments/AWB123/reattempt",
            {"date": "2026-12-28", "slot": "morning", "note": "test"},
            tms_api_key="tenant-key-1",
        )
        assert post_calls == 1
        assert reconciled2 is False

    await engine.dispose()


@pytest.mark.asyncio
async def test_tms_retries_429_and_500_and_paginates():
    ndr_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal ndr_calls
        if request.url.path == "/v1/ndr":
            ndr_calls += 1
            if ndr_calls == 1:
                return httpx.Response(429, headers={"Retry-After": "0.01"}, json={"error": "rate"})
            if ndr_calls == 2:
                return httpx.Response(500, json={"error": "flaky"})
            page = request.url.params.get("page")
            if page == "1":
                return httpx.Response(200, json={"items": [{"awb": "A1"}], "next_page": 2})
            return httpx.Response(200, json={"items": [{"awb": "A2"}], "next_page": None})
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    client = TmsClient(base_url="https://mock.tms", transport=transport, base_backoff=0.01)
    items = await client.list_ndrs(tms_api_key="tenant-key-2")
    assert [i["awb"] for i in items] == ["A1", "A2"]
    assert ndr_calls == 4


def test_idempotency_key_isolates_tenants():
    k1 = TmsClient.build_idempotency_key("hashA", "AWB1", "/v1/shipments/AWB1/rto", {"reason": "x"})
    k2 = TmsClient.build_idempotency_key("hashB", "AWB1", "/v1/shipments/AWB1/rto", {"reason": "x"})
    assert k1 != k2
