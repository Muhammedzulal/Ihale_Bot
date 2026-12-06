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


def format_message(rec: dict, rule_name: str, html: bool = True) -> str:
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


def send_email(subject: str, body: str) -> None:
    config.reload_env()
    if not (config.SMTP_HOST and config.MAIL_TO):
        raise RuntimeError("SMTP_HOST / MAIL_TO tanımlı değil (.env dosyasını kontrol edin)")
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"], msg["From"], msg["To"] = subject, config.SMTP_USER or config.MAIL_TO, config.MAIL_TO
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
