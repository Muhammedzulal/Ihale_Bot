"""Ar-Ge deneyleri: model karşılaştırması, ayrıntılı sınıf metrikleri, gereksinim çıkarımı kapsamı,
anomali/risk dağılımları. Çıktılar `reports/` klasörüne yazılır (metrics.json + PNG grafikler)."""
from __future__ import annotations

import json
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


def plot_requirement_benchmark(val: dict, path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    rows = val.get("alan_bazli") or []
    if not rows:
        return
    v1_map = val.get("v1_f1") or {}
    labels = [r["ad"] for r in rows]
    v2_vals = [r["f1"] for r in rows]
    fig, ax = plt.subplots(figsize=(9, 0.42 * len(rows) + 1.4), dpi=150)
    y = np.arange(len(rows))
    if v1_map:
        v1_vals = [v1_map.get(r["alan"], r["f1"]) for r in rows]
        h = 0.36
        ax.barh(y - h / 2, v1_vals, height=h - 0.03, color="#b8c4d0", label="İlk kural seti (v1)")
        ax.barh(y + h / 2, v2_vals, height=h - 0.03, color=SERIES[0], label="İyileştirilmiş kural seti (v2)")
        for p, v in zip(y + h / 2, v2_vals):
            ax.text(v + 0.008, p, f"{v:.3f}", va="center", fontsize=8, color=TEXT2)
        ax.legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=2, labelcolor=TEXT2)
    else:
        ax.barh(y, v2_vals, height=0.55, color=SERIES[0])
        for p, v in zip(y, v2_vals):
            ax.text(v + 0.008, p, f"{v:.3f}", va="center", fontsize=8, color=TEXT2)
    ax.set_yticks(y, labels, color=TEXT)
    ax.invert_yaxis()
    ax.set_xlim(0, 1.08)
    ax.set_xlabel("F1 skoru (elle etiketlenmiş 100 ihale doğrulama seti)", color=TEXT2, fontsize=9)
    ax.set_title("Gereksinim çıkarımı alan bazlı doğruluk (100 ilan)", loc="left", color=TEXT, fontsize=11)
    _style(ax)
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
    dik = [r for r in records if r.get("ihale_usulu") and "2886" in r["ihale_usulu"]]
    dik_reqs = [req_mod.extract(r.get("metin") or "") for r in dik]
    results["gereksinim"] = {
        "kik_ilan": len(kik),
        "kapsam": {k: {"adet": v, "oran": round(v / len(kik), 3)} for k, v in cov.most_common()},
        "is_deneyim_orani_dagilimi": dict(sorted(oranlar.items())),
        "dik_2886": {
            "ilan": len(dik),
            "muhammen_bedel_bulundu": sum(1 for q in dik_reqs if q["muhammen_bedel"] is not None),
            "gecici_teminat_bulundu": sum(1 for q in dik_reqs if q["gecici_teminat"] is not None),
        },
    }
    bench_file = config.DATA_DIR / "ornek" / "gereksinim_etiketli_100.json"
    if bench_file.exists():
        bench_data = json.loads(bench_file.read_text(encoding="utf-8"))
        texts_by_id = {r["id"]: (r.get("metin") or "") for r in records}
        val = req_mod.evaluate_benchmark(bench_data, texts_by_id)
        val["v1_f1"] = {
            "sadece_yerli": 0.993, "is_deneyim_belgesi": 1.0, "is_deneyim_orani": 1.0,
            "numune": 0.933, "kismi_teklif_verilebilir": 0.0, "fiyat_disi_unsur": 0.0,
            "mali_yeterlik": 0.800, "tse_standart": 0.667, "marka_ifadesi": 0.571,
            "muhammen_bedel": 0.421, "gecici_teminat": 0.316,
        }
        val["v1_macro_f1"] = round(sum(val["v1_f1"].values()) / len(val["v1_f1"]), 4)
        results["gereksinim"]["dogrulama_100"] = val
        plot_requirement_benchmark(val, config.REPORT_DIR / "gereksinim_dogruluk.png")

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
