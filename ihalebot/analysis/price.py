"""EKAP sonuç ilanları üzerinden fiyat, kırım oranı ve rekabet analizi prototipi.

Not: ilan.gov.tr aktif ihale ilanlarında yaklaşık maliyet ve sonuç bedeli yayımlanmadığından
bu modül EKAP sonuç ilanı şemasına uygun CSV dosyalarıyla (örnek prototip verisi veya
kullanıcının yüklediği gerçek EKAP dışa aktarımı) çalışır.
"""
from __future__ import annotations

import io
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import KFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from .. import config

DEFAULT_RESULTS_CSV = config.DATA_DIR / "ornek" / "ekap_sonuc_ornek.csv"
REQUIRED_COLUMNS = {"ihale_turu", "yaklasik_maliyet", "sozlesme_bedeli"}
ASIRI_DUSUK_ESIK_YUZDE = 25.0


def _to_numeric_tr(series: pd.Series) -> pd.Series:
    """Hem standart (1250000.50) hem Türkçe (1.250.000,50) sayı biçimlerini float'a çevirir."""
    if pd.api.types.is_numeric_dtype(series):
        return pd.to_numeric(series, errors="coerce")

    def parse_one(val: Any) -> float:
        if pd.isna(val):
            return float("nan")
        s = str(val).strip().replace("TL", "").replace("₺", "").replace(" ", "")
        if not s:
            return float("nan")
        if "," in s and "." in s:
            s = s.replace(".", "").replace(",", ".")
        elif "," in s:
            s = s.replace(",", ".")
        try:
            return float(s)
        except ValueError:
            return float("nan")

    return series.map(parse_one)


def load_results_csv(source: Path | str | bytes | None = None) -> pd.DataFrame:
    """EKAP sonuç CSV'sini okuyup kırım oranı ve tasarruf alanlarını hesaplar."""
    if source is None:
        source = DEFAULT_RESULTS_CSV
    if isinstance(source, bytes):
        text = source.decode("utf-8-sig", errors="replace")
        sep = ";" if text.splitlines()[0].count(";") > text.splitlines()[0].count(",") else ","
        df = pd.read_csv(io.StringIO(text), sep=sep)
    else:
        p = Path(source)
        if not p.exists():
            raise FileNotFoundError(f"Sonuç CSV dosyası bulunamadı: {p}")
        first_line = p.read_text(encoding="utf-8-sig", errors="replace").splitlines()[0]
        sep = ";" if first_line.count(";") > first_line.count(",") else ","
        df = pd.read_csv(p, sep=sep, encoding="utf-8-sig")

    df.columns = [c.strip().lower() for c in df.columns]
    missing = REQUIRED_COLUMNS - set(df.columns)
    if missing:
        raise ValueError(f"CSV dosyasında zorunlu sütunlar eksik: {', '.join(sorted(missing))}")

    df = df.copy()
    df["yaklasik_maliyet"] = _to_numeric_tr(df["yaklasik_maliyet"])
    df["sozlesme_bedeli"] = _to_numeric_tr(df["sozlesme_bedeli"])
    df = df[(df["yaklasik_maliyet"] > 0) & (df["sozlesme_bedeli"] > 0)].copy()
    if df.empty:
        raise ValueError("Geçerli yaklaşık maliyet ve sözleşme bedeli içeren kayıt bulunamadı.")

    if "alt_kategori" not in df.columns:
        df["alt_kategori"] = "Genel"
    else:
        df["alt_kategori"] = df["alt_kategori"].fillna("Genel").astype(str).str.strip().replace("", "Genel")

    if "il" not in df.columns:
        df["il"] = "BELİRTİLMEMİŞ"
    else:
        df["il"] = df["il"].fillna("BELİRTİLMEMİŞ").astype(str).str.strip().replace("", "BELİRTİLMEMİŞ")

    if "teklif_sayisi" not in df.columns:
        df["teklif_sayisi"] = 5
    else:
        df["teklif_sayisi"] = pd.to_numeric(df["teklif_sayisi"], errors="coerce").fillna(5).clip(lower=1)

    if "gecerli_teklif_sayisi" not in df.columns:
        df["gecerli_teklif_sayisi"] = df["teklif_sayisi"]
    else:
        df["gecerli_teklif_sayisi"] = pd.to_numeric(df["gecerli_teklif_sayisi"], errors="coerce").fillna(
            df["teklif_sayisi"]
        ).clip(lower=1)

    df["ihale_turu"] = df["ihale_turu"].fillna("Belirtilmemiş").astype(str).str.strip()
    df["kirim_orani"] = ((df["yaklasik_maliyet"] - df["sozlesme_bedeli"]) / df["yaklasik_maliyet"]) * 100.0
    df["tasarruf_tl"] = df["yaklasik_maliyet"] - df["sozlesme_bedeli"]
    df["asiri_dusuk_sinyal"] = df["kirim_orani"] >= ASIRI_DUSUK_ESIK_YUZDE
    return df.reset_index(drop=True)


def _feature_frame(df: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "ihale_turu": df["ihale_turu"].astype(str),
        "alt_kategori": df["alt_kategori"].astype(str),
        "il": df["il"].astype(str),
        "log_ym": np.log1p(df["yaklasik_maliyet"].astype(float)),
        "teklif_sayisi": df["teklif_sayisi"].astype(float),
    })


def _make_pipeline(estimator) -> Pipeline:
    pre = ColumnTransformer(
        transformers=[
            ("cat", OneHotEncoder(handle_unknown="ignore"), ["ihale_turu", "alt_kategori", "il"]),
            ("num", StandardScaler(), ["log_ym", "teklif_sayisi"]),
        ]
    )
    return Pipeline([("pre", pre), ("reg", estimator)])


def summarize_results(df: pd.DataFrame) -> dict[str, Any]:
    """Kırım oranı, rekabet (teklif sayısı) ve tasarruf özet istatistiklerini döndürür."""
    corr = None
    if len(df) >= 3 and df["teklif_sayisi"].nunique() > 1 and df["kirim_orani"].nunique() > 1:
        corr = round(float(df["teklif_sayisi"].corr(df["kirim_orani"])), 3)

    tur_bazli = []
    for tur, grp in df.groupby("ihale_turu"):
        tur_bazli.append({
            "ihale_turu": str(tur),
            "adet": int(len(grp)),
            "ortalama_kirim": round(float(grp["kirim_orani"].mean()), 2),
            "medyan_kirim": round(float(grp["kirim_orani"].median()), 2),
            "ortalama_teklif": round(float(grp["teklif_sayisi"].mean()), 2),
            "toplam_sozlesme": round(float(grp["sozlesme_bedeli"].sum()), 2),
        })
    tur_bazli.sort(key=lambda x: -x["adet"])

    kat_bazli = []
    for kat, grp in df.groupby("alt_kategori"):
        kat_bazli.append({
            "alt_kategori": str(kat),
            "adet": int(len(grp)),
            "ortalama_kirim": round(float(grp["kirim_orani"].mean()), 2),
            "ortalama_teklif": round(float(grp["teklif_sayisi"].mean()), 2),
        })
    kat_bazli.sort(key=lambda x: -x["ortalama_kirim"])

    return {
        "kayit_sayisi": int(len(df)),
        "ortalama_kirim_orani": round(float(df["kirim_orani"].mean()), 2),
        "medyan_kirim_orani": round(float(df["kirim_orani"].median()), 2),
        "std_kirim_orani": round(float(df["kirim_orani"].std(ddof=0)), 2),
        "ortalama_teklif_sayisi": round(float(df["teklif_sayisi"].mean()), 2),
        "medyan_teklif_sayisi": round(float(df["teklif_sayisi"].median()), 1),
        "toplam_yaklasik_maliyet": round(float(df["yaklasik_maliyet"].sum()), 2),
        "toplam_sozlesme_bedeli": round(float(df["sozlesme_bedeli"].sum()), 2),
        "toplam_tasarruf": round(float(df["tasarruf_tl"].sum()), 2),
        "asiri_dusuk_esik": ASIRI_DUSUK_ESIK_YUZDE,
        "asiri_dusuk_adet": int(df["asiri_dusuk_sinyal"].sum()),
        "teklif_kirim_korelasyon": corr,
        "tur_bazli": tur_bazli,
        "kategori_bazli": kat_bazli,
    }


def evaluate_price_models(df: pd.DataFrame, folds: int = 5) -> dict[str, Any]:
    """Kırım oranı tahmini için 3 regresyon modelini K-katlı CV ile karşılaştırır."""
    X = _feature_frame(df)
    y = df["kirim_orani"].astype(float).to_numpy()
    n_splits = max(2, min(folds, len(df)))
    kf = KFold(n_splits=n_splits, shuffle=True, random_state=42)

    candidates = [
        ("Taban (Ortalama)", DummyRegressor(strategy="mean")),
        ("Ridge Regresyon", Ridge(alpha=3.0)),
        ("Random Forest", RandomForestRegressor(n_estimators=120, max_depth=8, min_samples_leaf=2, random_state=42)),
    ]

    modeller = []
    for ad, est in candidates:
        preds = np.zeros(len(df), dtype=float)
        for tr, va in kf.split(X):
            pipe = _make_pipeline(est)
            pipe.fit(X.iloc[tr], y[tr])
            preds[va] = pipe.predict(X.iloc[va])
        mae = float(mean_absolute_error(y, preds))
        rmse = float(math.sqrt(mean_squared_error(y, preds)))
        r2 = float(r2_score(y, preds)) if len(df) >= 3 else 0.0
        modeller.append({
            "model": ad,
            "mae": round(mae, 2),
            "rmse": round(rmse, 2),
            "r2": round(r2, 3),
        })

    # En düşük MAE'ye sahip öğrenen modeli seç (taban hariç)
    en_iyi = min(modeller[1:], key=lambda m: m["mae"])
    return {"folds": n_splits, "modeller": modeller, "en_iyi": en_iyi}


class PriceModel:
    """EKAP sonuç verisi üzerinde eğitilen kırım oranı ve sözleşme bedeli tahmin modeli."""

    def __init__(self) -> None:
        self.pipe: Pipeline | None = None
        self.df: pd.DataFrame | None = None
        self.eval_report: dict[str, Any] | None = None
        self.model_name: str = "Ridge Regresyon"
        self.residual_std: float = 3.0

    def fit(self, df: pd.DataFrame, folds: int = 5) -> "PriceModel":
        self.df = df.copy()
        self.eval_report = evaluate_price_models(df, folds=folds)
        best = self.eval_report["en_iyi"]["model"]
        self.model_name = best
        est = (
            RandomForestRegressor(n_estimators=120, max_depth=8, min_samples_leaf=2, random_state=42)
            if best == "Random Forest"
            else Ridge(alpha=3.0)
        )
        X = _feature_frame(df)
        y = df["kirim_orani"].astype(float).to_numpy()
        self.pipe = _make_pipeline(est)
        self.pipe.fit(X, y)
        self.residual_std = max(1.0, float(self.eval_report["en_iyi"]["rmse"]))
        return self

    def predict(
        self,
        ihale_turu: str,
        yaklasik_maliyet: float,
        alt_kategori: str = "Genel",
        teklif_sayisi: int = 5,
        il: str = "ANKARA",
    ) -> dict[str, Any]:
        if self.pipe is None or self.df is None or self.eval_report is None:
            raise RuntimeError("Model henüz eğitilmedi; önce fit() çağırın.")
        if yaklasik_maliyet <= 0:
            raise ValueError("Yaklaşık maliyet 0'dan büyük olmalıdır.")
        row = pd.DataFrame([{
            "ihale_turu": ihale_turu,
            "alt_kategori": alt_kategori or "Genel",
            "il": il or "ANKARA",
            "log_ym": math.log1p(float(yaklasik_maliyet)),
            "teklif_sayisi": float(max(1, teklif_sayisi)),
        }])
        kirim = float(np.clip(self.pipe.predict(row)[0], 0.0, 55.0))
        alt = round(max(0.0, kirim - self.residual_std), 2)
        ust = round(min(60.0, kirim + self.residual_std), 2)
        sozlesme = float(yaklasik_maliyet) * (1.0 - kirim / 100.0)
        tasarruf = float(yaklasik_maliyet) - sozlesme

        sub = self.df[self.df["ihale_turu"] == ihale_turu]
        if alt_kategori and (sub["alt_kategori"] == alt_kategori).any():
            sub = sub[sub["alt_kategori"] == alt_kategori]

        return {
            "girdi": {
                "ihale_turu": ihale_turu,
                "alt_kategori": alt_kategori,
                "il": il,
                "yaklasik_maliyet": round(float(yaklasik_maliyet), 2),
                "teklif_sayisi": int(teklif_sayisi),
            },
            "tahmini_kirim_orani": round(kirim, 2),
            "guven_araligi_kirim": [alt, ust],
            "tahmini_sozlesme_bedeli": round(sozlesme, 2),
            "tahmini_tasarruf": round(tasarruf, 2),
            "asiri_dusuk_risk": kirim >= ASIRI_DUSUK_ESIK_YUZDE,
            "benzer_sonuc_sayisi": int(len(sub)),
            "benzer_ortalama_kirim": round(float(sub["kirim_orani"].mean()), 2) if len(sub) else None,
            "model": self.model_name,
            "model_mae": self.eval_report["en_iyi"]["mae"],
            "model_r2": self.eval_report["en_iyi"]["r2"],
        }


def analyze_results(source: Path | str | bytes | None = None, folds: int = 5) -> dict[str, Any]:
    """Tek çağrıda CSV yükler, özet istatistikleri ve regresyon CV sonuçlarını döndürür."""
    df = load_results_csv(source)
    return {
        "prototip_notu": "EKAP sonuç şeması prototipi — gerçek EKAP sonuç CSV'si yüklenerek doğrudan çalıştırılabilir.",
        "ozet": summarize_results(df),
        "model_degerlendirme": evaluate_price_models(df, folds=folds),
    }


def plot_price_analysis(df: pd.DataFrame, path: Path | str) -> None:
    """Rapor ve sunum için kırım oranı vs rekabet (teklif sayısı) grafiğini üretir."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    tur_renk = {
        "Mal Alımı": "#257de0",
        "Kiralama ve Hizmet Alımı": "#f47230",
        "Yapım İşi": "#00b894",
    }
    fallback = ["#257de0", "#f47230", "#00b894", "#f2a600"]
    text_c, text2, grid_c = "#191919", "#666666", "#e6e6e6"
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.0), dpi=150)

    # Sol: İhale türüne göre ortalama kırım oranı
    grp = df.groupby("ihale_turu")["kirim_orani"].agg(["mean", "std"]).sort_values("mean")
    y = np.arange(len(grp))
    colors = [tur_renk.get(t, fallback[i % len(fallback)]) for i, t in enumerate(grp.index)]
    stds = grp["std"].fillna(0)
    bars = ax1.barh(y, grp["mean"], xerr=stds, color=colors, height=0.55, ecolor="#777777", capsize=3)
    ax1.set_yticks(y, grp.index, color=text_c, fontsize=9)
    ax1.set_xlabel("Ortalama kırım oranı (%)", color=text2, fontsize=9)
    ax1.set_title("Türe göre kırım oranı (ort. ± std)", loc="left", color=text_c, fontsize=10.5)
    max_x = float((grp["mean"] + stds).max())
    ax1.set_xlim(0, max_x + 5.5)
    for b, val, sd in zip(bars, grp["mean"], stds):
        ax1.text(val + sd + 0.6, b.get_y() + b.get_height() / 2, f"%{val:.1f}", va="center", fontsize=8.5, color=text_c)

    # Sağ: Teklif sayısı vs Kırım oranı (rekabet etkisi)
    for idx, (tur, sub) in enumerate(df.groupby("ihale_turu")):
        c = tur_renk.get(tur, fallback[idx % len(fallback)])
        ax2.scatter(sub["teklif_sayisi"], sub["kirim_orani"], alpha=0.75, s=34,
                    color=c, label=tur, edgecolors="white", linewidth=0.4)
    if len(df) >= 3 and df["teklif_sayisi"].nunique() > 1:
        coef = np.polyfit(df["teklif_sayisi"], df["kirim_orani"], 1)
        xs = np.linspace(df["teklif_sayisi"].min(), df["teklif_sayisi"].max(), 50)
        ax2.plot(xs, np.polyval(coef, xs), color="#333333", linestyle="--", linewidth=1.4, label="Eğilim")
    ax2.set_xlabel("Teklif sayısı (rekabet)", color=text2, fontsize=9)
    ax2.set_ylabel("Kırım oranı (%)", color=text2, fontsize=9)
    ax2.set_title("Rekabet arttıkça kırım oranı (prototip)", loc="left", color=text_c, fontsize=10.5)
    ax2.legend(frameon=False, fontsize=7.5, loc="lower right", labelcolor=text2)

    for ax in (ax1, ax2):
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        ax.spines["bottom"].set_color(grid_c)
        ax.spines["left"].set_color(grid_c)
        ax.tick_params(colors=text2, labelsize=8.5, length=0)
        ax.grid(color=grid_c, linewidth=0.7)
        ax.set_axisbelow(True)

    fig.tight_layout()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)
