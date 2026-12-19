# İhale Bot v2.0 — Canlı Sunum Demo Senaryosu (5 Dakika)

Bu doküman, sunum sırasında **Modern Web Arayüzü**, **Streamlit Analiz Paneli**, **Şartname OCR**, **EKAP Fiyat/Kırım Prototipi** ve **İnteraktif Telegram Botu**'nu uçtan uca sorunsuz sergilemek için adım adım zamanlı demo akışını ve acil durum (B planı) rehberini içerir.

---

## Sunum Öncesi 2 Dakikalık Hazırlık Kontrol Listesi

1. Veri tabanının ve kategori modelinin hazır olduğundan emin olun:
   ```cmd
   cd /d d:\ihale
   .\.venv\Scripts\python.exe -m ihalebot stats
   ```
   *(4.033 ilanlık tam set için: `.\.venv\Scripts\python.exe -m ihalebot import data\ornek\ihaleler_2026-12-04.json.gz` ve `.\.venv\Scripts\python.exe -m ihalebot analyze`.)*
2. İki terminal penceresi açıp uygulamaları başlatın:
   ```cmd
   :: Terminal 1 — Modern Web Arayüzü + FastAPI (http://127.0.0.1:8000)
   cd /d d:\ihale
   .\.venv\Scripts\uvicorn.exe api.main:app --reload

   :: Terminal 2 — Streamlit Ar-Ge & Analiz Paneli (http://localhost:8501)
   cd /d d:\ihale
   .\.venv\Scripts\streamlit.exe run dashboard\app.py
   ```
   *(Opsiyonel Terminal 3 — Telegram Botu için `.env` doluysa: `.\.venv\Scripts\python.exe -m ihalebot bot`)*
3. Tarayıcıda iki sekme açık dursun: `http://127.0.0.1:8000` ve `http://localhost:8501`.

---

## 5 Dakikalık Adım Adım Canlı Demo Akışı

### Adım 1 — Modern Web Arayüzü & Şirket Portalı (0:00 – 1:30)
1. `http://127.0.0.1:8000` adresini açın; sağ üstten **Gündüz / Gece Modu** geçişini gösterin.
2. **Kayıt Ol / Giriş Yap** ile örnek bir şirket profili oluşturun (ör. *Anadolu Bilişim A.Ş.*, iller: `ANKARA, İSTANBUL`, anahtar kelimeler: `yazılım, sunucu, bilgisayar`, belgeler: `ISO 9001, ISO 27001`, iş deneyimi kapasitesi: `%50`).
3. **Şirketime Uygun** ekranını açın:
   - Her ihale için 0–100 **Uygunluk Skoru**, **Uygun / Koşullu Uygun / Uygun Değil** etiketi ve **Eksik Belge** listesini gösterin.
4. Bir ilana tıklayıp kayar **Detay Çekmecesi**ni açın → yeterlik gereksinimleri, zorluk skoru ve benzer ihaleleri inceleyip **"Takibe Al (Hazırlanıyor)"** deyin → **Kanban Takip Panosu**nda kartın geldiğini gösterin.

### Adım 2 — Şartname Yükleme + Kişisel Uygunluk + OCR (1:30 – 2:30)
1. Web arayüzünde (veya Streamlit **📄 Şartname analizi** sekmesinde) hazır `data/ornek/ornek_sartname_demo.txt` dosyasını yükleyin (Streamlit'te tek tıkla **"📎 Canlı Demo İçin Örnek Şartnameyi Doldur"** butonu da var).
2. **"Analiz et"** deyin:
   - İş deneyimi `%40`, ISO 9001/27001, TSE, numune, mali yeterlik, fiyat dışı unsur, kısmi teklif çıkarımını,
   - Tahmini kategori + güven skorunu ve benzer geçmiş ihaleleri,
   - Girişli şirket için anlık **Uygunluk Skoru + Eksik Belgeler** sonucunu,
   - Taranmış görüntü PDF'ler için **Tesseract OCR** seçeneğini vurgulayın.

### Adım 3 — Ar-Ge Performansı & Canlı Veri Güncelleme (2:30 – 3:30)
1. `http://localhost:8501` (Streamlit) üzerinde sol menüden **"🔄 Yeni İhaleleri Çek & Analiz Et"** butonunu gösterin (artımlı çekim bilinen ilanlara gelince otomatik durur).
2. **🧪 Model performansı** sekmesinde:
   - 51 alt kategoride **Macro-F1 0,757 / Doğruluk %81,9** (çoğunluk tabanı `%10,3`),
   - 100 elle etiketlenmiş ilanda gereksinim çıkarımı **v1 (0,609) → v2 (0,988)** artış grafiğini gösterin.

### Adım 4 — Canlı EKAP Piyasa İstihbaratı (İhaleGlobal) & Fiyat Prototipi (3:30 – 4:15)
1. Modern Web Arayüzünde **Piyasa İstihbaratı** (veya Streamlit **💰 Fiyat & kırım → Canlı EKAP Piyasa Verisi**) sekmesini açın.
2. `ihaleglobal.com/veri-api` (CC BY 4.0) üzerinden canlı çekilen **2019–2026 gerçek EKAP tenzilat (%) & tek teklif (%) trendini**, sektör kırılımını ve seçili ilin (ör. `ANKARA`) Top-10 alıcı kurum / yüklenici tablosunu gösterin.
3. Alt sekmeden tekil kırım tahmini formunda `Mal Alımı`, `Bilgisayar ve Bilişim Ekipmanları`, `2.500.000 TL`, `6 teklif` girip **"Tahmin Hesapla"** deyin.

### Adım 5 — İnteraktif Telegram Botu & Anlık Bildirim (4:15 – 5:00)
1. Telegram'da bot sohbetinden sırayla yazın:
   - `/istatistik` → veri tabanı özeti
   - `/ara yazılım` → en güncel aktif yazılım ihaleleri
   - `/uygun` (profilde `chat_id` kayıtlıysa e-postasız çalışır!) → şirkete en uygun 5 ihale + eksik belgeler
2. Paneldeki **🔔 Bildirimler** sekmesinden **"📨 Telegram Test Bildirimi Gönder"** ile anlık ihale kartını gönderin.

---

## Acil Durum (B Planı)

- **İnternet kesilirse:** Hazır 4.033 ilanlık yerel SQLite veri tabanı ile Adım 1, 2, 3 ve 4 tamamen çevrimdışı %100 çalışır (sadece canlı çekim ve Telegram atlanır).
- **Telegram token girilmemişse:** Paneldeki **"Kurallarla eşleşen aktif ihaleler (önizleme)"** kartlarını açın veya `python -m ihalebot notify --dry-run` çıktısını gösterin.
- **Swagger API göstermek için:** `http://127.0.0.1:8000/docs` adresinde 25+ uç noktayı (Kimlik, Şirket, İhaleler, Şartname/OCR, Fiyat Prototipi, Bildirimler) gösterebilirsiniz.
