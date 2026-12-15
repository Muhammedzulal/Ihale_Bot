"""İhale Bot REST API (FastAPI).

Çalıştırma:  uvicorn api.main:app --reload
Belgeler:    http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import json
from typing import Optional

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from ihalebot import config, db

app = FastAPI(
    title="İhale Bot API",
    description="ilan.gov.tr ihale ilanlarının toplanması, analizi ve sorgulanması",
    version="1.1.0",
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


class FiyatTahminIstek(BaseModel):
    ihale_turu: str = Field(..., examples=["Mal Alımı"])
    yaklasik_maliyet: float = Field(..., gt=0, examples=[2500000])
    alt_kategori: str = Field("Genel", examples=["Bilgisayar ve Bilişim Ekipmanları"])
    teklif_sayisi: int = Field(5, ge=1, le=100)
    il: str = Field("ANKARA", examples=["ANKARA"])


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


@app.get("/ocr/durum", tags=["analiz"])
def ocr_durum():
    """Opsiyonel Tesseract OCR ortamının hazır olup olmadığını döndürür."""
    from ihalebot.collector.documents import ocr_available
    return ocr_available()


@app.post("/sartname/analiz", tags=["analiz"])
async def sartname_analiz(
    dosya: UploadFile = File(..., description="PDF, DOCX, HTML veya TXT"),
    ocr: bool = Query(True, description="Taranmış PDF için opsiyonel Tesseract OCR dene"),
):
    from ihalebot.analysis import analyze_text
    from ihalebot.collector.documents import extract_text_with_info
    data = await dosya.read()
    try:
        info = extract_text_with_info(data, dosya.filename or "dosya.txt", use_ocr=ocr)
    except ValueError as e:
        raise HTTPException(400, str(e))
    text = info["metin"]
    if not text.strip():
        detay = f"Dosyadan metin çıkarılamadı ({info['uyari'] or 'taranmış PDF olabilir'})"
        raise HTTPException(422, detay)
    res = analyze_text(text)
    res["metin_uzunlugu"] = len(text)
    res["metin_yontemi"] = info["yontem"]
    res["ocr_kullanildi"] = info["ocr_kullanildi"]
    res["metin_onizleme"] = text[:1500]
    return res


@app.get("/fiyat/analiz", tags=["fiyat-prototip"])
def fiyat_analiz():
    """Örnek EKAP sonuç CSV'si üzerinden fiyat, kırım oranı ve rekabet analizi prototipi."""
    from ihalebot.analysis.price import analyze_results
    try:
        return analyze_results()
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))


@app.post("/fiyat/analiz", tags=["fiyat-prototip"])
async def fiyat_analiz_csv(dosya: UploadFile = File(..., description="EKAP sonuç ilanları CSV dosyası")):
    """Kullanıcının yüklediği EKAP sonuç CSV'si üzerinde kırım oranı ve model değerlendirmesi çalıştırır."""
    from ihalebot.analysis.price import analyze_results
    data = await dosya.read()
    try:
        return analyze_results(data)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/fiyat/tahmin", tags=["fiyat-prototip"])
def fiyat_tahmin(istek: FiyatTahminIstek):
    """EKAP sonuç prototip modeliyle beklenen kırım oranı (%) ve sözleşme bedeli tahmini üretir."""
    from ihalebot.analysis.price import PriceModel, load_results_csv
    try:
        df = load_results_csv()
        model = PriceModel().fit(df)
        return model.predict(
            ihale_turu=istek.ihale_turu,
            yaklasik_maliyet=istek.yaklasik_maliyet,
            alt_kategori=istek.alt_kategori,
            teklif_sayisi=istek.teklif_sayisi,
            il=istek.il,
        )
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(400, str(e))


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
