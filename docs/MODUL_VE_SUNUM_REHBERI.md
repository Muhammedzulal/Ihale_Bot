# İhale Bot — Modül Çalışma ve Sunum Hazırlık Rehberi

Bu doküman, 3 kişilik ekip üyelerinin sunum öncesinde kendi modüllerine hâkim olması, jüri/hoca sorularına net teknik yanıtlar verebilmesi ve canlı demoyu sorunsuz gerçekleştirmesi için hazırlanmıştır.

---

## 1. Modüller Nasıl Çalışıyor? (Görev Dağılımına Göre)

### Kişi 1 — Veri Toplama ve Pipeline (`ihalebot/collector/`, `ihalebot/__main__.py`, `tools/`)

1. **Neden Playwright HTML Kazıma Yerine JSON API?**
   - İlk prototip (`legacy_playwright_scraper.py`) tarayıcı açıp DOM üzerindeki `<a>` etiketlerini topluyordu; hem yavaştı hem de yalnızca başlık ve link alabiliyordu.
   - Sitenin Angular arayüzünün arka planda çağırdığı iki uç nokta tespit edildi (`ilan_api.py`):
     - `POST /api/api/services/app/Ad/AdsByFilter` (`ats: [3]` → İhale ilanları, sayfa başına 20 kayıt)
     - `GET /api/api/services/app/AdDetail/GetAdDetail?id=<id>` (HTML ilan metni, kategori ağacı, İKN, usul/tür/tarih filtreleri)
   - `RequestsBackend` doğrudan HTTP Session, otomatik yeniden deneme (exponential backoff) ve SSL yedeklemesi ile **10 kattan hızlı** çalışır (5 sayfa = 100 ilan ~9 saniye).
2. **Anti-Bot / Engelleme Yedeği (`PlaywrightBackend` & `browser_export.js`)**
   - Site doğrudan Python isteklerini engellerse `--mode playwright` gerçek bir Chromium oturumu açar ve aynı JSON uç noktalarını sayfa içinden `fetch()` ile çağırır. Son çare olarak `tools/browser_export.js` tarayıcı konsolundan JSON dışa aktarımı üretir.
3. **Artımlı (Incremental) Çekim ve Paralel Detay İndirme**
   - `iter_ads(..., stop_ids=known)`: Bir sayfadaki 20 ilanın tamamı SQLite veri tabanında zaten kayıtlıysa taramayı otomatik durdurur; böylece periyodik çalışmada tüm siteyi baştan taramaz.
   - Yeni ilanların detayları `ThreadPoolExecutor(max_workers=3)` ile paralel indirilir.
4. **Ayrıştırma (`parser.py`) ve Doküman Okuma (`documents.py`)**
   - `html_to_text`: İlan HTML tablolarını temiz satır/sekme yapısına çevirir, `Etiket : Değer` alanlarını birleştirir.
   - `extract_konu`: KİK ilanlarındaki **Madde 3.1 (Adı)** ve **Madde 3.2 (Niteliği, türü ve miktarı)** alanlarını ayıklar. Bu alan sınıflandırma modelinin başarısını doğrudan artırır.
   - `documents.py`: Yüklenen şartname dosyalarını önce `pdfplumber` (tablo düzeni için), başarısız olursa `pypdf` yedeğiyle; metin katmanı olmayan taranmış PDF'lerde ise opsiyonel **Tesseract OCR** (`ocr_pdf_to_text`, `tur+eng`) ile; Word dosyalarını `python-docx` ile düz metne çevirir.
   - `schedule` komutu `APScheduler` (`BlockingScheduler`, `Europe/Istanbul`) ile belirlenen saat aralığında `collect → analyze → notify` döngüsünü çalıştırır.

---

### Kişi 2 — Ar-Ge ve Yapay Zekâ (`ihalebot/analysis/`, `docs/ARGE_RAPORU.md`, `reports/`)

1. **Kural Tabanlı NLP Gereksinim Çıkarımı (`requirements.py`) ve 100 İlan Doğrulaması**
   - 4734 KİK yeterlik maddelerini (iş deneyimi `%` oranı, 23 belge türü, numune, yerli istekli, kısmi teklif, fiyat dışı unsur, marka ifadesi) ve 2886 DİK ilanlarındaki muhammen bedel / geçici teminat tutarlarını çıkarır.
   - **2886 Tablo Çözücü:** 2886 ilanlarının büyük kısmında bedeller tablo sütunlarında yer alır; geliştirilen çözücü yan yana duran `(Muhammen/Tahmini Bedel, Geçici Teminat)` sütunlarını ve 2886 sayılı Kanun'daki yasal teminat oranı bağıntısını (`%3` ve Milli Emlak/Orman `%10–%30`) kullanarak metrekare/ada/parsel sayılarıyla karıştırmadan bedeli çıkarır.
   - **100 İlanlık Elle Etiketlenmiş Doğrulama Seti (`data/ornek/gereksinim_etiketli_100.json`):** Tabakalı örneklenen 100 gerçek ilan (85 KİK + 15 DİK 2886) insan gözüyle etiketlenerek 11 alanda Precision / Recall / F1 ölçülmüştür. İlk kural setinde (v1) EKAP şablonundaki `"kısmı teklif"`, `"fiyat dışındaki unsurlar"` ve `"TÜRKAK Akreditasyon Markası"` kaynaklı hatalar yakalanıp düzeltilmiş (v2), **Macro-F1 0,609'dan 0,988'e** yükseltilmiştir.
2. **Kategori Sınıflandırma (`classifier.py` & `text.py`)**
   - Sitenin kendi kategori ağacından elde edilen etiketlerle denetimli öğrenme yapılmıştır (Görev A: 5 ihale türü; Görev B: ≥15 örneği olan 51 alt kategori).
   - 4 model (`ComplementNB`, `LogisticRegression`, `LinearSVC` kelime TF-IDF ve `LinearSVC` kelime+karakter 3-5 gram TF-IDF) × 3 girdi seviyesi (`yalnız başlık`, `başlık + konu`, `başlık + konu + tam metin`) 5 katlı tabakalı çapraz doğrulama (`StratifiedKFold`) ile karşılaştırılmıştır.
   - **Kritik Ar-Ge Bulgusu:** Alt kategoride `başlık + konu` girdisi (`Accuracy %81,9`, `Macro-F1 0,757`) tam metinden (`0,742`) daha başarılıdır; çünkü tam metindeki standart yasal KİK cümleleri ayırt edici sinyali sulandırır. Karakter 3-5 gramları ise kök bulucu (stemmer) kullanmadan Türkçenin eklemeli yapısını yakalar. Canlı sistemde `CalibratedClassifierCV` ile olasılık/güven skoru üretilir.
3. **Benzerlik, Anomali ve Katılım Zorluğu Skoru (`scoring.py`)**
   - **Benzerlik (`SimilarityIndex`):** `başlık + konu` TF-IDF vektörleri üzerinde kosinüs benzerliği ile en benzer 5 ihale (`skor ≥ 0,25`) bulunur.
   - **Anomali (`detect_anomalies`):** Her ihale türü kendi içinde Z-skor ile standartlaştırılıp 9 özellik üzerinde `IsolationForest` (`contamination=0.05`) çalıştırılır; en yüksek `|z|` skorlu özellikler Türkçe gerekçe olarak üretilir. Buna ek olarak 7 günden kısa süre, marka ifadesi ve **olası ihale bölme** (aynı idarenin aynı türde `≥0,80` benzerlikte en az 2 başka ilanı) kuralları uygulanır.
   - **Katılım Zorluğu / Risk Skoru (`risk_score`):** 0–100 arası açıklanabilir puanlama (Düşük `<25`, Orta `25–49`, Yüksek `≥50`).
4. **Fiyat & Kırım Oranı Prototipi (`price.py`):**
   - `ilan.gov.tr`'de yaklaşık maliyet yayımlanmadığından EKAP sonuç ilanı şemasına uygun 120 kayıtlık örnek veri setiyle (`data/ornek/ekap_sonuc_ornek.csv`) veya kullanıcının yüklediği gerçek EKAP CSV'siyle çalışır. Taban / Ridge / Random Forest modellerini 5 katlı CV ile karşılaştırır (`Ridge MAE: 2,20 puan, R²: 0,836`) ve interaktif kırım/sözleşme bedeli tahmini üretir.

---

### Kişi 3 — Backend, Web/Panel, Şirket Portalı ve Bildirim Entegrasyonu (`ihalebot/db.py`, `ihalebot/auth.py`, `ihalebot/services/`, `api/`, `web/`, `dashboard/`, `ihalebot/notify/`)

1. **Veri Tabanı Katmanı (`db.py` — SQLite WAL + OOP Repository)**
   - Harici ORM gerektirmeyen standart `sqlite3` (WAL modu, Türkçe büyük/küçük harf uyumlu `tr_lower` SQL fonksiyonu) ve OOP repository sınıfları (`CompanyRepository`, `TrackingRepository`, `RuleRepository`, `AnomalyFeedbackRepository`).
   - Tablolar: `ihaleler`, `analizler`, `sirketler`, `sirket_takip`, `sirket_kurallar`, `anomali_geribildirim`, `bildirimler` (mükerrer gönderim engeli) ve `calisma_log`.
2. **Kimlik Doğrulama & Uygunluk Motoru (`auth.py`, `services/matcher.py`)**
   - `AuthService`: PBKDF2-SHA256 (260.000 tur) parola hashleme, HMAC-SHA256 imzalı Bearer token, çıkışta token iptali (`POST /auth/cikis`) ve brute-force hız sınırlaması.
   - `EligibilityMatcher`: Şirket belgeleri, iş deneyimi kapasitesi, hedef il/tür/kategori ve anahtar kelimelerini ilan gereksinimleriyle karşılaştırıp 0–100 **Uygunluk Skoru**, **Karar (`Uygun` / `Koşullu Uygun` / `Uygun Değil`)** ve **Eksik Belge** listesi üretir.
3. **REST API (`api/main.py`) ve Modern Web Arayüzü (`web/`)**
   - FastAPI tabanlı v2.0 servisi: `/` kök adresinden **özel Modern Web Arayüzü** (`web/index.html`, `web/app.js`, `web/styles.css` — Gece/Gündüz modu, Şirketime Uygun, Kanban Takip Panosu, Kayar Detay Çekmecesi), `/docs` altında Swagger belgeleri; kimlik (`/auth/*`), şirket portalı (`/sirket/*`), anomali geri bildirim, şartname+OCR, fiyat prototipi ve bildirim uç noktaları.
4. **Streamlit Analiz Paneli (`dashboard/app.py`)**
   - 7 sekmeli Ar-Ge & analiz arayüzü ve sol kenar çubuğunda tek tıkla **"🔄 Yeni İhaleleri Çek & Analiz Et"** aracı.
5. **Bildirim Sistemi & İnteraktif Telegram Botu (`notify/__init__.py`, `notify/telegram_bot.py`)**
   - Global ve şirket bazlı (`min_uygunluk` eşikli) Telegram / e-posta bildirimleri + long-polling Telegram botu (`/start`, `/help`, `/istatistik`, `/ara`, `/uygun` — `chat_id` eşleştirme korumalı).
6. **Canlıya Alma & CI (`Dockerfile`, `docker-compose.yml`, `.github/workflows/ci.yml`)**
   - Docker Compose ile 4 servis (`api`, `dashboard`, `scheduler`, `bot`) ve Tesseract OCR destekli imaj; GitHub Actions CI üzerinde otomatik sözdizimi ve `pytest` (19/19) doğrulaması.
   - *Sunum dokümanları:* Hazır 12 slaytlık sunum için `docs/SUNUM_SLAYTLARI.md` + `docs/Ihale_Bot_Sunum.pptx`, 5 dakikalık adım adım canlı demo akışı için `docs/CANLI_DEMO_SENARYOSU.md` dosyalarına bakın.

---

## 2. Telegram Bildirim Demosu Kurulumu (3 Dakika)

1. Telegram'da **`@BotFather`** hesabını açın → `/newbot` yazın → isim ve kullanıcı adı verin → size verilen **HTTP API Token** değerini kopyalayın.
2. Oluşturduğunuz yeni botun sohbetini açıp **`/start`** (veya merhaba) yazın.
3. Proje klasöründeki `.env` dosyasına token'ı yapıştırın:
   ```env
   TELEGRAM_BOT_TOKEN=123456789:AAH...
   ```
4. `TELEGRAM_CHAT_ID` değerini otomatik bulmak için terminalde:
   ```powershell
   .\.venv\Scripts\python.exe -m ihalebot notify --check-bot
   ```
   *(veya Streamlit panelindeki **🔔 Bildirimler** sekmesinde **"🔍 Bot & Chat ID Sorgula"** butonuna tıklayın).*
5. Çıkan `chat_id` değerini `.env` içindeki `TELEGRAM_CHAT_ID=` karşısına yazın ve tek mesajlık canlı test gönderin:
   ```powershell
   .\.venv\Scripts\python.exe -m ihalebot notify --test
   ```
   *(Sunum sırasında paneldeki **"📨 Telegram Test Bildirimi Gönder"** butonuyla da istediğiniz kadar tekrarlayabilirsiniz; veri tabanındaki bildirim geçmişini kirletmez.)*

---

## 3. Sunumda Sorulabilecek Muhtemel Sorular ve Cevaplar

- **Soru 1: Neden BERT veya LLM yerine TF-IDF + LinearSVC ve kural tabanlı NLP kullandınız?**
  - *Cevap:* 4.033 ilanın tamamının analizi CPU üzerinde ~10 saniye sürüyor ve harici API maliyeti sıfır. Üstelik karakter 3-5 gram + kelime TF-IDF ile 51 sınıflı zor bir görevde `%81,9` doğruluk (çoğunluk tabanı `%10,3`) ve 100 ilanlık doğrulama setinde `0,988` Macro-F1 elde ettik. KİK ilanları yarı-yapısal resmi metinler olduğu için hibrit yaklaşım hız/doğruluk/açıklanabilirlik açısından en uygun çözümdür.
- **Soru 2: Alt kategori sınıflandırmasında tam metni modele vermek neden başarıyı düşürdü?**
  - *Cevap:* İlan metninin `%80`'i tüm ihalelerde ortak olan standart KİK yasal maddelerinden oluşuyor. Bu ortak kelimeler TF-IDF vektöründe gerçek iş konusunun ağırlığını seyreltiyor. Parser katmanında `konu` (Madde 3.1 + 3.2) alanını ayrıca ayıklamamız Macro-F1'i `0,742`'den `0,757`'ye çıkardı ve eğitim süresini 10 kat kısalttı.
- **Soru 3: Fiyat tahmini neden yapılmadı?**
  - *Cevap:* `ilan.gov.tr` üzerindeki 4.033 KİK ilanının hiçbirinde `attrEstimatedPrice` (yaklaşık maliyet) alanı dolu yayımlanmıyor; ihale sonuç bedelleri ise yalnızca EKAP sonuç ilanlarında yer alıyor. Yalnızca 2886 sayılı DİK satış/kiralama ilanlarında metin/tablo içinden muhammen bedel çıkarılabiliyor (%79,9 kapsam, 353 ilanın 282'si).
- **Soru 4: Anomali tespiti bir ihalede kesin usulsüzlük olduğunu mu gösteriyor?**
  - *Cevap:* Hayır; denetimsiz (`IsolationForest`) ve kural tabanlı bir **önceliklendirme / erken uyarı sinyali** üretir. Örneğin aynı kurumun kısa aralıkla çok yüksek metin benzerliğine (`≥0,80`) sahip birden fazla açık ihale açması "olası ihale bölme" olarak insan incelemesine sunulur.
- **Soru 5: Site bot korumasını artırırsa sistem durur mu?**
  - *Cevap:* Hayır, üç kademeli mimari var: (1) Doğrudan `requests` JSON API istemcisi, (2) Engellenirse gerçek Chromium oturumu içinden `fetch` çalıştıran `--mode playwright`, (3) Tarayıcı konsolundan dışa aktarma (`tools/browser_export.js` + `ihalebot import`).

---

## 4. Önerilen Sunum Akışı (10 Slayt)

1. **Problem ve Motivasyon:** Günlük yüzlerce kamu ihalesi, manuel tarama ve şartname okuma maliyeti.
2. **Uçtan Uca Mimari:** `ilan.gov.tr API → Collector → SQLite → NLP/ML Analiz → FastAPI / Streamlit / Telegram`.
3. **Veri Toplama Evrimi:** Playwright DOM kazımadan JSON API + artımlı çekime geçiş (4.033 ilan, 81 il, 2.009 kurum).
4. **Gereksinim Çıkarımı ve 100 İlan Doğrulaması:** Çıkarılan 23 belge/şart türü, EKAP şablon bulguları ve `v1 (0,609) → v2 (0,988)` F1 grafiği (`reports/gereksinim_dogruluk.png`).
5. **Kategori Sınıflandırma Deneyleri:** 4 model × 3 girdi karşılaştırması, Türkçe eklemeli yapıda karakter n-gram etkisi (`reports/model_karsilastirma_alt_kategori.png`).
6. **Benzerlik, Anomali ve İhale Bölme Tespiti:** `IsolationForest` + 4734/12 ve ihale bölme kuralları, açıklanabilir gerekçeler.
7. **Katılım Zorluğu (Risk) Skoru:** Firma bakış açısıyla 0–100 puanlama.
8. **Canlı Demo:** Streamlit paneli (filtreleme, şartname PDF yükleme, model performansı ve **Telegram canlı bildirim testi**).
9. **Kısıtlar:** Yaklaşık maliyet verisinin gizliliği, EKAP oturum sınırı, kısa zaman serisi.
10. **Gelecek Çalışmalar:** EKAP sonuç ilanlarıyla fiyat/rekabet tahmini, Türkçe BERT NER ve kişiselleştirilmiş öneri sistemi.
