"""RFC 5545 uyumlu iCalendar (.ics) dışa aktarım servisi.

Takip edilen veya seçilen kamu ihale ilanlarını son teklif tarihleriyle birlikte
Google Calendar, Outlook ve Apple Calendar'a tek tıkla aktarılabilir .ics dosyasına çevirir.
Harici kütüphane gerektirmez.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Iterable


def _ics_escape(text: str | None) -> str:
    s = str(text or "").replace("\\", "\\\\").replace(";", r"\;").replace(",", r"\,")
    return s.replace("\r\n", r"\n").replace("\n", r"\n").replace("\r", "")


def _parse_tender_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    s = str(value).strip()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(s[: len(fmt) + 2].strip(), fmt)
            if fmt == "%Y-%m-%d":
                dt = dt.replace(hour=10, minute=0)
            return dt
        except ValueError:
            continue
    return None


def _fold_line(line: str) -> str:
    """RFC 5545 satır katlama (en fazla 75 bayt/karakter civarı okunabilirlik için)."""
    if len(line) <= 74:
        return line
    parts = [line[:74]]
    rest = line[74:]
    while rest:
        parts.append(" " + rest[:73])
        rest = rest[73:]
    return "\r\n".join(parts)


def tenders_to_ics(tenders: Iterable[dict], calendar_name: str = "İhale Bot Takip") -> str:
    """İhale kayıtlarını 3 gün ve 1 gün öncesi hatırlatmalı .ics metnine dönüştürür."""
    now_utc = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Ihale Bot//Kamu Ihale Takvim//TR",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_ics_escape(calendar_name)}",
        "X-WR-TIMEZONE:Europe/Istanbul",
    ]

    for t in tenders:
        dt = _parse_tender_dt(t.get("ihale_tarihi"))
        if dt is None:
            continue
        end_dt = dt + timedelta(hours=1)
        uid = f"ihale-{t.get('id') or t.get('ihale_id') or abs(hash(t.get('baslik', '')))}@ihalebot.local"
        summary = f"[İhale] {(t.get('baslik') or 'Kamu İhalesi')[:120]}"
        desc_parts = [
            f"Kurum: {t.get('kurum') or '-'}",
            f"İl: {t.get('il') or '-'}",
            f"Tür: {t.get('ihale_turu') or '-'}",
            f"İKN: {t.get('ikn') or '-'}",
        ]
        if t.get("durum"):
            desc_parts.append(f"Takip Durumu: {t['durum']}")
        if t.get("uygunluk_skoru") is not None:
            desc_parts.append(f"Şirket Uygunluğu: %{int(round(float(t['uygunluk_skoru'])))}")
        if t.get("notlar"):
            desc_parts.append(f"Notlar: {t['notlar']}")
        if t.get("url"):
            desc_parts.append(f"İlan Linki: {t['url']}")

        ev = [
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTAMP:{now_utc}",
            f"DTSTART;TZID=Europe/Istanbul:{dt.strftime('%Y%m%dT%H%M%S')}",
            f"DTEND;TZID=Europe/Istanbul:{end_dt.strftime('%Y%m%dT%H%M%S')}",
            f"SUMMARY:{_ics_escape(summary)}",
            f"LOCATION:{_ics_escape(t.get('il') or '')}",
            f"DESCRIPTION:{_ics_escape(chr(10).join(desc_parts))}",
        ]
        if t.get("url"):
            ev.append(f"URL:{t['url']}")
        ev.extend([
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            "TRIGGER:-P3D",
            "DESCRIPTION:İhale son teklif tarihine 3 gün kaldı",
            "END:VALARM",
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            "TRIGGER:-P1D",
            "DESCRIPTION:İhale son teklif tarihine 1 gün kaldı",
            "END:VALARM",
            "END:VEVENT",
        ])
        lines.extend(ev)

    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold_line(ln) for ln in lines) + "\r\n"
