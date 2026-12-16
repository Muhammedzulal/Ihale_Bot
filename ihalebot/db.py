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

CREATE TABLE IF NOT EXISTS sirketler (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    ad                    TEXT NOT NULL,
    vergi_no              TEXT,
    eposta                TEXT NOT NULL UNIQUE,
    sifre_hash            TEXT NOT NULL,
    rol                   TEXT NOT NULL DEFAULT 'company',
    aktif                 INTEGER NOT NULL DEFAULT 1,
    iller                 TEXT NOT NULL DEFAULT '[]',       -- JSON liste
    turler                TEXT NOT NULL DEFAULT '[]',       -- JSON liste
    kategoriler           TEXT NOT NULL DEFAULT '[]',       -- JSON liste
    anahtar_kelimeler     TEXT NOT NULL DEFAULT '[]',       -- JSON liste
    belgeler              TEXT NOT NULL DEFAULT '[]',       -- JSON liste (ISO, TSE, CE vb. kodlar)
    max_is_deneyim_orani  INTEGER NOT NULL DEFAULT 50,      -- şirketin karşılayabildiği azami iş deneyimi %
    yerli_istekli         INTEGER NOT NULL DEFAULT 1,
    numune_verebilir      INTEGER NOT NULL DEFAULT 1,
    mali_yeterlik_var     INTEGER NOT NULL DEFAULT 1,
    max_risk              INTEGER NOT NULL DEFAULT 80,
    telegram_chat_id      TEXT,
    bildirim_eposta       TEXT,
    olusturma_zamani      TEXT,
    guncelleme_zamani     TEXT
);
CREATE INDEX IF NOT EXISTS ix_sirket_eposta ON sirketler(eposta);

CREATE TABLE IF NOT EXISTS ihale_takip (
    sirket_id         INTEGER NOT NULL REFERENCES sirketler(id) ON DELETE CASCADE,
    ihale_id          TEXT NOT NULL REFERENCES ihaleler(id) ON DELETE CASCADE,
    durum             TEXT NOT NULL DEFAULT 'inceleniyor',
    notlar            TEXT NOT NULL DEFAULT '',
    uygunluk_skoru    REAL,
    olusturma_zamani  TEXT,
    guncelleme_zamani TEXT,
    PRIMARY KEY (sirket_id, ihale_id)
);

CREATE TABLE IF NOT EXISTS sirket_bildirim_kurallari (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    sirket_id         INTEGER NOT NULL REFERENCES sirketler(id) ON DELETE CASCADE,
    ad                TEXT NOT NULL,
    anahtar_kelimeler TEXT NOT NULL DEFAULT '[]',
    iller             TEXT NOT NULL DEFAULT '[]',
    turler            TEXT NOT NULL DEFAULT '[]',
    kategoriler       TEXT NOT NULL DEFAULT '[]',
    max_risk          INTEGER NOT NULL DEFAULT 100,
    min_uygunluk      INTEGER NOT NULL DEFAULT 50,
    kanallar          TEXT NOT NULL DEFAULT '["telegram"]',
    aktif             INTEGER NOT NULL DEFAULT 1,
    olusturma_zamani  TEXT
);
CREATE INDEX IF NOT EXISTS ix_kural_sirket ON sirket_bildirim_kurallari(sirket_id);

CREATE TABLE IF NOT EXISTS anomali_geri_bildirim (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    sirket_id        INTEGER REFERENCES sirketler(id) ON DELETE SET NULL,
    ihale_id         TEXT NOT NULL REFERENCES ihaleler(id) ON DELETE CASCADE,
    etiket           TEXT NOT NULL,  -- 'gercek_anomali' | 'normal'
    aciklama         TEXT NOT NULL DEFAULT '',
    olusturma_zamani TEXT
);
CREATE INDEX IF NOT EXISTS ix_anomali_fb_ihale ON anomali_geri_bildirim(ihale_id);
"""

IHALE_COLUMNS = [
    "id", "ilan_no", "ikn", "baslik", "kurum", "kurum_kodu", "il", "ilce",
    "yayin_tarihi", "ihale_tarihi", "ihale_turu", "ihale_usulu", "kategori",
    "alt_kategori", "kategoriler", "konu", "metin", "url", "kaynak",
    "yaklasik_maliyet", "teminat", "goruntulenme", "dosyalar",
]
JSON_FIELDS = {
    "kategoriler", "dosyalar", "gereksinimler", "risk_nedenleri",
    "anomali_nedenleri", "benzerler", "iller", "turler",
    "anahtar_kelimeler", "belgeler", "kanallar",
}
TAKIP_DURUMLARI = ("inceleniyor", "hazirlaniyor", "teklif_verildi", "katilinmayacak", "kazanildi", "kaybedildi")

_INITIALIZED_DBS: set[str] = set()


def _sql_tr_lower(s: str | None) -> str:
    if not s:
        return ""
    return s.replace("İ", "i").replace("I", "ı").lower()


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


@contextmanager
def connect(db_path: Path | str | None = None):
    path = Path(db_path or config.DB_PATH).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    key = str(path)
    existed = path.exists()
    conn = sqlite3.connect(path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.create_function("tr_lower", 1, _sql_tr_lower)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    try:
        if not existed or key not in _INITIALIZED_DBS:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA)
            _INITIALIZED_DBS.add(key)
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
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
        where.append(
            "(tr_lower(i.baslik) LIKE :q OR tr_lower(i.kurum) LIKE :q "
            "OR tr_lower(i.konu) LIKE :q OR tr_lower(i.ikn) LIKE :q)"
        )
        params["q"] = f"%{_sql_tr_lower(q)}%"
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


# ----------------------------------------------------------------- OOP Repository Katmanı

class CompanyRepository:
    """Şirket hesapları ve ihale uygunluk profili için veri erişim sınıfı."""

    PROFILE_FIELDS = (
        "ad", "vergi_no", "iller", "turler", "kategoriler", "anahtar_kelimeler",
        "belgeler", "max_is_deneyim_orani", "yerli_istekli", "numune_verebilir",
        "mali_yeterlik_var", "max_risk", "telegram_chat_id", "bildirim_eposta",
    )

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    @staticmethod
    def _public(rec: dict | None) -> dict | None:
        if rec is None:
            return None
        out = dict(rec)
        out.pop("sifre_hash", None)
        for flag in ("aktif", "yerli_istekli", "numune_verebilir", "mali_yeterlik_var"):
            if flag in out and out[flag] is not None:
                out[flag] = bool(out[flag])
        return out

    def create(self, ad: str, eposta: str, sifre_hash: str, vergi_no: str | None = None,
               rol: str = "company", **profile_kwargs) -> dict:
        ts = now()
        data = {
            "ad": ad.strip(),
            "vergi_no": (vergi_no or "").strip() or None,
            "eposta": eposta.strip().lower(),
            "sifre_hash": sifre_hash,
            "rol": rol,
            "iller": profile_kwargs.get("iller") or [],
            "turler": profile_kwargs.get("turler") or [],
            "kategoriler": profile_kwargs.get("kategoriler") or [],
            "anahtar_kelimeler": profile_kwargs.get("anahtar_kelimeler") or [],
            "belgeler": profile_kwargs.get("belgeler") or [],
            "max_is_deneyim_orani": int(profile_kwargs.get("max_is_deneyim_orani", 50)),
            "yerli_istekli": int(bool(profile_kwargs.get("yerli_istekli", True))),
            "numune_verebilir": int(bool(profile_kwargs.get("numune_verebilir", True))),
            "mali_yeterlik_var": int(bool(profile_kwargs.get("mali_yeterlik_var", True))),
            "max_risk": int(profile_kwargs.get("max_risk", 80)),
            "telegram_chat_id": profile_kwargs.get("telegram_chat_id") or None,
            "bildirim_eposta": profile_kwargs.get("bildirim_eposta") or eposta.strip().lower(),
            "ts": ts,
        }
        enc = _encode(data)
        cur = self.conn.execute(
            """INSERT INTO sirketler (
                ad, vergi_no, eposta, sifre_hash, rol, iller, turler, kategoriler,
                anahtar_kelimeler, belgeler, max_is_deneyim_orani, yerli_istekli,
                numune_verebilir, mali_yeterlik_var, max_risk, telegram_chat_id,
                bildirim_eposta, olusturma_zamani, guncelleme_zamani
            ) VALUES (
                :ad, :vergi_no, :eposta, :sifre_hash, :rol, :iller, :turler, :kategoriler,
                :anahtar_kelimeler, :belgeler, :max_is_deneyim_orani, :yerli_istekli,
                :numune_verebilir, :mali_yeterlik_var, :max_risk, :telegram_chat_id,
                :bildirim_eposta, :ts, :ts
            )""",
            enc,
        )
        return self.get_by_id(cur.lastrowid)

    def get_by_email(self, eposta: str, include_hash: bool = False) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM sirketler WHERE eposta = ?", (eposta.strip().lower(),)
        ).fetchone()
        dec = _decode(row)
        return dec if include_hash else self._public(dec)

    def get_by_id(self, sirket_id: int, include_hash: bool = False) -> dict | None:
        row = self.conn.execute("SELECT * FROM sirketler WHERE id = ?", (sirket_id,)).fetchone()
        dec = _decode(row)
        return dec if include_hash else self._public(dec)

    def list_active(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM sirketler WHERE aktif = 1 ORDER BY id").fetchall()
        return [self._public(_decode(r)) for r in rows]

    def update_profile(self, sirket_id: int, updates: dict) -> dict | None:
        filtered = {k: v for k, v in updates.items() if k in self.PROFILE_FIELDS and v is not None}
        if not filtered:
            return self.get_by_id(sirket_id)
        for flag in ("yerli_istekli", "numune_verebilir", "mali_yeterlik_var"):
            if flag in filtered:
                filtered[flag] = int(bool(filtered[flag]))
        enc = _encode(filtered)
        sets = ", ".join(f"{k} = :{k}" for k in enc)
        self.conn.execute(
            f"UPDATE sirketler SET {sets}, guncelleme_zamani = :ts WHERE id = :id",
            {**enc, "ts": now(), "id": sirket_id},
        )
        return self.get_by_id(sirket_id)


class TrackingRepository:
    """Şirketlerin takip ettiği ihaleler (CRM / teklif hazırlık süreci)."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def upsert(self, sirket_id: int, ihale_id: str, durum: str = "inceleniyor",
               notlar: str = "", uygunluk_skoru: float | None = None) -> dict:
        if durum not in TAKIP_DURUMLARI:
            raise ValueError(f"Geçersiz takip durumu: {durum}")
        ts = now()
        exists = self.conn.execute(
            "SELECT 1 FROM ihale_takip WHERE sirket_id=? AND ihale_id=?", (sirket_id, ihale_id)
        ).fetchone()
        if exists:
            self.conn.execute(
                """UPDATE ihale_takip
                   SET durum=?, notlar=?, uygunluk_skoru=COALESCE(?, uygunluk_skoru), guncelleme_zamani=?
                   WHERE sirket_id=? AND ihale_id=?""",
                (durum, notlar, uygunluk_skoru, ts, sirket_id, ihale_id),
            )
        else:
            self.conn.execute(
                """INSERT INTO ihale_takip (sirket_id, ihale_id, durum, notlar, uygunluk_skoru, olusturma_zamani, guncelleme_zamani)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (sirket_id, ihale_id, durum, notlar, uygunluk_skoru, ts, ts),
            )
        return self.get_one(sirket_id, ihale_id)

    def get_one(self, sirket_id: int, ihale_id: str) -> dict | None:
        row = self.conn.execute(
            """SELECT t.*, i.baslik, i.kurum, i.il, i.ihale_turu, i.ihale_tarihi, i.url,
                      a.risk_skoru, a.risk_seviye
               FROM ihale_takip t
               JOIN ihaleler i ON i.id = t.ihale_id
               LEFT JOIN analizler a ON a.ihale_id = i.id
               WHERE t.sirket_id = ? AND t.ihale_id = ?""",
            (sirket_id, ihale_id),
        ).fetchone()
        return dict(row) if row else None

    def list_for_company(self, sirket_id: int, durum: str | None = None) -> list[dict]:
        sql = """SELECT t.*, i.baslik, i.kurum, i.il, i.ihale_turu, i.alt_kategori,
                        i.yayin_tarihi, i.ihale_tarihi, i.url, a.risk_skoru, a.risk_seviye
                 FROM ihale_takip t
                 JOIN ihaleler i ON i.id = t.ihale_id
                 LEFT JOIN analizler a ON a.ihale_id = i.id
                 WHERE t.sirket_id = ?"""
        params: list[Any] = [sirket_id]
        if durum:
            sql += " AND t.durum = ?"
            params.append(durum)
        sql += " ORDER BY t.guncelleme_zamani DESC"
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def delete(self, sirket_id: int, ihale_id: str) -> bool:
        cur = self.conn.execute(
            "DELETE FROM ihale_takip WHERE sirket_id=? AND ihale_id=?", (sirket_id, ihale_id)
        )
        return cur.rowcount > 0


class RuleRepository:
    """Şirket bazlı bildirim kuralları için CRUD deposu."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def list_for_company(self, sirket_id: int) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM sirket_bildirim_kurallari WHERE sirket_id=? ORDER BY id DESC", (sirket_id,)
        ).fetchall()
        out = []
        for r in rows:
            d = _decode(r)
            d["aktif"] = bool(d["aktif"])
            out.append(d)
        return out

    def list_all_active(self) -> list[dict]:
        rows = self.conn.execute(
            """SELECT r.*, s.ad AS sirket_adi, s.telegram_chat_id, s.bildirim_eposta, s.eposta AS sirket_eposta
               FROM sirket_bildirim_kurallari r
               JOIN sirketler s ON s.id = r.sirket_id
               WHERE r.aktif = 1 AND s.aktif = 1"""
        ).fetchall()
        out = []
        for r in rows:
            d = _decode(r)
            d["aktif"] = bool(d["aktif"])
            out.append(d)
        return out

    def create(self, sirket_id: int, rule: dict) -> dict:
        enc = _encode({
            "sirket_id": sirket_id,
            "ad": rule["ad"].strip(),
            "anahtar_kelimeler": rule.get("anahtar_kelimeler") or [],
            "iller": rule.get("iller") or [],
            "turler": rule.get("turler") or [],
            "kategoriler": rule.get("kategoriler") or [],
            "max_risk": int(rule.get("max_risk", 100)),
            "min_uygunluk": int(rule.get("min_uygunluk", 50)),
            "kanallar": rule.get("kanallar") or ["telegram"],
            "aktif": int(bool(rule.get("aktif", True))),
            "ts": now(),
        })
        cur = self.conn.execute(
            """INSERT INTO sirket_bildirim_kurallari
               (sirket_id, ad, anahtar_kelimeler, iller, turler, kategoriler,
                max_risk, min_uygunluk, kanallar, aktif, olusturma_zamani)
               VALUES (:sirket_id, :ad, :anahtar_kelimeler, :iller, :turler, :kategoriler,
                       :max_risk, :min_uygunluk, :kanallar, :aktif, :ts)""",
            enc,
        )
        return self.get_one(cur.lastrowid, sirket_id)

    def get_one(self, rule_id: int, sirket_id: int) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM sirket_bildirim_kurallari WHERE id=? AND sirket_id=?", (rule_id, sirket_id)
        ).fetchone()
        if not row:
            return None
        d = _decode(row)
        d["aktif"] = bool(d["aktif"])
        return d

    def update(self, rule_id: int, sirket_id: int, updates: dict) -> dict | None:
        allowed = ("ad", "anahtar_kelimeler", "iller", "turler", "kategoriler", "max_risk", "min_uygunluk", "kanallar", "aktif")
        filtered = {k: v for k, v in updates.items() if k in allowed and v is not None}
        if not filtered:
            return self.get_one(rule_id, sirket_id)
        if "aktif" in filtered:
            filtered["aktif"] = int(bool(filtered["aktif"]))
        enc = _encode(filtered)
        sets = ", ".join(f"{k} = :{k}" for k in enc)
        self.conn.execute(
            f"UPDATE sirket_bildirim_kurallari SET {sets} WHERE id = :id AND sirket_id = :sid",
            {**enc, "id": rule_id, "sid": sirket_id},
        )
        return self.get_one(rule_id, sirket_id)

    def delete(self, rule_id: int, sirket_id: int) -> bool:
        cur = self.conn.execute(
            "DELETE FROM sirket_bildirim_kurallari WHERE id=? AND sirket_id=?", (rule_id, sirket_id)
        )
        return cur.rowcount > 0


class FeedbackRepository:
    """Anomali tespiti için insan geri bildirimi deposu."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def add(self, ihale_id: str, etiket: str, sirket_id: int | None = None, aciklama: str = "") -> dict:
        if etiket not in ("gercek_anomali", "normal"):
            raise ValueError("etiket 'gercek_anomali' veya 'normal' olmalıdır")
        ts = now()
        cur = self.conn.execute(
            """INSERT INTO anomali_geri_bildirim (sirket_id, ihale_id, etiket, aciklama, olusturma_zamani)
               VALUES (?, ?, ?, ?, ?)""",
            (sirket_id, ihale_id, etiket, aciklama.strip(), ts),
        )
        return {"id": cur.lastrowid, "ihale_id": ihale_id, "etiket": etiket, "aciklama": aciklama.strip(), "olusturma_zamani": ts}

    def summary_for_ihale(self, ihale_id: str) -> dict[str, int]:
        rows = self.conn.execute(
            "SELECT etiket, COUNT(*) AS n FROM anomali_geri_bildirim WHERE ihale_id=? GROUP BY etiket",
            (ihale_id,),
        ).fetchall()
        return {r["etiket"]: r["n"] for r in rows}
