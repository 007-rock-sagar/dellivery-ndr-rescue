import asyncio
import hashlib
import json
import random
import time
from collections import deque
from pathlib import Path
from typing import Any
import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import ROOT_DIR, get_settings
from app.models import TmsWriteIntent
from app.pii_masker import hash_key


class TmsError(Exception):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class SlidingWindowRateLimiter:
    """Strictly caps requests per key below 30 req/min (default 25 req/min)."""

    def __init__(self, max_requests: int = 25, window_seconds: float = 60.0):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def acquire(self, key_hash: str) -> None:
        lock = self._locks.setdefault(key_hash, asyncio.Lock())
        async with lock:
            bucket = self._buckets.setdefault(key_hash, deque())
            while True:
                now = time.monotonic()
                while bucket and (now - bucket[0]) >= self.window_seconds:
                    bucket.popleft()
                if len(bucket) < self.max_requests:
                    bucket.append(now)
                    return
                wait_for = self.window_seconds - (now - bucket[0]) + 0.05
                await asyncio.sleep(max(wait_for, 0.05))


def _load_local_ndr_seed() -> dict[str, dict[str, Any]]:
    path = ROOT_DIR / "pilot_pack" / "ndr_events.jsonl"
    seed: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return seed
    with open(path, "r", encoding="utf-8") as f:
        for idx, line in enumerate(f):
            if not line.strip():
                continue
            row = json.loads(line)
            seed[row["awb"]] = row
            if idx >= 199:  # Keep fast in-memory seed of first 200 for local fallback
                break
    return seed


class TmsClient:
    """
    Resilient async client for Dellivery TMS Sandbox:
    - Rate limited < 30 req/min per tenant key
    - Paginates GET /v1/ndr
    - Exponential backoff + jitter on 429 / 5xx / timeouts
    - Lost-response idempotency via TmsWriteIntent + GET /v1/shipments/{awb} reconciliation
    - Local fallback mode when no tms_api_key is provided
    """

    def __init__(
        self,
        base_url: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        max_retries: int = 4,
        base_backoff: float = 0.25,
        max_requests_per_min: int = 25,
    ):
        settings = get_settings()
        self.base_url = (base_url or settings.tms_base_url).rstrip("/")
        self.transport = transport
        self.max_retries = max_retries
        self.base_backoff = base_backoff
        self.limiter = SlidingWindowRateLimiter(
            max_requests=max_requests_per_min, window_seconds=60.0
        )
        self._local_seed: dict[str, dict[str, Any]] | None = None

    def _get_local_seed(self) -> dict[str, dict[str, Any]]:
        if self._local_seed is None:
            self._local_seed = _load_local_ndr_seed()
        return self._local_seed

    @staticmethod
    def build_idempotency_key(
        tms_api_key_hash: str, awb: str, endpoint: str, payload: dict[str, Any]
    ) -> str:
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        raw = f"{tms_api_key_hash}|{awb}|{endpoint}|{canonical}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _client(self) -> httpx.AsyncClient:
        kwargs: dict[str, Any] = {"base_url": self.base_url, "timeout": 12.0}
        if self.transport is not None:
            kwargs["transport"] = self.transport
        return httpx.AsyncClient(**kwargs)

    async def _request_with_retry(
        self,
        method: str,
        path: str,
        tms_api_key: str,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        khash = hash_key(tms_api_key)
        headers = {
            "Authorization": f"Bearer {tms_api_key}",
            "Content-Type": "application/json",
        }
        if extra_headers:
            headers.update(extra_headers)

        last_err: Exception | None = None
        async with self._client() as client:
            for attempt in range(self.max_retries + 1):
                await self.limiter.acquire(khash)
                try:
                    resp = await client.request(
                        method, path, params=params, json=json_body, headers=headers
                    )
                    if resp.status_code == 429:
                        retry_after = float(resp.headers.get("Retry-After", "1.0"))
                        if attempt < self.max_retries:
                            await asyncio.sleep(retry_after + random.uniform(0.05, 0.25))
                            continue
                        raise TmsError("TMS rate limit exceeded (429)", 429)
                    if resp.status_code >= 500:
                        if attempt < self.max_retries:
                            delay = self.base_backoff * (2**attempt) + random.uniform(0.02, 0.15)
                            await asyncio.sleep(delay)
                            continue
                        raise TmsError(f"TMS server error ({resp.status_code})", resp.status_code)
                    if resp.status_code >= 400:
                        raise TmsError(
                            f"TMS client error ({resp.status_code}): {resp.text[:300]}",
                            resp.status_code,
                        )
                    return resp.json() if resp.content else {}
                except (httpx.TimeoutException, httpx.NetworkError) as exc:
                    last_err = exc
                    if attempt < self.max_retries:
                        delay = self.base_backoff * (2**attempt) + random.uniform(0.02, 0.15)
                        await asyncio.sleep(delay)
                        continue
                    raise TmsError(f"TMS network/timeout error: {exc}") from exc
        raise TmsError(f"TMS request failed: {last_err}")

    async def get_ndr_by_awb(self, awb: str, tms_api_key: str = "") -> dict[str, Any]:
        if not tms_api_key:
            seed = self._get_local_seed()
            if awb in seed:
                return seed[awb]
            raise TmsError(f"AWB {awb} not found in local seed", 404)

        data = await self._request_with_retry(
            "GET", "/v1/ndr", tms_api_key, params={"awb": awb}
        )
        # Defensive parsing across possible wrapper keys
        if isinstance(data, dict):
            if "awb" in data:
                return data
            for key in ("items", "data", "ndrs", "events", "results"):
                items = data.get(key)
                if isinstance(items, list) and items:
                    return items[0]
        if isinstance(data, list) and data:
            return data[0]
        # Fallback to /v1/shipments/{awb}
        return await self.get_shipment(awb, tms_api_key)

    async def list_ndrs(
        self, tms_api_key: str = "", status: str = "open", max_pages: int = 10
    ) -> list[dict[str, Any]]:
        if not tms_api_key:
            return list(self._get_local_seed().values())[:50]

        all_items: list[dict[str, Any]] = []
        page: int | None = 1
        pages_fetched = 0
        while page is not None and pages_fetched < max_pages:
            data = await self._request_with_retry(
                "GET",
                "/v1/ndr",
                tms_api_key,
                params={"status": status, "page": page, "per_page": 50},
            )
            pages_fetched += 1
            items = []
            next_page = None
            if isinstance(data, dict):
                for key in ("items", "data", "ndrs", "events", "results"):
                    if isinstance(data.get(key), list):
                        items = data[key]
                        break
                next_page = data.get("next_page")
            elif isinstance(data, list):
                items = data
            all_items.extend(items)
            page = next_page if next_page is not None else None
        return all_items

    async def get_shipment(self, awb: str, tms_api_key: str = "") -> dict[str, Any]:
        if not tms_api_key:
            seed = self._get_local_seed()
            if awb in seed:
                return seed[awb]
            return {"awb": awb, "status": "open", "timeline": []}
        return await self._request_with_retry("GET", f"/v1/shipments/{awb}", tms_api_key)

    async def check_pincode(self, pincode: str, tms_api_key: str = "") -> dict[str, Any]:
        if not tms_api_key:
            return {"pincode": pincode, "serviceable": True}
        return await self._request_with_retry("GET", f"/v1/pincodes/{pincode}", tms_api_key)

    @staticmethod
    def _matches_applied_state(
        shipment: dict[str, Any], endpoint: str, payload: dict[str, Any]
    ) -> bool:
        """Checks GET /v1/shipments/{awb} response to see if a dropped write already landed."""
        if not isinstance(shipment, dict):
            return False
        status = str(shipment.get("status", "")).lower()
        timeline = shipment.get("timeline") or shipment.get("events") or []
        tl_str = json.dumps(timeline, default=str).lower()

        if endpoint.endswith("/reattempt"):
            date = str(payload.get("date", "")).lower()
            slot = str(payload.get("slot", "")).lower()
            reatt = shipment.get("next_attempt") or shipment.get("reattempt") or {}
            if isinstance(reatt, dict) and reatt.get("date") == payload.get("date") and reatt.get("slot") == payload.get("slot"):
                return True
            return (date in tl_str and slot in tl_str) or "reattempt" in status or "rescheduled" in status

        if endpoint.endswith("/address"):
            addr = shipment.get("address") or {}
            if isinstance(addr, dict) and addr.get("pincode") == payload.get("pincode") and addr.get("line1") == payload.get("line1"):
                return True
            return str(payload.get("pincode", "")) in tl_str and "address" in tl_str

        if endpoint.endswith("/payment-mode"):
            pm = str(shipment.get("payment_mode", "")).lower()
            return pm == "prepaid" or "prepaid" in tl_str

        if endpoint.endswith("/rto"):
            return "rto" in status or "rto" in tl_str

        if endpoint.endswith("/opt-out"):
            return bool(shipment.get("opted_out")) or "opt_out" in tl_str or "opt-out" in tl_str or "opted_out" in status

        return False

    async def write_with_idempotency(
        self,
        db: AsyncSession,
        awb: str,
        endpoint: str,
        payload: dict[str, Any],
        tms_api_key: str = "",
    ) -> tuple[dict[str, Any], bool]:
        """
        Executes a TMS write with write-ahead intent logging, Idempotency-Key header,
        and live GET /v1/shipments/{awb} reconciliation on dropped responses.
        Returns (response_dict, reconciled_from_live_state: bool).
        """
        khash = hash_key(tms_api_key)
        idem_key = self.build_idempotency_key(khash, awb, endpoint, payload)

        intent = await db.get(TmsWriteIntent, idem_key)
        if intent and intent.status == "succeeded":
            return json.loads(intent.response_json or "{}"), False

        if not intent:
            intent = TmsWriteIntent(
                idempotency_key=idem_key,
                awb=awb,
                tms_api_key_hash=khash,
                endpoint=endpoint,
                payload_json=json.dumps(payload, sort_keys=True),
                status="pending",
                attempts=0,
            )
            db.add(intent)
            await db.flush()

        # Local fallback mode if no TMS API key is configured
        if not tms_api_key:
            intent.attempts += 1
            intent.status = "succeeded"
            mock_resp = {"ok": True, "mode": "local_fallback", "awb": awb, "endpoint": endpoint}
            intent.response_json = json.dumps(mock_resp)
            await db.flush()
            return mock_resp, False

        khash = hash_key(tms_api_key)
        headers = {
            "Authorization": f"Bearer {tms_api_key}",
            "Content-Type": "application/json",
            "Idempotency-Key": idem_key,
        }

        async with self._client() as client:
            for attempt in range(self.max_retries + 1):
                intent.attempts += 1
                # Before retrying after an earlier dropped response / 5xx, reconcile live state
                if attempt > 0:
                    try:
                        live = await self.get_shipment(awb, tms_api_key)
                        if self._matches_applied_state(live, endpoint, payload):
                            intent.status = "succeeded"
                            reconciled_resp = {
                                "ok": True,
                                "reconciled": True,
                                "awb": awb,
                                "shipment_status": live.get("status"),
                            }
                            intent.response_json = json.dumps(reconciled_resp)
                            await db.flush()
                            return reconciled_resp, True
                    except TmsError:
                        pass

                await self.limiter.acquire(khash)
                try:
                    resp = await client.post(endpoint, json=payload, headers=headers)
                    if resp.status_code == 429:
                        retry_after = float(resp.headers.get("Retry-After", "1.0"))
                        if attempt < self.max_retries:
                            await asyncio.sleep(retry_after + random.uniform(0.05, 0.2))
                            continue
                        raise TmsError("TMS write rate limited (429)", 429)
                    if resp.status_code >= 500:
                        if attempt < self.max_retries:
                            await asyncio.sleep(self.base_backoff * (2**attempt))
                            continue
                        raise TmsError(f"TMS write server error ({resp.status_code})", resp.status_code)
                    if resp.status_code >= 400:
                        intent.status = "failed_permanent"
                        await db.flush()
                        raise TmsError(
                            f"TMS write rejected ({resp.status_code}): {resp.text[:300]}",
                            resp.status_code,
                        )
                    data = resp.json() if resp.content else {"ok": True}
                    intent.status = "succeeded"
                    intent.response_json = json.dumps(data)
                    await db.flush()
                    return data, False
                except (httpx.TimeoutException, httpx.NetworkError) as exc:
                    if attempt < self.max_retries:
                        await asyncio.sleep(self.base_backoff * (2**attempt))
                        continue
                    # Final check on live state before failing
                    try:
                        live = await self.get_shipment(awb, tms_api_key)
                        if self._matches_applied_state(live, endpoint, payload):
                            intent.status = "succeeded"
                            reconciled_resp = {"ok": True, "reconciled": True, "awb": awb}
                            intent.response_json = json.dumps(reconciled_resp)
                            await db.flush()
                            return reconciled_resp, True
                    except TmsError:
                        pass
                    raise TmsError(f"TMS write network/timeout failure: {exc}") from exc

        raise TmsError("TMS write failed after retries")
