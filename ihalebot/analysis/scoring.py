"""Benzerlik, anomali tespiti ve risk / katılım zorluğu skorlaması."""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .text import model_input

# ------------------------------------------------------------------ benzerlik


class SimilarityIndex:
    """TF-IDF kosinüs benzerliği ile benzer ihale arama."""

    def __init__(self, records: list[dict], mode: str = "konu"):
        self.ids = [r["id"] for r in records]
        self.records = records
        self.vec = TfidfVectorizer(ngram_range=(1, 2), min_df=1, sublinear_tf=True)
        self.M = self.vec.fit_transform([model_input(r, mode) for r in records])
        self.mode = mode

    def neighbours(self, k: int = 5, min_score: float = 0.25) -> dict[str, list[dict]]:
        out = {}
        n = self.M.shape[0]
        for start in range(0, n, 500):  # bellek için parça parça
            S = cosine_similarity(self.M[start:start + 500], self.M)
            for row, sims in enumerate(S):
                i = start + row
                sims[i] = -1
                top = np.argpartition(-sims, min(k, n - 1))[: k + 1]
                top = sorted(top, key=lambda j: -sims[j])
                out[self.ids[i]] = [{"id": self.ids[j], "skor": round(float(sims[j]), 3)}
                                    for j in top if sims[j] >= min_score][:k]
        return out

    def query(self, text: str, k: int = 10) -> list[dict]:
        from .text import normalize
        q = self.vec.transform([normalize(text)])
        sims = cosine_similarity(q, self.M)[0]
        top = np.argsort(-sims)[:k]
        return [{"id": self.ids[j], "skor": round(float(sims[j]), 3)} for j in top if sims[j] > 0]


# ------------------------------------------------------------------ özellikler

def _days_between(a: str | None, b: str | None) -> float | None:
    try:
        d1 = datetime.strptime(a[:10], "%Y-%m-%d")
        d2 = datetime.strptime(b[:10], "%Y-%m-%d")
        return (d2 - d1).days
    except (TypeError, ValueError):
        return None


FEATURES = ["ilan_suresi_gun", "metin_uzunlugu_log", "belge_sayisi", "is_deneyim_orani",
            "yeterlik_madde_sayisi", "numune", "marka_ifadesi", "fiyat_disi_unsur", "mali_yeterlik"]

FEATURE_ADLARI = {
    "ilan_suresi_gun": "ilan süresi (gün)",
    "metin_uzunlugu_log": "ilan metni uzunluğu",
    "belge_sayisi": "istenen belge sayısı",
    "is_deneyim_orani": "iş deneyimi oranı",
    "yeterlik_madde_sayisi": "yeterlik madde sayısı",
    "numune": "numune şartı",
    "marka_ifadesi": "marka ifadesi",
    "fiyat_disi_unsur": "fiyat dışı unsur",
    "mali_yeterlik": "mali yeterlik şartı",
}


def features(rec: dict, req: dict) -> dict:
    sure = _days_between(rec.get("yayin_tarihi"), rec.get("ihale_tarihi"))
    return {
        "ilan_suresi_gun": sure,
        "metin_uzunlugu_log": math.log1p(len(rec.get("metin") or "")),
        "belge_sayisi": req.get("belge_sayisi", 0),
        "is_deneyim_orani": req.get("is_deneyim_orani") or 0,
        "yeterlik_madde_sayisi": req.get("yeterlik_madde_sayisi", 0),
        "numune": int(bool(req.get("numune") or any(b["kod"] == "numune" for b in req.get("belgeler", [])))),
        "marka_ifadesi": int(bool(req.get("marka_ifadesi"))),
        "fiyat_disi_unsur": int(bool(req.get("fiyat_disi_unsur"))),
        "mali_yeterlik": int(not req.get("mali_yeterlik_istenmiyor", True)),
    }


BINARY = {"numune", "marka_ifadesi", "fiyat_disi_unsur", "mali_yeterlik"}


def is_ek_duyuru(rec: dict) -> bool:
    """Düzeltme (zeyilname) ve iptal ilanları kendi başına bir ihale değildir."""
    kat = (rec.get("kategori") or "") + " " + (rec.get("alt_kategori") or "")
    bas = (rec.get("baslik") or "").lower()
    return "Zeyilname" in kat or "İptal" in kat or bas.startswith(("düzeltme ilanı", "iptal ilanı", "ihale iptal"))


def is_kik(rec: dict) -> bool:
    return bool(rec.get("ihale_usulu") and "4734" in rec["ihale_usulu"]
                and rec.get("ihale_turu") in ("Mal Alımı", "Kiralama ve Hizmet Alımı", "Yapım İşi")
                and not is_ek_duyuru(rec))


# ------------------------------------------------------------------ anomali

def detect_anomalies(records: list[dict], reqs: dict[str, dict], neighbours: dict[str, list[dict]],
                     contamination: float = 0.05) -> dict[str, dict]:
    """KİK (4734) ilanlarında IsolationForest + kural tabanlı anomali tespiti.

    İstatistiksel kısım: aynı ihale türündeki ilanlara göre olağandışı özellik kombinasyonları.
    Kural kısmı: kısa ilan süresi, marka ifadesi, olası ihale bölme (aynı idare, çok benzer konu).
    """
    results: dict[str, dict] = {}
    kik = [r for r in records if is_kik(r)]
    by_id = {r["id"]: r for r in records}

    # Olası ihale bölme: aynı kurum, ≥0.8 benzerlik, ≥2 başka ilan (zeyilnameler hariç)
    bolme = {}
    for r in kik:
        same = [n for n in neighbours.get(r["id"], [])
                if n["skor"] >= 0.8 and by_id.get(n["id"], {}).get("kurum") == r.get("kurum")
                and by_id.get(n["id"], {}).get("ihale_turu") == r.get("ihale_turu")]
        if len(same) >= 2:
            bolme[r["id"]] = len(same)

    for tur in {r["ihale_turu"] for r in kik}:
        grp = [r for r in kik if r["ihale_turu"] == tur]
        if len(grp) < 30:
            continue
        F = [features(r, reqs[r["id"]]) for r in grp]
        sure_med = float(np.nanmedian([f["ilan_suresi_gun"] for f in F if f["ilan_suresi_gun"] is not None] or [0]))
        X = np.array([[f[k] if f[k] is not None else sure_med for k in FEATURES] for f in F], dtype=float)
        mu, sd = X.mean(axis=0), X.std(axis=0) + 1e-9
        Z = (X - mu) / sd
        iso = IsolationForest(n_estimators=300, contamination=contamination, random_state=42).fit(Z)
        scores = -iso.score_samples(Z)  # büyük = daha anormal
        flags = iso.predict(Z) == -1
        smin, smax = scores.min(), scores.max()
        for i, r in enumerate(grp):
            reasons = []
            if flags[i]:
                top = np.argsort(-np.abs(Z[i]))[:3]
                for j in top:
                    name = FEATURES[j]
                    if abs(Z[i, j]) < 1.5 or name == "marka_ifadesi":
                        continue
                    if name in BINARY:
                        if X[i, j] == 1:
                            reasons.append(f"{tur} ilanlarında nadir görülen şart: {FEATURE_ADLARI[name]} "
                                           f"(ilanların %{mu[j] * 100:.0f}'inde var)")
                        continue
                    yon = "yüksek" if Z[i, j] > 0 else "düşük"
                    deger = math.expm1(X[i, j]) if name == "metin_uzunlugu_log" else X[i, j]
                    ort = math.expm1(mu[j]) if name == "metin_uzunlugu_log" else mu[j]
                    reasons.append(f"Olağandışı {yon} {FEATURE_ADLARI[name]}: {deger:.0f} ({tur} ortalaması {ort:.0f})")
            f = F[i]
            if f["ilan_suresi_gun"] is not None and 0 <= f["ilan_suresi_gun"] < 7:
                reasons.append(f"Çok kısa ilan süresi: {f['ilan_suresi_gun']:.0f} gün")
            if f["marka_ifadesi"]:
                reasons.append("Metinde marka ifadesi geçiyor (4734/12: teknik şartnamede kural olarak marka belirtilemez) — kontrol edilmeli")
            if r["id"] in bolme:
                reasons.append(f"Olası ihale bölme: aynı idarenin çok benzer konulu {bolme[r['id']]} ilanı daha var")
            norm = float((scores[i] - smin) / (smax - smin + 1e-9))
            results[r["id"]] = {
                "anomali_skoru": round(norm, 3),
                "anomali_mi": int(bool(flags[i]) or r["id"] in bolme or (f["ilan_suresi_gun"] is not None and 0 <= f["ilan_suresi_gun"] < 7)),
                "anomali_nedenleri": reasons,
                "ozellikler": f,
            }
    return results


# ------------------------------------------------------------------ risk skoru

def risk_score(rec: dict, req: dict, anomaly: dict | None) -> dict:
    """0-100 arası 'katılım zorluğu / risk' skoru ve gerekçeleri.

    Firma bakış açısıyla: yüksek skor = teklif hazırlaması zor veya dikkat gerektiren ihale.
    """
    pts, reasons = 0, []
    sure = _days_between(rec.get("yayin_tarihi"), rec.get("ihale_tarihi"))
    if sure is not None:
        if sure < 10:
            pts += 20; reasons.append(f"Teklif hazırlama süresi kısa ({sure} gün)")
        elif sure < 15:
            pts += 10; reasons.append(f"Teklif hazırlama süresi sınırlı ({sure} gün)")
    ido = req.get("is_deneyim_orani")
    if ido:
        if ido >= 80:
            pts += 25; reasons.append(f"Çok yüksek iş deneyimi şartı (%{ido})")
        elif ido >= 50:
            pts += 15; reasons.append(f"Yüksek iş deneyimi şartı (%{ido})")
        elif ido >= 25:
            pts += 5
    if req.get("numune") or any(b["kod"] == "numune" for b in req.get("belgeler", [])):
        pts += 10; reasons.append("Numune isteniyor")
    ekstra = [b for b in req.get("belgeler", []) if b["kod"] not in ("is_deneyim", "numune", "yerli_mali")]
    if len(ekstra) > 1:
        p = min(20, 5 * (len(ekstra) - 1)); pts += p
        reasons.append(f"{len(ekstra)} farklı belge/sertifika isteniyor")
    if not req.get("mali_yeterlik_istenmiyor", True) and any(b["kod"] in ("bilanco", "is_hacmi") for b in req.get("belgeler", [])):
        pts += 10; reasons.append("Ekonomik ve mali yeterlik belgesi isteniyor")
    if req.get("fiyat_disi_unsur"):
        pts += 10; reasons.append("Fiyat dışı unsurlar değerlendirilecek")
    if req.get("marka_ifadesi") and is_kik(rec):
        pts += 5; reasons.append("Marka ifadesi geçiyor")
    if anomaly and anomaly.get("anomali_mi"):
        pts += 15; reasons.append("Anomali tespit edildi")
    pts = min(100, pts)
    seviye = "Düşük" if pts < 25 else "Orta" if pts < 50 else "Yüksek"
    return {"risk_skoru": float(pts), "risk_seviye": seviye, "risk_nedenleri": reasons}


def market_density(records: list[dict], gun: int = 30) -> dict[str, int]:
    """Her alt kategori için son `gun` gündeki ilan sayısı (piyasa yoğunluğu göstergesi)."""
    if not records:
        return {}
    last = max(r["yayin_tarihi"] for r in records if r.get("yayin_tarihi"))
    cnt = defaultdict(int)
    for r in records:
        d = _days_between(r.get("yayin_tarihi"), last)
        if d is not None and d <= gun and r.get("alt_kategori"):
            cnt[r["alt_kategori"]] += 1
    return dict(cnt)
