"""İhale Bot REST API (FastAPI).

Çalıştırma:  uvicorn api.main:app --reload
Belgeler:    http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import json
from typing import Optional

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from ihalebot import config, db

app = FastAPI(
    title="İhale Bot API",
    description="ilan.gov.tr ihale ilanlarının toplanması, analizi ve sorgulanması",
    version="1.0.0",
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.get("/saglik", tags=["sistem"])
def saglik():
    with db.connect() as conn:
        n = conn.execute("SELECT COUNT(*) FROM ihaleler").fetchone()[0]
        son = conn.execute("SELECT * FROM calisma_log ORDER BY id DESC LIMIT 1").fetchone()
    return {"durum": "ok", "kayit": n, "son_calisma": dict(son) if son else None}


@app.get("/ihaleler", tags=["ihaleler"])
def ihaleler(
    q: Optional[str] = Query(None, description="başlık, kurum, konu veya İKN içinde arama"),
    il: Optional[str] = None,
    tur: Optional[str] = Query(None, description="Mal Alımı, Kiralama ve Hizmet Alımı, Yapım İşi, Satış, Kiraya Verme"),
    kategori: Optional[str] = None,
    baslangic: Optional[str] = Query(None, description="yayın tarihi alt sınırı (YYYY-MM-DD)"),
    bitis: Optional[str] = Query(None, description="yayın tarihi üst sınırı (YYYY-MM-DD)"),
    min_risk: Optional[float] = Query(None, ge=0, le=100),
    sadece_anomali: bool = False,
    sadece_aktif: bool = False,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    with db.connect() as conn:
        total, rows = db.search(conn, q, il, tur, kategori, baslangic, bitis, min_risk, sadece_anomali,
                                sadece_aktif, limit, offset)
    return {"toplam": total, "limit": limit, "offset": offset, "kayitlar": rows}


@app.get("/ihaleler/{ihale_id}", tags=["ihaleler"])
def ihale_detay(ihale_id: str, metin: bool = False):
    with db.connect() as conn:
        rec = db.get_ihale(conn, ihale_id)
    if not rec:
        raise HTTPException(404, "İhale bulunamadı")
    if not metin:
        rec.pop("metin", None)
    from ihalebot.analysis.requirements import summary_lines
    rec["gereksinim_ozeti"] = summary_lines(rec.get("gereksinimler") or {})
    return rec


@app.get("/istatistikler", tags=["analiz"])
def istatistikler():
    with db.connect() as conn:
        return db.stats(conn)


@app.get("/filtreler", tags=["analiz"])
def filtreler():
    with db.connect() as conn:
        return {c: db.distinct(conn, c) for c in ("il", "ihale_turu", "alt_kategori", "ihale_usulu")}


@app.get("/anomaliler", tags=["analiz"])
def anomaliler(limit: int = Query(100, le=1000)):
    with db.connect() as conn:
        rows = conn.execute(
            """SELECT i.id, i.baslik, i.kurum, i.il, i.ihale_turu, i.yayin_tarihi, i.ihale_tarihi, i.url,
                      a.anomali_skoru, a.anomali_nedenleri, a.risk_skoru
               FROM analizler a JOIN ihaleler i ON i.id = a.ihale_id
               WHERE a.anomali_mi = 1 ORDER BY a.anomali_skoru DESC LIMIT ?""", (limit,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["anomali_nedenleri"] = json.loads(d["anomali_nedenleri"] or "[]")
        out.append(d)
    return out


@app.get("/model/metrikler", tags=["analiz"])
def model_metrikleri():
    p = config.REPORT_DIR / "metrics.json"
    if not p.exists():
        raise HTTPException(404, "Önce `python -m ihalebot experiment` çalıştırın")
    return json.loads(p.read_text(encoding="utf-8"))


@app.post("/sartname/analiz", tags=["analiz"])
async def sartname_analiz(dosya: UploadFile = File(..., description="PDF, DOCX, HTML veya TXT")):
    from ihalebot.analysis import analyze_text
    from ihalebot.collector.documents import extract_text
    data = await dosya.read()
    try:
        text = extract_text(data, dosya.filename or "dosya.txt")
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not text.strip():
        raise HTTPException(422, "Dosyadan metin çıkarılamadı (taranmış PDF olabilir)")
    res = analyze_text(text)
    res["metin_uzunlugu"] = len(text)
    res["metin_onizleme"] = text[:1500]
    return res


@app.post("/gorevler/calistir", tags=["sistem"])
def calistir(background: BackgroundTasks, sayfa: int = Query(5, ge=1, le=100)):
    """Toplama + analiz + bildirim işini arka planda başlatır."""
    from ihalebot.__main__ import run_once
    background.add_task(run_once, sayfa)
    return {"durum": "başlatıldı", "sayfa": sayfa}


@app.get("/bildirimler/kurallar", tags=["bildirimler"])
def bildirim_kurallari():
    from ihalebot.notify import load_rules
    config.reload_env()
    with db.connect() as conn:
        gonderilen = conn.execute("SELECT COUNT(*) FROM bildirimler").fetchone()[0]
    return {
        "kurallar": load_rules(),
        "telegram_hazir": bool(config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID),
        "email_hazir": bool(config.SMTP_HOST and config.MAIL_TO),
        "toplam_gonderilen": gonderilen,
    }


@app.get("/bildirimler/onizleme", tags=["bildirimler"])
def bildirim_onizleme(limit: int = Query(10, ge=1, le=100)):
    from ihalebot.notify import notify
    return notify(dry_run=True, limit=limit)


@app.post("/bildirimler/test", tags=["bildirimler"])
def bildirim_test(kanal: str = Query("telegram", pattern="^(telegram|email)$")):
    from ihalebot.notify import send_test_notification
    try:
        return send_test_notification(kanal=kanal)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))
