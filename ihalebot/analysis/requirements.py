"""İlan / şartname metninden kritik gereksinimleri çıkaran kural tabanlı NLP modülü.

KİK standart ilan formlarındaki (4734) yeterlik maddeleri ve 2886 sayılı DİK ilanlarındaki
muhammen bedel / teminat ifadeleri düzenli ifadeler ve anahtar kelime sözlükleriyle yakalanır.
Aynı fonksiyon PDF/DOCX şartname metinlerinde de çalışır.
"""
from __future__ import annotations

import re

# (anahtar, açıklama, desen)
BELGE_DESENLERI: list[tuple[str, str, str]] = [
    ("is_deneyim", "İş deneyim belgesi", r"[İi]ş deneyim"),
    ("iso_9001", "ISO 9001 Kalite Yönetim", r"ISO\s?9001|[Kk]alite [Yy]önetim [Ss]istemi"),
    ("iso_14001", "ISO 14001 Çevre Yönetim", r"ISO\s?14001|[Çç]evre [Yy]önetim [Ss]istemi"),
    ("iso_45001", "ISO 45001 / OHSAS İSG", r"ISO\s?45001|OHSAS\s?18001|[İi]ş [Ss]ağlığı ve [Gg]üvenliği [Yy]önetim"),
    ("iso_27001", "ISO 27001 Bilgi Güvenliği", r"ISO\s?27001|[Bb]ilgi [Gg]üvenliği [Yy]önetim"),
    ("iso_10002", "ISO 10002 Müşteri Memnuniyeti", r"ISO\s?10002"),
    ("tse", "TSE / Türk Standartları belgesi", r"\bTSE\b|TSEK|Türk Standartları|TS\s?EN"),
    ("ce", "CE uygunluk", r"\bCE\b(?: [Bb]elge| [İi]şaret| [Uu]ygunluk)?"),
    ("yetki_belgesi", "Yetki / faaliyet belgesi", r"[Yy]etki [Bb]elgesi|[Ff]aaliyet [Bb]elgesi"),
    ("yetkili_satici", "Yetkili satıcı / servis belgesi", r"[Yy]etkili [Ss]atıcı|[Yy]etkili [Ss]ervis|[Yy]etkili [Bb]ayi"),
    ("kapasite_raporu", "Kapasite raporu", r"[Kk]apasite [Rr]aporu"),
    ("sanayi_sicil", "Sanayi sicil belgesi", r"[Ss]anayi [Ss]icil"),
    ("uretim_izin", "Üretim izin / ruhsat", r"[Üü]retim [İi]zin|[İi]şletme [Kk]ayıt [Bb]elge|[Üü]retim [Rr]uhsat|[İi]şletme [Rr]uhsat"),
    ("oda_kaydi", "Oda kayıt belgesi", r"[Mm]eslek [Oo]dası|[Oo]dası [Bb]elgesi|odaya kayıtlı|[Oo]da [Kk]ayıt [Bb]elge"),
    ("bilanco", "Bilanço", r"[Bb]ilanço"),
    ("is_hacmi", "İş hacmi belgesi", r"[İi]ş hacmi"),
    ("banka_referans", "Banka referans mektubu", r"[Bb]anka [Rr]eferans"),
    ("teknik_personel", "Teknik personel taahhüdü", r"[Tt]eknik personel|[Aa]nahtar teknik personel"),
    ("makine_techizat", "Makine / teçhizat taahhüdü", r"[Mm]akine,? (?:ve )?teçhizat"),
    ("yerli_mali", "Yerli malı belgesi", r"[Yy]erli [Mm]alı [Bb]elgesi"),
    ("numune", "Numune", r"[Nn]umune sunulması istenmektedir|[Nn]umune (?:verilecek|istenecek|teslim)"),
    ("katalog", "Katalog / broşür", r"[Kk]atalog|[Bb]roşür"),
]

FLAG_DESENLERI: dict[str, str] = {
    "sadece_yerli": r"sadece yerli istekliler|YERLİ İSTEKLİLERDEN",
    "yabanci_katilabilir": r"yerli ve yabancı istekliler",
    "fiyat_disi_unsur": r"fiyat dışı unsur",
    "sadece_fiyat": r"sadece fiyat esasına",
    "kismi_teklif_verilebilir": r"[Kk]ısmi teklif verilebilir",
    "kismi_teklif_verilemez": r"[Kk]ısmi teklif verilemez",
    "e_teklif": r"e-teklif|EKAP üzerinden",
    "sinir_deger": r"[Ss]ınır değer",
    "marka_ifadesi": r"\b[Mm]arka(?:sı|lı)?\b",
    "cevre_kriteri": r"[Çç]evreye duyarlı|[Ee]nerji verimli|[Ss]ıfır atık",
    "zeyilname": r"[Dd]üzeltme [İi]lanı|ZEYİLNAME|[Zz]eyilname",
    "iptal": r"[İi]hale [İi]ptal|iptal edilmiştir",
    "dokuman_satin_alma": r"doküman(?:ı|ını)? satın al",
}

_TL = r"(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)\s*(?:-\s*)?(?:TL|TRY|₺|Türk Lirası)"


def _tl_to_float(s: str) -> float | None:
    try:
        return float(s.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def _money_after(text: str, label: str, window: int = 120) -> float | None:
    for m in re.finditer(label, text):
        seg = text[m.end(): m.end() + window]
        mm = re.search(r"₺\s*(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?)|" + _TL, seg)
        if mm:
            val = _tl_to_float(mm.group(1) or mm.group(2))
            if val and val >= 100:
                return val
    return None


def extract(text: str) -> dict:
    """Metinden yapılandırılmış gereksinim sözlüğü üretir."""
    text = text or ""
    belgeler = [{"kod": k, "ad": ad} for k, ad, p in BELGE_DESENLERI if re.search(p, text)]
    flags = {k: bool(re.search(p, text)) for k, p in FLAG_DESENLERI.items()}

    oranlar = [int(x) for x in re.findall(r"%\s*(\d{1,3})\s*(?:\([^)]{0,15}\)\s*)?oranından az olmamak", text)]
    is_deneyim_orani = max(oranlar) if oranlar else None

    yeterlik_maddeleri = len(set(re.findall(r"\b4\.\d+(?:\.\d+)*\.?", text)))
    mali_yeterlik_yok = bool(re.search(r"[Ee]konomik ve mali yeterliğe ilişkin bilgi, belge veya kriter belirtilmemiştir", text))
    mesleki_yeterlik_yok = bool(re.search(r"[Mm]esleki ve teknik yeterliğe ilişkin bilgi, belge veya kriter belirtilmemiştir", text))

    benzer = None
    m = re.search(r"benzer iş olarak kabul edilecek işler\s*:?\s*(?:4\.\d\.\d\.?\s*)?(.+?)(?=\n\s*\d+\s*[-.]\s|\Z)", text, re.S)
    if m:
        benzer = re.sub(r"\s+", " ", m.group(1)).strip()[:400]

    sure = None
    m = re.search(r"(?:Süresi/teslim tarihi|İşin süresi|Süresi)\s*:\s*([^\n]{3,250})", text)
    if m:
        sure = m.group(1).strip()

    muhammen = _money_after(text, r"[Mm]uhammen [Bb]edel(?:i|in)?") or _money_after(text, r"[Tt]ahmin(?:i|en) [Bb]edel(?:i)?")
    teminat = _money_after(text, r"[Gg]eçici [Tt]eminat(?:ı| miktarı| tutarı| bedeli)?", 80)

    # Katılım zorluğuna katkı yapan madde sayısı (risk skorunda kullanılır)
    agirlik = len(belgeler) + int(flags["sadece_yerli"]) + int(bool(is_deneyim_orani and is_deneyim_orani >= 50))

    return {
        "belgeler": belgeler,
        "belge_sayisi": len(belgeler),
        "is_deneyim_orani": is_deneyim_orani,
        "benzer_is_tanimi": benzer,
        "yeterlik_madde_sayisi": yeterlik_maddeleri,
        "mali_yeterlik_istenmiyor": mali_yeterlik_yok,
        "mesleki_yeterlik_istenmiyor": mesleki_yeterlik_yok,
        "sure": sure,
        "muhammen_bedel": muhammen,
        "gecici_teminat": teminat,
        "zorluk_puani": agirlik,
        **flags,
    }


def summary_lines(req: dict) -> list[str]:
    """Dashboard / bildirimler için okunabilir özet."""
    out = []
    if req.get("is_deneyim_orani"):
        out.append(f"İş deneyimi: teklif bedelinin en az %{req['is_deneyim_orani']} oranında")
    if req.get("numune") or any(b["kod"] == "numune" for b in req.get("belgeler", [])):
        out.append("Numune isteniyor")
    if req.get("sadece_yerli"):
        out.append("Sadece yerli istekliler katılabilir")
    if req.get("fiyat_disi_unsur"):
        out.append("Fiyat dışı unsurlar değerlendirilecek")
    if req.get("kismi_teklif_verilebilir"):
        out.append("Kısmi teklif verilebilir")
    if not req.get("mali_yeterlik_istenmiyor") and any(b["kod"] in ("bilanco", "is_hacmi", "banka_referans") for b in req.get("belgeler", [])):
        out.append("Ekonomik/mali yeterlik belgesi isteniyor")
    belgeler = [b["ad"] for b in req.get("belgeler", []) if b["kod"] not in ("is_deneyim", "numune")]
    if belgeler:
        out.append("Belgeler: " + ", ".join(belgeler))
    if req.get("muhammen_bedel"):
        out.append(f"Muhammen/tahmini bedel: {req['muhammen_bedel']:,.2f} TL".replace(",", "X").replace(".", ",").replace("X", "."))
    if req.get("gecici_teminat"):
        out.append(f"Geçici teminat: {req['gecici_teminat']:,.2f} TL".replace(",", "X").replace(".", ",").replace("X", "."))
    if req.get("sure"):
        out.append(f"Süre: {req['sure']}")
    return out
