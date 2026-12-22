"""Cliente da API do Clash Royale com limite de requisições e novas tentativas."""
import logging
import threading
import time
from urllib.parse import quote

import requests

log = logging.getLogger(__name__)
BASE_URL = "https://api.clashroyale.com/v1"


class RateLimiter:
    """Token bucket simples: no máximo `rate` requisições por segundo."""

    def __init__(self, rate: float):
        self.interval = 1.0 / rate
        self.next_at = time.monotonic()
        self.lock = threading.Lock()

    def wait(self):
        with self.lock:
            now = time.monotonic()
            if now < self.next_at:
                time.sleep(self.next_at - now)
            self.next_at = max(now, self.next_at) + self.interval


class ClashApi:
    def __init__(self, token: str, rate_per_sec: float = 5.0, max_retries: int = 4):
        self.session = requests.Session()
        self.session.headers["Authorization"] = f"Bearer {token.strip()}"
        self.limiter = RateLimiter(rate_per_sec)
        self.max_retries = max_retries

    def _get(self, path: str, params: dict | None = None) -> dict | None:
        for attempt in range(self.max_retries + 1):
            self.limiter.wait()
            resp = self.session.get(f"{BASE_URL}{path}", params=params, timeout=15)
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code == 404:
                return None
            if resp.status_code in (403,):
                # Token inválido ou IP diferente do cadastrado: não adianta tentar de novo
                raise RuntimeError(f"403 em {path}: {resp.text[:200]}")
            # 429 (limite) e 5xx: espera crescente e tenta de novo
            wait = min(60, 2 ** attempt)
            log.warning("HTTP %s em %s, nova tentativa em %ss", resp.status_code, path, wait)
            time.sleep(wait)
        log.error("Desisti de %s após %s tentativas", path, self.max_retries + 1)
        return None

    def _paged(self, path: str, limit: int, max_items: int) -> list[dict]:
        items, after = [], None
        while len(items) < max_items:
            params = {"limit": min(limit, max_items - len(items))}
            if after:
                params["after"] = after
            data = self._get(path, params)
            if not data:
                break
            items.extend(data.get("items", []))
            after = data.get("paging", {}).get("cursors", {}).get("after")
            if not after:
                break
        return items

    def cards(self) -> list[dict]:
        return (self._get("/cards") or {}).get("items", [])

    def top_players(self, location: str, max_items: int) -> tuple[list[dict], str]:
        """Tenta o ranking do Path of Legends; se vier vazio (entre temporadas), usa troféus."""
        pol = self._paged(f"/locations/{location}/pathoflegend/players", 200, max_items)
        if pol:
            return pol, "pathoflegend"
        return self._paged(f"/locations/{location}/rankings/players", 200, max_items), "trophies"

    def battlelog(self, tag: str) -> list[dict]:
        return self._get(f"/players/{quote(tag)}/battlelog") or []
