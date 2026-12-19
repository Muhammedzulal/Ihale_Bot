"""Komut satırı arayüzü.

Örnekler:
    python -m ihalebot collect --pages 20          # ilan.gov.tr'den yeni ihaleleri çek
    python -m ihalebot collect --mode playwright   # API engellenirse tarayıcı üzerinden çek
    python -m ihalebot import data/ihale_export.json
    python -m ihalebot analyze                     # NLP/ML analizini çalıştır
    python -m ihalebot experiment                  # Ar-Ge deneyleri + rapor (reports/)
    python -m ihalebot fiyat                       # EKAP sonuç CSV'si ile fiyat/kırım prototipi
    python -m ihalebot notify --dry-run            # bildirimleri önizle
    python -m ihalebot run                         # collect + analyze + notify
    python -m ihalebot schedule --hours 6          # 6 saatte bir otomatik çalıştır
    python -m ihalebot sartname sartname.pdf       # PDF/DOCX şartname analizi (opsiyonel OCR)
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path


def _print(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2, default=str))


def cmd_collect(a):
    from .collector import collect
    r = collect(max_pages=a.pages, mode=a.mode, incremental=not a.full, headless=not a.show)
    r.pop("yeni_idler", None)
    _print(r)


def cmd_import(a):
    from .collector import import_export
    r = import_export(a.path)
    r.pop("yeni_idler", None)
    _print(r)


def cmd_analyze(a):
    from .analysis import run_analysis
    _print(run_analysis(retrain=not a.no_train))


def cmd_experiment(a):
    from .analysis.experiments import run_experiments
    _print(run_experiments(folds=a.folds))


def cmd_fiyat(a):
    from . import config
    from .analysis.price import PriceModel, analyze_results, load_results_csv, plot_price_analysis
    src = Path(a.csv) if a.csv else None
    out = analyze_results(src, folds=a.folds)
    if a.grafik:
        df = load_results_csv(src)
        plot_path = config.REPORT_DIR / "fiyat_kirim_prototip.png"
        plot_price_analysis(df, plot_path)
        out["grafik"] = str(plot_path)
    if a.yaklasik_maliyet:
        df = load_results_csv(src)
        model = PriceModel().fit(df, folds=a.folds)
        out["tahmin"] = model.predict(
            ihale_turu=a.tur,
            yaklasik_maliyet=a.yaklasik_maliyet,
            alt_kategori=a.kategori,
            teklif_sayisi=a.teklif_sayisi,
            il=a.il,
        )
    _print(out)


def cmd_notify(a):
    from .notify import (
        discover_telegram_chat_id,
        notify,
        notify_companies,
        notify_deadlines,
        send_daily_digest,
        send_test_notification,
    )
    if a.check_bot:
        _print(discover_telegram_chat_id())
        return
    if a.test:
        _print(send_test_notification(kanal=a.kanal))
        return
    if a.hatirlatma:
        r = notify_deadlines(days_ahead=a.gun, dry_run=a.dry_run)
        if a.dry_run:
            for p in r.pop("onizleme", []):
                print(f"--- [HATIRLATMA] {p['sirket']} ({p['kalan']})\n{p['mesaj']}\n")
        else:
            r.pop("onizleme", None)
        _print(r)
        return
    if a.ozet:
        r = send_daily_digest(min_uygunluk=a.min_uygunluk, limit=a.limit, kanal=a.kanal, dry_run=a.dry_run)
        if a.dry_run:
            for o in r.get("ozetler", []):
                print(f"--- [ÖZET] {o['sirket']}\n{o['mesaj']}\n")
        _print(r)
        return
    r = notify(dry_run=a.dry_run, limit=a.limit)
    rc = notify_companies(dry_run=a.dry_run, limit=a.limit)
    if a.dry_run:
        for p in r.pop("onizleme", [])[: a.limit]:
            print(f"--- [{p['kanal']}] {p['kural']}\n{p['mesaj']}\n")
        for p in rc.pop("onizleme", [])[: a.limit]:
            print(f"--- [ŞİRKET:{p['sirket']}] {p['kural']} (%{p['uygunluk_skoru']})\n{p['mesaj']}\n")
    else:
        r.pop("onizleme", None)
        rc.pop("onizleme", None)
    _print({"genel": r, "sirketler": rc})


def run_once(pages: int = 10, mode: str = "requests") -> dict:
    from .analysis import run_analysis
    from .collector import collect
    from .notify import notify, notify_companies, notify_deadlines
    c = collect(max_pages=pages, mode=mode)
    yeni_idler = c.pop("yeni_idler")
    an = run_analysis(retrain=True) if c["yeni"] else {"atlandi": "yeni kayıt yok"}
    n = notify(ids=yeni_idler) if c["yeni"] else {"gonderilen": 0}
    nc = notify_companies(ids=yeni_idler) if c["yeni"] else {"gonderilen": 0}
    nh = notify_deadlines(days_ahead=3)
    return {
        "toplama": c,
        "analiz": an,
        "bildirim": {k: v for k, v in n.items() if k != "onizleme"},
        "sirket_bildirim": {k: v for k, v in nc.items() if k != "onizleme"},
        "hatirlatma": {k: v for k, v in nh.items() if k != "onizleme"},
    }


def cmd_run(a):
    _print(run_once(a.pages, a.mode))


def cmd_schedule(a):
    log = logging.getLogger("schedule")
    try:
        from apscheduler.schedulers.blocking import BlockingScheduler
    except ImportError:
        BlockingScheduler = None
    job = lambda: log.info("Periyodik çalışma sonucu: %s", run_once(a.pages, a.mode))  # noqa: E731
    job()
    if BlockingScheduler:
        sch = BlockingScheduler(timezone="Europe/Istanbul")
        sch.add_job(job, "interval", hours=a.hours, max_instances=1, coalesce=True)
        log.info("APScheduler başlatıldı: %s saatte bir. Durdurmak için Ctrl+C.", a.hours)
        sch.start()
    else:
        log.info("APScheduler yüklü değil; basit döngü ile %s saatte bir çalışılacak.", a.hours)
        while True:
            time.sleep(a.hours * 3600)
            job()


def cmd_sartname(a):
    from .analysis import analyze_text
    from .collector.documents import extract_text_with_info
    p = Path(a.path)
    info = extract_text_with_info(p.read_bytes(), p.name, use_ocr=not a.no_ocr)
    text = info["metin"]
    if not text.strip():
        raise SystemExit(f"Metin çıkarılamadı: {info.get('uyari') or 'boş dosya'}")
    r = analyze_text(text)
    r["metin_uzunlugu"] = len(text)
    r["metin_yontemi"] = info["yontem"]
    r["ocr_kullanildi"] = info["ocr_kullanildi"]
    _print(r)


def cmd_stats(a):
    from . import db
    with db.connect() as conn:
        s = db.stats(conn)
    _print({k: s[k] for k in ("toplam", "aktif", "kurum_sayisi", "anomali", "tur", "risk_seviye")})


def cmd_bot(a):
    from .notify.telegram_bot import TelegramBotHandler
    TelegramBotHandler().poll_forever()


def cmd_piyasa(a):
    from .collector.ihaleglobal_api import ihaleglobal_client
    if a.il:
        _print(ihaleglobal_client.get_province_summary(a.il, yil=a.yil))
    else:
        _print(ihaleglobal_client.get_overview(yil=a.yil))


def main(argv=None):
    p = argparse.ArgumentParser(prog="ihalebot", description="İhale Bot — ilan.gov.tr ihale takip ve analiz aracı")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("collect", help="ilan.gov.tr'den ihale çek")
    s.add_argument("--pages", type=int, default=10, help="sayfa sayısı (sayfa başına 20 ilan)")
    s.add_argument("--mode", choices=["requests", "playwright"], default="requests")
    s.add_argument("--full", action="store_true", help="artımlı değil, tüm sayfaları yeniden işle")
    s.add_argument("--show", action="store_true", help="playwright modunda tarayıcıyı göster")
    s.set_defaults(func=cmd_collect)

    s = sub.add_parser("import", help="tarayıcı dışa aktarımı JSON'unu içe al")
    s.add_argument("path")
    s.set_defaults(func=cmd_import)

    s = sub.add_parser("analyze", help="gereksinim/kategori/benzerlik/anomali/risk analizi")
    s.add_argument("--no-train", action="store_true", help="kayıtlı modeli kullan, yeniden eğitme")
    s.set_defaults(func=cmd_analyze)

    s = sub.add_parser("experiment", help="model karşılaştırma deneyleri ve Ar-Ge raporu")
    s.add_argument("--folds", type=int, default=5)
    s.set_defaults(func=cmd_experiment)

    s = sub.add_parser("fiyat", help="EKAP sonuç CSV'si üzerinden fiyat/kırım oranı analizi (prototip)")
    s.add_argument("csv", nargs="?", default=None, help="EKAP sonuç CSV yolu (boş = örnek veri seti)")
    s.add_argument("--folds", type=int, default=5)
    s.add_argument("--grafik", action="store_true", help="reports/fiyat_kirim_prototip.png grafiğini üret")
    s.add_argument("--yaklasik-maliyet", type=float, default=None, help="tekil tahmin için yaklaşık maliyet (TL)")
    s.add_argument("--tur", default="Mal Alımı", help="tekil tahmin için ihale türü")
    s.add_argument("--kategori", default="Bilgisayar ve Bilişim Ekipmanları", help="tekil tahmin için alt kategori")
    s.add_argument("--teklif-sayisi", type=int, default=5, help="tekil tahmin için beklenen teklif sayısı")
    s.add_argument("--il", default="ANKARA", help="tekil tahmin için il")
    s.set_defaults(func=cmd_fiyat)

    s = sub.add_parser("piyasa", help="İhaleGlobal Açık Veri API'den canlı EKAP tenzilat/rekabet/il özeti")
    s.add_argument("--il", default=None, help="il bazlı tam piyasa özeti (ör. ANKARA)")
    s.add_argument("--yil", type=int, default=None, help="yıl filtresi (ör. 2025, 2026)")
    s.set_defaults(func=cmd_piyasa)

    s = sub.add_parser("notify", help="bildirim gönder, hatırlatma veya günlük özet üret")
    s.add_argument("--dry-run", action="store_true", help="göndermeden eşleşen bildirimleri önizle")
    s.add_argument("--limit", type=int, default=5, help="tek seferde gönderilecek/önizlenecek en fazla bildirim")
    s.add_argument("--test", action="store_true", help="tek mesajlık canlı demo/test bildirimi gönder")
    s.add_argument("--kanal", choices=["telegram", "email"], default="telegram", help="--test veya --ozet için kanal")
    s.add_argument("--check-bot", action="store_true", help="Telegram bot bağlantısını ve chat_id bilgisini sorgula")
    s.add_argument("--hatirlatma", action="store_true", help="son teklif tarihi yaklaşan takip ihaleleri için hatırlatma")
    s.add_argument("--gun", type=int, default=3, help="--hatirlatma için kalan gün eşiği (varsayılan 3)")
    s.add_argument("--ozet", action="store_true", help="şirketler için günlük uygun ihale özeti (daily digest)")
    s.add_argument("--min-uygunluk", type=int, default=65, help="--ozet için en düşük uygunluk skoru")
    s.set_defaults(func=cmd_notify)

    for name, fn, h in (("run", cmd_run, "collect + analyze + notify"), ("schedule", cmd_schedule, "periyodik çalıştır")):
        s = sub.add_parser(name, help=h)
        s.add_argument("--pages", type=int, default=10)
        s.add_argument("--mode", choices=["requests", "playwright"], default="requests")
        if name == "schedule":
            s.add_argument("--hours", type=float, default=6)
        s.set_defaults(func=fn)

    s = sub.add_parser("sartname", help="PDF/DOCX/TXT şartname analizi")
    s.add_argument("path")
    s.add_argument("--no-ocr", action="store_true", help="taranmış PDF'lerde OCR denemesini kapat")
    s.set_defaults(func=cmd_sartname)

    s = sub.add_parser("stats", help="veri tabanı özeti")
    s.set_defaults(func=cmd_stats)

    s = sub.add_parser("bot", help="interaktif Telegram botunu (/help, /ara, /uygun) başlat")
    s.set_defaults(func=cmd_bot)

    a = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    a.func(a)


if __name__ == "__main__":
    main()
