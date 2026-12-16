"""Şirket profili — ihale uygunluk değerlendirme motoru (OOP).

Şirketin sahip olduğu belgeler, iş deneyimi kapasitesi, faaliyet illeri,
ihale türleri ve anahtar kelimelerini ilanın NLP ile çıkarılmış şartlarıyla
karşılaştırarak 0-100 arası açıklanabilir bir uygunluk skoru ve aksiyon listesi üretir.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from ..analysis.requirements import BELGE_DESENLERI
from ..analysis.text import tr_lower, tr_upper

# Şirket profili ekranında seçilebilecek belge/sertifika kataloğu (meta kodlar hariç)
_META_DOC_CODES = {"is_deneyim", "numune", "katalog"}
BELGE_SECENEKLERI: dict[str, str] = {
    kod: ad for kod, ad, _ in BELGE_DESENLERI if kod not in _META_DOC_CODES
}


@dataclass
class MatchResult:
    ihale_id: str
    uygunluk_skoru: int
    karar: str  # "Uygun" | "Koşullu Uygun" | "Uygun Değil"
    karsilananlar: list[str] = field(default_factory=list)
    eksik_belgeler: list[str] = field(default_factory=list)
    engeller: list[str] = field(default_factory=list)
    uyarilar: list[str] = field(default_factory=list)
    eslesen_kelimeler: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


class EligibilityMatcher:
    """Şirket profiline göre ihale uygunluğunu değerlendiren kural + NLP tabanlı motor."""

    def evaluate(self, company: dict, tender: dict) -> MatchResult:
        req = tender.get("gereksinimler") or {}
        if isinstance(req, str):
            import json
            try:
                req = json.loads(req)
            except Exception:  # noqa: BLE001
                req = {}

        karsilananlar: list[str] = []
        eksik_belgeler: list[str] = []
        engeller: list[str] = []
        uyarilar: list[str] = []
        eslesen_kelimeler: list[str] = []

        has_scope_filter = bool(company.get("anahtar_kelimeler") or company.get("kategoriler"))
        score = 75 if has_scope_filter else 90

        # 1) Anahtar kelime ve sektör/kategori uyumu
        hay = tr_lower(
            " ".join(
                str(tender.get(k) or "")
                for k in ("baslik", "konu", "alt_kategori", "tahmini_kategori", "kurum")
            )
        )
        kws = [tr_lower(k.strip()) for k in (company.get("anahtar_kelimeler") or []) if k and k.strip()]
        if kws:
            matched = [k for k in kws if k in hay]
            if matched:
                eslesen_kelimeler = matched
                score += min(20, 10 + 5 * len(matched))
                karsilananlar.append(f"Faaliyet anahtar kelimeleri eşleşti: {', '.join(matched[:4])}")
            else:
                score -= 25
                uyarilar.append("Tanımlı anahtar kelimeler ilan metninde geçmiyor")

        comp_cats = set(company.get("kategoriler") or [])
        if comp_cats:
            t_cats = {tender.get("alt_kategori"), tender.get("tahmini_kategori")} - {None}
            if comp_cats & t_cats:
                score += 10
                karsilananlar.append(f"Hedef kategori eşleşti: {', '.join(sorted(comp_cats & t_cats))}")
            else:
                score -= 15
                uyarilar.append("İhale kategorisi şirketin hedef kategorileri dışında")

        # 2) İl ve İhale Türü uyumu
        comp_iller = {tr_upper(i) for i in (company.get("iller") or []) if i}
        tender_il = tr_upper(tender.get("il") or "")
        if comp_iller:
            if tender_il and tender_il in comp_iller:
                score += 5
                karsilananlar.append(f"Hedef il eşleşti ({tender.get('il')})")
            elif tender_il:
                score -= 20
                uyarilar.append(f"İhale ili ({tender.get('il')}) şirketin hedef illeri dışında")

        comp_turler = set(company.get("turler") or [])
        tender_tur = tender.get("ihale_turu")
        if comp_turler:
            if tender_tur in comp_turler:
                score += 5
                karsilananlar.append(f"İhale türü uyumlu ({tender_tur})")
            elif tender_tur:
                score -= 25
                uyarilar.append(f"İhale türü ({tender_tur}) şirket tercihleri dışında")

        # 3) Kesin / Kritik Katılım Şartları
        if req.get("sadece_yerli") and not company.get("yerli_istekli", True):
            score -= 50
            engeller.append("İhale yalnızca yerli isteklilere açık (şirket profili yabancı)")
        elif req.get("sadece_yerli"):
            karsilananlar.append("Yerli istekli şartı karşılanıyor")

        ido = req.get("is_deneyim_orani")
        max_ido = int(company.get("max_is_deneyim_orani", 50))
        if ido is not None:
            if ido <= max_ido:
                karsilananlar.append(f"İş deneyimi oranı karşılanıyor (istenen %{ido}, kapasite %{max_ido})")
            else:
                score -= 30
                engeller.append(f"İş deneyimi oranı aşıyor (istenen %{ido}, şirket kapasitesi %{max_ido})")

        req_docs = req.get("belgeler") or []
        req_codes = {b.get("kod"): b.get("ad") or BELGE_SECENEKLERI.get(b.get("kod"), b.get("kod")) for b in req_docs if b.get("kod")}

        needs_numune = bool(req.get("numune") or "numune" in req_codes)
        if needs_numune:
            if company.get("numune_verebilir", True):
                karsilananlar.append("Numune sunumu sağlanabilir")
            else:
                score -= 20
                engeller.append("İhalede numune isteniyor (şirket profili numune sunamıyor)")

        needs_mali = (not req.get("mali_yeterlik_istenmiyor", True)) and bool({"bilanco", "is_hacmi"} & set(req_codes))
        if needs_mali:
            if company.get("mali_yeterlik_var", True):
                karsilananlar.append("Ekonomik ve mali yeterlik şartı karşılanıyor")
            else:
                score -= 25
                engeller.append("Bilanço / iş hacmi (mali yeterlik) isteniyor")

        # 4) Sertifika ve Belge Eşleştirmesi
        company_docs = set(company.get("belgeler") or [])
        cert_penalties = 0
        for kod, ad in req_codes.items():
            if kod in _META_DOC_CODES or kod in ("bilanco", "is_hacmi"):
                continue
            if kod in company_docs:
                karsilananlar.append(f"Belge mevcut: {ad}")
            else:
                eksik_belgeler.append(ad)
                cert_penalties += 12
        score -= min(36, cert_penalties)

        # 5) Risk eşiği
        risk_val = tender.get("risk_skoru")
        max_risk = int(company.get("max_risk", 80))
        if risk_val is not None and risk_val > max_risk:
            score -= 15
            uyarilar.append(f"Katılım zorluğu ({risk_val:.0f}/100) şirket eşiğini ({max_risk}) aşıyor")

        final_score = max(0, min(100, int(round(score))))
        if engeller or final_score < 45:
            karar = "Uygun Değil"
        elif eksik_belgeler or final_score < 75:
            karar = "Koşullu Uygun"
        else:
            karar = "Uygun"

        return MatchResult(
            ihale_id=str(tender.get("id") or ""),
            uygunluk_skoru=final_score,
            karar=karar,
            karsilananlar=karsilananlar,
            eksik_belgeler=eksik_belgeler,
            engeller=engeller,
            uyarilar=uyarilar,
            eslesen_kelimeler=eslesen_kelimeler,
        )

    def rank_tenders(
        self,
        company: dict,
        tenders: list[dict],
        min_score: int = 0,
        limit: int = 100,
    ) -> list[dict]:
        """İhaleleri şirket uygunluk skoruna göre değerlendirir ve en uygundan başlayarak sıralar."""
        ranked = []
        for t in tenders:
            res = self.evaluate(company, t)
            if res.uygunluk_skoru >= min_score:
                ranked.append({**t, "uygunluk": res.to_dict()})
        ranked.sort(key=lambda x: (-x["uygunluk"]["uygunluk_skoru"], x.get("risk_skoru") or 0))
        return ranked[:limit]
