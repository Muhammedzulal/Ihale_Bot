# İhale Bot

Dijital Dönüşüm dersi kapsamındaki 3 kişilik proje: **ilan.gov.tr** üzerindeki kamu ihale ilanlarını
otomatik toplayan, NLP/ML ile analiz eden, REST API ve panel üzerinden sunan ve kullanıcı kriterlerine
uyan yeni ihaleler için Telegram / e-posta bildirimi gönderen sistem.

```
ilan.gov.tr API ──► collector ──► SQLite ──► analysis (NLP/ML) ──► FastAPI  ──► dış sistemler
   (requests /       (ayrıştırma,                 ├ gereksinim çıkarımı      Streamlit ──► kullanıcı
    Playwright)       PDF/DOCX)                   ├ kategori sınıflandırma   Telegram / e-posta
                                                  ├ benzer ihale arama
       APScheduler (periyodik)                    ├ anomali tespiti
                                                  └ katılım zorluğu skoru
```

## Kurulum

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows  (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
playwright install chromium     # yalnızca --mode playwright kullanılacaksa
copy .env.example .env          # bildirim ayarları için doldurun
```

## Hızlı başlangıç

```bash
python -m ihalebot collect --pages 200   # tüm aktif ihaleleri çek (~4000 ilan, sayfa başına 20)
python -m ihalebot analyze               # gereksinim, kategori, benzerlik, anomali, risk
python -m ihalebot experiment            # Ar-Ge deneyleri -> reports/metrics.json + grafikler
streamlit run dashboard/app.py           # panel: http://localhost:8501
uvicorn api.main:app --reload            # API:   http://127.0.0.1:8000/docs
```

Hazır veri seti ile denemek için (çekmeden):

```bash
python -m ihalebot import data/ornek/ihaleler_2026-12-04.json.gz
python -m ihalebot analyze
```

Diğer komutlar:

| Komut | Açıklama |
|---|---|
| `python -m ihalebot collect --pages 10` | Artımlı çekim: bilinen ilanlara gelince durur |
| `python -m ihalebot collect --mode playwright --show` | API doğrudan engellenirse gerçek tarayıcı üzerinden çeker |
| `python -m ihalebot run` | collect + analyze + yeni ilanlar için bildirim |
| `python -m ihalebot schedule --hours 6` | APScheduler ile 6 saatte bir `run` |
| `python -m ihalebot notify --dry-run` | Gönderilecek bildirimleri önizle |
| `python -m ihalebot notify --check-bot` | Telegram bot bağlantısını ve `chat_id` bilgisini sorgula |
| `python -m ihalebot notify --test` | Tek mesajlık canlı Telegram / e-posta demo bildirimi gönder |
| `python -m ihalebot sartname dosya.pdf` | PDF/DOCX şartnameden gereksinim çıkarımı + benzer ihaleler |
| `python -m ihalebot stats` | Veri tabanı özeti |
| `pytest` | Testler |

## Proje yapısı

```
ihalebot/
  config.py                 ayarlar (.env okunur)
  db.py                     SQLite şeması ve sorgular (API ve panel ortak kullanır)
  collector/
    ilan_api.py             ilan.gov.tr JSON API istemcisi (requests + Playwright yedek modu)
    parser.py               API yanıtı -> yapılandırılmış kayıt (İKN, tarih, usul, tür, konu...)
    documents.py            PDF (pdfplumber/pypdf), DOCX, HTML, TXT metin çıkarma
    legacy_playwright_scraper.py   ilk prototip (link toplama), referans için
  analysis/
    requirements.py         kural tabanlı NLP: iş deneyimi oranı, belgeler, numune, yerli istekli, muhammen bedel...
    classifier.py           TF-IDF + NB / LogReg / LinearSVC karşılaştırması, kalibre edilmiş kategori modeli
    scoring.py              benzerlik (kosinüs), IsolationForest + kural anomali, katılım zorluğu skoru
    experiments.py          Ar-Ge deney düzeneği ve grafikler
  notify/                   Telegram Bot API ve SMTP bildirimleri
api/main.py                 FastAPI uç noktaları
dashboard/app.py            Streamlit paneli
config/bildirim_kurallari.json   bildirim kriterleri
tools/browser_export.js     tarayıcı konsolundan veri dışa aktarma (son çare yedek)
docs/ARGE_RAPORU.md         Ar-Ge raporu
docs/MODUL_VE_SUNUM_REHBERI.md  ekip için modül çalışma ve sunum/demo rehberi
data/ornek/gereksinim_etiketli_100.json  elle etiketlenmiş 100 ilanlık doğrulama seti
```

## Veri kaynağı

ilan.gov.tr'nin arayüzünün kullandığı JSON uç noktaları:

* `POST /api/api/services/app/Ad/AdsByFilter` — `{"keys": {"ats": [3]}, "skipCount": 0, "maxResultCount": 20}` (ats=3 → ihale)
* `GET /api/api/services/app/AdDetail/GetAdDetail?id=<id>` — HTML ilan metni, kategori ağacı, usul/tür/tarih/İKN filtreleri

Sayfa başına en fazla 20 kayıt döner. İstekler arasında varsayılan 0,4 sn bekleme vardır (`IHALEBOT_DELAY`).
Şartname dokümanlarının kendisi EKAP'ta (giriş gerektirir) olduğundan sistem ilan metnini analiz eder;
elde edilen şartname PDF/DOCX dosyaları `sartname` komutu veya panelden yüklenerek analiz edilir.

## Canlıya Alma (Docker Compose)

Üretim/canlı ortamda **API**, **Web Paneli** ve **Otomatik Zamanlayıcı (Scheduler)** tek komutla ayağa kalkar:

```bash
copy .env.example .env    # IHALEBOT_SECRET_KEY ve bildirim bilgilerini doldurun
docker compose up -d --build
```

Servisler:
* **Web Paneli (Şirket Portalı):** `http://localhost:8501`
* **REST API & Swagger:** `http://localhost:8000/docs`
* **Scheduler:** 6 saatte bir `collect + analyze + notify + notify_companies` çalıştırır.

## Şirket Portalı & Uygunluk Otomasyonu (v2.0)

* **Kayıt & Giriş (`/auth/kayit`, `/auth/giris`):** Şirketler kendi hesaplarını oluşturur (PBKDF2-SHA256 parola hashleme + HMAC-SHA256 imzalı Bearer token).
* **Otomatik İhale Uygunluk Motoru (`ihalebot/services/matcher.py`):** Şirketin sahip olduğu belgeler (ISO 9001/27001/14001/45001, TSE, CE, yetki belgesi vb.), iş deneyimi kapasitesi, hedef il/tür/kategori ve anahtar kelimeleri ilanların NLP çıktılarıyla karşılaştırılır; her ihale için 0–100 **Uygunluk Skoru**, **Karar (`Uygun` / `Koşullu Uygun` / `Uygun Değil`)** ve **Eksik Belge** listesi üretilir.
* **İhale Takip Panosu (`/sirket/takip`):** Şirketler uygun buldukları ihaleleri `İnceleniyor → Hazırlanıyor → Teklif Verildi → Kazanıldı` akışında notlarıyla takip edebilir.
* **Şirket Bazlı Bildirim Kuralları (`/sirket/kurallar`):** Her şirket kendi `min_uygunluk` eşiği, Telegram Chat ID ve e-posta adresine göre bağımsız bildirim kuralları tanımlayabilir.

## API uç noktaları

| Uç nokta | Açıklama |
|---|---|
| `POST /auth/kayit`, `POST /auth/giris`, `GET /auth/ben` | Şirket kaydı, giriş ve oturum bilgisi |
| `GET /sirket/profil`, `PUT /sirket/profil` | Şirket uygunluk profili yönetimi |
| `GET /sirket/uygun-ihaleler` | Şirket profiline göre uygunluk skorlu ve sıralı aktif ihaleler |
| `GET/POST/DELETE /sirket/takip` | Şirket ihale takip (CRM) listesi |
| `GET/POST/PUT/DELETE /sirket/kurallar` | Şirket bazlı bildirim kuralları CRUD |
| `GET /ihaleler` | filtreli liste (`q, il, tur, kategori, baslangic, bitis, min_risk, sadece_anomali, sadece_aktif, limit, offset`) |
| `GET /ihaleler/{id}` | detay + gereksinimler + risk + anomali + benzer ihaleler (+ girişli şirket için uygunluk) |
| `GET /istatistikler` | tür / il / kategori / günlük dağılımlar |
| `GET /filtreler`, `GET /belge-katalogu` | filtre ve belge seçenekleri |
| `GET /anomaliler`, `POST /anomaliler/{id}/geri-bildirim` | anomali listesi ve insan geri bildirimi |
| `GET /model/metrikler` | deney sonuçları |
| `POST /sartname/analiz` | önbellekli dosya yükleme ile şartname analizi (+ şirket uygunluğu) |
| `POST /gorevler/calistir` | kilitli arka plan toplama+analiz+bildirim işi (yetki gerektirir) |
| `GET /bildirimler/kurallar`, `GET /bildirimler/onizleme`, `POST /bildirimler/test` | bildirim kuralları, önizleme ve test |

## Bildirimler

`config/bildirim_kurallari.json` içinde anahtar kelime, il, tür, kategori ve en yüksek risk eşiği
ile kurallar tanımlanır. `.env` içinde `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` (BotFather) ve/veya
SMTP bilgileri girilir. Aynı ihale aynı kural için bir kez bildirilir (`bildirimler` tablosu).

## Görev dağılımı

| Kişi | Modüller |
|---|---|
| 1 — Veri toplama & pipeline | `collector/`, `__main__.py` (collect/schedule), `tools/` |
| 2 — Ar-Ge & yapay zekâ | `analysis/`, `docs/ARGE_RAPORU.md`, `reports/` |
| 3 — Backend, panel & entegrasyon | `db.py`, `api/`, `dashboard/`, `notify/` |
