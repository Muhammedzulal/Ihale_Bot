# İhale Bot (v2.1) — Kurulum ve Çalıştırma Rehberi

Bu rehber, **İhale Bot** projesini ZIP arşivinden veya GitHub deposundan ilk kez açan bir kullanıcının projeyi 5 dakika içinde sorunsuz şekilde ayağa kaldırması için hazırlanmıştır.

---

## 1. Gereksinimler

- **Python 3.10 veya üzeri** (önerilen: Python 3.11) — [python.org/downloads](https://www.python.org/downloads/)
  - *Windows kurulumunda "Add Python to PATH" kutucuğunu işaretleyin.*
- *(İsteğe bağlı — tek komutla çalıştırmak için)* **Docker Desktop**

---

## 2. Adım Adım Yerel Kurulum

### A) Windows (PowerShell)

1. ZIP dosyasını bir klasöre çıkarın (ör. `C:\Ihale_Bot`) ve PowerShell ile o klasöre girin:
   ```powershell
   cd C:\Ihale_Bot
   ```
2. Sanal ortamı (`.venv`) oluşturup bağımlılıkları kurun:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install --upgrade pip
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
3. Ortam ayarları dosyasını oluşturun:
   ```powershell
   copy .env.example .env
   ```
   *(Not: Sistem `.env` düzenlemeden de çalışır. Telegram veya e-posta bildirimi kullanacaksanız `.env` içindeki ilgili satırları doldurun.)*

### B) macOS / Linux (Terminal)

```bash
cd Ihale_Bot
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
```

---

## 3. Veri Setini Yükleme ve Analiz Etme

Projede çevrimdışı hızlı deneme için **4.033 gerçek kamu ihalesi** hazır olarak gelir (`data/ornek/ihaleler_2026-12-04.json.gz`).

**Windows PowerShell:**
```powershell
.\.venv\Scripts\python.exe -m ihalebot import data/ornek/ihaleler_2026-12-04.json.gz
.\.venv\Scripts\python.exe -m ihalebot analyze
```

**macOS / Linux:**
```bash
python -m ihalebot import data/ornek/ihaleler_2026-12-04.json.gz
python -m ihalebot analyze
```

*(İsteğe bağlı: `ilan.gov.tr`'den güncel ilanları canlı çekmek için `python -m ihalebot collect --pages 10` ve ardından `python -m ihalebot analyze` komutunu çalıştırabilirsiniz.)*

---

## 4. Uygulamayı Başlatma

### Modern Web Arayüzü + REST API (Önerilen)

**Windows:**
```powershell
.\.venv\Scripts\uvicorn.exe api.main:app --reload
```
**macOS / Linux:**
```bash
uvicorn api.main:app --reload
```

Tarayıcınızdan açın:
- **Modern Web Arayüzü (Şirket Portalı, Gece/Gündüz Modu, Kanban, Şartname Analizi):** `http://127.0.0.1:8000/`
- **REST API Dokümantasyonu (Swagger):** `http://127.0.0.1:8000/docs`

### Diğer Modüller (İsteğe Bağlı — Ayrı Terminallerde)

| Amaç | Windows Komutu |
|---|---|
| **Streamlit Ar-Ge Paneli** (`http://localhost:8501`) | `.\.venv\Scripts\streamlit.exe run dashboard/app.py` |
| **İnteraktif Telegram Botu** (`/help`, `/ara`, `/uygun`) | `.\.venv\Scripts\python.exe -m ihalebot bot` |
| **6 Saatte Bir Otomatik Toplama & Bildirim** | `.\.venv\Scripts\python.exe -m ihalebot schedule --hours 6` |
| **Otomatik Testleri Çalıştırma (22 test)** | `.\.venv\Scripts\python.exe -m pytest -q` |

---

## 5. Docker ile Tek Komutta Çalıştırma (Alternatif)

Python kurmadan **API + Modern Web Arayüzü + Streamlit Paneli + Zamanlayıcı + Telegram Botu** servislerinin tamamını başlatmak için:

```bash
cp .env.example .env
docker compose up -d --build
```

- Modern Web Arayüzü: `http://localhost:8000/`
- Streamlit Paneli: `http://localhost:8501/`
- Durdurmak için: `docker compose down`

---

## 6. Sık Karşılaşılan Durumlar

- **Port 8000 dolu hatası (`WinError 10013` / `Address already in use`):** Başka bir port kullanın:
  ```powershell
  .\.venv\Scripts\uvicorn.exe api.main:app --port 8080
  ```
- **Telegram Bildirimi:** `@BotFather` üzerinden aldığınız tam token'ı (`123456789:ABC...`) `.env` içindeki `TELEGRAM_BOT_TOKEN=` satırına yazın, Telegram'dan botunuza `/start` gönderin ve web arayüzündeki **Şirket Profili → Bot & Chat ID Bul** butonuyla `TELEGRAM_CHAT_ID` değerinizi alın.
- **Taranmış PDF'ler (OCR):** Metin katmanı olmayan taranmış PDF şartnameleri için sistemde `Tesseract OCR` (`tur` dil paketi) kurulu olmalıdır; Docker imajında hazır gelir.
