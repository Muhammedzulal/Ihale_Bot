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
    ("iso_22000", "ISO 22000 Gıda Güvenliği", r"ISO\s?22000|HACCP"),
    ("iso_10002", "ISO 10002 Müşteri Memnuniyeti", r"ISO\s?10002"),
    ("tse", "TSE / Türk Standartları belgesi", r"\bTSE\b|TSEK|Türk Standartları|\bTS\s*(?:EN\b|\d{3,}\b)|[Hh]izmet [Yy]eterlilik [Bb]elgesi"),
    ("ce", "CE uygunluk", r"\bCE\b(?: [Bb]elge| [İi]şaret| [Uu]ygunluk)?"),
    ("yetki_belgesi", "Yetki / faaliyet belgesi", r"[Yy]etki [Bb]elgesi|[Ff]aaliyet [Bb]elgesi"),
    ("yetkili_satici", "Yetkili satıcı / servis belgesi", r"[Yy]etkili [Ss]atıcı|[Yy]etkili [Ss]ervis|[Yy]etkili [Bb]ayi"),
    ("kapasite_raporu", "Kapasite raporu", r"[Kk]apasite [Rr]aporu"),
    ("sanayi_sicil", "Sanayi sicil belgesi", r"[Ss]anayi [Ss]icil"),
    ("uretim_izin", "Üretim izin / ruhsat", r"[Üü]retim [İi]zin|[İi]şletme [Kk]ayıt [Bb]elge|[Üü]retim [Rr]uhsat|[İi]şletme [Rr]uhsat"),
    ("oda_kaydi", "Oda kayıt belgesi", r"[Mm]eslek [Oo]dası|[Oo]dası [Bb]elgesi|odaya kayıtlı|[Oo]da [Kk]ayıt [Bb]elge"),
    ("bilanco", "Bilanço", r"[Bb]ilanço"),
    ("is_hacmi", "İş hacmi belgesi", r"[İi]ş hacmi|[Gg]elir[- ][Gg]ider [Tt]ablosu|tutarında ciro yaptığına"),
    ("banka_referans", "Banka referans mektubu", r"[Bb]anka [Rr]eferans"),
    ("teknik_personel", "Teknik personel taahhüdü", r"[Tt]eknik personel|[Aa]nahtar teknik personel"),
    ("makine_techizat", "Makine / teçhizat taahhüdü", r"[Mm]akine,? (?:ve )?teçhizat"),
    ("yerli_mali", "Yerli malı belgesi", r"[Yy]erli [Mm]alı [Bb]elgesi"),
    ("numune", "Numune", r"[Nn]umune sunulması[^\n.]{0,45}istenmektedir|[Nn]umune (?:verilecek|istenecek|teslim)|\n\s*NUMUNE\s*\n"),
    ("katalog", "Katalog / broşür", r"[Kk]atalog|[Bb]roşür"),
]

FLAG_DESENLERI: dict[str, str] = {
    "sadece_yerli": r"sadece yerli istekliler|YERLİ İSTEKLİLERDEN|gerçek kişi olması halinde T\.C\. vatandaşı olmak",
    "yabanci_katilabilir": r"yerli ve yabancı (?:tüm )?istekliler",
    "fiyat_disi_unsur": r"fiyat dışındaki unsurlar|fiyat dışı unsur",
    "sadece_fiyat": r"sadece fiyat esasına",
    "kismi_teklif_verilebilir": r"[Kk]ısm[iı]\s+teklif\s+verilebilir",
    "kismi_teklif_verilemez": r"[Kk]ısm[iı]\s+teklif\s+verilemez",
    "e_teklif": r"e-teklif|EKAP üzerinden",
    "sinir_deger": r"[Ss]ınır değer",
    "marka_ifadesi": r"\b[Mm]arka(?:sı|lı)?\b",
    "cevre_kriteri": r"[Çç]evreye duyarlı|[Ee]nerji verimli|[Ss]ıfır atık",
    "zeyilname": r"[Dd]üzeltme [İi]lanı|ZEYİLNAME|[Zz]eyilname",
    "iptal": r"[İi]hale [İi]ptal|iptal edilmiştir",
    "dokuman_satin_alma": r"doküman(?:ı|ını)? satın al",
}

_NUM = r"(?:\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:,\d{1,2})?)"
_TL = r"(" + _NUM + r")\s*(?:[.,-]+\s*)?(?:TL|TRY|₺|Türk Lirası)"
_MARKA_BOILERPLATE = re.compile(
    r"TÜRKAK\s+Akreditasyon\s+Markası|akreditasyon\s+markası|marka\s+ve\s+model\s+belirtilmeksizin",
    re.I,
)


def _tl_to_float(s: str) -> float | None:
    s = (s or "").strip()
    if not s:
        return None
    # İngilizce binlik ayırıcı: 1,230,000.00 veya 150,000,00
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?", s):
        s = s.replace(",", "")
    elif re.fullmatch(r"\d{1,3}(?:,\d{3})+,\d{2}", s):
        s = s[:-3].replace(",", "") + "." + s[-2:]
    else:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _money_after(text: str, label: str, window: int = 120) -> float | None:
    from .text import tr_lower
    low = tr_lower(text)
    stop_pat = r"şartname|doküman|dosya\s+bedeli" + (r"|ge[çc]ici\s+teminat" if "teminat" not in label else "")
    for m in re.finditer(label, low):
        seg = text[m.end(): m.end() + window]
        stop = re.search(stop_pat, tr_lower(seg))
        if stop:
            seg = seg[: stop.start()]
        mm = re.search(r"₺\s*(" + _NUM + r")|" + _TL, seg)
        if mm:
            val = _tl_to_float(mm.group(1) or mm.group(2))
            if val and val >= 100:
                return val
    return None


def _is_bond_pair(muh: float, tem: float) -> bool:
    """2886 DİK uyarınca geçici teminat; toplam muhammen bedelin %3'ü (Milli Emlak/Orman'da %10-%30)
    ya da aylık kira bedeli yazılmışsa çok yıllık toplamın %3'üdür."""
    if muh < 500 or tem < 50 or tem == muh:
        return False
    r = tem / muh
    if 0.025 <= r <= 0.35:
        return True
    # Aylık muhammen bedel + 1/2/3/5/10 yıllık %3 geçici teminat (ör. 36 ay * %3 = 1.08, 60 ay * %3 = 1.80)
    return any(abs(r - months * 0.03) <= 0.04 for months in (12, 24, 36, 48, 60, 120))


def _table_bedel_teminat(text: str) -> tuple[float | None, float | None]:
    """2886 tablo düzenindeki ilanlarda yan yana duran (Muhammen/Tahmini/Kira Bedeli, Geçici Teminat) çiftini bulur."""
    from .text import tr_lower
    low = tr_lower(text)
    cand_re = re.compile(
        r"₺\s*(" + _NUM + r")"
        r"|(" + _NUM + r")\s*(?:[.,-]+\s*)?(?:TL|TRY|₺)"
        r"|\b(\d{1,3}(?:\.\d{3})+(?:,\d{2})?|\d{1,3}(?:,\d{3})+(?:\.\d{2})?|\d{3,},\d{2})\b"
    )
    hdr_re = re.compile(
        r"(?:muhammen\s+bedel|tahmin(?:i|\s+edilen)[^\n]{0,35}bedel|(?:aylık|yıllık|\d+\s+yıllık)\s+kira\s+bedeli)"
        r"([\s\S]{0,120}?)ge[çc]ici\s+teminat"
    )
    for hdr in hdr_re.finditer(low):
        between = text[hdr.start(1): hdr.end(1)]
        # İki başlık arasında para tutarı varsa bu bir tablo başlığı değil, satır içi anahtar-değer çiftidir
        if re.search(r"₺\s*" + _NUM + r"|" + _TL, between):
            continue
        seg = text[hdr.end(): hdr.end() + 1200]
        vals: list[float] = []
        for cm in cand_re.finditer(seg):
            raw = cm.group(1) or cm.group(2) or cm.group(3)
            after = seg[cm.end(): cm.end() + 6]
            before = seg[max(0, cm.start() - 4): cm.start()]
            if re.match(r"^\.\d{4}", after) or re.search(r"\d{1,2}\.$", before):
                continue
            v = _tl_to_float(raw)
            if v is not None and v >= 50:
                vals.append(v)
        for k in range(len(vals) - 1):
            if 0.025 <= (vals[k + 1] / vals[k]) <= 0.35 and vals[k + 1] != vals[k]:
                return vals[k], vals[k + 1]
        for k in range(len(vals) - 1):
            if _is_bond_pair(vals[k], vals[k + 1]):
                return vals[k], vals[k + 1]
    return None, None


def extract(text: str) -> dict:
    """Metinden yapılandırılmış gereksinim sözlüğü üretir."""
    text = text or ""
    belgeler = [{"kod": k, "ad": ad} for k, ad, p in BELGE_DESENLERI if re.search(p, text)]
    flags = {k: bool(re.search(p, text)) for k, p in FLAG_DESENLERI.items()}

    # Kalite maddesindeki standart 'TÜRKAK Akreditasyon Markası' ibaresi marka şartı değildir
    if flags["marka_ifadesi"]:
        cleaned_marka = _MARKA_BOILERPLATE.sub(" ", text)
        flags["marka_ifadesi"] = bool(re.search(FLAG_DESENLERI["marka_ifadesi"], cleaned_marka))

    # Madde 5 'sadece fiyat esasına göre' diyorsa 4.1 başlığındaki şablon ifadesi fiyat dışı unsur sayılmaz
    if flags["fiyat_disi_unsur"] and flags["sadece_fiyat"] and not re.search(r"fiyatla birlikte fiyat dışındaki unsurlar", text):
        flags["fiyat_disi_unsur"] = False

    oranlar = [int(x) for x in re.findall(r"%\s*(\d{1,3})\s*(?:\([^)]{0,15}\)\s*)?oranından az olmamak", text)]
    is_deneyim_orani = max(oranlar) if oranlar else None

    yeterlik_maddeleri = len(set(re.findall(r"\b4\.\d+(?:\.\d+)*\.?", text)))
    mali_yeterlik_yok = bool(re.search(
        r"[Ee]konomik ve mali yeterl(?:i|ili)ğe ilişkin (?:bilgi,\s*)?belge veya kriter(?:ler)? belirtilmemiştir", text
    ))
    mesleki_yeterlik_yok = bool(re.search(
        r"[Mm]esleki ve teknik yeterl(?:i|ili)ğe ilişkin (?:bilgi,\s*)?belge veya kriter(?:ler)? belirtilmemiştir", text
    ))

    benzer = None
    m = re.search(r"benzer iş olarak kabul edilecek işler\s*:?\s*(?:4\.\d\.\d\.?\s*)?(.+?)(?=\n\s*\d+\s*[-.]\s|\Z)", text, re.S)
    if m:
        benzer = re.sub(r"\s+", " ", m.group(1)).strip()[:400]

    sure = None
    m = re.search(r"(?:Süresi/teslim tarihi|İşin süresi|Süresi)\s*:\s*([^\n]{3,250})", text)
    if m:
        sure = m.group(1).strip()

    muhammen = (
        _money_after(text, r"muhammen\s+bedel(?:i|in)?")
        or _money_after(text, r"tahmin(?:i|en|\s+edilen)[\s\S]{0,45}?bedel(?:i)?")
    )
    teminat = _money_after(text, r"ge[çc]ici\s+teminat(?:ı| miktarı| tutarı| bedeli)?(?:\s*\(%\s*\d+\))?", 90)
    t_muh, t_tem = _table_bedel_teminat(text)
    if t_muh is not None and t_tem is not None and (muhammen is None or teminat is None or teminat == muhammen):
        muhammen = muhammen if muhammen is not None else t_muh
        teminat = t_tem if (teminat is None or teminat == muhammen) else teminat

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


ALAN_ADLARI: dict[str, str] = {
    "sadece_yerli": "Sadece yerli istekli",
    "is_deneyim_belgesi": "İş deneyim belgesi",
    "is_deneyim_orani": "İş deneyimi oranı (%)",
    "numune": "Numune şartı",
    "kismi_teklif_verilebilir": "Kısmi teklif verilebilir",
    "fiyat_disi_unsur": "Fiyat dışı unsur",
    "mali_yeterlik": "Ekonomik/mali yeterlik",
    "tse_standart": "TSE / standart belgesi",
    "marka_ifadesi": "Marka ifadesi",
    "muhammen_bedel": "Muhammen/tahmini bedel (2886)",
    "gecici_teminat": "Geçici teminat tutarı (2886)",
}


def benchmark_predictions(text: str) -> dict:
    """Etiketli doğrulama setindeki alan şemasına göre çıkarım çıktısı döndürür."""
    q = extract(text)
    kodlar = {b["kod"] for b in q["belgeler"]}
    return {
        "sadece_yerli": bool(q["sadece_yerli"]),
        "is_deneyim_belgesi": "is_deneyim" in kodlar,
        "is_deneyim_orani": q["is_deneyim_orani"],
        "numune": "numune" in kodlar or bool(q.get("numune")),
        "kismi_teklif_verilebilir": bool(q["kismi_teklif_verilebilir"]),
        "fiyat_disi_unsur": bool(q["fiyat_disi_unsur"]),
        "mali_yeterlik": (not q["mali_yeterlik_istenmiyor"]) and bool(kodlar & {"bilanco", "is_hacmi", "banka_referans"}),
        "tse_standart": "tse" in kodlar,
        "marka_ifadesi": bool(q["marka_ifadesi"]),
        "muhammen_bedel": q["muhammen_bedel"],
        "gecici_teminat": q["gecici_teminat"],
    }


def evaluate_benchmark(dataset: list[dict], texts_by_id: dict[str, str]) -> dict:
    """Elle etiketlenmiş doğrulama seti (ör. 100 ilan) üzerinde alan bazlı Precision / Recall / F1 / Doğruluk hesaplar."""
    if not dataset:
        return {}
    fields = list(dataset[0]["etiketler"].keys())
    preds = {item["id"]: benchmark_predictions(texts_by_id.get(item["id"], "")) for item in dataset}
    rows = []
    for f in fields:
        tp = fp = fn = tn = 0
        for item in dataset:
            y = item["etiketler"][f]
            p = preds[item["id"]][f]
            if isinstance(y, bool):
                if y and p:
                    tp += 1
                elif not y and p:
                    fp += 1
                elif y and not p:
                    fn += 1
                else:
                    tn += 1
            else:
                ok = y is not None and p is not None and abs(float(y) - float(p)) <= max(1.0, abs(float(y)) * 0.001)
                if y is not None and ok:
                    tp += 1
                elif y is None and p is not None:
                    fp += 1
                elif y is not None and p is None:
                    fn += 1
                elif y is not None and p is not None and not ok:
                    fp += 1
                    fn += 1
                else:
                    tn += 1
        prec = tp / (tp + fp) if (tp + fp) else 1.0
        rec = tp / (tp + fn) if (tp + fn) else 1.0
        f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
        total = len(dataset)
        acc = (tp + tn) / total if total else 0.0
        rows.append({
            "alan": f,
            "ad": ALAN_ADLARI.get(f, f),
            "destek": tp + fn,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "tn": tn,
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "accuracy": round(acc, 4),
        })
    macro_p = round(sum(r["precision"] for r in rows) / len(rows), 4)
    macro_r = round(sum(r["recall"] for r in rows) / len(rows), 4)
    macro_f1 = round(sum(r["f1"] for r in rows) / len(rows), 4)
    micro_tp = sum(r["tp"] for r in rows)
    micro_fp = sum(r["fp"] for r in rows)
    micro_fn = sum(r["fn"] for r in rows)
    micro_p = micro_tp / (micro_tp + micro_fp) if (micro_tp + micro_fp) else 0.0
    micro_r = micro_tp / (micro_tp + micro_fn) if (micro_tp + micro_fn) else 0.0
    micro_f1 = 2 * micro_p * micro_r / (micro_p + micro_r) if (micro_p + micro_r) else 0.0
    return {
        "ilan_sayisi": len(dataset),
        "alan_sayisi": len(rows),
        "macro_precision": macro_p,
        "macro_recall": macro_r,
        "macro_f1": macro_f1,
        "micro_f1": round(micro_f1, 4),
        "alan_bazli": rows,
    }
