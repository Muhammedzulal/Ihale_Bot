"""ilan.gov.tr API yanıtlarını veri tabanı kaydına dönüştürür."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from bs4 import BeautifulSoup

from ..config import ILAN_BASE_URL

TR_TZ = timezone(timedelta(hours=3))  # Türkiye'de yaz saati uygulaması yok


def html_to_text(html: str) -> str:
    """İlan HTML'ini, tablo hücreleri sekmeyle ve satırlar alt satırla ayrılmış düz metne çevirir."""
    if not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["style", "script", "meta"]):
        tag.decompose()
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for td in soup.find_all(["td", "th"]):
        td.insert_after("\t")
    for tr in soup.find_all(["tr", "div", "p", "table"]):
        tr.insert_after("\n")
    text = soup.get_text()
    return clean_text(text)


def clean_text(text: str) -> str:
    text = text.replace("\xa0", " ").replace("\r", "")
    text = re.sub(r"[ \u200b]+", " ", text)
    text = re.sub(r" *\t[ \t]*", "\t", text)
    text = re.sub(r"\n[ \t]*", "\n", text)
    # "Etiket\n\n:\n\nDeğer" biçimindeki tablo hücrelerini "Etiket : Değer" satırına indirger
    text = re.sub(r"[ \t]*\n+[ \t]*:[ \t]*\n+[ \t]*", " : ", text)
    text = re.sub(r"\t:\t", " : ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _parse_tr_datetime(value: str | None) -> str | None:
    """'25.12.2026 10:30' veya '25.12.2026 - 10:30' -> '2026-12-25 10:30'."""
    if not value:
        return None
    m = re.search(r"(\d{1,2})[./](\d{1,2})[./](\d{4})(?:\D{0,5}(\d{1,2})[:.](\d{2}))?", value)
    if not m:
        return None
    d, mo, y, hh, mm = m.groups()
    try:
        dt = datetime(int(y), int(mo), int(d), int(hh or 0), int(mm or 0))
    except ValueError:
        return None
    return dt.strftime("%Y-%m-%d %H:%M")


def _publish_date(iso: str | None) -> str | None:
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return iso[:10]
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(TR_TZ).strftime("%Y-%m-%d")


_NEXT_ITEM = r"(?=\n\s*(?:\d+\s*[.-]|[a-zçğıöşü]\)|[^\n:]{2,70}\s:)|\Z)"


def _field(text: str, label_regex: str) -> str | None:
    """'Etiket : Değer' biçimindeki bir alanın değerini, bir sonraki maddeye/etikete kadar döndürür."""
    m = re.search(label_regex + r"[^\n:]{0,80}?\s*:\s*(.+?)" + _NEXT_ITEM, text, re.S)
    if not m:
        return None
    val = re.sub(r"\s+", " ", m.group(1)).strip(" :\t")
    val = re.sub(r"Ayrıntılı bilgiye EKAP.*$", "", val).strip()
    return val[:600] or None


def _to_float(v) -> float | None:
    if v in (None, "", 0):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[^\d,.]", "", str(v))
    if not s:
        return None
    s = s.replace(".", "").replace(",", ".") if "," in s else s
    try:
        return float(s)
    except ValueError:
        return None


_GENERIC_HEAD = re.compile(r"^(İHALE İLANI|İLAN|DÜZELTME İLANI|İ L A N|DUYURU)\b", re.I)


def extract_konu(text: str, baslik: str = "") -> str:
    """İhale konusu işin adı ve niteliğini ilan metninden çıkarır (NLP modelleri için temiz girdi)."""
    m = re.search(r"İhale konusu|\n\s*3\s*-\s*İhale", text)
    seg = text[m.start():] if m else text
    ad = (_field(seg, r"İhale konusu [^:\n]{0,40}adı") or _field(seg, r"(?:\d\s*\.\s*\d\s*\.?\s*)?Adı\b")) if m else None
    nitelik = _field(seg, r"(?:\d\s*\.\s*\d\s*\.?\s*)?Niteliği") if m else None
    parts = [p for p in (ad, nitelik) if p]
    if not parts:
        # KİK standart formu dışındaki ilanlar: ilk anlamlı başlık satırları
        lines = [ln.strip() for ln in text.split("\n") if len(ln.strip()) > 8 and not _GENERIC_HEAD.match(ln.strip())]
        parts = [baslik] + lines[:2] if baslik else lines[:2]
    return " | ".join(dict.fromkeys(p for p in parts if p))[:1000]


def parse_ad(ad: dict, detail: dict | None = None) -> dict:
    """Arama sonucundaki ilan (`ad`) ve isteğe bağlı detay yanıtından (`detail`) bir ihale kaydı üretir.

    `detail` iki biçimde olabilir:
      * GetAdDetail API'sinin `result` nesnesi (HTML `content` alanı ile)
      * tarayıcı dışa aktarımındaki sade biçim (düz `text` alanı ile)
    """
    detail = detail or {}
    filters = {f.get("key"): f.get("value") for f in (detail.get("filters") or detail.get("adTypeFilters")
                                                     or ad.get("adTypeFilters") or [])}
    if "text" in detail:
        text = clean_text(detail.get("text") or "")
    else:
        text = html_to_text(detail.get("content") or "")

    cats = detail.get("categories") or []
    cats = [c.get("name") if isinstance(c, dict) else c for c in cats]
    cats = [c for c in cats if c and c != "İhale Duyuruları"]
    values = {v.get("key"): v.get("value") for v in (ad.get("values") or [])}

    ihale_tarihi = None
    for k, v in filters.items():
        if k and "Tarih" in k:
            ihale_tarihi = _parse_tr_datetime(v)
            if ihale_tarihi:
                break
    metin_tarihi = _parse_tr_datetime(_field(text, r"(?:2\s*\.\s*1\s*\.?\s*)?Tarih(?:i)? ve [Ss]aati"))
    if metin_tarihi and (not ihale_tarihi or (ihale_tarihi.endswith("00:00") and metin_tarihi[:10] == ihale_tarihi[:10])):
        ihale_tarihi = metin_tarihi
    if not ihale_tarihi and detail.get("attrAuctionDate"):
        ihale_tarihi = _parse_tr_datetime(str(detail["attrAuctionDate"])) or str(detail["attrAuctionDate"])[:16].replace("T", " ")

    ikn = filters.get("İhale Kayıt No")
    if not ikn:
        m = re.search(r"\b(20\d{2}/\d{3,})\b", text)
        ikn = m.group(1) if m else None

    url = ad.get("urlStr") or detail.get("urlStr") or ""
    return {
        "id": str(ad.get("id") or detail.get("id")),
        "ilan_no": ad.get("adNo") or detail.get("adNo"),
        "ikn": ikn,
        "baslik": (ad.get("title") or detail.get("title") or "").strip(),
        "kurum": (ad.get("advertiserName") or detail.get("advertiserName") or "").strip() or None,
        "kurum_kodu": detail.get("advertiserCode"),
        "il": ad.get("addressCityName") or detail.get("addressCityName"),
        "ilce": ad.get("addressCountyName") or detail.get("county") or detail.get("addressCountyName"),
        "yayin_tarihi": _publish_date(ad.get("publishStartDate")),
        "ihale_tarihi": ihale_tarihi,
        "ihale_turu": filters.get("İhale Türü"),
        "ihale_usulu": filters.get("İhale Usulü"),
        "kategori": cats[0] if cats else None,
        "alt_kategori": values.get("Kategori") or (cats[-1] if cats else None),
        "kategoriler": cats,
        "konu": extract_konu(text, (ad.get("title") or "").strip()),
        "metin": text,
        "url": url if url.startswith("http") else f"{ILAN_BASE_URL}{url}",
        "kaynak": ad.get("adSourceName") or detail.get("adSourceName"),
        "yaklasik_maliyet": _to_float(detail.get("attrEstimatedPrice")),
        "teminat": _to_float(detail.get("attrAssurancePrice")),
        "goruntulenme": detail.get("hitCount"),
        "dosyalar": detail.get("files") or [
            p.get("mega") or p.get("normal") for p in (detail.get("photos") or []) if isinstance(p, dict)
        ],
    }
