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


def test_gereksinim_uc_durumlar_v2():
    from ihalebot.analysis.requirements import extract
    # EKAP şablonundaki 'kısmı teklif', 'yeterliliğe' ve 'TÜRKAK Akreditasyon Markası' yanlış pozitifi
    metin = (
        "4.1. ... ile fiyat dışı unsurlara ilişkin bilgi ve belgelere aşağıda yer verilmiştir\n"
        "4.2. Ekonomik ve mali yeterliliğe ilişkin belge veya kriterler belirtilmemiştir.\n"
        "4.3.1. Numune sunulması ve demonstrasyon yapılması istenmektedir.\n"
        "4.3.2. TÜRKAK Akreditasyon Markası taşıyan belge ve sertifikalar... TS 7808\n"
        "5- Ekonomik açıdan en avantajlı teklif sadece fiyat esasına göre belirlenecektir.\n"
        "10- Bu ihalede, kısmı teklif verilebilir."
    )
    req = extract(metin)
    kodlar = {b["kod"] for b in req["belgeler"]}
    assert req["kismi_teklif_verilebilir"] is True
    assert req["mali_yeterlik_istenmiyor"] is True
    assert req["marka_ifadesi"] is False
    assert req["fiyat_disi_unsur"] is False
    assert "numune" in kodlar and "tse" in kodlar

    # Gerçek fiyat dışı unsur + 2886 çok satırlı tablo çıkarımı (FIX[1])
    req_fdu = extract("5- Ekonomik açıdan en avantajlı teklif fiyatla birlikte fiyat dışındaki unsurlar da dikkate alınarak belirlenecektir.")
    assert req_fdu["fiyat_disi_unsur"] is True

    req_tablo = extract(FIX[1]["detail"]["text"])
    assert req_tablo["muhammen_bedel"] == pytest.approx(2360000.0)
    assert req_tablo["gecici_teminat"] == pytest.approx(70800.0)


def test_etiketli_100_dogrulama_seti():
    from ihalebot.analysis.requirements import evaluate_benchmark
    bench_path = Path(__file__).resolve().parent.parent / "data" / "ornek" / "gereksinim_etiketli_100.json"
    data = json.loads(bench_path.read_text(encoding="utf-8"))
    assert len(data) == 100
    # Küçük alt küme üzerinde şema ve metrik hesabı kontrolü
    res = evaluate_benchmark(data[:5], {d["id"]: "" for d in data[:5]})
    assert res["ilan_sayisi"] == 5 and res["alan_sayisi"] == 11


def test_bildirim_limit_ve_api(tmp_db, monkeypatch):
    from fastapi.testclient import TestClient
    from api.main import app
    from ihalebot import db
    from ihalebot.collector.parser import parse_ad
    from ihalebot.notify import notify

    recs = []
    for idx in range(3):
        r = parse_ad(FIX[0]["ad"], FIX[0]["detail"])
        r["id"] = f"test_{idx}"
        r["baslik"] = f"Yazılım ve bilgisayar alımı {idx}"
        r["ihale_tarihi"] = "2999-01-01 10:00"
        recs.append(r)
    with db.connect() as conn:
        db.upsert_ihaleler(conn, recs)

    gonderilen_mesajlar = []
    monkeypatch.setattr("ihalebot.notify.send_telegram", lambda txt, chat_id=None: gonderilen_mesajlar.append(txt))
    out = notify(limit=2)
    assert out["gonderilen"] == 2 and len(gonderilen_mesajlar) == 2

    client = TestClient(app)
    assert client.get("/saglik").json()["kayit"] == 3
    assert client.get("/ihaleler?q=bilgisayar").json()["toplam"] == 3
    assert client.get("/bildirimler/kurallar").status_code == 200
    assert client.get("/bildirimler/onizleme?limit=2").status_code == 200
    r_sart = client.post("/sartname/analiz", files={"dosya": ("ornek.txt", FIX[0]["detail"]["text"].encode("utf-8"), "text/plain")})
    assert r_sart.status_code == 200 and r_sart.json()["gereksinimler"]["is_deneyim_orani"] == 30
    assert r_sart.json()["metin_yontemi"] == "text" and r_sart.json()["ocr_kullanildi"] is False


def test_ocr_fallback_ve_durum(monkeypatch):
    from ihalebot.analysis.requirements import extract
    from ihalebot.collector import documents

    status = documents.ocr_available()
    assert {"hazir", "pytesseract", "tesseract", "mesaj"} <= status.keys()

    # Metin katmanı olmayan PDF'de OCR yedeği devreye girmeli
    monkeypatch.setattr(
        documents,
        "ocr_pdf_to_text",
        lambda data, lang="tur+eng": "İş deneyimi teklif edilen bedelin % 35 oranından az olmamak üzere. Numune sunulması istenmektedir.",
    )
    info = documents.extract_text_with_info(b"%PDF-1.4 empty", "taranmis.pdf", use_ocr=True)
    assert info["yontem"] == "ocr" and info["ocr_kullanildi"] is True
    req = extract(info["metin"])
    assert req["is_deneyim_orani"] == 35 and any(b["kod"] == "numune" for b in req["belgeler"])

    # OCR kapatılırsa metin boş ve uyarı dolu dönmeli
    info_no = documents.extract_text_with_info(b"%PDF-1.4 empty", "taranmis.pdf", use_ocr=False)
    assert info_no["metin"] == "" and info_no["yontem"] == "bos" and info_no["uyari"]


def test_fiyat_kirim_prototip_ve_model():
    from ihalebot.analysis.price import PriceModel, evaluate_price_models, load_results_csv, summarize_results

    df = load_results_csv()
    assert len(df) == 120
    ozet = summarize_results(df)
    assert ozet["kayit_sayisi"] == 120
    assert 5.0 < ozet["ortalama_kirim_orani"] < 30.0
    assert ozet["teklif_kirim_korelasyon"] is not None and ozet["teklif_kirim_korelasyon"] > 0.3

    ev = evaluate_price_models(df, folds=5)
    taban_mae = ev["modeller"][0]["mae"]
    assert ev["en_iyi"]["mae"] < taban_mae
    assert ev["en_iyi"]["r2"] > 0.5

    model = PriceModel().fit(df)
    pred = model.predict("Mal Alımı", 2_500_000, "Bilgisayar ve Bilişim Ekipmanları", teklif_sayisi=6, il="ANKARA")
    assert 0 < pred["tahmini_kirim_orani"] < 40
    assert pred["tahmini_sozlesme_bedeli"] < 2_500_000
    assert pred["guven_araligi_kirim"][0] <= pred["tahmini_kirim_orani"] <= pred["guven_araligi_kirim"][1]

    # Türkçe noktalı virgül ve virgüllü sayı biçimli CSV desteği
    tr_csv = (
        "ihale_turu;alt_kategori;il;yaklasik_maliyet;sozlesme_bedeli;teklif_sayisi\n"
        "Mal Alımı;Gıda;ANKARA;1.000.000,00;850.000,00;5\n"
        "Yapım İşi;Bina Yapım İşleri;İSTANBUL;5.000.000,00;4.000.000,00;8\n"
    ).encode("utf-8")
    df_tr = load_results_csv(tr_csv)
    assert len(df_tr) == 2
    assert df_tr.loc[0, "kirim_orani"] == pytest.approx(15.0)
    assert df_tr.loc[1, "kirim_orani"] == pytest.approx(20.0)


def test_fiyat_ocr_ve_demo_sartname_api(tmp_db):
    from fastapi.testclient import TestClient
    from api.main import app

    client = TestClient(app)
    r_ocr = client.get("/ocr/durum")
    assert r_ocr.status_code == 200 and "hazir" in r_ocr.json()

    r_fa = client.get("/fiyat/analiz")
    assert r_fa.status_code == 200
    body = r_fa.json()
    assert body["ozet"]["kayit_sayisi"] == 120 and "en_iyi" in body["model_degerlendirme"]

    r_ft = client.post("/fiyat/tahmin", json={
        "ihale_turu": "Yapım İşi",
        "yaklasik_maliyet": 10_000_000,
        "alt_kategori": "Bina Yapım İşleri",
        "teklif_sayisi": 8,
        "il": "ANKARA",
    })
    assert r_ft.status_code == 200 and r_ft.json()["tahmini_sozlesme_bedeli"] < 10_000_000

    demo_path = Path(__file__).resolve().parent.parent / "data" / "ornek" / "ornek_sartname_demo.txt"
    r_demo = client.post("/sartname/analiz", files={"dosya": ("ornek_sartname_demo.txt", demo_path.read_bytes(), "text/plain")})
    assert r_demo.status_code == 200
    g = r_demo.json()["gereksinimler"]
    assert g["is_deneyim_orani"] == 40
    assert g["kismi_teklif_verilebilir"] is True
    assert g["fiyat_disi_unsur"] is True
    assert g["sadece_yerli"] is True
