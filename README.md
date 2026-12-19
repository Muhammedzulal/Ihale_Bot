# İhale Bot

Kamu ihale ilanlarını (**ilan.gov.tr**) otomatik toplayan, **İhaleGlobal Açık Veri API (CC BY 4.0)** üzerinden gerçek EKAP tenzilat/rekabet piyasa istatistikleriyle zenginleştiren, NLP/ML ile analiz eden, kayıtlı şirketlerin profiline göre **otomatik ihale uygunluk skoru** üreten, REST API, Modern Web Arayüzü ve Streamlit paneli üzerinden sunan, interaktif Telegram botu ve e-posta bildirimi sağlayan uçtan uca platform.

```
ilan.gov.tr API ──────► collector ──► SQLite (WAL) ──► analysis (NLP/ML) ──► FastAPI + Web UI
İhaleGlobal API ──────► (EKAP CC BY 4.0: tenzilat,     ├ gereksinim çıkarımı   Streamlit ──► analiz paneli
(ihaleglobal.com)        rekabet, il/sektör, Top-10)   ├ kategori sınıflandırma Telegram bot / e-posta
                                                       ├ benzer ihale & anomali
       APScheduler (periyodik)                         ├ şirket uygunluk motoru
                                                       └ fiyat/kırım analizi
```

## Canlıya Alma (Docker Compose)

Üretim/canlı ortamda **API**, **Web Paneli** ve **Otomatik Zamanlayıcı (Scheduler)** tek komutla ayağa kalkar:

```bash
copy .env.example .env    # IHALEBOT_SECRET_KEY ve bildirim bilgilerini doldurun
docker compose up -d --build
```

* **Modern Web Arayüzü (Önerilen — Gece/Gündüz Modu, Kanban, Detay Çekmecesi):** `http://localhost:8000`
* **REST API & Swagger:** `http://localhost:8000/docs`
* **Streamlit Analiz Paneli:** `http://localhost:8501`
* **Scheduler & Telegram Bot:** 6 saatte bir otomatik toplama/analiz/bildirim + `/help`, `/ara`, `/uygun`, `/istatistik` komutları.

## Şirket Portalı & Uygunluk Otomasyonu (v2.0)

* **Kayıt & Giriş (`/auth/kayit`, `/auth/giris`):** Şirketler kendi hesaplarını oluşturur (PBKDF2-SHA256 parola hashleme + HMAC-SHA256 imzalı Bearer token).
* **Otomatik İhale Uygunluk Motoru (`ihalebot/services/matcher.py`):** Şirketin sahip olduğu belgeler (ISO 9001/27001/14001/45001, TSE, CE, yetki belgesi vb.), iş deneyimi kapasitesi, hedef il/tür/kategori ve anahtar kelimeleri ilanların NLP çıktılarıyla karşılaştırılır; her ihale için 0–100 **Uygunluk Skoru**, **Karar (`Uygun` / `Koşullu Uygun` / `Uygun Değil`)** ve **Eksik Belge** listesi üretilir.
* **İhale Takip Panosu (`/sirket/takip`):** Şirketler uygun buldukları ihaleleri `İnceleniyor → Hazırlanıyor → Teklif Verildi → Kazanıldı` akışında notlarıyla takip edebilir.
* **Şirket Bazlı Bildirim Kuralları (`/sirket/kurallar`):** Her şirket kendi `min_uygunluk` eşiği, Telegram Chat ID ve e-posta adresine göre bağımsız bildirim kuralları tanımlayabilir.

## Yerel Kurulum

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows  (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
playwright install chromium     # yalnızca --mode playwright kullanılacaksa
copy .env.example .env          # bildirim ve güvenlik ayarları için doldurun
```

*(Opsiyonel — taranmış görüntü PDF şartnameleri için OCR: `pip install pytesseract` + sistemde Tesseract OCR `tur` dil paketi.)*

## Hızlı Başlangıç

```bash
python -m ihalebot collect --pages 200   # tüm aktif ihaleleri çek (~4000 ilan, sayfa başına 20)
python -m ihalebot analyze               # gereksinim, kategori, benzerlik, anomali, risk
python -m ihalebot experiment            # Ar-Ge deneyleri -> reports/metrics.json + grafikler
streamlit run dashboard/app.py           # panel: http://localhost:8501
uvicorn api.main:app --reload            # API:   http://127.0.0.1:8000/docs
```

Hazır veri seti ile denemek için:

```bash
python -m ihalebot import data/ornek/ihaleler_2026-12-04.json.gz
python -m ihalebot analyze
```

Diğer komutlar:

| Komut | Açıklama |
|---|---|
| `python -m ihalebot collect --pages 10` | Artımlı çekim: bilinen ilanlara gelince durur |
| `python -m ihalebot collect --mode playwright --show` | API doğrudan engellenirse gerçek tarayıcı üzerinden çeker |
| `python -m ihalebot run` | collect + analyze + global ve şirket bildirimleri |
| `python -m ihalebot schedule --hours 6` | APScheduler ile 6 saatte bir `run` |
| `python -m ihalebot fiyat` | EKAP sonuç CSV'si üzerinden fiyat/kırım oranı prototip analizi |
| `python -m ihalebot notify --dry-run` | Gönderilecek bildirimleri önizle |
| `python -m ihalebot notify --check-bot` | Telegram bot bağlantısını ve `chat_id` bilgisini sorgula |
| `python -m ihalebot notify --test` | Tek mesajlık canlı Telegram / e-posta demo bildirimi gönder |
| `python -m ihalebot sartname dosya.pdf` | PDF/DOCX şartnameden gereksinim çıkarımı + benzer ihaleler (opsiyonel OCR) |
| `python -m ihalebot stats` | Veri tabanı özeti |
| `pytest` | Birim ve entegrasyon testleri |

## API Uç Noktaları

| Uç nokta | Açıklama |
|---|---|
| `POST /auth/kayit`, `POST /auth/giris`, `GET /auth/ben` | Şirket kaydı, giriş ve oturum bilgisi |
| `GET /sirket/profil`, `PUT /sirket/profil` | Şirket uygunluk profili yönetimi |
| `GET /sirket/uygun-ihaleler` | Şirket profiline göre uygunluk skorlu ve sıralı aktif ihaleler |
| `GET/POST/DELETE /sirket/takip` | Şirket ihale takip (CRM) listesi |
| `GET/POST/PUT/DELETE /sirket/kurallar` | Şirket bazlı bildirim kuralları CRUD |
| `GET /ihaleler`, `GET /ihaleler/{id}` | Filtreli arama ve detay (+ girişli şirket için uygunluk) |
| `GET /istatistikler`, `GET /filtreler`, `GET /belge-katalogu` | İstatistikler, filtre ve belge seçenekleri |
| `GET /anomaliler`, `POST /anomaliler/{id}/geri-bildirim` | Anomali listesi ve insan geri bildirimi |
| `GET /model/metrikler`, `GET /ocr/durum` | Deney sonuçları ve OCR hazırlık durumu |
| `POST /sartname/analiz` | Önbellekli dosya yükleme ile şartname analizi (+ OCR + şirket uygunluğu) |
| `GET/POST /fiyat/analiz`, `POST /fiyat/tahmin` | EKAP sonuç CSV fiyat/kırım analizi ve tahmini |
| `POST /gorevler/calistir` | Kilitli arka plan toplama+analiz+bildirim işi (yetki gerektirir) |
| `GET /bildirimler/kurallar`, `GET /bildirimler/onizleme`, `POST /bildirimler/test` | Bildirim kuralları, önizleme ve test |
