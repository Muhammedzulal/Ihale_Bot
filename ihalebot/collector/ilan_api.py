"""ilan.gov.tr ihale ilanlarını toplayan istemci.

İlk prototip sayfadaki linkleri Playwright ile topluyordu; sitenin Angular arayüzünün
kullandığı JSON API'sini doğrudan çağırmak çok daha hızlı ve yapısal veri veriyor:

  * POST /api/api/services/app/Ad/AdsByFilter   -> ilan listesi (sayfa başına en fazla 20)
  * GET  /api/api/services/app/AdDetail/GetAdDetail?id=... -> ilan detayı (HTML içerik, filtreler)

İki çalışma modu vardır:
  * ``requests`` (varsayılan): doğrudan HTTP. Hızlı ve hafif.
  * ``playwright``: gerçek bir Chromium açar ve aynı istekleri sayfanın içinden ``fetch`` ile yapar.
    Site bot korumasını sıkılaştırırsa (403, captcha, TLS parmak izi) bu mod tarayıcı oturumu,
    çerezleri ve başlıklarıyla birebir aynı göründüğü için engellenmez.
"""
from __future__ import annotations

import json
import logging
import random
import time
from typing import Iterator

from .. import config

log = logging.getLogger(__name__)

HEADERS = {
    "accept": "text/plain",
    "accept-language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
    "content-type": "application/json-patch+json",
    "origin": config.ILAN_BASE_URL,
    "referer": f"{config.ILAN_BASE_URL}/ilan/kategori/9/ihale-duyurulari",
    "user-agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"),
    "x-request-origin": "IGT-UI",
    "x-requested-with": "XMLHttpRequest",
}


def _search_payload(page: int, keys: dict | None = None) -> dict:
    k = {"ats": [config.ILAN_AD_TYPE_IHALE], **(keys or {})}
    if page > 1:
        k["currentPage"] = [page]
    return {"keys": k, "skipCount": (page - 1) * config.ILAN_PAGE_SIZE, "maxResultCount": config.ILAN_PAGE_SIZE}


class RequestsBackend:
    def __init__(self, timeout: int = 30, retries: int = 3):
        import requests
        self.s = requests.Session()
        self.s.headers.update(HEADERS)
        self.timeout = timeout
        self.retries = retries
        self.verify = True

    def _call(self, method: str, endpoint: str, **kw) -> dict:
        import requests
        url = config.ILAN_BASE_URL + endpoint
        last = None
        for attempt in range(1, self.retries + 1):
            try:
                r = self.s.request(method, url, timeout=self.timeout, verify=self.verify, **kw)
                if r.status_code in (429, 503):
                    raise requests.HTTPError(f"{r.status_code} sınırlama")
                r.raise_for_status()
                return r.json()
            except requests.exceptions.SSLError as e:
                if config.ALLOW_INSECURE_SSL:
                    log.warning("SSL doğrulaması başarısız (%s); IHALEBOT_ALLOW_INSECURE_SSL=true olduğu için doğrulamasız tekrar deneniyor.", e)
                    import urllib3
                    urllib3.disable_warnings()
                    self.verify = False
                    last = e
                else:
                    raise RuntimeError(
                        f"SSL sertifika doğrulaması başarısız ({e}). "
                        "Geliştirme ortamında geçici olarak IHALEBOT_ALLOW_INSECURE_SSL=true ayarlayabilirsiniz."
                    ) from e
            except Exception as e:  # noqa: BLE001
                last = e
                wait = 2 ** attempt + random.random()
                log.warning("İstek hatası (%s/%s): %s — %.1f sn bekleniyor", attempt, self.retries, e, wait)
                time.sleep(wait)
        raise RuntimeError(f"{endpoint} isteği başarısız: {last}")

    def search(self, page: int, keys: dict | None = None) -> dict:
        return self._call("POST", config.ILAN_SEARCH_ENDPOINT, data=json.dumps(_search_payload(page, keys)))

    def detail(self, ad_id: str) -> dict:
        return self._call("GET", config.ILAN_DETAIL_ENDPOINT, params={"id": ad_id})

    def close(self):
        self.s.close()


class PlaywrightBackend:
    """İstekleri gerçek tarayıcının içinden yapar (anti-bot fallback)."""

    def __init__(self, headless: bool = True):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self.browser = self._pw.chromium.launch(headless=headless,
                                                args=["--disable-blink-features=AutomationControlled"])
        ctx = self.browser.new_context(user_agent=HEADERS["user-agent"], locale="tr-TR")
        self.page = ctx.new_page()
        self.page.goto(f"{config.ILAN_BASE_URL}/ilan/kategori/9/ihale-duyurulari", wait_until="domcontentloaded",
                       timeout=60000)
        self.page.wait_for_timeout(2000)

    def _fetch(self, method: str, path: str, body: dict | None = None) -> dict:
        js = """async ([method, path, body]) => {
            const h = {'content-type':'application/json-patch+json','accept':'text/plain',
                       'x-request-origin':'IGT-UI','x-requested-with':'XMLHttpRequest'};
            const r = await fetch(path, {method, headers:h, body: body ? JSON.stringify(body) : undefined});
            if (!r.ok) throw new Error('HTTP ' + r.status);
            return await r.json();
        }"""
        return self.page.evaluate(js, [method, path, body])

    def search(self, page: int, keys: dict | None = None) -> dict:
        return self._fetch("POST", config.ILAN_SEARCH_ENDPOINT, _search_payload(page, keys))

    def detail(self, ad_id: str) -> dict:
        return self._fetch("GET", f"{config.ILAN_DETAIL_ENDPOINT}?id={ad_id}")

    def close(self):
        self.browser.close()
        self._pw.stop()


def make_backend(mode: str = "requests", headless: bool = True):
    if mode == "playwright":
        return PlaywrightBackend(headless=headless)
    return RequestsBackend()


def iter_ads(backend, max_pages: int = 10, keys: dict | None = None, stop_ids: set[str] | None = None) -> Iterator[dict]:
    """İhale ilanlarını en yeniden eskiye doğru sayfa sayfa döndürür.

    ``stop_ids`` verilirse, bir sayfadaki tüm ilanlar zaten biliniyorsa (artımlı çekim) durur.
    """
    for page in range(1, max_pages + 1):
        data = backend.search(page, keys)
        ads = (data.get("result") or {}).get("ads") or []
        if not ads:
            break
        yield from ads
        if stop_ids is not None and all(str(a.get("id")) in stop_ids for a in ads):
            log.info("Sayfa %s tamamen biliniyor, artımlı çekim durduruldu.", page)
            break
        time.sleep(config.REQUEST_DELAY_SEC)


def fetch_detail(backend, ad_id: str) -> dict:
    data = backend.detail(ad_id)
    if not data.get("success", True):
        raise RuntimeError(f"Detay alınamadı: {ad_id}")
    return data.get("result") or {}
