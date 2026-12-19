"""Kullanıcı kriterlerine uyan yeni ihaleler için Telegram / e-posta bildirimi.

Kurallar `config/bildirim_kurallari.json` dosyasında tanımlanır:

    [
      {"ad": "Yazılım ihaleleri",
       "anahtar_kelimeler": ["yazılım", "lisans", "bilgi sistemi"],
       "iller": [],                       # boş = tüm iller
       "turler": ["Mal Alımı", "Kiralama ve Hizmet Alımı"],
       "kategoriler": [],
       "max_risk": 100,
       "kanallar": ["telegram", "email"]}
    ]
"""
from __future__ import annotations

import json
import logging
import smtplib
import time
from datetime import datetime
from email.mime.text import MIMEText

from .. import config, db
from ..analysis.requirements import summary_lines
from ..analysis.text import tr_lower, tr_upper

log = logging.getLogger(__name__)


def load_rules() -> list[dict]:
    if not config.NOTIFY_RULES_FILE.exists():
        return []
    return json.loads(config.NOTIFY_RULES_FILE.read_text(encoding="utf-8"))


def save_rules(rules: list[dict]) -> None:
    config.NOTIFY_RULES_FILE.parent.mkdir(parents=True, exist_ok=True)
    config.NOTIFY_RULES_FILE.write_text(json.dumps(rules, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def matches(rec: dict, rule: dict) -> bool:
    hay = tr_lower(" ".join(str(rec.get(k) or "") for k in ("baslik", "konu", "kurum", "alt_kategori")))
    kws = [tr_lower(k) for k in rule.get("anahtar_kelimeler") or []]
    if kws and not any(k in hay for k in kws):
        return False
    if rule.get("iller") and (rec.get("il") or "") not in [tr_upper(i) for i in rule["iller"]]:
        return False
    if rule.get("turler") and rec.get("ihale_turu") not in rule["turler"]:
        return False
    if rule.get("kategoriler") and rec.get("alt_kategori") not in rule["kategoriler"] \
            and rec.get("tahmini_kategori") not in rule["kategoriler"]:
        return False
    if rule.get("max_risk") is not None and (rec.get("risk_skoru") or 0) > rule["max_risk"]:
        return False
    if rec.get("ihale_tarihi") and rec["ihale_tarihi"] < datetime.now().strftime("%Y-%m-%d %H:%M"):
        return False  # tarihi geçmiş ihale
    return True


def format_message(rec: dict, rule_name: str, html: bool = True, uygunluk: dict | None = None) -> str:
    if html:
        from html import escape
        rec = {k: escape(v) if isinstance(v, str) else v for k, v in rec.items()}
    b = (lambda s: f"<b>{s}</b>") if html else (lambda s: s)
    lines = [
        f"🔔 {b('Yeni ihale')} — {rule_name}",
        f"{b(rec.get('baslik', ''))}",
        f"🏛 {rec.get('kurum') or '-'} ({rec.get('il') or '-'})",
        f"📂 {rec.get('ihale_turu') or '-'} / {rec.get('alt_kategori') or rec.get('tahmini_kategori') or '-'}",
        f"📅 İhale tarihi: {rec.get('ihale_tarihi') or '-'}   IKN: {rec.get('ikn') or '-'}",
    ]
    if uygunluk:
        lines.append(f"🎯 Şirket uygunluğu: {b(str(uygunluk['uygunluk_skoru']) + '/100')} ({uygunluk['karar']})")
        if uygunluk.get("eksik_belgeler"):
            lines.append(f"📋 Eksik belgeler: {', '.join(uygunluk['eksik_belgeler'][:3])}")
    if rec.get("risk_skoru") is not None:
        lines.append(f"⚠️ Katılım zorluğu: {rec.get('risk_seviye')} ({rec['risk_skoru']:.0f}/100)")
    if rec.get("gereksinimler"):
        lines += [f"• {s}" for s in summary_lines(rec["gereksinimler"])[:4]]
    lines.append(rec.get("url") or "")
    return "\n".join(lines)


def send_telegram(text: str, chat_id: str | None = None) -> None:
    import requests
    config.reload_env()
    cid = chat_id or config.TELEGRAM_CHAT_ID
    if not (config.TELEGRAM_BOT_TOKEN and cid):
        raise RuntimeError("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID tanımlı değil (.env dosyasını kontrol edin)")
    r = requests.post(f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage",
                      data={"chat_id": cid, "text": text, "parse_mode": "HTML",
                            "disable_web_page_preview": True}, timeout=20)
    r.raise_for_status()


def discover_telegram_chat_id(token: str | None = None) -> dict:
    """BotFather token'ı doğrulayıp bota mesaj atan son sohbetlerin chat_id bilgisini döndürür."""
    import requests
    config.reload_env()
    tok = token or config.TELEGRAM_BOT_TOKEN
    if not tok:
        raise RuntimeError("TELEGRAM_BOT_TOKEN tanımlı değil (.env dosyasına ekleyin)")
    me = requests.get(f"https://api.telegram.org/bot{tok}/getMe", timeout=15)
    me.raise_for_status()
    bot_info = me.json().get("result") or {}
    upd = requests.get(f"https://api.telegram.org/bot{tok}/getUpdates", timeout=15)
    upd.raise_for_status()
    chats = []
    seen = set()
    for item in reversed(upd.json().get("result") or []):
        msg = item.get("message") or item.get("channel_post") or item.get("my_chat_member") or {}
        chat = msg.get("chat") or {}
        cid = str(chat.get("id") or "")
        if cid and cid not in seen:
            seen.add(cid)
            ad = " ".join(filter(None, [chat.get("title"), chat.get("first_name"), chat.get("last_name"),
                                        f"@{chat['username']}" if chat.get("username") else None]))
            chats.append({"chat_id": cid, "ad": ad or cid, "tip": chat.get("type")})
    return {"bot_kullanici_adi": bot_info.get("username"), "bot_adi": bot_info.get("first_name"), "sohbetler": chats}


def send_test_notification(kanal: str = "telegram", chat_id: str | None = None) -> dict:
    """Veri tabanından örnek bir aktif ihaleyi (yoksa demo kaydını) seçip tek mesajlık demo bildirimi gönderir."""
    config.reload_env()
    sample = None
    rule_name = "Demo Bildirim Testi"
    rules = load_rules()
    with db.connect() as conn:
        rows = [r[0] for r in conn.execute(
            "SELECT id FROM ihaleler WHERE ihale_tarihi >= ? LIMIT 80",
            (datetime.now().strftime("%Y-%m-%d %H:%M"),),
        )]
        for iid in rows:
            rec = db.get_ihale(conn, iid)
            if not rec:
                continue
            for rule in rules:
                if matches(rec, rule):
                    sample, rule_name = rec, f"{rule['ad']} (Test)"
                    break
            if sample:
                break
        if not sample and rows:
            sample = db.get_ihale(conn, rows[0])
    if not sample:
        sample = {
            "id": "demo",
            "baslik": "Bilişim Altyapısı ve Sunucu Donanımı Alımı (Demo)",
            "kurum": "ÖRNEK KAMU İDARESİ",
            "il": "ANKARA",
            "ihale_turu": "Mal Alımı",
            "alt_kategori": "Bilgisayar ve Bilişim Ekipmanları",
            "ihale_tarihi": "2026-12-28 10:30",
            "ikn": "2026/999999",
            "risk_skoru": 15.0,
            "risk_seviye": "Düşük",
            "gereksinimler": {"is_deneyim_orani": 25, "sadece_yerli": True, "belgeler": []},
            "url": "https://www.ilan.gov.tr",
        }
    if kanal == "telegram":
        cid = chat_id or config.TELEGRAM_CHAT_ID
        if not cid and config.TELEGRAM_BOT_TOKEN:
            disc = discover_telegram_chat_id(config.TELEGRAM_BOT_TOKEN)
            if disc["sohbetler"]:
                cid = disc["sohbetler"][0]["chat_id"]
        send_telegram(format_message(sample, rule_name, html=True), chat_id=cid)
        return {"durum": "gönderildi", "kanal": "telegram", "chat_id": cid, "ihale_id": sample.get("id"),
                "baslik": sample.get("baslik")}
    if kanal == "email":
        send_email(f"[İhale Bot Test] {sample['baslik'][:70]}", format_message(sample, rule_name, html=False))
        return {"durum": "gönderildi", "kanal": "email", "alici": config.MAIL_TO, "ihale_id": sample.get("id"),
                "baslik": sample.get("baslik")}
    raise ValueError(f"Desteklenmeyen bildirim kanalı: {kanal}")


def send_email(subject: str, body: str, to_addr: str | None = None) -> None:
    config.reload_env()
    recipient = to_addr or config.MAIL_TO
    if not (config.SMTP_HOST and recipient):
        raise RuntimeError("SMTP_HOST / alıcı e-posta tanımlı değil (.env dosyasını veya şirket profilini kontrol edin)")
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"], msg["From"], msg["To"] = subject, config.SMTP_USER or recipient, recipient
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=30) as s:
        s.starttls()
        if config.SMTP_USER:
            s.login(config.SMTP_USER, config.SMTP_PASS)
        s.send_message(msg)


def notify(ids: list[str] | None = None, dry_run: bool = False, limit: int | None = None) -> dict:
    """Kurallara uyan ve daha önce bildirilmemiş ihaleleri gönderir.

    `ids` verilirse yalnızca bu ihaleler (ör. son çekimde gelen yeni ilanlar) değerlendirilir.
    `limit` verilirse en fazla bu kadar bildirim gönderilir / önizlenir (canlı demoda taşmayı önler).
    """
    config.reload_env()
    rules = load_rules()
    if not rules:
        log.info("Bildirim kuralı yok (%s).", config.NOTIFY_RULES_FILE)
        return {"gonderilen": 0, "eslesen": 0}
    sent, errors, matched, preview = 0, 0, 0, []
    stop = False
    with db.connect() as conn:
        if ids is None:
            ids = [r[0] for r in conn.execute("SELECT id FROM ihaleler WHERE ihale_tarihi >= ?",
                                              (datetime.now().strftime("%Y-%m-%d %H:%M"),))]
        for iid in ids:
            if stop:
                break
            rec = db.get_ihale(conn, iid)
            if not rec:
                continue
            for rule in rules:
                if stop or not matches(rec, rule):
                    continue
                for kanal in rule.get("kanallar", ["telegram"]):
                    if db.already_notified(conn, iid, kanal, rule["ad"]):
                        continue
                    matched += 1
                    if dry_run:
                        if limit is None or len(preview) < limit:
                            preview.append({"ihale_id": iid, "kanal": kanal, "kural": rule["ad"],
                                            "baslik": rec.get("baslik"), "kurum": rec.get("kurum"),
                                            "il": rec.get("il"), "mesaj": format_message(rec, rule["ad"], False)})
                        continue
                    try:
                        if kanal == "telegram":
                            if sent > 0:
                                time.sleep(0.3)
                            send_telegram(format_message(rec, rule["ad"]))
                        elif kanal == "email":
                            send_email(f"[İhale Bot] {rec['baslik'][:80]}", format_message(rec, rule["ad"], False))
                        db.mark_notified(conn, iid, kanal, rule["ad"])
                        sent += 1
                        if limit is not None and sent >= limit:
                            stop = True
                            break
                    except Exception as e:  # noqa: BLE001
                        errors += 1
                        log.warning("Bildirim gönderilemedi (%s): %s", kanal, e)
                        if limit is not None and errors >= 3 and sent == 0:
                            stop = True
                            break
    return {"gonderilen": sent, "eslesen": matched, "hata": errors, "onizleme": preview}


def notify_companies(ids: list[str] | None = None, dry_run: bool = False, limit: int | None = None) -> dict:
    """Kayıtlı şirketlerin veri tabanındaki kurallarına ve uygunluk skorlarına göre bildirim gönderir."""
    from ..services.matcher import EligibilityMatcher

    config.reload_env()
    matcher = EligibilityMatcher()
    sent, errors, matched, preview = 0, 0, 0, []
    stop = False

    with db.connect() as conn:
        comp_repo = db.CompanyRepository(conn)
        rule_repo = db.RuleRepository(conn)
        active_rules = rule_repo.list_all_active()
        if not active_rules:
            return {"gonderilen": 0, "eslesen": 0, "hata": 0, "onizleme": []}

        companies_by_id = {c["id"]: c for c in comp_repo.list_active()}
        if ids is None:
            ids = [
                r[0]
                for r in conn.execute(
                    "SELECT id FROM ihaleler WHERE ihale_tarihi >= ?",
                    (datetime.now().strftime("%Y-%m-%d %H:%M"),),
                )
            ]

        for iid in ids:
            if stop:
                break
            rec = db.get_ihale(conn, iid)
            if not rec:
                continue
            for rule in active_rules:
                if stop or not matches(rec, rule):
                    continue
                company = companies_by_id.get(rule["sirket_id"])
                if not company:
                    continue
                match_res = matcher.evaluate(company, rec).to_dict()
                if match_res["uygunluk_skoru"] < int(rule.get("min_uygunluk", 0)):
                    continue

                kural_key = f"sirket:{company['id']}:{rule['ad']}"
                for kanal in rule.get("kanallar") or ["telegram"]:
                    if db.already_notified(conn, iid, kanal, kural_key):
                        continue
                    matched += 1
                    if dry_run:
                        if limit is None or len(preview) < limit:
                            preview.append({
                                "sirket_id": company["id"],
                                "sirket": company["ad"],
                                "ihale_id": iid,
                                "kanal": kanal,
                                "kural": rule["ad"],
                                "uygunluk_skoru": match_res["uygunluk_skoru"],
                                "baslik": rec.get("baslik"),
                                "mesaj": format_message(rec, f"{company['ad']} · {rule['ad']}", False, match_res),
                            })
                        continue
                    try:
                        if kanal == "telegram":
                            if sent > 0:
                                time.sleep(0.3)
                            send_telegram(
                                format_message(rec, rule["ad"], html=True, uygunluk=match_res),
                                chat_id=company.get("telegram_chat_id") or None,
                            )
                        elif kanal == "email":
                            send_email(
                                f"[İhale Bot · %{match_res['uygunluk_skoru']} Uygun] {rec['baslik'][:70]}",
                                format_message(rec, rule["ad"], html=False, uygunluk=match_res),
                                to_addr=company.get("bildirim_eposta") or company.get("eposta"),
                            )
                        db.mark_notified(conn, iid, kanal, kural_key)
                        sent += 1
                        if limit is not None and sent >= limit:
                            stop = True
                            break
                    except Exception as e:  # noqa: BLE001
                        errors += 1
                        log.warning("Şirket bildirimi gönderilemedi (sirket=%s, kanal=%s): %s", company["id"], kanal, e)
    return {"gonderilen": sent, "eslesen": matched, "hata": errors, "onizleme": preview}


def notify_deadlines(days_ahead: int = 3, dry_run: bool = False) -> dict:
    """Takip edilen ('inceleniyor'/'hazirlaniyor') ihaleler için son teklif tarihi yaklaşanlara hatırlatma gönderir."""
    from datetime import timedelta
    from html import escape

    config.reload_env()
    now_dt = datetime.now()
    horizon = now_dt + timedelta(days=days_ahead)
    sent, matched, errors, preview = 0, 0, 0, []

    with db.connect() as conn:
        comp_repo = db.CompanyRepository(conn)
        track_repo = db.TrackingRepository(conn)
        for company in comp_repo.list_active():
            tracked = track_repo.list_for_company(company["id"])
            for item in tracked:
                if item.get("durum") not in ("inceleniyor", "hazirlaniyor"):
                    continue
                ihale_ts = item.get("ihale_tarihi")
                if not ihale_ts:
                    continue
                try:
                    dt = datetime.strptime(str(ihale_ts)[:16], "%Y-%m-%d %H:%M")
                except ValueError:
                    try:
                        dt = datetime.strptime(str(ihale_ts)[:10], "%Y-%m-%d")
                    except ValueError:
                        continue
                if not (now_dt <= dt <= horizon):
                    continue

                kalan_saat = max(1, int((dt - now_dt).total_seconds() // 3600))
                kalan_gun = (dt.date() - now_dt.date()).days
                kalan_str = f"{kalan_gun} gün" if kalan_gun >= 1 else f"{kalan_saat} saat"
                kural_key = f"hatirlatma:{company['id']}:{days_ahead}g"
                iid = str(item["ihale_id"])
                if db.already_notified(conn, iid, "telegram", kural_key):
                    continue
                matched += 1

                msg_plain = (
                    f"⏰ Son Teklif Hatırlatması ({kalan_str} kaldı) — {company['ad']}\n"
                    f"{item.get('baslik') or ''}\n"
                    f"🏛 {item.get('kurum') or '-'} ({item.get('il') or '-'})\n"
                    f"📅 İhale tarihi: {ihale_ts}  |  Durum: {item.get('durum')}\n"
                    f"{item.get('url') or ''}"
                )
                msg_html = (
                    f"⏰ <b>Son Teklif Hatırlatması ({escape(kalan_str)} kaldı)</b> — {escape(company['ad'])}\n"
                    f"<b>{escape(item.get('baslik') or '')}</b>\n"
                    f"🏛 {escape(item.get('kurum') or '-')} ({escape(item.get('il') or '-')})\n"
                    f"📅 İhale tarihi: <code>{escape(str(ihale_ts))}</code>  |  Durum: {escape(str(item.get('durum') or '-'))}\n"
                    f"{item.get('url') or ''}"
                )
                if dry_run:
                    preview.append({
                        "sirket": company["ad"], "ihale_id": iid, "kalan": kalan_str,
                        "baslik": item.get("baslik"), "mesaj": msg_plain,
                    })
                    continue
                try:
                    send_telegram(msg_html, chat_id=company.get("telegram_chat_id") or None)
                    db.mark_notified(conn, iid, "telegram", kural_key)
                    sent += 1
                except Exception as e:  # noqa: BLE001
                    errors += 1
                    log.warning("Son teklif hatırlatması gönderilemedi (sirket=%s): %s", company["id"], e)

    return {"gonderilen": sent, "eslesen": matched, "hata": errors, "gun": days_ahead, "onizleme": preview}


def build_daily_digest(company: dict, min_uygunluk: int = 65, limit: int = 8) -> dict:
    """Bir şirket için günün en uygun aktif ihalelerinden özet (daily digest) raporu oluşturur."""
    from html import escape
    from ..services.matcher import EligibilityMatcher

    matcher = EligibilityMatcher()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    with db.connect() as conn:
        rows = [
            db._decode(r)
            for r in conn.execute(
                """SELECT i.id, i.baslik, i.kurum, i.il, i.ihale_turu, i.alt_kategori,
                          i.ihale_tarihi, i.yayin_tarihi, i.url, i.konu,
                          a.tahmini_kategori, a.gereksinimler, a.risk_skoru, a.risk_seviye
                   FROM ihaleler i LEFT JOIN analizler a ON a.ihale_id = i.id
                   WHERE i.ihale_tarihi >= ?""",
                (now_str,),
            ).fetchall()
        ]
    ranked = matcher.rank_tenders(company, rows, min_score=min_uygunluk, limit=limit)
    tarih = datetime.now().strftime("%d.%m.%Y")
    plain_lines = [f"🗞️ Günlük İhale Özeti ({tarih}) — {company['ad']}", f"%{min_uygunluk}+ uygun {len(ranked)} aktif ihale:"]
    html_lines = [f"🗞️ <b>Günlük İhale Özeti ({tarih})</b> — {escape(company['ad'])}",
                  f"<b>%{min_uygunluk}+ uygun {len(ranked)} aktif ihale:</b>"]

    for idx, r in enumerate(ranked, 1):
        u = r["uygunluk"]
        eksik = f" · Eksik: {', '.join(u['eksik_belgeler'][:2])}" if u.get("eksik_belgeler") else ""
        plain_lines.append(
            f"\n{idx}. [%{u['uygunluk_skoru']} {u['karar']}] {(r.get('baslik') or '')[:85]}\n"
            f"   {r.get('kurum') or '-'} ({r.get('il') or '-'}) · 📅 {r.get('ihale_tarihi') or '-'}{eksik}\n"
            f"   {r.get('url') or ''}"
        )
        html_lines.append(
            f"\n{idx}. <b>%{u['uygunluk_skoru']} ({escape(u['karar'])})</b> — {escape((r.get('baslik') or '')[:85])}\n"
            f"   🏛 {escape(r.get('kurum') or '-')} ({escape(r.get('il') or '-')}) · 📅 {escape(r.get('ihale_tarihi') or '-')}{escape(eksik)}\n"
            f"   🔗 {r.get('url') or ''}"
        )

    return {
        "tarih": tarih,
        "sirket_id": company["id"],
        "sirket": company["ad"],
        "min_uygunluk": min_uygunluk,
        "adet": len(ranked),
        "kayitlar": [
            {
                "id": r["id"], "baslik": r.get("baslik"), "kurum": r.get("kurum"),
                "il": r.get("il"), "ihale_tarihi": r.get("ihale_tarihi"), "url": r.get("url"),
                "uygunluk_skoru": r["uygunluk"]["uygunluk_skoru"], "karar": r["uygunluk"]["karar"],
                "eksik_belgeler": r["uygunluk"].get("eksik_belgeler", []),
            }
            for r in ranked
        ],
        "mesaj": "\n".join(plain_lines),
        "mesaj_html": "\n".join(html_lines),
    }


def send_daily_digest(
    company_id: int | None = None,
    min_uygunluk: int = 65,
    limit: int = 8,
    kanal: str = "telegram",
    dry_run: bool = False,
) -> dict:
    """Aktif şirketlere (veya tek bir şirkete) günlük uygun ihale özeti gönderir."""
    config.reload_env()
    sent, skipped, errors, digests = 0, 0, 0, []
    today = datetime.now().strftime("%Y-%m-%d")

    with db.connect() as conn:
        repo = db.CompanyRepository(conn)
        companies = [repo.get_by_id(company_id)] if company_id is not None else repo.list_active()
        companies = [c for c in companies if c]

    for comp in companies:
        dig = build_daily_digest(comp, min_uygunluk=min_uygunluk, limit=limit)
        if dig["adet"] == 0:
            skipped += 1
            continue
        digest_key = f"ozet:{today}:{comp['id']}"
        with db.connect() as conn:
            if not dry_run and company_id is None and db.already_notified(conn, digest_key, kanal, "gunluk_ozet"):
                skipped += 1
                continue
        if dry_run:
            digests.append({k: v for k, v in dig.items() if k != "mesaj_html"})
            continue
        try:
            if kanal == "telegram":
                send_telegram(dig["mesaj_html"], chat_id=comp.get("telegram_chat_id") or None)
            elif kanal == "email":
                send_email(
                    f"[İhale Bot · Günlük Özet] {dig['adet']} uygun ihale ({dig['tarih']})",
                    dig["mesaj"],
                    to_addr=comp.get("bildirim_eposta") or comp.get("eposta"),
                )
            else:
                raise ValueError(f"Desteklenmeyen kanal: {kanal}")
            with db.connect() as conn:
                db.mark_notified(conn, digest_key, kanal, "gunluk_ozet")
            sent += 1
            digests.append({"sirket": comp["ad"], "adet": dig["adet"], "kanal": kanal})
        except Exception as e:  # noqa: BLE001
            errors += 1
            log.warning("Günlük özet gönderilemedi (sirket=%s): %s", comp["id"], e)
            if company_id is not None:
                raise

    return {"gonderilen": sent, "atlanan": skipped, "hata": errors, "ozetler": digests}
