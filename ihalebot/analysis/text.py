"""Türkçe metin ön işleme yardımcıları."""
from __future__ import annotations

import re

_TR_LOWER = str.maketrans({"I": "ı", "İ": "i"})

STOPWORDS = set("""
ve veya ile için bir bu şu o da de ki mi mu mı mü ama fakat ancak gibi kadar olan olarak olup
olacak olacaktır edilecek edilecektir yapılacak yapılacaktır alınacak alınacaktır alınacaktir
yaptırılacak yaptırılacaktır satın alım alımı alımları işi işleri hizmeti hizmet adet kalem
tarafından üzere göre ait her tüm daha en çok az sonra önce ise ihale ihalesi ihaleye ilan
idare idaresi idarenin yılı yıl kg lt ton m2 m3 no sayılı madde maddesi
""".split())


_TR_UPPER = str.maketrans({"i": "İ", "ı": "I"})


def tr_upper(s: str) -> str:
    return (s or "").translate(_TR_UPPER).upper()


def tr_lower(s: str) -> str:
    return (s or "").translate(_TR_LOWER).lower()


def normalize(s: str) -> str:
    """Küçük harf, sayıları/noktalama işaretlerini atar, gereksiz kelimeleri çıkarır."""
    s = tr_lower(s)
    s = re.sub(r"https?://\S+", " ", s)
    s = re.sub(r"\d+", " ", s)
    s = re.sub(r"[^\wçğıöşü]+", " ", s)
    return " ".join(w for w in s.split() if len(w) > 1 and w not in STOPWORDS)


def model_input(rec: dict, mode: str = "konu") -> str:
    """Modellere verilecek metin. Deneylerde farklı girdi seviyeleri karşılaştırılır.

    * ``baslik``: yalnızca ilan başlığı
    * ``konu``: başlık + ihale konusu işin adı/niteliği (varsayılan)
    * ``tam``: başlık + konu + ilk 3000 karakter metin
    """
    parts = [rec.get("baslik") or ""]
    if mode in ("konu", "tam"):
        parts.append(rec.get("konu") or "")
    if mode == "tam":
        parts.append((rec.get("metin") or "")[:3000])
    return normalize(" ".join(parts))
