"""Ar-Ge deneyleri: model karşılaştırması, ayrıntılı sınıf metrikleri, gereksinim çıkarımı kapsamı,
anomali/risk dağılımları. Çıktılar `reports/` klasörüne yazılır (metrics.json + PNG grafikler)."""
from __future__ import annotations

import logging
from collections import Counter

from .. import config, db
from . import requirements as req_mod
from .classifier import best_config, detailed_report, dump, evaluate
from .scoring import is_ek_duyuru, is_kik

log = logging.getLogger(__name__)

# Varsayılan doğrulanmış kategorik palet (dataviz referans paleti, ilk 3 slot)
SERIES = ["#257de0", "#f47230", "#00b894"]
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"
GIRDI_AD = {"baslik": "Yalnız başlık", "konu": "Başlık + konu", "tam": "Başlık + konu + tam metin"}


def _style(ax):
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=TEXT2, labelsize=9, length=0)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def plot_model_comparison(results: dict, target: str, path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    rows = [r for r in results["deneyler"] if r["hedef"] == target]
    models = list(dict.fromkeys(r["model"] for r in rows))
    modes = list(dict.fromkeys(r["girdi"] for r in rows))
    fig, ax = plt.subplots(figsize=(9, 0.9 * len(models) + 1.4), dpi=150)
    h = 0.8 / len(modes)
    y = np.arange(len(models))
    for k, mode in enumerate(modes):
        vals = [next(r["macro_f1"] for r in rows if r["model"] == m and r["girdi"] == mode) for m in models]
        pos = y + (k - (len(modes) - 1) / 2) * h
        ax.barh(pos, vals, height=h - 0.04, color=SERIES[k], label=GIRDI_AD.get(mode, mode))
        for p, v in zip(pos, vals):
            ax.text(v + 0.005, p, f"{v:.3f}", va="center", fontsize=8, color=TEXT2)
    ax.set_yticks(y, models, color=TEXT)
    ax.invert_yaxis()
    ax.set_xlim(0, 1.05)
    ax.set_xlabel("Macro F1 (5 katlı çapraz doğrulama)", color=TEXT2, fontsize=9)
    hedef_ad = "ihale alt kategorisi" if target == "alt_kategori" else "ihale türü"
    ax.set_title(f"Model karşılaştırması — {hedef_ad}", loc="left", color=TEXT, fontsize=11)
    _style(ax)
    ax.legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=3, labelcolor=TEXT2)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def plot_daily(conn, path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    s = db.stats(conn)
    import pandas as pd
    turler = ["Mal Alımı", "Kiralama ve Hizmet Alımı", "Yapım İşi"]
    son = max(g["gun"] for g in s["gunluk"])
    # Son 28 gün, takvim günü olarak (ilan olmayan günler 0)
    gunler = [d.strftime("%Y-%m-%d") for d in pd.date_range(end=son, periods=28)]
    fig, ax = plt.subplots(figsize=(9, 3.6), dpi=150)
    for k, t in enumerate(turler):
        m = {r["gun"]: r["sayi"] for r in s["gunluk_tur"] if r["tur"] == t}
        vals = [m.get(g, 0) for g in gunler]
        ax.plot(range(len(gunler)), vals, color=SERIES[k], linewidth=2, label=t)
        ax.text(len(gunler) - 1 + 0.2, vals[-1], t, color=TEXT2, fontsize=8, va="center")
    step = 7
    ax.set_xticks(range(len(gunler) - 1, -1, -step), [f"{g[8:]}.{g[5:7]}" for g in gunler][::-step])
    ax.set_xlim(-0.5, len(gunler) + 4)
    ax.set_title("Günlük yayımlanan ihale ilanı sayısı — son 28 gün, hâlâ yayında olan ilanlar",
                 loc="left", color=TEXT, fontsize=11)
    _style(ax)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.grid(axis="x", visible=False)
    ax.legend(frameon=False, fontsize=8, loc="upper left", labelcolor=TEXT2)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def run_experiments(folds: int = 5) -> dict:
    with db.connect() as conn:
        records = db.all_ihaleler(conn)
        analiz = {r["ihale_id"]: dict(r) for r in conn.execute("SELECT * FROM analizler")}
        plot_daily(conn, config.REPORT_DIR / "gunluk_ilan.png")
    if len(records) < 100:
        raise SystemExit("Deney için en az 100 kayıt gerekli.")

    results = evaluate(records, folds=folds)
    best = best_config(results, "alt_kategori")
    results["en_iyi"] = best
    results["ayrinti"] = detailed_report(records, "alt_kategori", best["girdi"], best["model"], folds)
    for t in ("alt_kategori", "ihale_turu"):
        plot_model_comparison(results, t, config.REPORT_DIR / f"model_karsilastirma_{t}.png")

    # Gereksinim çıkarımı kapsamı (KİK ilanları)
    kik = [r for r in records if is_kik(r)]
    reqs = [req_mod.extract(r.get("metin") or "") for r in kik]
    cov = Counter()
    for q in reqs:
        for b in q["belgeler"]:
            cov[b["ad"]] += 1
        for k in ("sadece_yerli", "fiyat_disi_unsur", "kismi_teklif_verilebilir", "marka_ifadesi", "e_teklif"):
            cov[k] += int(q[k])
        cov["is_deneyim_orani_bulundu"] += int(q["is_deneyim_orani"] is not None)
    oranlar = Counter(q["is_deneyim_orani"] for q in reqs if q["is_deneyim_orani"])
    results["gereksinim"] = {
        "kik_ilan": len(kik),
        "kapsam": {k: {"adet": v, "oran": round(v / len(kik), 3)} for k, v in cov.most_common()},
        "is_deneyim_orani_dagilimi": dict(sorted(oranlar.items())),
    }

    an = [a for a in analiz.values()]
    results["anomali"] = {
        "incelenen_kik": len(kik),
        "anomali": sum(1 for a in an if a["anomali_mi"]),
        "ek_duyuru_haric": sum(1 for r in records if is_ek_duyuru(r)),
    }
    results["risk"] = dict(Counter(a["risk_seviye"] for a in an if a["risk_seviye"]))
    results["veri_ozeti"] = {
        "toplam": len(records),
        "tarih_araligi": [min(r["yayin_tarihi"] for r in records if r["yayin_tarihi"]),
                          max(r["yayin_tarihi"] for r in records if r["yayin_tarihi"])],
        "tur": dict(Counter(r["ihale_turu"] or "Belirtilmemiş" for r in records).most_common()),
        "usul": dict(Counter(r["ihale_usulu"] or "Belirtilmemiş" for r in records).most_common(8)),
        "il_sayisi": len({r["il"] for r in records if r["il"]}),
        "kurum_sayisi": len({r["kurum"] for r in records if r["kurum"]}),
    }
    dump(results, config.REPORT_DIR / "metrics.json")
    log.info("Deney sonuçları reports/ klasörüne yazıldı.")
    return {"en_iyi": best, "veri": results["veri"], "rapor": str(config.REPORT_DIR / "metrics.json")}
