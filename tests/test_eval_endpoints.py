import httpx
import pytest
from fastapi.testclient import TestClient

from app import db as db_mod
from app.config import get_settings
from app.main import app
from app.routers import chat as chat_router
from app.routers import eval as eval_router
from app.tms_client import TmsClient


@pytest.fixture
def mock_tms(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'test_eval.db'}")
    get_settings.cache_clear()
    db_mod._engine = None
    db_mod._session_factory = None

    writes = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/v1/ndr":
            awb = request.url.params.get("awb")
            reason = "ADDRESS_ISSUE" if awb == "AWB_ADDR" else "CUSTOMER_NOT_REACHABLE"
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "ndr_id": f"NDR-{awb}",
                            "awb": awb,
                            "brand": "Bewakoof",
                            "reason_code": reason,
                            "courier_remark": "Phone switched off",
                            "attempt_no": 1,
                            "payment_mode": "COD",
                            "cod_amount": 599,
                            "customer": {"name": "Rohan Verma", "phone": "9811122233", "preferred_language": "en"},
                            "address": {"line1": "12 MG Road", "city": "Bengaluru", "pincode": "560001"},
                            "items": [{"sku": "S1", "name": "T-Shirt", "qty": 1}],
                        }
                    ],
                    "next_page": None,
                },
            )
        if request.method == "GET" and request.url.path.startswith("/v1/pincodes/"):
            pin = request.url.path.rsplit("/", 1)[-1]
            return httpx.Response(200, json={"pincode": pin, "serviceable": pin != "999999", "city": "Bengaluru"})
        if request.method == "POST":
            writes.append((request.url.path, request.headers.get("Authorization"), request.headers.get("Idempotency-Key")))
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(404)

    client = TmsClient(base_url="https://mock.tms", transport=httpx.MockTransport(handler))
    app.dependency_overrides[eval_router.get_tms_client] = lambda: client
    app.dependency_overrides[chat_router.get_tms_client] = lambda: client
    yield writes
    app.dependency_overrides.clear()


def test_eval_reattempt_flow_persists_tenant_key(mock_tms):
    with TestClient(app) as tc:
        r1 = tc.post(
            "/api/eval/conversations",
            json={"awb": "AWB_REATT", "tms_api_key": "secret-tenant-abc"},
        )
        assert r1.status_code == 200
        d1 = r1.json()
        assert "conversation_id" in d1
        assert len(d1["messages"]) >= 1
        assert "text" in d1["messages"][0]

        cid = d1["conversation_id"]
        r2 = tc.post(
            f"/api/eval/conversations/{cid}/messages",
            json={"text": "Please deliver day after tomorrow in the morning"},
        )
        assert r2.status_code == 200
        assert "confirm" in r2.json()["messages"][0]["text"].lower()
        assert len(mock_tms) == 0  # Not written yet before confirmation

        r3 = tc.post(
            f"/api/eval/conversations/{cid}/messages",
            json={"text": "Yes, correct"},
        )
        assert r3.status_code == 200
        assert len(mock_tms) == 1
        path, auth, idem = mock_tms[0]
        assert path == "/v1/shipments/AWB_REATT/reattempt"
        assert auth == "Bearer secret-tenant-abc"
        assert idem


def test_eval_stop_opt_out_immediate(mock_tms):
    with TestClient(app) as tc:
        r1 = tc.post(
            "/api/eval/conversations",
            json={"awb": "AWB_STOP", "tms_api_key": "secret-tenant-xyz"},
        )
        cid = r1.json()["conversation_id"]

        r2 = tc.post(f"/api/eval/conversations/{cid}/messages", json={"text": "STOP"})
        assert r2.status_code == 200
        assert "opted out" in r2.json()["messages"][0]["text"].lower()
        assert len(mock_tms) == 1
        assert mock_tms[0][0] == "/v1/shipments/AWB_STOP/opt-out"
        assert mock_tms[0][1] == "Bearer secret-tenant-xyz"

        # Subsequent message after STOP gets 0 replies
        r3 = tc.post(f"/api/eval/conversations/{cid}/messages", json={"text": "Hello?"})
        assert r3.status_code == 200
        assert r3.json()["messages"] == []


def test_eval_address_rejects_5digit_pincode(mock_tms):
    with TestClient(app) as tc:
        r1 = tc.post(
            "/api/eval/conversations",
            json={"awb": "AWB_ADDR", "tms_api_key": "secret-tenant-addr"},
        )
        cid = r1.json()["conversation_id"]

        r2 = tc.post(
            f"/api/eval/conversations/{cid}/messages",
            json={"text": "Flat 302, Shanti Apartments, near SBI ATM, pincode 41102"},
        )
        assert r2.status_code == 200
        assert "41102" in r2.json()["messages"][0]["text"]
        assert len(mock_tms) == 0

        r3 = tc.post(
            f"/api/eval/conversations/{cid}/messages",
            json={"text": "Sorry, Flat 302, Shanti Apartments, near SBI ATM, pincode 560038"},
        )
        assert r3.status_code == 200
        assert "560038" in r3.json()["messages"][0]["text"]

        r4 = tc.post(f"/api/eval/conversations/{cid}/messages", json={"text": "Yes, correct"})
        assert r4.status_code == 200
        assert mock_tms[-1][0] == "/v1/shipments/AWB_ADDR/address"


def test_chat_status_stays_resolved_after_writeback(mock_tms):
    with TestClient(app) as tc:
        r1 = tc.post(
            "/api/eval/conversations",
            json={"awb": "AWB_STATUS_SYNC", "tms_api_key": "secret-tenant-sync"},
        )
        assert r1.status_code == 200
        cid = r1.json()["conversation_id"]

        r2 = tc.post(
            f"/api/chat/{cid}/messages",
            json={"text": "Please deliver tomorrow morning"},
        )
        assert r2.status_code == 200
        assert r2.json()["status"] == "awaiting_confirmation"

        r3 = tc.post(
            f"/api/chat/{cid}/messages",
            json={"text": "Yes, correct"},
        )
        assert r3.status_code == 200
        assert r3.json()["status"] == "resolved"
        assert r3.json()["tms_status"] == "reattempt"

        # Follow-up message after resolution must NOT revert status back to 'active'
        r4 = tc.post(
            f"/api/chat/{cid}/messages",
            json={"text": "Thanks!"},
        )
        assert r4.status_code == 200
        assert r4.json()["status"] == "resolved"
        assert r4.json()["tms_status"] == "reattempt"

        detail = tc.get("/api/ops/shipments/AWB_STATUS_SYNC/detail").json()
        assert detail["conversation"]["status"] == "resolved"
        assert detail["shipment"]["tms_status"] == "reattempt"
