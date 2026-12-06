"""Veri toplama: ilan.gov.tr istemcisi, ayrıştırıcı ve doküman metin çıkarma."""
from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import db
from .ilan_api import fetch_detail, iter_ads, make_backend
from .parser import parse_ad

log = logging.getLogger(__name__)


def collect(max_pages: int = 10, mode: str = "requests", incremental: bool = True,
            headless: bool = True, workers: int = 3) -> dict:
    """İlanları çeker, detaylarını alır, ayrıştırıp veri tabanına yazar."""
    started = db.now()
    with db.connect() as conn:
        known = {r[0] for r in conn.execute("SELECT id FROM ihaleler")} if incremental else None

    backend = make_backend(mode, headless=headless)
    errors = 0
    records = []
    try:
        ads = list(iter_ads(backend, max_pages=max_pages, stop_ids=known))
        # Aynı ilan birden fazla sayfada görünebilir
        uniq = {str(a["id"]): a for a in ads}
        todo = [a for i, a in uniq.items() if not known or i not in known]
        log.info("%d ilan listelendi, %d tanesi yeni; detaylar çekiliyor…", len(uniq), len(todo))

        fetch_errors = 0

        def work(ad):
            nonlocal fetch_errors
            try:
                return parse_ad(ad, fetch_detail(backend, str(ad["id"])))
            except Exception as e:  # noqa: BLE001
                fetch_errors += 1
                log.warning("Detay hatası %s: %s", ad.get("id"), e)
                return parse_ad(ad)  # en azından liste bilgisini kaydet

        if mode == "playwright":  # tarayıcı sayfası thread-safe değil
            records = [work(a) for a in todo]
        else:
            with ThreadPoolExecutor(max_workers=workers) as ex:
                records = list(ex.map(work, todo))
        errors = sum(1 for r in records if not r.get("metin"))
    finally:
        backend.close()

    with db.connect() as conn:
        yeni, guncel = db.upsert_ihaleler(conn, records)
        db.log_run(conn, "collect", started, len(yeni), guncel, fetch_errors, f"mode={mode}, pages={max_pages}")
    result = {"islenen": len(records), "yeni": len(yeni), "guncellenen": guncel, "detaysiz": errors,
              "hata": fetch_errors, "yeni_idler": yeni}
    log.info("Toplama bitti: %s", {k: v for k, v in result.items() if k != "yeni_idler"})
    return result


def import_export(path: str | Path) -> dict:
    """Tarayıcıdan dışa aktarılmış JSON'u (`tools/browser_export.js`) veri tabanına aktarır.

    Biçim: {"list": [AdsByFilter ilanları], "det": {id: detay}}  ya da  [{"ad":..., "detail":...}]
    """
    started = db.now()
    p = Path(path)
    if p.suffix == ".gz":
        import gzip
        raw = json.loads(gzip.decompress(p.read_bytes()).decode("utf-8"))
    else:
        raw = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        det = raw.get("det", {})
        pairs = [(a, det.get(str(a["id"]))) for a in {str(a["id"]): a for a in raw["list"]}.values()]
    else:
        pairs = [(x["ad"], x.get("detail")) for x in raw]
    records = [parse_ad(a, d) for a, d in pairs]
    with db.connect() as conn:
        yeni, guncel = db.upsert_ihaleler(conn, records)
        db.log_run(conn, "import", started, len(yeni), guncel, 0, str(path))
    return {"kayit": len(records), "yeni": len(yeni), "guncellenen": guncel, "yeni_idler": yeni}
