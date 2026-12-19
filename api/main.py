"""İhale Bot REST API (FastAPI).

Çalıştırma:  uvicorn api.main:app --reload
Belgeler:    http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import BackgroundTasks, Depends, FastAPI, File, Header, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ihalebot import config, db
from ihalebot.auth import AuthError, auth_service
from ihalebot.schemas import (
    AnomalyFeedbackRequest,
    LoginRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    RuleCreateRequest,
    RuleUpdateRequest,
    TextAnalyzeRequest,
    TrackingRequest,
    UrlAnalyzeRequest,
)
from ihalebot.services.matcher import BELGE_SECENEKLERI, EligibilityMatcher

app = FastAPI(
    title="İhale Bot API",
    description="Kamu ihale ilanlarının toplanması, NLP/ML analizi, fiyat/kırım prototipi ve şirketlere özel ihale uygunluk platformu",
    version="2.0.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

_JOB_LOCK = threading.Lock()
_JOB_RUNNING = False
_MATCHER = EligibilityMatcher()
WEB_DIR = Path(__file__).resolve().parent.parent / "web"

if WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


@app.get("/", include_in_schema=False)
def web_index():
    index_file = WEB_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return {"mesaj": "İhale Bot API çalışıyor. Belgeler için /docs adresine gidin."}


class FiyatTahminIstek(BaseModel):
    ihale_turu: str = Field(..., examples=["Mal Alımı"])
    yaklasik_maliyet: float = Field(..., gt=0, examples=[2500000])
    alt_kategori: str = Field("Genel", examples=["Bilgisayar ve Bilişim Ekipmanları"])
    teklif_sayisi: int = Field(5, ge=1, le=100)
    il: str = Field("ANKARA", examples=["ANKARA"])


# ------------------------------------------------------------------ Kimlik Doğrulama Bağımlılıkları

def _extract_bearer(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return None


def get_optional_company(authorization: Optional[str] = Header(None)) -> Optional[dict]:
    token = _extract_bearer(authorization)
    if not token:
        return None
    try:
        return auth_service.get_company_from_token(token)
    except AuthError:
        return None


def get_current_company(authorization: Optional[str] = Header(None)) -> dict:
    token = _extract_bearer(authorization)
    if not token:
        raise HTTPException(401, "Bu işlem için giriş yapmanız gerekiyor (Bearer token eksik)")
    try:
        company = auth_service.get_company_from_token(token)
    except AuthError as e:
        raise HTTPException(401, str(e)) from e
    if not company:
        raise HTTPException(401, "Şirket hesabı bulunamadı")
    return company


def require_admin_or_key(
    x_api_key: Optional[str] = Header(None),
    company: Optional[dict] = Depends(get_optional_company),
) -> None:
    if config.ADMIN_API_KEY and x_api_key == config.ADMIN_API_KEY:
        return
    if company and company.get("rol") == "admin":
        return
    if not config.ADMIN_API_KEY and company is not None:
        return
    raise HTTPException(403, "Yönetici yetkisi veya geçerli X-API-Key gerekiyor")


# ------------------------------------------------------------------ Sistem & Genel

@app.get("/saglik", tags=["sistem"])
def saglik():
    with db.connect() as conn:
        n = conn.execute("SELECT COUNT(*) FROM ihaleler").fetchone()[0]
        sirket_sayisi = conn.execute("SELECT COUNT(*) FROM sirketler WHERE aktif=1").fetchone()[0]
        son = conn.execute("SELECT * FROM calisma_log ORDER BY id DESC LIMIT 1").fetchone()
    return {
        "durum": "ok",
        "surum": "2.0.0",
        "kayit": n,
        "sirket_sayisi": sirket_sayisi,
        "gorev_calisiyor": _JOB_RUNNING,
        "son_calisma": dict(son) if son else None,
    }


@app.get("/belge-katalogu", tags=["sistem"])
def belge_katalogu():
    """Şirket profilinde seçilebilecek belge/sertifika kodları ve adları."""
    return {"belgeler": BELGE_SECENEKLERI}


# ------------------------------------------------------------------ Kimlik Doğrulama (Şirketler)

@app.post("/auth/kayit", tags=["kimlik"])
def auth_kayit(body: RegisterRequest):
    try:
        sirket, token = auth_service.register(
            ad=body.ad,
            eposta=body.eposta,
            sifre=body.sifre,
            vergi_no=body.vergi_no,
            iller=body.iller,
            turler=body.turler,
            kategoriler=body.kategoriler,
            anahtar_kelimeler=body.anahtar_kelimeler,
            belgeler=body.belgeler,
            max_is_deneyim_orani=body.max_is_deneyim_orani,
            yerli_istekli=body.yerli_istekli,
            numune_verebilir=body.numune_verebilir,
            mali_yeterlik_var=body.mali_yeterlik_var,
            max_risk=body.max_risk,
            telegram_chat_id=body.telegram_chat_id,
            bildirim_eposta=body.bildirim_eposta,
        )
    except AuthError as e:
        raise HTTPException(400, str(e)) from e
    return {"sirket": sirket, "token": token, "token_type": "bearer"}


@app.post("/auth/giris", tags=["kimlik"])
def auth_giris(body: LoginRequest):
    try:
        sirket, token = auth_service.login(body.eposta, body.sifre)
    except AuthError as e:
        raise HTTPException(401, str(e)) from e
    return {"sirket": sirket, "token": token, "token_type": "bearer"}


@app.get("/auth/ben", tags=["kimlik"])
def auth_ben(company: dict = Depends(get_current_company)):
    return company


@app.post("/auth/cikis", tags=["kimlik"])
def auth_cikis(authorization: Optional[str] = Header(None)):
    """Geçerli Bearer token'ı iptal ederek oturumu güvenli biçimde kapatır."""
    token = _extract_bearer(authorization)
    if not token:
        raise HTTPException(401, "Çıkış için geçerli Bearer token gerekiyor")
    try:
        auth_service.revoke_token(token)
    except AuthError as e:
        raise HTTPException(401, str(e)) from e
    return {"durum": "oturum kapatıldı"}


# ------------------------------------------------------------------ Şirket Profili, Uygunluk & Takip

@app.get("/sirket/profil", tags=["sirket"])
def sirket_profil_get(company: dict = Depends(get_current_company)):
    return company


@app.put("/sirket/profil", tags=["sirket"])
def sirket_profil_update(body: ProfileUpdateRequest, company: dict = Depends(get_current_company)):
    with db.connect() as conn:
        updated = db.CompanyRepository(conn).update_profile(company["id"], body.model_dump(exclude_none=True))
    return updated


@app.get("/sirket/uygun-ihaleler", tags=["sirket"])
def sirket_uygun_ihaleler(
    q: Optional[str] = None,
    il: Optional[str] = None,
    tur: Optional[str] = None,
    min_uygunluk: int = Query(0, ge=0, le=100),
    karar: Optional[str] = Query(None, pattern="^(Uygun|Koşullu Uygun|Uygun Değil)$"),
    sadece_aktif: bool = True,
    limit: int = Query(60, ge=1, le=200),
    company: dict = Depends(get_current_company),
):
    """Giriş yapan şirketin profiline göre ihaleleri uygunluk skoruyla sıralar."""
    with db.connect() as conn:
        sql = """SELECT i.id, i.ilan_no, i.ikn, i.baslik, i.kurum, i.il, i.ilce, i.yayin_tarihi, i.ihale_tarihi,
                        i.ihale_turu, i.ihale_usulu, i.kategori, i.alt_kategori, i.konu, i.url,
                        a.tahmini_kategori, a.kategori_guven, a.gereksinimler, a.risk_skoru, a.risk_seviye,
                        a.anomali_mi
                 FROM ihaleler i LEFT JOIN analizler a ON a.ihale_id = i.id"""
        where, params = [], []
        if sadece_aktif:
            where.append("i.ihale_tarihi >= ?")
            params.append(datetime.now().strftime("%Y-%m-%d %H:%M"))
        if q:
            where.append("(tr_lower(i.baslik) LIKE ? OR tr_lower(i.kurum) LIKE ? OR tr_lower(i.konu) LIKE ?)")
            qp = f"%{db._sql_tr_lower(q)}%"
            params.extend([qp, qp, qp])
        if il:
            where.append("i.il = ?")
            params.append(il)
        if tur:
            where.append("i.ihale_turu = ?")
            params.append(tur)
        if where:
            sql += " WHERE " + " AND ".join(where)
        rows = [db._decode(r) for r in conn.execute(sql, params).fetchall()]

    ranked = _MATCHER.rank_tenders(company, rows, min_score=min_uygunluk, limit=len(rows))
    if karar:
        ranked = [r for r in ranked if r["uygunluk"]["karar"] == karar]
    for r in ranked:
        r.pop("konu", None)
        r.pop("gereksinimler", None)
    return {"toplam": len(ranked), "kayitlar": ranked[:limit]}


@app.get("/sirket/takip", tags=["sirket"])
def sirket_takip_liste(durum: Optional[str] = None, company: dict = Depends(get_current_company)):
    with db.connect() as conn:
        return {"kayitlar": db.TrackingRepository(conn).list_for_company(company["id"], durum=durum)}


@app.post("/sirket/takip", tags=["sirket"])
def sirket_takip_ekle(body: TrackingRequest, company: dict = Depends(get_current_company)):
    with db.connect() as conn:
        ihale = db.get_ihale(conn, body.ihale_id)
        if not ihale:
            raise HTTPException(404, "İhale bulunamadı")
        match_res = _MATCHER.evaluate(company, ihale)
        rec = db.TrackingRepository(conn).upsert(
            company["id"], body.ihale_id, body.durum, body.notlar, float(match_res.uygunluk_skoru)
        )
    return rec


@app.delete("/sirket/takip/{ihale_id}", tags=["sirket"])
def sirket_takip_sil(ihale_id: str, company: dict = Depends(get_current_company)):
    with db.connect() as conn:
        ok = db.TrackingRepository(conn).delete(company["id"], ihale_id)
    if not ok:
        raise HTTPException(404, "Takip kaydı bulunamadı")
    return {"durum": "silindi", "ihale_id": ihale_id}


@app.get("/sirket/takip/takvim.ics", tags=["sirket"])
def sirket_takip_takvim(company: dict = Depends(get_current_company)):
    """Şirketin takip panosundaki ihaleleri Google Calendar / Outlook uyumlu .ics dosyası olarak indirir."""
    from ihalebot.services.calendar_ics import tenders_to_ics
    with db.connect() as conn:
        items = db.TrackingRepository(conn).list_for_company(company["id"])
    ics_text = tenders_to_ics(items, calendar_name=f"İhale Bot — {company['ad']}")
    return Response(
        content=ics_text,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="ihalebot_takip.ics"'},
    )


@app.get("/sirket/gunluk-ozet", tags=["sirket"])
def sirket_gunluk_ozet(
    min_uygunluk: int = Query(65, ge=0, le=100),
    limit: int = Query(8, ge=1, le=20),
    company: dict = Depends(get_current_company),
):
    """Şirket için günün en uygun aktif ihalelerinden oluşan özet (daily digest) önizlemesi."""
    from ihalebot.notify import build_daily_digest
    res = build_daily_digest(company, min_uygunluk=min_uygunluk, limit=limit)
    res.pop("mesaj_html", None)
    return res


@app.post("/sirket/gunluk-ozet/gonder", tags=["sirket"])
def sirket_gunluk_ozet_gonder(
    kanal: str = Query("telegram", pattern="^(telegram|email)$"),
    min_uygunluk: int = Query(65, ge=0, le=100),
    limit: int = Query(8, ge=1, le=20),
    company: dict = Depends(get_current_company),
):
    """Şirketin günlük uygun ihale özetini Telegram veya e-posta ile anında gönderir."""
    from ihalebot.notify import send_daily_digest
    try:
        return send_daily_digest(company_id=company["id"], min_uygunluk=min_uygunluk, limit=limit, kanal=kanal)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e)) from e


@app.get("/sirket/kurallar", tags=["sirket"])
def sirket_kurallar_liste(company: dict = Depends(get_current_company)):
    with db.connect() as conn:
        return {"kurallar": db.RuleRepository(conn).list_for_company(company["id"])}


@app.post("/sirket/kurallar", tags=["sirket"])
def sirket_kurallar_ekle(body: RuleCreateRequest, company: dict = Depends(get_current_company)):
    with db.connect() as conn:
        return db.RuleRepository(conn).create(company["id"], body.model_dump())


@app.put("/sirket/kurallar/{rule_id}", tags=["sirket"])
def sirket_kurallar_guncelle(rule_id: int, body: RuleUpdateRequest, company: dict = Depends(get_current_company)):
    with db.connect() as conn:
        rec = db.RuleRepository(conn).update(rule_id, company["id"], body.model_dump(exclude_none=True))
    if not rec:
        raise HTTPException(404, "Bildirim kuralı bulunamadı")
    return rec


@app.delete("/sirket/kurallar/{rule_id}", tags=["sirket"])
def sirket_kurallar_sil(rule_id: int, company: dict = Depends(get_current_company)):
    with db.connect() as conn:
        ok = db.RuleRepository(conn).delete(rule_id, company["id"])
    if not ok:
        raise HTTPException(404, "Bildirim kuralı bulunamadı")
    return {"durum": "silindi", "id": rule_id}


# ------------------------------------------------------------------ İhaleler & Analiz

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


@app.get("/ihaleler/karsilastir", tags=["ihaleler"])
def ihale_karsilastir(
    ids: str = Query(..., description="Virgülle ayrılmış 2–4 ihale ID (ör. id1,id2)"),
    piyasa: bool = Query(False, description="İhaleGlobal EKAP il referansı ekle"),
    company: Optional[dict] = Depends(get_optional_company),
):
    """Seçilen 2–4 ihaleyi yeterlik şartları, risk, uygunluk ve EKAP il referansıyla yan yana kıyaslar."""
    from ihalebot.analysis.requirements import summary_lines
    id_list = [x.strip() for x in ids.split(",") if x.strip()]
    if len(id_list) < 2 or len(id_list) > 4:
        raise HTTPException(400, "Kıyaslama için en az 2, en fazla 4 ihale ID girilmelidir.")

    ig = None
    if piyasa:
        from ihalebot.collector.ihaleglobal_api import ihaleglobal_client
        ig = ihaleglobal_client

    items = []
    with db.connect() as conn:
        for iid in id_list:
            rec = db.get_ihale(conn, iid)
            if not rec:
                raise HTTPException(404, f"İhale bulunamadı: {iid}")
            req = rec.get("gereksinimler") or {}
            belge_adlari = [b.get("ad") or b.get("kod") for b in (req.get("belgeler") or [])]
            kalan_gun = None
            if rec.get("ihale_tarihi"):
                try:
                    dt = datetime.strptime(str(rec["ihale_tarihi"])[:16], "%Y-%m-%d %H:%M")
                    kalan_gun = (dt.date() - datetime.now().date()).days
                except ValueError:
                    pass
            entry = {
                "id": rec["id"],
                "ikn": rec.get("ikn"),
                "baslik": rec.get("baslik"),
                "kurum": rec.get("kurum"),
                "il": rec.get("il"),
                "ihale_turu": rec.get("ihale_turu"),
                "ihale_usulu": rec.get("ihale_usulu"),
                "alt_kategori": rec.get("alt_kategori") or rec.get("tahmini_kategori"),
                "yayin_tarihi": rec.get("yayin_tarihi"),
                "ihale_tarihi": rec.get("ihale_tarihi"),
                "kalan_gun": kalan_gun,
                "url": rec.get("url"),
                "risk_skoru": rec.get("risk_skoru"),
                "risk_seviye": rec.get("risk_seviye"),
                "anomali_mi": bool(rec.get("anomali_mi")),
                "is_deneyim_orani": req.get("is_deneyim_orani"),
                "belge_sayisi": len(belge_adlari),
                "belgeler": belge_adlari,
                "numune": bool(req.get("numune") or any(b.get("kod") == "numune" for b in (req.get("belgeler") or []))),
                "sadece_yerli": bool(req.get("sadece_yerli")),
                "kismi_teklif": bool(req.get("kismi_teklif_verilebilir")),
                "fiyat_disi_unsur": bool(req.get("fiyat_disi_unsur")),
                "mali_yeterlik": not req.get("mali_yeterlik_istenmiyor", True),
                "muhammen_bedel": req.get("muhammen_bedel"),
                "gereksinim_ozeti": summary_lines(req),
                "uygunluk": _MATCHER.evaluate(company, rec).to_dict() if company else None,
                "piyasa_referans": ig.get_province_benchmark(rec.get("il")) if (ig and rec.get("il")) else None,
            }
            items.append(entry)
    return {"adet": len(items), "ihaleler": items}


@app.get("/ihaleler/{ihale_id}/takvim.ics", tags=["ihaleler"])
def ihale_takvim_ics(ihale_id: str):
    """Tek bir ihale ilanını 3 gün ve 1 gün hatırlatmalı .ics takvim dosyası olarak indirir."""
    from ihalebot.services.calendar_ics import tenders_to_ics
    with db.connect() as conn:
        rec = db.get_ihale(conn, ihale_id)
    if not rec:
        raise HTTPException(404, "İhale bulunamadı")
    ics_text = tenders_to_ics([rec], calendar_name=f"İhale {rec.get('ikn') or rec['id']}")
    return Response(
        content=ics_text,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="ihale_{ihale_id}.ics"'},
    )


EKAP_ARAMA_URL = "https://ekap.kik.gov.tr/EKAP/Ortak/IhaleArama/index.html"


def _normalize_dosyalar(raw) -> list[dict]:
    """ilan.gov.tr dosyalar alanını tıklanabilir [{ad, url}] listesine dönüştürür."""
    out: list[dict] = []
    if not raw or not isinstance(raw, list):
        return out
    for item in raw:
        if isinstance(item, str) and item.strip():
            s = item.strip()
            url = s if s.startswith("http") else f"{config.ILAN_BASE_URL}/{s.lstrip('/')}"
            ad = Path(s.split("?")[0]).name or "İlan Eki"
            out.append({"ad": ad, "url": url})
        elif isinstance(item, dict):
            link = (item.get("fileLink") or item.get("url") or "").strip()
            name = (item.get("displayName") or item.get("name") or "").strip()
            if not link and not name:
                continue
            if link.startswith("http"):
                url = link if (not name or link.endswith(name)) else f"{link.rstrip('/')}/{name}"
            else:
                path_part = f"{link.rstrip('/')}/{name}" if (link and name and not link.endswith(name)) else (link or name)
                url = f"{config.ILAN_BASE_URL}/{path_part.lstrip('/')}"
            out.append({"ad": name or Path(url).name or "İlan Eki", "url": url})
    return out


def _is_safe_public_url(url: str) -> bool:
    """SSRF koruması: yalnızca kamuya açık http(s) adreslerine izin verir."""
    import ipaddress
    import socket
    from urllib.parse import urlparse

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    if host in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or host.endswith(".local"):
        return False
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        ip_str = info[4][0]
        try:
            ip = ipaddress.ip_address(ip_str)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
                return False
        except ValueError:
            return False
    return True


@app.get("/ihaleler/{ihale_id}/metin-indir", tags=["ihaleler"])
def ihale_metin_indir(ihale_id: str):
    """İhalenin tam ilan metnini .txt dosyası olarak indirir."""
    with db.connect() as conn:
        rec = db.get_ihale(conn, ihale_id)
    if not rec:
        raise HTTPException(404, "İhale bulunamadı")
    header = (
        f"BAŞLIK: {rec.get('baslik') or ''}\n"
        f"KURUM: {rec.get('kurum') or '-'}\n"
        f"İL: {rec.get('il') or '-'}  |  İKN: {rec.get('ikn') or '-'}  |  İHALE TARİHİ: {rec.get('ihale_tarihi') or '-'}\n"
        f"KAYNAK: {rec.get('url') or ''}\n"
        + "=" * 72 + "\n\n"
    )
    body = header + (rec.get("metin") or rec.get("konu") or "")
    safe_name = (rec.get("ikn") or rec["id"]).replace("/", "_").replace(" ", "_")
    return Response(
        content=body,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="ihale_{safe_name}.txt"'},
    )


@app.get("/ihaleler/{ihale_id}", tags=["ihaleler"])
def ihale_detay(
    ihale_id: str,
    metin: bool = False,
    piyasa: bool = Query(False, description="İhaleGlobal Açık Veri API'den ilin gerçek EKAP kırım/rekabet referansını ekle"),
    company: Optional[dict] = Depends(get_optional_company),
):
    with db.connect() as conn:
        rec = db.get_ihale(conn, ihale_id)
        fb = db.FeedbackRepository(conn).summary_for_ihale(ihale_id) if rec else {}
    if not rec:
        raise HTTPException(404, "İhale bulunamadı")
    if not metin:
        rec.pop("metin", None)
    from ihalebot.analysis.requirements import summary_lines
    rec["gereksinim_ozeti"] = summary_lines(rec.get("gereksinimler") or {})
    rec["anomali_geri_bildirim"] = fb
    rec["ekap_arama_url"] = EKAP_ARAMA_URL
    rec["dosya_linkleri"] = _normalize_dosyalar(rec.get("dosyalar"))
    if company:
        rec["uygunluk"] = _MATCHER.evaluate(company, rec).to_dict()
    if piyasa and rec.get("il"):
        from ihalebot.collector.ihaleglobal_api import ihaleglobal_client
        rec["piyasa_referans"] = ihaleglobal_client.get_province_benchmark(rec.get("il"))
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


@app.post("/anomaliler/{ihale_id}/geri-bildirim", tags=["analiz"])
def anomali_geri_bildirim(
    ihale_id: str,
    body: AnomalyFeedbackRequest,
    company: Optional[dict] = Depends(get_optional_company),
):
    with db.connect() as conn:
        if not db.get_ihale(conn, ihale_id):
            raise HTTPException(404, "İhale bulunamadı")
        return db.FeedbackRepository(conn).add(
            ihale_id=ihale_id,
            etiket=body.etiket,
            sirket_id=company["id"] if company else None,
            aciklama=body.aciklama,
        )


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
    company: Optional[dict] = Depends(get_optional_company),
):
    from ihalebot.analysis import analyze_text
    from ihalebot.collector.documents import extract_text_with_info
    data = await dosya.read()
    try:
        info = extract_text_with_info(data, dosya.filename or "dosya.txt", use_ocr=ocr)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    text = info["metin"]
    if not text.strip():
        detay = f"Dosyadan metin çıkarılamadı ({info['uyari'] or 'taranmış PDF olabilir'})"
        raise HTTPException(422, detay)
    res = analyze_text(text)
    if company:
        fake_tender = {
            "id": "sartname",
            "baslik": dosya.filename or "",
            "konu": text[:2000],
            "tahmini_kategori": res.get("tahmini_kategori"),
            "gereksinimler": res.get("gereksinimler") or {},
        }
        res["uygunluk"] = _MATCHER.evaluate(company, fake_tender).to_dict()
    res["metin_uzunlugu"] = len(text)
    res["metin_yontemi"] = info["yontem"]
    res["ocr_kullanildi"] = info["ocr_kullanildi"]
    res["metin_onizleme"] = text[:1500]
    return res


@app.get("/sartname/ornek", tags=["analiz"])
def sartname_ornek():
    """Tek tıkla deneme için hazır örnek şartname metnini döndürür."""
    demo_path = config.DATA_DIR / "ornek" / "ornek_sartname_demo.txt"
    if not demo_path.exists():
        raise HTTPException(404, "Örnek şartname dosyası bulunamadı")
    return {
        "dosya_adi": demo_path.name,
        "metin": demo_path.read_text(encoding="utf-8"),
    }


@app.post("/sartname/analiz-metin", tags=["analiz"])
def sartname_analiz_metin(
    body: TextAnalyzeRequest,
    company: Optional[dict] = Depends(get_optional_company),
):
    """Yapıştırılan ham şartname/ilan metnini doğrudan analiz eder."""
    from ihalebot.analysis import analyze_text
    text = body.metin.strip()
    res = analyze_text(text)
    if company:
        fake_tender = {
            "id": "metin",
            "baslik": body.baslik,
            "konu": text[:2000],
            "tahmini_kategori": res.get("tahmini_kategori"),
            "gereksinimler": res.get("gereksinimler") or {},
        }
        res["uygunluk"] = _MATCHER.evaluate(company, fake_tender).to_dict()
    res["kaynak_baslik"] = body.baslik
    res["metin_uzunlugu"] = len(text)
    res["metin_yontemi"] = "dogrudan_metin"
    res["ocr_kullanildi"] = False
    res["metin_onizleme"] = text[:1500]
    return res


@app.post("/sartname/analiz-ihale/{ihale_id}", tags=["analiz"])
def sartname_analiz_ihale(
    ihale_id: str,
    company: Optional[dict] = Depends(get_optional_company),
):
    """Sistemdeki herhangi bir ilanın metnini indirme/yükleme yapmadan tek tıkla analiz eder."""
    from ihalebot.analysis import analyze_text
    with db.connect() as conn:
        rec = db.get_ihale(conn, ihale_id)
    if not rec:
        raise HTTPException(404, "İhale bulunamadı")
    text = (rec.get("metin") or rec.get("konu") or rec.get("baslik") or "").strip()
    if not text:
        raise HTTPException(422, "Bu ihale kaydında analiz edilecek metin bulunamadı")
    res = analyze_text(text)
    if company:
        eval_rec = {**rec, "gereksinimler": res.get("gereksinimler") or rec.get("gereksinimler") or {}}
        res["uygunluk"] = _MATCHER.evaluate(company, eval_rec).to_dict()
    res["ihale"] = {
        "id": rec["id"],
        "baslik": rec.get("baslik"),
        "kurum": rec.get("kurum"),
        "il": rec.get("il"),
        "ikn": rec.get("ikn"),
        "ihale_tarihi": rec.get("ihale_tarihi"),
        "url": rec.get("url"),
        "ekap_arama_url": EKAP_ARAMA_URL,
        "dosya_linkleri": _normalize_dosyalar(rec.get("dosyalar")),
    }
    res["kaynak_baslik"] = rec.get("baslik") or ihale_id
    res["metin_uzunlugu"] = len(text)
    res["metin_yontemi"] = "ilan_veritabani"
    res["ocr_kullanildi"] = False
    res["metin_onizleme"] = text[:1500]
    return res


@app.post("/sartname/analiz-url", tags=["analiz"])
def sartname_analiz_url(
    body: UrlAnalyzeRequest,
    company: Optional[dict] = Depends(get_optional_company),
):
    """Kamuya açık bir PDF/DOCX/TXT/HTML bağlantısını indirip doğrudan analiz eder."""
    from urllib.parse import urlparse
    import requests as req_lib
    from ihalebot.analysis import analyze_text
    from ihalebot.collector.documents import extract_text_with_info

    url = body.url.strip()
    if not _is_safe_public_url(url):
        raise HTTPException(400, "Yalnızca kamuya açık geçerli http/https dosya bağlantıları desteklenir")
    try:
        r = req_lib.get(url, timeout=20, stream=True, headers={"User-Agent": "IhaleBot/2.1"})
        r.raise_for_status()
        chunks, total = [], 0
        max_bytes = 15 * 1024 * 1024  # 15 MB
        for chunk in r.iter_content(chunk_size=65536):
            total += len(chunk)
            if total > max_bytes:
                raise HTTPException(413, "Dosya boyutu 15 MB sınırını aşıyor")
            chunks.append(chunk)
        data = b"".join(chunks)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"Dosya indirilemedi: {e}") from e

    fname = Path(urlparse(url).path).name or "dokuman.pdf"
    if "." not in fname:
        ctype = (r.headers.get("content-type") or "").lower()
        if "pdf" in ctype:
            fname += ".pdf"
        elif "wordprocessingml" in ctype or "docx" in ctype:
            fname += ".docx"
        elif "html" in ctype:
            fname += ".html"
        else:
            fname += ".txt"
    try:
        info = extract_text_with_info(data, fname, use_ocr=body.ocr)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    text = info["metin"]
    if not text.strip():
        raise HTTPException(422, f"Bağlantıdan metin çıkarılamadı ({info['uyari'] or 'taranmış PDF olabilir'})")
    res = analyze_text(text)
    if company:
        fake_tender = {
            "id": "url",
            "baslik": fname,
            "konu": text[:2000],
            "tahmini_kategori": res.get("tahmini_kategori"),
            "gereksinimler": res.get("gereksinimler") or {},
        }
        res["uygunluk"] = _MATCHER.evaluate(company, fake_tender).to_dict()
    res["kaynak_baslik"] = fname
    res["kaynak_url"] = url
    res["metin_uzunlugu"] = len(text)
    res["metin_yontemi"] = info["yontem"]
    res["ocr_kullanildi"] = info["ocr_kullanildi"]
    res["metin_onizleme"] = text[:1500]
    return res


# ------------------------------------------------------------------ EKAP Piyasa İstihbaratı (İhaleGlobal Açık Veri API — CC BY 4.0)

@app.get("/piyasa/ozet", tags=["piyasa-ihaleglobal"])
def piyasa_ozet(yil: Optional[int] = Query(None, ge=2019, le=2030)):
    """İhaleGlobal Açık Veri API üzerinden canlı EKAP tenzilat, rekabet ve doğrudan temin özeti."""
    from ihalebot.collector.ihaleglobal_api import IhaleGlobalError, ihaleglobal_client
    try:
        return ihaleglobal_client.get_overview(yil=yil)
    except IhaleGlobalError as e:
        raise HTTPException(502, str(e)) from e


@app.get("/piyasa/il/{il}", tags=["piyasa-ihaleglobal"])
def piyasa_il_ozeti(il: str, yil: Optional[int] = Query(None, ge=2019, le=2030)):
    """Seçili il için İhaleGlobal EKAP tenzilat/rekabet, sektör hacmi, yerlilik ve Top-10 kurum/yüklenici özeti."""
    from ihalebot.collector.ihaleglobal_api import IhaleGlobalError, ihaleglobal_client
    try:
        return ihaleglobal_client.get_province_summary(il, yil=yil)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except IhaleGlobalError as e:
        raise HTTPException(502, str(e)) from e


@app.get("/piyasa/rekabet", tags=["piyasa-ihaleglobal"])
def piyasa_rekabet(
    boyut: str = Query("sektor", pattern="^(genel|il|sektor|usul|idare_tur)$"),
    yil: Optional[int] = Query(None, ge=2019, le=2030),
    limit: int = Query(50, ge=1, le=200),
):
    """İhaleGlobal rekabet endeksi sorgusu (gerçek EKAP tenzilat % ve tek teklif %)."""
    from ihalebot.collector.ihaleglobal_api import ATTRIBUTION, IhaleGlobalError, ihaleglobal_client
    try:
        rows = ihaleglobal_client.get_competition(boyut=boyut, yil=yil, limit=limit)
        return {"boyut": boyut, "yil": yil, "kayit_sayisi": len(rows), "kayitlar": rows, "atif": ATTRIBUTION}
    except IhaleGlobalError as e:
        raise HTTPException(502, str(e)) from e


# ------------------------------------------------------------------ EKAP Fiyat / Kırım Prototipi

@app.get("/fiyat/analiz", tags=["fiyat-prototip"])
def fiyat_analiz():
    """Örnek EKAP sonuç CSV'si üzerinden fiyat, kırım oranı ve rekabet analizi prototipi."""
    from ihalebot.analysis.price import analyze_results
    try:
        return analyze_results()
    except FileNotFoundError as e:
        raise HTTPException(404, str(e)) from e


@app.post("/fiyat/analiz", tags=["fiyat-prototip"])
async def fiyat_analiz_csv(dosya: UploadFile = File(..., description="EKAP sonuç ilanları CSV dosyası")):
    """Kullanıcının yüklediği EKAP sonuç CSV'si üzerinde kırım oranı ve model değerlendirmesi çalıştırır."""
    from ihalebot.analysis.price import analyze_results
    data = await dosya.read()
    try:
        return analyze_results(data)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/fiyat/tahmin", tags=["fiyat-prototip"])
def fiyat_tahmin(istek: FiyatTahminIstek, piyasa: bool = Query(True, description="İhaleGlobal gerçek EKAP il referansını ekle")):
    """EKAP sonuç prototip modeliyle beklenen kırım oranı (%) ve sözleşme bedeli tahmini üretir."""
    from ihalebot.analysis.price import PriceModel, load_results_csv
    try:
        df = load_results_csv()
        model = PriceModel().fit(df)
        out = model.predict(
            ihale_turu=istek.ihale_turu,
            yaklasik_maliyet=istek.yaklasik_maliyet,
            alt_kategori=istek.alt_kategori,
            teklif_sayisi=istek.teklif_sayisi,
            il=istek.il,
        )
        if piyasa and istek.il:
            from ihalebot.collector.ihaleglobal_api import ihaleglobal_client
            out["ekap_il_referans"] = ihaleglobal_client.get_province_benchmark(istek.il)
        return out
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(400, str(e)) from e


# ------------------------------------------------------------------ Arka Plan Görevleri & Bildirimler

def _run_guarded(sayfa: int) -> None:
    global _JOB_RUNNING
    from ihalebot.__main__ import run_once
    try:
        run_once(sayfa)
    finally:
        with _JOB_LOCK:
            _JOB_RUNNING = False


@app.post("/gorevler/calistir", tags=["sistem"])
def calistir(
    background: BackgroundTasks,
    sayfa: int = Query(5, ge=1, le=100),
    _: None = Depends(require_admin_or_key),
):
    """Toplama + analiz + bildirim işini arka planda başlatır (çift çalışmaya karşı kilitli)."""
    global _JOB_RUNNING
    with _JOB_LOCK:
        if _JOB_RUNNING:
            raise HTTPException(409, "Bir toplama/analiz görevi zaten çalışıyor")
        _JOB_RUNNING = True
    background.add_task(_run_guarded, sayfa)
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
def bildirim_test(
    kanal: str = Query("telegram", pattern="^(telegram|email)$"),
    company: Optional[dict] = Depends(get_optional_company),
    _: None = Depends(require_admin_or_key),
):
    from ihalebot.notify import send_test_notification
    try:
        cid = company.get("telegram_chat_id") if company else None
        return send_test_notification(kanal=kanal, chat_id=cid)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e)) from e


@app.get("/bildirimler/bot-durum", tags=["bildirimler"])
def bildirim_bot_durum(company: dict = Depends(get_current_company)):
    from ihalebot.notify import discover_telegram_chat_id
    try:
        return discover_telegram_chat_id()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e)) from e
