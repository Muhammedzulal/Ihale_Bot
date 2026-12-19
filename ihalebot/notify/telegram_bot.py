"""İnteraktif Telegram Bot dinleyicisi (OOP, long-polling).

Çalıştırma:  python -m ihalebot bot
Komutlar:    /start, /help, /istatistik, /ara <kelime>, /uygun <sirket_eposta>
"""
from __future__ import annotations

import logging
import time
from datetime import datetime
from html import escape

import requests

from .. import config, db
from ..services.matcher import EligibilityMatcher

log = logging.getLogger(__name__)

BOT_COMMANDS = [
    ("start", "Botu başlatır ve hoş geldin mesajı gösterir"),
    ("help", "Tüm komutları ve açıklamalarını listeler"),
    ("istatistik", "Veri tabanındaki güncel ihale özetini gösterir"),
    ("ara", "İhale başlığı/kurumunda arama yapar (ör: /ara yazılım)"),
    ("uygun", "Kayıtlı şirket için en uygun 5 ihaleyi listeler (ör: /uygun info@sirket.com)"),
]


class TelegramBotHandler:
    """Telegram Bot API üzerinden gelen komutları işleyen sınıf."""

    def __init__(self, token: str | None = None):
        config.reload_env()
        self.token = token or config.TELEGRAM_BOT_TOKEN
        self.matcher = EligibilityMatcher()

    @property
    def base_url(self) -> str:
        if not self.token:
            raise RuntimeError("TELEGRAM_BOT_TOKEN tanımlı değil (.env dosyasını kontrol edin)")
        return f"https://api.telegram.org/bot{self.token}"

    def register_commands(self) -> None:
        """Telegram menüsünde `/` yazınca komutların otomatik görünmesini sağlar."""
        payload = [{"command": cmd, "description": desc} for cmd, desc in BOT_COMMANDS]
        try:
            r = requests.post(f"{self.base_url}/setMyCommands", json={"commands": payload}, timeout=15)
            r.raise_for_status()
        except Exception as e:  # noqa: BLE001
            log.warning("setMyCommands başarısız: %s", e)

    def send_reply(self, chat_id: str | int, text: str) -> None:
        r = requests.post(
            f"{self.base_url}/sendMessage",
            data={
                "chat_id": str(chat_id),
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=20,
        )
        r.raise_for_status()

    def handle_command(self, text: str, chat_id: str | int | None = None) -> str:
        """Gelen mesaj metnini ayrıştırır ve yanıt metnini (HTML) döndürür."""
        raw = (text or "").strip()
        if not raw:
            return self._help_text()

        parts = raw.split(maxsplit=1)
        cmd = parts[0].split("@")[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""

        if cmd == "/start":
            return (
                "👋 <b>İhale Bot'a Hoş Geldiniz!</b>\n\n"
                "Kamu ihale ilanlarını buradan sorgulayabilir, şirket profilinize uygun ihaleleri "
                "anında görebilirsiniz.\n\n"
                "Komutları görmek için /help yazabilirsiniz."
            )
        if cmd in ("/help", "/yardim"):
            return self._help_text()
        if cmd in ("/istatistik", "/stats"):
            return self._stats_text()
        if cmd == "/ara":
            return self._search_text(arg)
        if cmd == "/uygun":
            return self._eligible_text(arg, chat_id=chat_id)
        return "❓ Bilinmeyen komut. Kullanılabilir komutlar için /help yazın."

    @staticmethod
    def _help_text() -> str:
        lines = ["📌 <b>İhale Bot Komutları</b>\n"]
        for cmd, desc in BOT_COMMANDS:
            lines.append(f"/{cmd} — {desc}")
        return "\n".join(lines)

    @staticmethod
    def _stats_text() -> str:
        with db.connect() as conn:
            s = db.stats(conn)
        return (
            "📊 <b>Veri Tabanı Özeti</b>\n"
            f"• Toplam ihale: <b>{s['toplam']}</b>\n"
            f"• Aktif (tarihi geçmemiş): <b>{s['aktif']}</b>\n"
            f"• Kurum sayısı: <b>{s['kurum_sayisi']}</b>\n"
            f"• Anomali işaretli: <b>{s['anomali']}</b>"
        )

    @staticmethod
    def _search_text(query: str) -> str:
        if not query:
            return "🔎 Lütfen aranacak kelimeyi yazın. Örnek:\n<code>/ara yazılım</code>"
        with db.connect() as conn:
            total, rows = db.search(conn, q=query, sadece_aktif=True, limit=5)
        q_safe = escape(query)
        if not rows:
            return f"🔎 <b>{q_safe}</b> için aktif ihale bulunamadı."
        lines = [f"🔎 <b>{q_safe}</b> için {total} aktif ihaleden ilk {len(rows)} tanesi:\n"]
        for r in rows:
            risk = f" · Zorluk {r['risk_skoru']:.0f}/100" if r.get("risk_skoru") is not None else ""
            lines.append(
                f"• <b>{escape((r.get('baslik') or '')[:90])}</b>\n"
                f"  🏛 {escape(r.get('kurum') or '-')} ({escape(r.get('il') or '-')})\n"
                f"  📅 {escape(r.get('ihale_tarihi') or '-')}{risk}\n"
                f"  🔗 {r.get('url') or ''}"
            )
        return "\n".join(lines)

    def _eligible_text(self, email: str, chat_id: str | int | None = None) -> str:
        cid_str = str(chat_id) if chat_id is not None else ""
        with db.connect() as conn:
            repo = db.CompanyRepository(conn)
            company = None
            if email and "@" in email:
                company = repo.get_by_email(email)
            elif not email and cid_str:
                for c in repo.list_active():
                    if str(c.get("telegram_chat_id") or "") == cid_str:
                        company = c
                        break
            else:
                return "🏢 Lütfen kayıtlı şirket e-postanızı yazın (veya profilinize Telegram Chat ID bağlayın). Örnek:\n<code>/uygun ihale@sirket.com</code>"

            if not company:
                if email:
                    return f"❌ <code>{escape(email)}</code> ile kayıtlı aktif şirket bulunamadı."
                return "🏢 Bu Telegram sohbetine bağlı bir şirket profili yok. Önce web panelden Telegram Chat ID bilginizi kaydedin veya <code>/uygun eposta</code> yazın."

            # Şirket bir Telegram sohbetine bağlandıysa başka bir sohbetin sorgulamasını engelle
            linked_cid = str(company.get("telegram_chat_id") or "").strip()
            if cid_str and linked_cid and linked_cid != cid_str:
                return "🔒 Bu şirket hesabı başka bir Telegram sohbetine bağlıdır; erişim reddedildi."

            rows = [
                db._decode(r)
                for r in conn.execute(
                    """SELECT i.id, i.baslik, i.kurum, i.il, i.ihale_turu, i.alt_kategori,
                              i.ihale_tarihi, i.url, i.konu, a.tahmini_kategori, a.gereksinimler, a.risk_skoru
                       FROM ihaleler i LEFT JOIN analizler a ON a.ihale_id = i.id
                       WHERE i.ihale_tarihi >= ?""",
                    (datetime.now().strftime("%Y-%m-%d %H:%M"),),
                ).fetchall()
            ]
        ranked = self.matcher.rank_tenders(company, rows, min_score=50, limit=5)
        comp_name = escape(company["ad"])
        if not ranked:
            return f"🏢 <b>{comp_name}</b> için %50+ uygunlukta aktif ihale bulunamadı."
        lines = [f"🎯 <b>{comp_name}</b> için en uygun {len(ranked)} aktif ihale:\n"]
        for r in ranked:
            u = r["uygunluk"]
            eksik = f" · Eksik: {escape(', '.join(u['eksik_belgeler'][:2]))}" if u.get("eksik_belgeler") else ""
            lines.append(
                f"• <b>%{u['uygunluk_skoru']} ({escape(u['karar'])})</b> — {escape((r.get('baslik') or '')[:80])}\n"
                f"  🏛 {escape(r.get('kurum') or '-')} ({escape(r.get('il') or '-')}){eksik}\n"
                f"  🔗 {r.get('url') or ''}"
            )
        return "\n".join(lines)

    def poll_forever(self, timeout: int = 30) -> None:
        """Telegram güncellemelerini sürekli dinler (long-polling)."""
        self.register_commands()
        offset = 0
        log.info("Telegram bot dinleniyor (/help, /ara, /uygun, /istatistik)...")
        while True:
            try:
                r = requests.get(
                    f"{self.base_url}/getUpdates",
                    params={"offset": offset, "timeout": timeout},
                    timeout=timeout + 10,
                )
                r.raise_for_status()
                for item in r.json().get("result") or []:
                    offset = item["update_id"] + 1
                    msg = item.get("message") or {}
                    chat_id = (msg.get("chat") or {}).get("id")
                    text = msg.get("text") or ""
                    if chat_id and text.startswith("/"):
                        reply = self.handle_command(text, chat_id=chat_id)
                        self.send_reply(chat_id, reply)
            except KeyboardInterrupt:
                log.info("Telegram bot durduruldu.")
                break
            except Exception as e:  # noqa: BLE001
                log.warning("Telegram polling hatası: %s", e)
                time.sleep(3)
