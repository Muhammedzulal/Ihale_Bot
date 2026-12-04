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


def send_telegram(text: str) -> None:
    import requests
    if not (config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID):
        raise RuntimeError("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID tanımlı değil")
    r = requests.post(f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage",
                      data={"chat_id": config.TELEGRAM_CHAT_ID, "text": text, "parse_mode": "HTML",
                            "disable_web_page_preview": True}, timeout=20)
    r.raise_for_status()


def send_email(subject: str, body: str) -> None:
    if not (config.SMTP_HOST and config.MAIL_TO):
        raise RuntimeError("SMTP_HOST / MAIL_TO tanımlı değil")
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"], msg["From"], msg["To"] = subject, config.SMTP_USER or config.MAIL_TO, config.MAIL_TO
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=30) as s:
        s.starttls()
        if config.SMTP_USER:
            s.login(config.SMTP_USER, config.SMTP_PASS)
        s.send_message(msg)


def notify(ids: list[str] | None = None, dry_run: bool = False) -> dict:
    """Kurallara uyan ve daha önce bildirilmemiş ihaleleri gönderir.

    `ids` verilirse yalnızca bu ihaleler (ör. son çekimde gelen yeni ilanlar) değerlendirilir.
    """
    rules = load_rules()
    if not rules:
        log.info("Bildirim kuralı yok (%s).", config.NOTIFY_RULES_FILE)
        return {"gonderilen": 0}
    sent, errors, preview = 0, 0, []
    with db.connect() as conn:
        if ids is None:
            ids = [r[0] for r in conn.execute("SELECT id FROM ihaleler WHERE ihale_tarihi >= ?",
                                              (datetime.now().strftime("%Y-%m-%d %H:%M"),))]
        for iid in ids:
            rec = db.get_ihale(conn, iid)
            if not rec:
                continue
            for rule in rules:
                if not matches(rec, rule):
                    continue
                for kanal in rule.get("kanallar", ["telegram"]):
                    if db.already_notified(conn, iid, kanal, rule["ad"]):
                        continue
                    if dry_run:
                        preview.append({"kanal": kanal, "kural": rule["ad"], "mesaj": format_message(rec, rule["ad"], False)})
                        continue
                    try:
                        if kanal == "telegram":
                            send_telegram(format_message(rec, rule["ad"]))
                        elif kanal == "email":
                            send_email(f"[İhale Bot] {rec['baslik'][:80]}", format_message(rec, rule["ad"], False))
                        db.mark_notified(conn, iid, kanal, rule["ad"])
                        sent += 1
                    except Exception as e:  # noqa: BLE001
                        errors += 1
                        log.warning("Bildirim gönderilemedi (%s): %s", kanal, e)
    return {"gonderilen": sent, "hata": errors, "onizleme": preview}
