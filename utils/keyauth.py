import json
import logging
import time

import aiohttp

log = logging.getLogger("keyauth")

_SELLER = "https://keyauth.win/api/seller/"
_CACHE_TTL = 300
_MAX_BODY = 64 * 1024

_cache: dict[str, tuple[dict, float]] = {}
_timeout = aiohttp.ClientTimeout(total=10, connect=5)
_session: aiohttp.ClientSession | None = None

async def _get_session() -> aiohttp.ClientSession:
    global _session
    if _session is None or _session.closed:
        _session = aiohttp.ClientSession(timeout=_timeout)
    return _session

async def close_http() -> None:
    global _session
    if _session is not None and not _session.closed:
        await _session.close()
    _session = None

async def _read_json(resp: aiohttp.ClientResponse) -> dict | None:
    if resp.status != 200:
        log.warning("KeyAuth returned HTTP %d", resp.status)
        return None
    raw = await resp.content.read(_MAX_BODY)
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        log.warning("KeyAuth response is not valid JSON (status=%d)", resp.status)
        return None

async def fetch_app(sellerkey: str) -> dict | None:
    now = time.monotonic()
    if sellerkey in _cache:
        data, ts = _cache[sellerkey]
        if now - ts < _CACHE_TTL:
            return data

    try:
        session = await _get_session()
        async with session.get(
            _SELLER,
            params={"sellerkey": sellerkey, "type": "appdetails"},
        ) as r:
            res = await _read_json(r)

        if not res or not res.get("success"):
            return None

        app = res.get("appdetails")
        if not isinstance(app, dict):
            return None
        app["sellerkey"] = sellerkey
        _cache[sellerkey] = (app, now)
        return app

    except aiohttp.ClientError as e:
        log.warning("fetch_app network error: %s", e)
        return None
    except Exception:
        log.exception("fetch_app unexpected error for sellerkey=%s", sellerkey[:8])
        return None

async def verify(key: str, app: dict) -> tuple[bool, str]:
    try:
        sellerkey = str(app.get("sellerkey", "")).strip()
        if len(sellerkey) != 32:
            return False, "invalid_sellerkey"

        session = await _get_session()
        async with session.get(
            _SELLER,
            params={"type": "verify", "sellerkey": sellerkey, "key": key},
        ) as r:
            result = await _read_json(r)

        if result is None:
            return False, "network_error"

        message = str(result.get("message", ""))[:180]
        return bool(result.get("success", False)), message

    except aiohttp.ClientError as e:
        log.warning("verify network error: %s", e)
        return False, "network_error"
    except Exception:
        log.exception("verify unexpected error key=%s", key[:4])
        return False, "unknown_error"