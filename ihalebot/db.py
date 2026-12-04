"""SQLite veri tabanı katmanı.

Harici bağımlılık gerektirmemesi için standart kütüphanedeki sqlite3 kullanılır.
API ve dashboard aynı sorgu fonksiyonlarını paylaşır.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS ihaleler (
    id                TEXT PRIMARY KEY,
    ilan_no           TEXT,
    ikn               TEXT,
    baslik            TEXT,
    kurum             TEXT,
    kurum_kodu        TEXT,
    il                TEXT,
    ilce              TEXT,
    yayin_tarihi      TEXT,      -- YYYY-MM-DD (Türkiye saati)
    ihale_tarihi      TEXT,      -- YYYY-MM-DD HH:MM
    ihale_turu        TEXT,      -- Mal Alımı / Hizmet Alımı / Yapım İşi ...
    ihale_usulu       TEXT,
    kategori          TEXT,      -- ilan.gov.tr ana kategori (ör. Mal Alım İhaleleri)
    alt_kategori      TEXT,      -- en spesifik kategori (ör. Tahıl Ürünleri ...)
    kategoriler       TEXT,      -- JSON liste
    konu              TEXT,      -- ihale konusu işin adı + niteliği
    metin             TEXT,      -- ilanın düz metni
    url               TEXT,
    kaynak            TEXT,
    yaklasik_maliyet  REAL,
    teminat           REAL,
    goruntulenme      INTEGER,
    dosyalar          TEXT,      -- JSON liste
    eklenme_zamani    TEXT,
    guncelleme_zamani TEXT
);
CREATE INDEX IF NOT EXISTS ix_ihale_il ON ihaleler(il);
CREATE INDEX IF NOT EXISTS ix_ihale_tur ON ihaleler(ihale_turu);
CREATE INDEX IF NOT EXISTS ix_ihale_yayin ON ihaleler(yayin_tarihi);

CREATE TABLE IF NOT EXISTS analizler (
    ihale_id          TEXT PRIMARY KEY REFERENCES ihaleler(id) ON DELETE CASCADE,
    tahmini_kategori  TEXT,
    kategori_guven    REAL,
    gereksinimler     TEXT,      -- JSON
    risk_skoru        REAL,
    risk_seviye       TEXT,
    risk_nedenleri    TEXT,      -- JSON liste
    anomali_skoru     REAL,
    anomali_mi        INTEGER,
    anomali_nedenleri TEXT,      -- JSON liste
    benzerler         TEXT,      -- JSON liste [{id, skor}]
    analiz_zamani     TEXT
);

CREATE TABLE IF NOT EXISTS bildirimler (
    ihale_id        TEXT,
    kanal           TEXT,
    kural           TEXT,
    gonderim_zamani TEXT,
    PRIMARY KEY (ihale_id, kanal, kural)
);

CREATE TABLE IF NOT EXISTS calisma_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    is_adi      TEXT,
    baslangic   TEXT,
    bitis       TEXT,
    yeni        INTEGER,
    guncellenen INTEGER,
    hata        INTEGER,
    notlar      TEXT
);
"""

IHALE_COLUMNS = [
    "id", "ilan_no", "ikn", "baslik", "kurum", "kurum_kodu", "il", "ilce",
    "yayin_tarihi", "ihale_tarihi", "ihale_turu", "ihale_usulu", "kategori",
    "alt_kategori", "kategoriler", "konu", "metin", "url", "kaynak",
    "yaklasik_maliyet", "teminat", "goruntulenme", "dosyalar",
]
JSON_FIELDS = {"kategoriler", "dosyalar", "gereksinimler", "risk_nedenleri",
               "anomali_nedenleri", "benzerler"}


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


@contextmanager
def connect(db_path: Path | str | None = None):
    path = Path(db_path or config.DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        conn.executescript(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def _encode(rec: dict) -> dict:
    out = {}
    for k, v in rec.items():
        out[k] = json.dumps(v, ensure_ascii=False) if k in JSON_FIELDS and v is not None and not isinstance(v, str) else v
    return out


def _decode(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    for k in JSON_FIELDS & d.keys():
        if isinstance(d[k], str):
            try:
                d[k] = json.loads(d[k])
            except json.JSONDecodeError:
                pass
    return d


# ----------------------------------------------------------------- yazma
def upsert_ihaleler(conn: sqlite3.Connection, records: Iterable[dict]) -> tuple[list[str], int]:
    """Kayıtları ekler/günceller. (yeni eklenen id listesi, güncellenen sayısı) döndürür."""
    yeni: list[str] = []
    guncel = 0
    ts = now()
    for rec in records:
        rec = _encode({c: rec.get(c) for c in IHALE_COLUMNS})
        exists = conn.execute("SELECT 1 FROM ihaleler WHERE id=?", (rec["id"],)).fetchone()
        if exists:
            sets = ", ".join(f"{c}=:{c}" for c in IHALE_COLUMNS if c != "id")
            conn.execute(f"UPDATE ihaleler SET {sets}, guncelleme_zamani=:ts WHERE id=:id", {**rec, "ts": ts})
            guncel += 1
        else:
            cols = ", ".join(IHALE_COLUMNS)
            vals = ", ".join(f":{c}" for c in IHALE_COLUMNS)
            conn.execute(
                f"INSERT INTO ihaleler ({cols}, eklenme_zamani, guncelleme_zamani) VALUES ({vals}, :ts, :ts)",
                {**rec, "ts": ts},
            )
            yeni.append(rec["id"])
    return yeni, guncel


def upsert_analizler(conn: sqlite3.Connection, rows: Iterable[dict]) -> int:
    cols = ["ihale_id", "tahmini_kategori", "kategori_guven", "gereksinimler", "risk_skoru",
            "risk_seviye", "risk_nedenleri", "anomali_skoru", "anomali_mi", "anomali_nedenleri",
            "benzerler", "analiz_zamani"]
    n = 0
    for r in rows:
        r = _encode({c: r.get(c) for c in cols})
        r["analiz_zamani"] = r["analiz_zamani"] or now()
        conn.execute(
            f"INSERT OR REPLACE INTO analizler ({', '.join(cols)}) VALUES ({', '.join(':' + c for c in cols)})", r
        )
        n += 1
    return n


def log_run(conn, is_adi: str, baslangic: str, yeni=0, guncellenen=0, hata=0, notlar="") -> None:
    conn.execute(
        "INSERT INTO calisma_log (is_adi, baslangic, bitis, yeni, guncellenen, hata, notlar) VALUES (?,?,?,?,?,?,?)",
        (is_adi, baslangic, now(), yeni, guncellenen, hata, notlar),
    )


def mark_notified(conn, ihale_id: str, kanal: str, kural: str) -> None:
    conn.execute("INSERT OR IGNORE INTO bildirimler VALUES (?,?,?,?)", (ihale_id, kanal, kural, now()))


def already_notified(conn, ihale_id: str, kanal: str, kural: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM bildirimler WHERE ihale_id=? AND kanal=? AND kural=?", (ihale_id, kanal, kural)
    ).fetchone() is not None


# ----------------------------------------------------------------- okuma
def all_ihaleler(conn) -> list[dict]:
    return [_decode(r) for r in conn.execute("SELECT * FROM ihaleler ORDER BY yayin_tarihi DESC, id DESC")]


def search(conn, q: str | None = None, il: str | None = None, tur: str | None = None,
           kategori: str | None = None, baslangic: str | None = None, bitis: str | None = None,
           min_risk: float | None = None, sadece_anomali: bool = False, sadece_aktif: bool = False,
           limit: int = 50, offset: int = 0) -> tuple[int, list[dict]]:
    """Filtreli arama. (toplam, kayitlar) döndürür. Kayıtlarda analiz alanları da bulunur."""
    where, params = [], {}
    if q:
        where.append("(i.baslik LIKE :q OR i.kurum LIKE :q OR i.konu LIKE :q OR i.ikn LIKE :q)")
        params["q"] = f"%{q}%"
    if il:
        where.append("i.il = :il"); params["il"] = il
    if tur:
        where.append("i.ihale_turu = :tur"); params["tur"] = tur
    if kategori:
        where.append("(i.alt_kategori = :kat OR i.kategori = :kat)"); params["kat"] = kategori
    if baslangic:
        where.append("i.yayin_tarihi >= :bas"); params["bas"] = baslangic
    if bitis:
        where.append("i.yayin_tarihi <= :bit"); params["bit"] = bitis
    if min_risk is not None:
        where.append("a.risk_skoru >= :mr"); params["mr"] = min_risk
    if sadece_anomali:
        where.append("a.anomali_mi = 1")
    if sadece_aktif:
        where.append("i.ihale_tarihi >= :simdi"); params["simdi"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    base = f"FROM ihaleler i LEFT JOIN analizler a ON a.ihale_id = i.id {clause}"
    total = conn.execute(f"SELECT COUNT(*) {base}", params).fetchone()[0]
    rows = conn.execute(
        f"""SELECT i.id, i.ilan_no, i.ikn, i.baslik, i.kurum, i.il, i.ilce, i.yayin_tarihi, i.ihale_tarihi,
                   i.ihale_turu, i.ihale_usulu, i.kategori, i.alt_kategori, i.url,
                   a.tahmini_kategori, a.kategori_guven, a.risk_skoru, a.risk_seviye,
                   a.anomali_mi, a.anomali_skoru
            {base} ORDER BY i.yayin_tarihi DESC, i.id DESC LIMIT :lim OFFSET :off""",
        {**params, "lim": limit, "off": offset},
    ).fetchall()
    return total, [dict(r) for r in rows]


def get_ihale(conn, ihale_id: str) -> dict | None:
    row = conn.execute(
        """SELECT i.*, a.tahmini_kategori, a.kategori_guven, a.gereksinimler, a.risk_skoru, a.risk_seviye,
                  a.risk_nedenleri, a.anomali_skoru, a.anomali_mi, a.anomali_nedenleri, a.benzerler
           FROM ihaleler i LEFT JOIN analizler a ON a.ihale_id = i.id WHERE i.id = ?""",
        (ihale_id,),
    ).fetchone()
    d = _decode(row)
    if d and d.get("benzerler"):
        ids = [b["id"] for b in d["benzerler"]]
        info = {r["id"]: dict(r) for r in conn.execute(
            f"SELECT id, baslik, kurum, il, yayin_tarihi, ihale_turu FROM ihaleler WHERE id IN ({','.join('?' * len(ids))})",
            ids)}
        d["benzerler"] = [{**info.get(b["id"], {"id": b["id"]}), "skor": b["skor"]} for b in d["benzerler"]]
    return d


def stats(conn) -> dict[str, Any]:
    q = lambda sql: [dict(r) for r in conn.execute(sql)]  # noqa: E731
    return {
        "toplam": conn.execute("SELECT COUNT(*) FROM ihaleler").fetchone()[0],
        "aktif": conn.execute("SELECT COUNT(*) FROM ihaleler WHERE ihale_tarihi >= ?",
                              (datetime.now().strftime("%Y-%m-%d %H:%M"),)).fetchone()[0],
        "kurum_sayisi": conn.execute("SELECT COUNT(DISTINCT kurum) FROM ihaleler").fetchone()[0],
        "anomali": conn.execute("SELECT COUNT(*) FROM analizler WHERE anomali_mi=1").fetchone()[0],
        "tur": q("SELECT COALESCE(ihale_turu,'Belirtilmemiş') AS ad, COUNT(*) AS sayi FROM ihaleler GROUP BY 1 ORDER BY 2 DESC"),
        "il": q("SELECT il AS ad, COUNT(*) AS sayi FROM ihaleler WHERE il IS NOT NULL GROUP BY 1 ORDER BY 2 DESC"),
        "kategori": q("SELECT alt_kategori AS ad, COUNT(*) AS sayi FROM ihaleler WHERE alt_kategori IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT 25"),
        "usul": q("SELECT ihale_usulu AS ad, COUNT(*) AS sayi FROM ihaleler WHERE ihale_usulu IS NOT NULL GROUP BY 1 ORDER BY 2 DESC"),
        "gunluk": q("SELECT yayin_tarihi AS gun, COUNT(*) AS sayi FROM ihaleler WHERE yayin_tarihi IS NOT NULL GROUP BY 1 ORDER BY 1"),
        "gunluk_tur": q("SELECT yayin_tarihi AS gun, ihale_turu AS tur, COUNT(*) AS sayi FROM ihaleler WHERE yayin_tarihi IS NOT NULL GROUP BY 1,2 ORDER BY 1"),
        "kurum": q("SELECT kurum AS ad, COUNT(*) AS sayi FROM ihaleler GROUP BY 1 ORDER BY 2 DESC LIMIT 20"),
        "risk_seviye": q("SELECT risk_seviye AS ad, COUNT(*) AS sayi FROM analizler WHERE risk_seviye IS NOT NULL GROUP BY 1"),
        "son_calisma": [dict(r) for r in conn.execute("SELECT * FROM calisma_log ORDER BY id DESC LIMIT 10")],
    }


def distinct(conn, column: str) -> list[str]:
    assert column in {"il", "ihale_turu", "alt_kategori", "kategori", "ihale_usulu"}
    return [r[0] for r in conn.execute(f"SELECT DISTINCT {column} FROM ihaleler WHERE {column} IS NOT NULL ORDER BY 1")]
