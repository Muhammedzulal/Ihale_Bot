"""Çok kullanıcılı şirket platformu, kimlik doğrulama, uygunluk motoru ve API testleri."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

FIX = json.loads((Path(__file__).parent / "fixtures" / "ornek_ilanlar.json").read_text(encoding="utf-8"))


@pytest.fixture()
def tmp_db(tmp_path, monkeypatch):
    from ihalebot import config
    from ihalebot.auth import auth_service
    from ihalebot.services.analyzer_cache import analyzer_cache

    monkeypatch.setattr(config, "DB_PATH", tmp_path / "platform_test.db")
    monkeypatch.setattr(config, "SECRET_KEY", "test-secret-key-123456")
    monkeypatch.setattr(config, "ADMIN_API_KEY", "secret-admin-key")
    analyzer_cache.invalidate()
    auth_service.clear_security_state()
    return tmp_path / "platform_test.db"


def test_auth_service_register_login_and_token(tmp_db):
    from ihalebot.auth import AuthError, auth_service

    sirket, token = auth_service.register(
        ad="Anadolu Yazılım A.Ş.",
        eposta="ihale@anadoluyazilim.com",
        sifre="GucluSifre123",
        iller=["ANKARA"],
        anahtar_kelimeler=["yazılım", "sunucu"],
        belgeler=["iso_9001", "iso_27001"],
    )
    assert sirket["ad"] == "Anadolu Yazılım A.Ş."
    assert "sifre_hash" not in sirket
    assert token.count(".") == 2

    # Aynı e-posta ile tekrar kayıt engellenmeli
    with pytest.raises(AuthError):
        auth_service.register(ad="Diğer", eposta="ihale@anadoluyazilim.com", sifre="123456")

    # Yanlış şifre reddedilmeli
    with pytest.raises(AuthError):
        auth_service.login("ihale@anadoluyazilim.com", "yanlis")

    # Doğru giriş ve token doğrulama
    s2, tok2 = auth_service.login("ihale@anadoluyazilim.com", "GucluSifre123")
    assert s2["id"] == sirket["id"]
    loaded = auth_service.get_company_from_token(tok2)
    assert loaded["eposta"] == "ihale@anadoluyazilim.com"


def test_eligibility_matcher_decisions():
    from ihalebot.services.matcher import EligibilityMatcher

    matcher = EligibilityMatcher()
    company = {
        "iller": ["ANKARA", "İSTANBUL"],
        "turler": ["Mal Alımı", "Kiralama ve Hizmet Alımı"],
        "kategoriler": [],
        "anahtar_kelimeler": ["yazılım", "sunucu"],
        "belgeler": ["iso_9001", "iso_27001"],
        "max_is_deneyim_orani": 40,
        "yerli_istekli": True,
        "numune_verebilir": True,
        "mali_yeterlik_var": True,
        "max_risk": 70,
    }

    # 1) Doğrudan uygun ihale
    t_ok = {
        "id": "1",
        "baslik": "Kurumsal Yazılım ve Sunucu Bakım Hizmeti",
        "il": "ANKARA",
        "ihale_turu": "Kiralama ve Hizmet Alımı",
        "risk_skoru": 20,
        "gereksinimler": {
            "is_deneyim_orani": 30,
            "sadece_yerli": True,
            "mali_yeterlik_istenmiyor": True,
            "belgeler": [{"kod": "iso_27001", "ad": "ISO 27001 Bilgi Güvenliği"}],
        },
    }
    res_ok = matcher.evaluate(company, t_ok)
    assert res_ok.karar == "Uygun"
    assert res_ok.uygunluk_skoru >= 85
    assert not res_ok.eksik_belgeler and not res_ok.engeller

    # 2) Eksik belgeli -> Koşullu Uygun
    t_cond = {
        **t_ok,
        "id": "2",
        "gereksinimler": {
            "is_deneyim_orani": 30,
            "sadece_yerli": True,
            "mali_yeterlik_istenmiyor": True,
            "belgeler": [{"kod": "tse", "ad": "TSE / Türk Standartları belgesi"}],
        },
    }
    res_cond = matcher.evaluate(company, t_cond)
    assert res_cond.karar == "Koşullu Uygun"
    assert "TSE / Türk Standartları belgesi" in res_cond.eksik_belgeler

    # 3) İş deneyimi kapasitesini aşan -> Uygun Değil
    t_no = {
        **t_ok,
        "id": "3",
        "gereksinimler": {"is_deneyim_orani": 80, "sadece_yerli": True, "belgeler": []},
    }
    res_no = matcher.evaluate(company, t_no)
    assert res_no.karar == "Uygun Değil"
    assert any("İş deneyimi" in e for e in res_no.engeller)


def test_turkish_case_insensitive_search(tmp_db):
    from ihalebot import db
    from ihalebot.collector.parser import parse_ad

    rec = parse_ad(FIX[0]["ad"], FIX[0]["detail"])
    rec["id"] = "tr_1"
    rec["baslik"] = "İSTANBUL Şehir İçi Işıklandırma İşleri"
    with db.connect() as conn:
        db.upsert_ihaleler(conn, [rec])
        total1, _ = db.search(conn, q="istanbul")
        total2, _ = db.search(conn, q="ışıklandırma")
        assert total1 == 1 and total2 == 1


def test_company_portal_api_end_to_end(tmp_db, monkeypatch):
    from fastapi.testclient import TestClient
    from api.main import app
    from ihalebot import db
    from ihalebot.analysis.requirements import extract
    from ihalebot.collector.parser import parse_ad
    from ihalebot.notify import notify_companies

    rec = parse_ad(FIX[0]["ad"], FIX[0]["detail"])
    rec["id"] = "ihale_100"
    rec["baslik"] = "Kuru Gıda ve Yazılım Alımı"
    rec["il"] = "ADANA"
    rec["ihale_tarihi"] = "2999-01-01 10:00"
    req = extract(rec["metin"])
    with db.connect() as conn:
        db.upsert_ihaleler(conn, [rec])
        db.upsert_analizler(conn, [{
            "ihale_id": "ihale_100",
            "tahmini_kategori": "Gıda",
            "kategori_guven": 0.91,
            "gereksinimler": req,
            "risk_skoru": 20.0,
            "risk_seviye": "Düşük",
            "risk_nedenleri": [],
            "anomali_skoru": 0.1,
            "anomali_mi": 0,
            "anomali_nedenleri": [],
            "benzerler": [],
        }])

    client = TestClient(app)

    # Modern web arayüzü kök dizinden sunulmalı
    root_res = client.get("/")
    assert root_res.status_code == 200 and "İhale Bot" in root_res.text

    # Yetkisiz arka plan görevi engellenmeli
    assert client.post("/gorevler/calistir").status_code == 403

    # 1) Şirket kaydı
    reg = client.post("/auth/kayit", json={
        "ad": "Çukurova Gıda Ltd.",
        "eposta": "teklif@cukurovagida.com",
        "sifre": "Sifre1234",
        "iller": ["ADANA"],
        "anahtar_kelimeler": ["kuru gıda"],
        "belgeler": ["iso_9001"],
        "max_is_deneyim_orani": 50,
    })
    assert reg.status_code == 200
    token = reg.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2) Oturum ve profil güncelleme
    assert client.get("/auth/ben", headers=headers).json()["ad"] == "Çukurova Gıda Ltd."
    upd = client.put("/sirket/profil", headers=headers, json={"telegram_chat_id": "999888"})
    assert upd.status_code == 200 and upd.json()["telegram_chat_id"] == "999888"

    # 3) Şirkete uygun ihaleler
    uyg = client.get("/sirket/uygun-ihaleler", headers=headers)
    assert uyg.status_code == 200
    assert uyg.json()["toplam"] == 1
    assert uyg.json()["kayitlar"][0]["uygunluk"]["uygunluk_skoru"] >= 70

    # 4) İhale takip (CRM)
    tk = client.post("/sirket/takip", headers=headers, json={
        "ihale_id": "ihale_100", "durum": "hazirlaniyor", "notlar": "Teklif dosyası açıldı"
    })
    assert tk.status_code == 200 and tk.json()["durum"] == "hazirlaniyor"
    assert len(client.get("/sirket/takip", headers=headers).json()["kayitlar"]) == 1
    assert client.delete("/sirket/takip/ihale_100", headers=headers).status_code == 200

    # 5) Şirket bildirim kuralı CRUD + multi-tenant bildirim
    kr = client.post("/sirket/kurallar", headers=headers, json={
        "ad": "Adana Gıda Kuralı",
        "anahtar_kelimeler": ["kuru gıda"],
        "iller": ["ADANA"],
        "min_uygunluk": 50,
        "kanallar": ["telegram"],
    })
    assert kr.status_code == 200
    rule_id = kr.json()["id"]
    assert len(client.get("/sirket/kurallar", headers=headers).json()["kurallar"]) == 1

    sent_msgs = []
    monkeypatch.setattr("ihalebot.notify.send_telegram", lambda txt, chat_id=None: sent_msgs.append((chat_id, txt)))
    nc = notify_companies()
    assert nc["gonderilen"] == 1
    assert sent_msgs[0][0] == "999888"
    assert "Şirket uygunluğu" in sent_msgs[0][1]

    assert client.put(f"/sirket/kurallar/{rule_id}", headers=headers, json={"aktif": False}).json()["aktif"] is False
    assert client.delete(f"/sirket/kurallar/{rule_id}", headers=headers).status_code == 200

    # 6) Anomali geri bildirimi
    fb = client.post("/anomaliler/ihale_100/geri-bildirim", headers=headers, json={"etiket": "normal", "aciklama": "Standart gıda alımı"})
    assert fb.status_code == 200 and fb.json()["etiket"] == "normal"

    # 7) Şartname analizinde girişli şirket için uygunluk dönmesi
    sart = client.post(
        "/sartname/analiz",
        headers=headers,
        files={"dosya": ("sartname.txt", FIX[0]["detail"]["text"].encode("utf-8"), "text/plain")},
    )
    assert sart.status_code == 200
    assert "uygunluk" in sart.json()


def test_telegram_bot_commands(tmp_db):
    from ihalebot import db
    from ihalebot.auth import auth_service
    from ihalebot.collector.parser import parse_ad
    from ihalebot.notify.telegram_bot import TelegramBotHandler

    rec = parse_ad(FIX[0]["ad"], FIX[0]["detail"])
    rec["id"] = "tg_1"
    rec["baslik"] = "Çelik Boru ve Yazılım Alımı"
    rec["ihale_tarihi"] = "2999-01-01 10:00"
    with db.connect() as conn:
        db.upsert_ihaleler(conn, [rec])

    auth_service.register(
        ad="Demir Çelik A.Ş.",
        eposta="bot@demircelik.com",
        sifre="123456",
        anahtar_kelimeler=["çelik"],
    )

    bot = TelegramBotHandler(token="dummy")
    help_msg = bot.handle_command("/help")
    assert "/ara" in help_msg and "/uygun" in help_msg and "/istatistik" in help_msg

    stats_msg = bot.handle_command("/istatistik")
    assert "Toplam ihale: <b>1</b>" in stats_msg

    ara_msg = bot.handle_command("/ara çelik")
    assert "Çelik Boru" in ara_msg

    uygun_msg = bot.handle_command("/uygun bot@demircelik.com")
    assert "Demir Çelik A.Ş." in uygun_msg

    # Chat ID bağlı şirket için yetkisiz sohbet reddedilmeli, yetkili sohbet e-postasız da çalışmalı
    auth_service.register(
        ad="Korumalı Bilişim A.Ş.",
        eposta="guvenli@bilisim.com",
        sifre="123456",
        anahtar_kelimeler=["yazılım"],
        telegram_chat_id="555111",
    )
    denied = bot.handle_command("/uygun guvenli@bilisim.com", chat_id="999000")
    assert "reddedildi" in denied.lower()
    auto_ok = bot.handle_command("/uygun", chat_id="555111")
    assert "Korumalı Bilişim A.Ş." in auto_ok


def test_auth_logout_and_rate_limit(tmp_db):
    from fastapi.testclient import TestClient
    from api.main import app
    from ihalebot.auth import AuthError, auth_service

    client = TestClient(app)
    reg = client.post("/auth/kayit", json={
        "ad": "Güvenlik Test A.Ş.",
        "eposta": "sec@test.com",
        "sifre": "Parola123",
    })
    assert reg.status_code == 200
    token = reg.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Çıkış sonrası aynı token reddedilmeli
    assert client.post("/auth/cikis", headers=headers).status_code == 200
    assert client.get("/auth/ben", headers=headers).status_code == 401

    # Kaba kuvvet denemesi hız sınırına takılmalı
    for _ in range(auth_service.MAX_LOGIN_ATTEMPTS):
        with pytest.raises(AuthError):
            auth_service.login("sec@test.com", "yanlis-sifre")
    with pytest.raises(AuthError, match="Çok fazla başarısız"):
        auth_service.login("sec@test.com", "Parola123")


def test_ihaleglobal_client_and_piyasa_api(tmp_db, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from api.main import app
    from ihalebot import db
    from ihalebot.collector.ihaleglobal_api import IhaleGlobalClient
    from ihalebot.collector.parser import parse_ad

    fake_responses = {
        "veri_surum": [{"id": 1, "surum": "v2026-W51", "guncelleme": "2026-12-14T05:44:30+00:00"}],
        "veri_rekabet_endeksi:genel": [
            {"boyut": "genel", "deger": "Tumu", "yil": 2025, "ihale_sayisi": 155549, "tek_teklif_pct": 25.9, "tenzilat_ort": 17.3},
            {"boyut": "genel", "deger": "Tumu", "yil": 2026, "ihale_sayisi": 161290, "tek_teklif_pct": 15.0, "tenzilat_ort": 24.7},
        ],
        "veri_rekabet_endeksi:sektor": [
            {"boyut": "sektor", "deger": "İnşaat - Altyapı - Üstyapı - Yapım", "yil": 2026, "ihale_sayisi": 18000, "tek_teklif_pct": 13.8, "tenzilat_ort": 22.1},
        ],
        "veri_rekabet_endeksi:il": [
            {"boyut": "il", "deger": "ANKARA", "yil": 2026, "ihale_sayisi": 12450, "tek_teklif_pct": 21.4, "tenzilat_ort": 19.8},
        ],
        "veri_rekabet_endeksi:usul": [
            {"boyut": "usul", "deger": "Açık", "yil": 2026, "ihale_sayisi": 120000, "tek_teklif_pct": 18.0, "tenzilat_ort": 24.0},
        ],
        "veri_dt_endeksi": [
            {"boyut": "genel", "deger": "Tumu", "yil": 2026, "islem_sayisi": 1723246, "medyan_bedel": 39500, "toplam_bedel": 395607391780},
        ],
        "veri_il_sektor": [{"il": "ANKARA", "sektor": "İnşaat", "ihale_sayisi": 38681, "toplam_bedel": 4429425134026}],
        "veri_il_yerlilik": [{"il": "ANKARA", "sektor": "Bilişim", "ihale_sayisi": 400, "toplam_bedel": 1000000, "yerli_bedel": 700000, "yerli_pct": 70.0}],
        "veri_il_top_kurum": [{"il": "ANKARA", "kurum": "TOKİ", "sozlesme_sayisi": 4557, "bedel": 830834525354, "sira": 1}],
        "veri_il_top_firma": [{"il": "ANKARA", "firma": "Örnek İnşaat A.Ş.", "firma_il": "ANKARA", "sozlesme_sayisi": 26, "bedel": 191359345651, "sira": 1}],
    }

    calls = {"n": 0}

    class FakeResp:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self):
            pass

        def json(self):
            return self._payload

    def fake_get(url, headers=None, params=None, timeout=12):
        calls["n"] += 1
        ep = url.rsplit("/", 1)[-1]
        if ep == "veri_rekabet_endeksi":
            boyut = (params or {}).get("boyut", "eq.genel").replace("eq.", "")
            return FakeResp(fake_responses[f"{ep}:{boyut}"])
        return FakeResp(fake_responses[ep])

    ig = IhaleGlobalClient(cache_file=tmp_path / "ig_cache.json", ttl_sec=600)
    monkeypatch.setattr(ig._session, "get", fake_get)
    monkeypatch.setattr("ihalebot.collector.ihaleglobal_api.ihaleglobal_client", ig)

    ov = ig.get_overview()
    assert ov["surum"] == "v2026-W51"
    assert ov["aktif_yil"] == 2026
    assert ov["son_genel"]["tenzilat_ort"] == 24.7
    calls_after_first = calls["n"]
    # Bellek önbelleği tekrar istek atmamalı
    assert ig.get_overview()["aktif_yil"] == 2026
    assert calls["n"] == calls_after_first

    # API uç noktaları ve ihale detay piyasa referansı
    rec = parse_ad(FIX[0]["ad"], FIX[0]["detail"])
    rec["id"] = "ig_test_1"
    rec["il"] = "ANKARA"
    with db.connect() as conn:
        db.upsert_ihaleler(conn, [rec])

    client = TestClient(app)
    r_ov = client.get("/piyasa/ozet")
    assert r_ov.status_code == 200 and r_ov.json()["lisans"] == "CC BY 4.0"

    r_il = client.get("/piyasa/il/ankara")
    assert r_il.status_code == 200
    assert r_il.json()["il"] == "ANKARA" and r_il.json()["ortalama_yerlilik_pct"] == 70.0
    assert r_il.json()["top_kurumlar"][0]["kurum"] == "TOKİ"

    r_rk = client.get("/piyasa/rekabet?boyut=sektor&yil=2026")
    assert r_rk.status_code == 200 and r_rk.json()["kayit_sayisi"] == 1

    r_det = client.get("/ihaleler/ig_test_1?piyasa=true")
    assert r_det.status_code == 200
    assert r_det.json()["piyasa_referans"]["tenzilat_ort"] == 19.8

    r_pred = client.post("/fiyat/tahmin?piyasa=true", json={
        "ihale_turu": "Mal Alımı",
        "yaklasik_maliyet": 2_000_000,
        "alt_kategori": "Gıda",
        "teklif_sayisi": 5,
        "il": "ANKARA",
    })
    assert r_pred.status_code == 200
    assert r_pred.json()["ekap_il_referans"]["tenzilat_ort"] == 19.8


def test_calendar_ics_deadline_digest_and_compare(tmp_db, monkeypatch):
    from datetime import datetime, timedelta
    from fastapi.testclient import TestClient
    from api.main import app
    from ihalebot import db
    from ihalebot.analysis.requirements import extract
    from ihalebot.collector.parser import parse_ad
    from ihalebot.notify import notify_deadlines, send_daily_digest
    from ihalebot.services.calendar_ics import tenders_to_ics

    # 2 gün sonra bitecek acil ihale + 20 gün sonra bitecek normal ihale
    soon_dt = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d 10:30")
    later_dt = (datetime.now() + timedelta(days=20)).strftime("%Y-%m-%d 14:00")

    r1 = parse_ad(FIX[0]["ad"], FIX[0]["detail"])
    r1["id"], r1["baslik"], r1["il"], r1["ihale_tarihi"] = "cmp_1", "Kurumsal Yazılım ve Sunucu Alımı", "ANKARA", soon_dt
    r2 = parse_ad(FIX[1]["ad"], FIX[1]["detail"])
    r2["id"], r2["baslik"], r2["il"], r2["ihale_tarihi"] = "cmp_2", "Bina Onarım ve Yapım İşi", "İSTANBUL", later_dt

    with db.connect() as conn:
        db.upsert_ihaleler(conn, [r1, r2])
        db.upsert_analizler(conn, [
            {"ihale_id": "cmp_1", "tahmini_kategori": "Yazılım", "kategori_guven": 0.9,
             "gereksinimler": extract(r1["metin"]), "risk_skoru": 20.0, "risk_seviye": "Düşük",
             "risk_nedenleri": [], "anomali_skoru": 0.1, "anomali_mi": 0, "anomali_nedenleri": [], "benzerler": []},
            {"ihale_id": "cmp_2", "tahmini_kategori": "Yapım", "kategori_guven": 0.88,
             "gereksinimler": extract(r2["metin"]), "risk_skoru": 45.0, "risk_seviye": "Orta",
             "risk_nedenleri": [], "anomali_skoru": 0.2, "anomali_mi": 0, "anomali_nedenleri": [], "benzerler": []},
        ])

    # 1) ICS takvim üretimi
    ics = tenders_to_ics([r1, r2])
    assert "BEGIN:VCALENDAR" in ics and "BEGIN:VEVENT" in ics and "TRIGGER:-P3D" in ics

    client = TestClient(app)
    reg = client.post("/auth/kayit", json={
        "ad": "Takvim Test Bilişim A.Ş.",
        "eposta": "takvim@test.com",
        "sifre": "Parola123",
        "iller": ["ANKARA"],
        "anahtar_kelimeler": ["yazılım", "sunucu"],
        "telegram_chat_id": "777111",
    })
    assert reg.status_code == 200
    headers = {"Authorization": f"Bearer {reg.json()['token']}"}

    # Takibe al ve .ics indir
    assert client.post("/sirket/takip", headers=headers, json={"ihale_id": "cmp_1", "durum": "hazirlaniyor", "notlar": "Acil"}).status_code == 200
    r_ics_one = client.get("/ihaleler/cmp_1/takvim.ics")
    assert r_ics_one.status_code == 200 and "text/calendar" in r_ics_one.headers["content-type"] and "Kurumsal Yaz" in r_ics_one.text
    r_ics_all = client.get("/sirket/takip/takvim.ics", headers=headers)
    assert r_ics_all.status_code == 200 and "BEGIN:VEVENT" in r_ics_all.text

    # 2) Son teklif tarihi hatırlatması (tek sefer gönderilir, tekrarında mükerrer göndermez)
    sent = []
    monkeypatch.setattr("ihalebot.notify.send_telegram", lambda txt, chat_id=None: sent.append((chat_id, txt)))
    d1 = notify_deadlines(days_ahead=3)
    assert d1["gonderilen"] == 1 and sent[0][0] == "777111" and "Son Teklif Hatırlatması" in sent[0][1]
    d2 = notify_deadlines(days_ahead=3)
    assert d2["gonderilen"] == 0

    # 3) Günlük özet (Daily Digest)
    r_dig = client.get("/sirket/gunluk-ozet?min_uygunluk=50", headers=headers)
    assert r_dig.status_code == 200 and r_dig.json()["adet"] >= 1
    r_dig_send = client.post("/sirket/gunluk-ozet/gonder?kanal=telegram&min_uygunluk=50", headers=headers)
    assert r_dig_send.status_code == 200 and r_dig_send.json()["gonderilen"] == 1
    assert any("Günlük İhale Özeti" in msg for _, msg in sent)
    assert send_daily_digest(min_uygunluk=50, dry_run=True)["ozetler"]

    # 4) İki ihaleyi yan yana kıyaslama
    r_cmp = client.get("/ihaleler/karsilastir?ids=cmp_1,cmp_2", headers=headers)
    assert r_cmp.status_code == 200
    cmp_body = r_cmp.json()
    assert cmp_body["adet"] == 2
    assert cmp_body["ihaleler"][0]["uygunluk"] is not None
    assert cmp_body["ihaleler"][0]["id"] == "cmp_1" and cmp_body["ihaleler"][1]["id"] == "cmp_2"


def test_direct_sartname_shortcuts_and_ekap_links(tmp_db):
    from fastapi.testclient import TestClient
    from api.main import app
    from ihalebot import db
    from ihalebot.collector.parser import parse_ad

    rec = parse_ad(FIX[0]["ad"], FIX[0]["detail"])
    rec["id"] = "dir_1"
    rec["dosyalar"] = [{"fileLink": "IlanEki/2026/12/01/ILN1/", "displayName": "sartname.pdf"}]
    with db.connect() as conn:
        db.upsert_ihaleler(conn, [rec])

    client = TestClient(app)

    # 1) İhale detayında EKAP arama linki ve normalize edilmiş dosya linkleri olmalı
    det = client.get("/ihaleler/dir_1")
    assert det.status_code == 200
    det_json = det.json()
    assert "ekap.kik.gov.tr" in det_json["ekap_arama_url"]
    assert det_json["dosya_linkleri"][0]["ad"] == "sartname.pdf"
    assert det_json["dosya_linkleri"][0]["url"].startswith("https://www.ilan.gov.tr/")

    # 2) İlan metni .txt indirme
    dl = client.get("/ihaleler/dir_1/metin-indir")
    assert dl.status_code == 200 and "text/plain" in dl.headers["content-type"]
    assert "İKN:" in dl.text

    # 3) Sistemdeki ihaleden tek tıkla doğrudan şartname analizi
    r_ih = client.post("/sartname/analiz-ihale/dir_1")
    assert r_ih.status_code == 200
    body = r_ih.json()
    assert body["gereksinimler"]["is_deneyim_orani"] == 30
    assert body["ihale"]["id"] == "dir_1" and body["metin_yontemi"] == "ilan_veritabani"

    # 4) Örnek şartname + doğrudan metin analizi
    r_demo = client.get("/sartname/ornek")
    assert r_demo.status_code == 200 and len(r_demo.json()["metin"]) > 50
    r_txt = client.post("/sartname/analiz-metin", json={"metin": r_demo.json()["metin"], "baslik": "Demo"})
    assert r_txt.status_code == 200 and r_txt.json()["metin_yontemi"] == "dogrudan_metin"

    # 5) URL analizinde SSRF (localhost) engellenmeli
    r_ssrf = client.post("/sartname/analiz-url", json={"url": "http://127.0.0.1:8000/saglik"})
    assert r_ssrf.status_code == 400


