# İhale Bot — Canlı Sunum Demo Senaryosu (5 Dakika)

Bu doküman, sunum sırasında tüm sistemin uçtan uca sorunsuz sergilenmesi için adım adım zamanlı demo akışını ve acil durum (internet/Telegram kesintisi) B planını içerir.

---

## Sunum Öncesi 2 Dakikalık Hazırlık Kontrol Listesi

1. Sanal ortamı etkinleştirip veri tabanının hazır olduğundan emin olun:
   ```powershell
   .\.venv\Scripts\activate
   python -m ihalebot stats
   ```
   *(Veri tabanı boşsa paneldeki **"📦 Hazır Veri Setini Yükle & Analiz Et"** butonuna veya `python -m ihalebot import data/ornek/ihaleler_2026-12-04.json.gz && python -m ihalebot analyze` komutuna tıklayın.)*
2. Paneli ve isteğe bağlı Swagger API'yi ayrı terminallerde başlatın:
   ```powershell
   streamlit run dashboard/app.py
   # (Opsiyonel 2. terminal)
   uvicorn api.main:app --reload
   ```
3. Telegram canlı demosu için `.env` içinde `TELEGRAM_BOT_TOKEN` ve `TELEGRAM_CHAT_ID` tanımlı olsun ve telefonunuzda / masaüstü Telegram uygulamanızda bot sohbeti açık dursun.
4. `data/ornek/ornek_sartname_demo.txt` dosyasının (veya bir PDF şartnamenin) hazır olduğunu doğrulayın.

---

## 5 Dakikalık Adım Adım Canlı Demo Akışı

### Adım 1 — Genel Bakış ve Canlı Veri Güncelleme (0:00 – 1:00)
1. **📊 Genel bakış** sekmesini gösterin: 4.033+ ihale, 2.009 kurum, 81 il, günlük ilan trendi ve sektör dağılımı.
2. Sol kenar çubuğunda **⚙️ Canlı Veri Güncelleme** bölümünde sayfa sayısını `3` seçip **"🔄 Yeni İhaleleri Çek & Analiz Et"** butonuna tıklayın.
   - *Anlatılacak nokta:* Sistem `ilan.gov.tr` JSON API'sinden yalnızca son çekimden sonra yayımlanan yeni ilanları artımlı (incremental) olarak çeker, mevcut kayıtlara ulaştığında otomatik durur ve analizi yeniler.

### Adım 2 — Filtreleme, Risk & Anomali İnceleme (1:00 – 2:00)
1. Kenar çubuğundan **İhale türü: Mal Alımı** ve **Sadece tarihi geçmemiş ihaleler** filtresini uygulayın.
2. **📋 İhaleler** sekmesinde bir satıra tıklayıp detay kartını açın:
   - Otomatik çıkarılan yeterlik şartları (iş deneyimi oranı, istenen belgeler, yerli istekli, numune),
   - 0–100 arası açıklanabilir **katılım zorluğu skoru** ve gerekçeleri,
   - TF-IDF kosinüs benzerliğiyle eşleşen **benzer ihaleler**.
3. **⚠️ Risk & anomali** sekmesine geçip anomali işaretli bir ilanın Türkçe gerekçesini gösterin (`IsolationForest` + olası ihale bölme / marka ifadesi kuralları).

### Adım 3 — Şartname Yükleme ve Opsiyonel OCR (2:00 – 3:00)
1. **📄 Şartname analizi** sekmesine geçin.
2. **"📎 Canlı Demo İçin Örnek Şartnameyi Doldur"** butonuna basın (veya bir PDF şartname yükleyin) ve **"Analiz et"** deyin.
   - *Anlatılacak nokta:* Sistem birkaç milisaniyede iş deneyimi oranını (`%40`), ISO 9001 / ISO 27001 / TSE / numune / mali yeterlik / fiyat dışı unsur / kısmi teklif şartlarını çıkarır, kategoriyi tahmin eder ve veri tabanındaki en benzer geçmiş ihaleleri listeler.
   - Taranmış (görüntü) PDF'ler için **opsiyonel Tesseract OCR** desteğinin durum göstergesini ve onay kutusunu vurgulayın.

### Adım 4 — Model Performansı ve EKAP Fiyat / Kırım Prototipi (3:00 – 4:00)
1. **🧪 Model performansı** sekmesinde:
   - 51 alt kategoride **Macro-F1 0,757 / Doğruluk %81,9** (taban `%10,3`),
   - 100 elle etiketlenmiş ilanda gereksinim çıkarımı **v1 (0,609) → v2 (0,988)** artış grafiğini gösterin.
2. **💰 Fiyat & kırım (Prototip)** sekmesine geçin:
   - `ilan.gov.tr`'de yaklaşık maliyet yayımlanmadığı kısıtını dürüstçe hatırlatıp EKAP sonuç CSV'siyle çalışan prototipi gösterin.
   - Alt kısımdaki **İnteraktif Kırım Oranı & Sözleşme Bedeli Tahmini** formunda `Mal Alımı`, `Bilgisayar ve Bilişim Ekipmanları`, `2.500.000 TL`, `6 teklif` girip **"Tahmin Hesapla"** butonuna basın; beklenen kırım oranı ve sözleşme bedelini gösterin.

### Adım 5 — Telegram Anlık Bildirim Testi (4:00 – 5:00)
1. **🔔 Bildirimler** sekmesine geçin.
2. Tanımlı kuralları ve eşleşen aktif ilan önizlemelerini gösterin.
3. **"📨 Telegram Test Bildirimi Gönder"** butonuna tıklayın ve birkaç saniye içinde Telegram sohbetine düşen biçimli ihale kartını (başlık, kurum, İKN, zorluk skoru, gereksinimler, ilan linki) jüriye gösterin.

---

## Acil Durum (B Planı)

- **İnternet kesilirse:** Canlı çekim (Adım 1) yerine hazır `data/ornek/ihaleler_2026-12-04.json.gz` veri tabanı tamamen yerel (SQLite) çalıştığından Adım 2, 3, 4 çevrimdışı %100 çalışmaya devam eder.
- **Telegram token henüz girilmemişse:** Adım 5'te **"Kurallarla eşleşen aktif ihaleler (önizleme)"** kartlarını açıp Telegram'a gönderilecek gerçek mesaj içeriğini doğrudan panelden (veya `python -m ihalebot notify --dry-run` ile) gösterin.
- **Swagger API göstermek isterseniz:** Tarayıcıda `http://127.0.0.1:8000/docs` adresini açıp `/ihaleler`, `/sartname/analiz`, `/fiyat/tahmin` ve `/bildirimler/test` uç noktalarını gösterin.
