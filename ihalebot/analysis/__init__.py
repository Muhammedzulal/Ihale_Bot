"""Ar-Ge / analiz katmanı: gereksinim çıkarımı, sınıflandırma, benzerlik, anomali ve risk skoru."""
from __future__ import annotations

import json
import logging
import time

from .. import config, db
from . import requirements as req_mod
from .classifier import CategoryModel
from .scoring import SimilarityIndex, detect_anomalies, risk_score

log = logging.getLogger(__name__)
MODEL_PATH = config.MODEL_DIR / "kategori_modeli.joblib"


def run_analysis(retrain: bool = True) -> dict:
    """Tüm kayıtları analiz edip `analizler` tablosunu yeniler."""
    t0 = time.time()
    started = db.now()
    with db.connect() as conn:
        records = db.all_ihaleler(conn)
    if not records:
        log.warning("Veri tabanında kayıt yok; önce `collect` veya `import` çalıştırın.")
        return {"kayit": 0}

    reqs = {r["id"]: req_mod.extract(r.get("metin") or "") for r in records}

    model = None
    if retrain or not MODEL_PATH.exists():
        try:
            model = CategoryModel().fit(records)
            model.save(MODEL_PATH)
            log.info("Kategori modeli eğitildi: %d örnek, %d sınıf", model.n_train, len(model.classes))
        except ValueError as e:
            log.warning("Model eğitilemedi (yetersiz veri?): %s", e)
    else:
        model = CategoryModel.load(MODEL_PATH)
    preds = dict(zip([r["id"] for r in records], model.predict(records))) if model else {}

    sim = SimilarityIndex(records)
    neighbours = sim.neighbours(k=5)
    anomalies = detect_anomalies(records, reqs, neighbours)

    rows = []
    for r in records:
        a = anomalies.get(r["id"], {})
        rs = risk_score(r, reqs[r["id"]], a)
        cat, conf = preds.get(r["id"], (None, None))
        rows.append({
            "ihale_id": r["id"],
            "tahmini_kategori": cat,
            "kategori_guven": round(conf, 3) if conf is not None else None,
            "gereksinimler": reqs[r["id"]],
            **rs,
            "anomali_skoru": a.get("anomali_skoru"),
            "anomali_mi": a.get("anomali_mi", 0),
            "anomali_nedenleri": a.get("anomali_nedenleri", []),
            "benzerler": neighbours.get(r["id"], []),
        })
    with db.connect() as conn:
        n = db.upsert_analizler(conn, rows)
        db.log_run(conn, "analyze", started, 0, n, 0, f"{time.time() - t0:.1f} sn")
    out = {"analiz_edilen": n, "anomali": sum(r["anomali_mi"] for r in rows),
           "yuksek_risk": sum(r["risk_seviye"] == "Yüksek" for r in rows), "sure_sn": round(time.time() - t0, 1)}
    from ..services.analyzer_cache import analyzer_cache
    analyzer_cache.invalidate()
    log.info("Analiz tamamlandı: %s", out)
    return out


def analyze_text(text: str, k: int = 5) -> dict:
    """Tek bir şartname/ilan metnini (ör. yüklenen PDF) analiz eder: gereksinimler, tahmini kategori, benzerler."""
    from ..services.analyzer_cache import analyzer_cache

    req = req_mod.extract(text)
    result = {"gereksinimler": req, "ozet": req_mod.summary_lines(req)}
    fake = {"baslik": "", "konu": text[:3000], "metin": text}
    model = analyzer_cache.get_model(MODEL_PATH)
    if model is not None:
        cat, conf = model.predict([fake])[0]
        result["tahmini_kategori"], result["kategori_guven"] = cat, round(conf, 3)
    sim, by_id = analyzer_cache.get_similarity()
    if sim is not None:
        hits = sim.query(text[:5000], k=k)
        result["benzer_ihaleler"] = [
            {
                "id": h["id"],
                "skor": h["skor"],
                "baslik": by_id[h["id"]]["baslik"],
                "kurum": by_id[h["id"]]["kurum"],
                "il": by_id[h["id"]]["il"],
            }
            for h in hits
            if h["id"] in by_id
        ]
    return json.loads(json.dumps(result, ensure_ascii=False, default=str))
