"""İhaleGlobal Açık Veri API istemcisi (PostgREST, CC BY 4.0).

Türkiye kamu alımlarının (EKAP) gerçek agrega piyasa göstergelerine erişim sağlar:
- Yıl / il / sektör / usul bazında ortalama tenzilat (kırım) oranı ve tek teklif oranı
- Doğrudan temin işlem hacimleri ve medyan/ortalama bedeller
- İl × sektör toplam sözleşme bedeli ve yerli firma payı
- İl / sektör bazında en büyük 10 alıcı kurum ve yüklenici firma

Not: İhaleGlobal API yalnızca toplulaştırılmış (agrega) EKAP istatistikleri döndürür;
bireysel aktif ihale ilanları ilan.gov.tr üzerinden toplanmaya devam eder (hibrit mimari).
Kaynak ve lisans: İhaleGlobal Araştırma Enstitüsü (CC BY 4.0) — https://ihaleglobal.com/veri-api
"""
from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from typing import Any

import requests

from .. import config
from ..analysis.text import tr_upper

log = logging.getLogger(__name__)

ATTRIBUTION = "Kaynak: İhaleGlobal Araştırma Enstitüsü Açık Veri API (CC BY 4.0) — https://ihaleglobal.com/veri-api"


class IhaleGlobalError(RuntimeError):
    """İhaleGlobal API erişim hatası."""


class IhaleGlobalClient:
    """Önbellekli, çevrimdışı disk yedeğine sahip İhaleGlobal Açık Veri API istemcisi."""

    def __init__(
        self,
        base_url: str | None = None,
        anon_key: str | None = None,
        api_key: str | None = None,
        ttl_sec: int = 900,
        cache_file: Path | None = None,
    ):
        self.base_url = (base_url or config.IHALEGLOBAL_BASE_URL).rstrip("/")
        self.anon_key = anon_key if anon_key is not None else config.IHALEGLOBAL_ANON_KEY
        self.api_key = api_key if api_key is not None else config.IHALEGLOBAL_API_KEY
        self.ttl_sec = ttl_sec
        self.cache_file = cache_file or (config.DATA_DIR / "ihaleglobal_cache.json")
        self._lock = threading.Lock()
        self._mem_cache: dict[str, tuple[float, Any]] = {}
        self._session = requests.Session()

    def _headers(self) -> dict[str, str]:
        h = {"apikey": self.anon_key, "Accept": "application/json", "User-Agent": "IhaleBot/2.0 (Academic)"}
        if self.api_key:
            h["X-Api-Key"] = self.api_key
        return h

    def _cache_key(self, endpoint: str, params: dict[str, Any] | None) -> str:
        items = sorted((str(k), str(v)) for k, v in (params or {}).items())
        return f"{endpoint}?{'&'.join(f'{k}={v}' for k, v in items)}"

    def _load_disk_cache(self) -> dict[str, Any]:
        if not self.cache_file.exists():
            return {}
        try:
            return json.loads(self.cache_file.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {}

    def _save_disk_entry(self, key: str, value: Any) -> None:
        try:
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            data = self._load_disk_cache()
            data[key] = {"ts": time.time(), "data": value}
            # Boyutu makul tut
            if len(data) > 120:
                oldest = sorted(data.items(), key=lambda kv: kv[1].get("ts", 0))[:-100]
                for k, _ in oldest:
                    data.pop(k, None)
            self.cache_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        except Exception as e:  # noqa: BLE001
            log.debug("İhaleGlobal disk önbelleği yazılamadı: %s", e)

    def clear_cache(self) -> None:
        with self._lock:
            self._mem_cache.clear()

    def query(self, endpoint: str, params: dict[str, Any] | None = None, timeout: int = 12) -> list[dict]:
        """PostgREST uç noktasını sorgular; bellek TTL ve çevrimdışı disk önbelleği kullanır."""
        key = self._cache_key(endpoint, params)
        now = time.time()
        with self._lock:
            cached = self._mem_cache.get(key)
            if cached and (now - cached[0]) < self.ttl_sec:
                return cached[1]

        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        try:
            r = self._session.get(url, headers=self._headers(), params=params or {}, timeout=timeout)
            r.raise_for_status()
            payload = r.json()
            if not isinstance(payload, list):
                payload = [payload] if isinstance(payload, dict) else []
            with self._lock:
                self._mem_cache[key] = (now, payload)
            self._save_disk_entry(key, payload)
            return payload
        except Exception as e:  # noqa: BLE001
            disk = self._load_disk_cache().get(key)
            if disk and isinstance(disk.get("data"), list):
                log.warning("İhaleGlobal erişilemedi (%s); önbellekteki veri kullanılıyor.", e)
                with self._lock:
                    self._mem_cache[key] = (now, disk["data"])
                return disk["data"]
            raise IhaleGlobalError(f"İhaleGlobal API sorgusu başarısız ({endpoint}): {e}") from e

    # ------------------------------------------------------------------ Temel uç noktalar

    def get_version(self) -> dict:
        rows = self.query("veri_surum", {"limit": 1})
        return rows[0] if rows else {}

    def get_competition(
        self,
        boyut: str = "genel",
        yil: int | None = None,
        deger: str | None = None,
        order: str = "ihale_sayisi.desc",
        limit: int = 100,
    ) -> list[dict]:
        params: dict[str, Any] = {"boyut": f"eq.{boyut}", "order": order, "limit": limit}
        if yil is not None:
            params["yil"] = f"eq.{yil}"
        else:
            params["yil"] = "gt.0"
        if deger:
            params["deger"] = f"eq.{tr_upper(deger) if boyut == 'il' else deger}"
        return self.query("veri_rekabet_endeksi", params)

    def get_direct_procurement(
        self,
        boyut: str = "genel",
        yil: int | None = None,
        order: str = "yil.asc",
        limit: int = 100,
    ) -> list[dict]:
        params: dict[str, Any] = {"boyut": f"eq.{boyut}", "order": order, "limit": limit}
        params["yil"] = f"eq.{yil}" if yil is not None else "gt.0"
        return self.query("veri_dt_endeksi", params)

    def get_province_sectors(self, il: str, limit: int = 15) -> list[dict]:
        return self.query("veri_il_sektor", {"il": f"eq.{tr_upper(il)}", "order": "toplam_bedel.desc", "limit": limit})

    def get_province_localization(self, il: str, limit: int = 15) -> list[dict]:
        return self.query("veri_il_yerlilik", {"il": f"eq.{tr_upper(il)}", "order": "toplam_bedel.desc", "limit": limit})

    def get_province_top_buyers(self, il: str, limit: int = 10) -> list[dict]:
        return self.query("veri_il_top_kurum", {"il": f"eq.{tr_upper(il)}", "order": "sira.asc", "limit": limit})

    def get_province_top_contractors(self, il: str, limit: int = 10) -> list[dict]:
        return self.query("veri_il_top_firma", {"il": f"eq.{tr_upper(il)}", "order": "sira.asc", "limit": limit})

    # ------------------------------------------------------------------ Birleşik piyasa istihbaratı

    def get_overview(self, yil: int | None = None) -> dict[str, Any]:
        """Türkiye geneli EKAP tenzilat (kırım), rekabet, sektör ve doğrudan temin özeti."""
        surum = self.get_version()
        yillik = self.get_competition(boyut="genel", order="yil.asc", limit=20)
        available_years = sorted({int(r["yil"]) for r in yillik if r.get("yil")})
        aktif_yil = yil if (yil in available_years) else (available_years[-1] if available_years else 2025)

        sektorler = self.get_competition(boyut="sektor", yil=aktif_yil, order="ihale_sayisi.desc", limit=30)
        iller = self.get_competition(boyut="il", yil=aktif_yil, order="ihale_sayisi.desc", limit=85)
        usuller = self.get_competition(boyut="usul", yil=aktif_yil, order="ihale_sayisi.desc", limit=20)
        dt_yillik = self.get_direct_procurement(boyut="genel", order="yil.asc", limit=20)

        son_genel = next((r for r in yillik if r.get("yil") == aktif_yil), yillik[-1] if yillik else {})
        son_dt = next((r for r in dt_yillik if r.get("yil") == aktif_yil), dt_yillik[-1] if dt_yillik else {})

        return {
            "kaynak": "İhaleGlobal Açık Veri API",
            "lisans": "CC BY 4.0",
            "atif": ATTRIBUTION,
            "surum": surum.get("surum"),
            "guncelleme": surum.get("guncelleme"),
            "aktif_yil": aktif_yil,
            "yillar": available_years,
            "son_genel": son_genel,
            "son_dogrudan_temin": son_dt,
            "yillik_rekabet": yillik,
            "yillik_dogrudan_temin": dt_yillik,
            "sektor_rekabet": sektorler,
            "il_rekabet": iller,
            "usul_rekabet": usuller,
        }

    def get_province_summary(self, il: str, yil: int | None = None) -> dict[str, Any]:
        """Tek bir il için tam EKAP piyasa istihbaratı (tenzilat, rekabet, sektörler, yerlilik, Top-10)."""
        il_norm = tr_upper((il or "").strip())
        if not il_norm:
            raise ValueError("İl adı boş olamaz")
        rekabet = self.get_competition(boyut="il", deger=il_norm, order="yil.asc", limit=15)
        available_years = sorted({int(r["yil"]) for r in rekabet if r.get("yil")})
        aktif_yil = yil if (yil in available_years) else (available_years[-1] if available_years else None)
        guncel = next((r for r in rekabet if r.get("yil") == aktif_yil), rekabet[-1] if rekabet else {})

        sektorler = self.get_province_sectors(il_norm, limit=15)
        yerlilik = self.get_province_localization(il_norm, limit=15)
        top_kurum = self.get_province_top_buyers(il_norm, limit=10)
        top_firma = self.get_province_top_contractors(il_norm, limit=10)

        ort_yerli = None
        if yerlilik:
            tot_bedel = sum(float(x.get("toplam_bedel") or 0) for x in yerlilik)
            tot_yerli = sum(float(x.get("yerli_bedel") or 0) for x in yerlilik)
            if tot_bedel > 0:
                ort_yerli = round((tot_yerli / tot_bedel) * 100.0, 1)

        return {
            "il": il_norm,
            "aktif_yil": aktif_yil,
            "guncel_rekabet": guncel,
            "yillik_rekabet": rekabet,
            "ortalama_yerlilik_pct": ort_yerli,
            "sektorler": sektorler,
            "yerlilik": yerlilik,
            "top_kurumlar": top_kurum,
            "top_firmalar": top_firma,
            "atif": ATTRIBUTION,
        }

    def get_province_benchmark(self, il: str | None) -> dict | None:
        """Bireysel bir ihale detayını zenginleştirmek için o ilin güncel EKAP kırım/rekabet referansını döndürür."""
        if not il:
            return None
        il_norm = tr_upper(il.strip())
        try:
            genel = self.get_competition(boyut="genel", order="yil.desc", limit=1)
            latest_year = int(genel[0]["yil"]) if genel and genel[0].get("yil") else 2025
            iller = self.get_competition(boyut="il", yil=latest_year, order="ihale_sayisi.desc", limit=90)
            row = next((r for r in iller if tr_upper(r.get("deger") or "") == il_norm), None)
            if not row:
                return None
            return {
                "il": il_norm,
                "yil": latest_year,
                "ihale_sayisi": row.get("ihale_sayisi"),
                "tenzilat_ort": row.get("tenzilat_ort"),
                "tek_teklif_pct": row.get("tek_teklif_pct"),
                "kaynak": "İhaleGlobal (EKAP, CC BY 4.0)",
            }
        except Exception as e:  # noqa: BLE001
            log.debug("İl piyasa referansı alınamadı (%s): %s", il_norm, e)
            return None


ihaleglobal_client = IhaleGlobalClient()
