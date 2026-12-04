import json
from pathlib import Path

import pytest

FIX = json.loads((Path(__file__).parent / "fixtures" / "ornek_ilanlar.json").read_text(encoding="utf-8"))


@pytest.fixture()
def tmp_db(tmp_path, monkeypatch):
    from ihalebot import config
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    return tmp_path / "test.db"


def test_parse_kik_ilani():
    from ihalebot.collector.parser import parse_ad
    r = parse_ad(FIX[0]["ad"], FIX[0]["detail"])
    assert r["id"] == "2313547"
    assert r["ikn"] == "2026/2436219"
    assert r["ihale_turu"] == "Mal Alımı"
    assert r["ihale_tarihi"] == "2026-12-25 10:30"
    assert r["yayin_tarihi"] == "2026-12-04"  # UTC 21:00 -> Türkiye saatiyle ertesi gün
    assert r["il"] == "ADANA"
    assert "Kuru Gıda" in r["konu"]
    assert r["url"].startswith("https://www.ilan.gov.tr/ilan/2313547")


def test_parse_html_icerik():
    from ihalebot.collector.parser import html_to_text, extract_konu
    html = ("<table><tr><td>3.1. Adı</td><td>:</td><td>Kırtasiye Alımı</td></tr>"
            "<tr><td>3.2. Niteliği, türü ve miktarı</td><td>:</td><td>50 kalem</td></tr></table>")
    text = "3- İhale konusu mal alımının\n" + html_to_text(html)
    assert extract_konu(text) == "Kırtasiye Alımı | 50 kalem"


def test_gereksinim_cikarimi():
    from ihalebot.analysis.requirements import extract, summary_lines
    req = extract(FIX[0]["detail"]["text"])
    assert req["is_deneyim_orani"] == 30
    assert req["sadece_yerli"] is True
    assert req["mali_yeterlik_istenmiyor"] is True
    assert any(b["kod"] == "numune" for b in req["belgeler"])
    assert any("İş deneyimi" in s for s in summary_lines(req))


def test_muhammen_bedel_2886():
    from ihalebot.analysis.requirements import extract
    req = extract("Muhammen bedeli : 3.681.377,19-TL / 3 YIL + KDV\nGeçici teminat tutarı: 110.441,32 TL")
    assert req["muhammen_bedel"] == pytest.approx(3681377.19)
    assert req["gecici_teminat"] == pytest.approx(110441.32)


def test_db_ve_arama(tmp_db):
    from ihalebot import db
    from ihalebot.collector.parser import parse_ad
    recs = [parse_ad(x["ad"], x["detail"]) for x in FIX]
    with db.connect() as conn:
        yeni, guncel = db.upsert_ihaleler(conn, recs)
        assert len(yeni) == 3 and guncel == 0
        yeni, guncel = db.upsert_ihaleler(conn, recs)
        assert yeni == [] and guncel == 3
        total, rows = db.search(conn, q="ramazan")
        assert total == 1 and rows[0]["id"] == "2313547"
        assert db.get_ihale(conn, "2313547")["kategoriler"][0] == "Mal Alım İhaleleri"


def test_bildirim_kurali():
    from ihalebot.collector.parser import parse_ad
    from ihalebot.notify import format_message, matches
    rec = parse_ad(FIX[0]["ad"], FIX[0]["detail"])
    rec["ihale_tarihi"] = "2999-01-01 10:00"
    assert matches(rec, {"anahtar_kelimeler": ["KURU GIDA"], "iller": ["Adana"]})
    assert not matches(rec, {"anahtar_kelimeler": ["yazılım"]})
    assert not matches(rec, {"turler": ["Yapım İşi"]})
    assert "Kuru gıda" in format_message(rec, "test", html=False)


def test_risk_skoru():
    from ihalebot.analysis.scoring import risk_score
    rec = {"yayin_tarihi": "2026-12-01", "ihale_tarihi": "2026-12-06 10:00", "ihale_usulu": "4734", "ihale_turu": "Mal Alımı"}
    req = {"is_deneyim_orani": 80, "belgeler": [{"kod": "numune"}], "mali_yeterlik_istenmiyor": True}
    r = risk_score(rec, req, None)
    assert r["risk_skoru"] == 55 and r["risk_seviye"] == "Yüksek"
