---
marp: true
theme: default
paginate: true
title: İhale Bot v2.0 — Dijital Dönüşüm Proje Sunumu
---

# İhale Bot v2.0
### Kamu İhale İlanlarının Otomatik Toplanması, NLP/ML Analizi ve Şirket İhale Uygunluk Platformu

**Ders:** Dijital Dönüşüm  
**Ekip (3 Kişi):** Veri Toplama & Pipeline · Ar-Ge & Yapay Zekâ · Backend, Web/Panel & Otomasyon  
**Veri Kaynağı:** `ilan.gov.tr` (4.033 aktif ilan · 81 il · 2.009 kamu idaresi)

<!--
Konuşmacı Notu (Açılış — ~30 sn):
İhale Bot v2.0, kamu ihale takibini, şartname analizini ve şirket uygunluk değerlendirmesini tek platformda birleştiren uçtan uca bir dijital dönüşüm sistemidir.
-->

---

## 1. Problem ve Motivasyon

* Kamu idareleri iş günü başına ortalama **~200 yeni ihale ilanı** yayımlıyor.
* Firmaların günlük yaşadığı temel sorunlar:
  * İlgili sektör ve ildeki ilanları manuel tarama yükü
  * Uzun KİK/DİK metinlerinden iş deneyimi, sertifika (ISO/TSE/CE), numune ve süre şartlarını tek tek ayıklama
  * Kendi belgeleriyle hangi ihaleye **katılabileceğini** geç fark etme
  * Teklif süreçlerini dağınık Excel/e-posta ile takip etme
* **Çözüm:** Otomatik toplama → NLP/ML analiz → **Şirket Uygunluk Motoru** → Kanban CRM → **İnteraktif Telegram Botu**.

<!--
Konuşmacı Notu (Kişi 1 — ~45 sn):
KOBİ'lerin her gün saatler harcadığı manuel ihale taramasını saniyelere indirip her şirkete özel "katılabilir misin, hangi belgen eksik?" yanıtı üretiyoruz.
-->

---

## 2. Uçtan Uca Mimari (v2.0)

```text
ilan.gov.tr JSON API ──► Collector (requests / Playwright) ──► SQLite (WAL)
        ▲                      │                                    │
   APScheduler           PDF/DOCX + OCR                     NLP / ML & Uygunluk
   (6 saatte bir)                                           ├ Gereksinim çıkarımı (v2)
                                                            ├ Kategori modeli (51 sınıf)
  Modern Web UI (web/: Gece/Gündüz, Kanban) ◄── FastAPI ◄── ├ Benzerlik & Anomali (+ geri bildirim)
  Streamlit Analiz Paneli (7 sekme)         ◄────────────── ├ Şirket Uygunluk Motoru (0-100)
  İnteraktif Telegram Botu & SMTP           ◄────────────── └ EKAP Fiyat/Kırım Prototipi
```

* **Docker Compose ile 4 servis tek komutla ayakta:** `api` (Web + REST) · `dashboard` · `scheduler` · `bot`
* **Harici AI API maliyeti: 0 TL** · 4.033 ilanın analizi CPU'da **~10 saniye** · **GitHub Actions CI (`pytest 19/19`)**.

<!--
Konuşmacı Notu (Kişi 1 — ~45 sn):
Sistem tamamen yerel ve modüler çalışıyor; Docker Compose ile 4 konteyner halinde tek komutla canlıya alınabiliyor.
-->

---

## 3. Veri Toplama Evrimi ve Veri Seti

* **Playwright DOM kazıma → JSON API geçişi:**
  1. `RequestsBackend`: `AdsByFilter` + `GetAdDetail` (5 sayfa = 100 ilan **~9 saniye**, 10x hızlı).
  2. `PlaywrightBackend` (`--mode playwright`): Anti-bot engeline karşı gerçek tarayıcı yedeği.
  3. `tools/browser_export.js` + `import`: Çevrimdışı yedek akış.
* **Artımlı (Incremental) çekim:** Bilinen ilanlara gelince otomatik durur; panelden tek tıkla veya `APScheduler` ile çalışır.
* **Doküman & OCR:** `pdfplumber` → `pypdf` → metin katmanı olmayan taranmış PDF'lerde **Tesseract OCR (`tur+eng`)**.
* **Veri Seti:** **4.033 ilan** · **2.009 kurum** · **81 il** (3.388 KİK 4734 · 345 DİK 2886 · 300 diğer).

![Günlük ilan sayısı](../reports/gunluk_ilan.png)

<!--
Konuşmacı Notu (Kişi 1 — ~1 dk):
Hafta sonları ilan yayımlanmıyor, Pazartesi günleri belirgin bir yığılma oluşuyor. Docker imajında Tesseract OCR hazır kurulu geliyor.
-->

---

## 4. Gereksinim Çıkarımı ve 100 İlan Doğrulaması

* 4734 KİK yeterlik maddelerinden **23 belge/şart türü** ve 2886 DİK tablo/metinlerinden **muhammen bedel (%79,9 kapsam)** çıkarılır.
* **100 İlanlık Elle Etiketlenmiş Doğrulama Seti (`seed=42`):**
  * Gerçek EKAP şablon farkları yakalandı: `"kısmı teklif"`, `"TÜRKAK Akreditasyon Markası"` yanlış pozitifi, `"fiyat dışındaki unsurlar"` ve 2886 çok sütunlu tablo okuyucu.
  * **Sonuç:** 11 alanda **Macro-F1: 0,609 → 0,988** · **Micro-F1: 0,992**.

![Gereksinim doğruluk grafiği](../reports/gereksinim_dogruluk.png)

<!--
Konuşmacı Notu (Kişi 2 — ~1 dk):
Elle etiketlediğimiz 100 ilanlık doğrulama seti sayesinde EKAP şablonundaki gerçek yazım farklılıklarını yakalayıp Macro-F1'i 0,609'dan 0,988'e çıkardık.
-->

---

## 5. Metin Sınıflandırma Deneyleri (24 Model × 5 Katlı CV)

* **Görev A — İhale Türü (5 sınıf, 4.014 örnek):** En iyi **Macro-F1: 0,959**.
* **Görev B — Alt Kategori (51 sınıf, 2.861 örnek; taban `%10,3`):**
  * En iyi model: **Kelime + Karakter (3–5 gram) TF-IDF + LinearSVC (`başlık + konu`)**
  * **Doğruluk: %81,9** · **Macro-F1: 0,757** · `CalibratedClassifierCV` ile güven skoru.
* **Kritik Bulgu:** Tam metin eklemek skoru düşürüyor (`0,757 → 0,742`) çünkü standart yasal KİK kalıp cümleleri sinyali sulandırıyor; karakter n-gramları Türkçenin eklemeli yapısını stemmer olmadan yakalıyor.

![Alt kategori karşılaştırması](../reports/model_karsilastirma_alt_kategori.png)

<!--
Konuşmacı Notu (Kişi 2 — ~1 dk):
Parser'da 'ihale konusu' alanını ayrıca ayıklamamız alt kategori başarısını doğrudan artırdı ve eğitim süresini 10 kat kısalttı.
-->

---

## 6. Benzerlik, Anomali (+ Geri Bildirim) ve Zorluk Skoru

* **Benzer İhale Arama:** `başlık + konu` TF-IDF kosinüs benzerliğiyle her ihale ve şartname için en benzer 5 ilan (`skor ≥ 0,25`, bellek önbellekli).
* **Anomali Tespiti (3.356 KİK ilanı):**
  * İhale türü bazında Z-skor + 9 özellikte `IsolationForest` (`contamination=0.05`) + Türkçe gerekçeler.
  * Kural tabanlı: `<7 gün` ilan süresi, 4734/12 marka ifadesi ve **olası ihale bölme** (aynı kurum + `≥0,80` benzerlikte ≥2 başka ilan).
  * **Sonuç:** **192 ilan (%5,7)** anomali işaretli (17'si olası ihale bölme).
  * **v2.0 Geri Bildirim Döngüsü:** Kullanıcılar anomalileri `normal / supheli / dogrulandi` olarak etiketleyebiliyor.
* **Katılım Zorluğu (Risk) Skoru (0–100):** Düşük 3.363 · Orta 609 · Yüksek 61.

<!--
Konuşmacı Notu (Kişi 2 — ~1 dk):
Anomali tespiti kesin usulsüzlük iddiası değil önceliklendirme sinyalidir; v2.0'daki geri bildirim özelliğiyle zamanla etiketli veri birikmesini de sağladık.
-->

---

## 7. Şirket Portalı & Otomatik İhale Uygunluk Motoru (v2.0)

* **Çok Kullanıcılı Kimlik Doğrulama (`ihalebot/auth.py`):**
  * PBKDF2-SHA256 (260.000 tur) parola hashleme · HMAC-SHA256 Bearer token · çıkışta token iptali (`/auth/cikis`) · giriş hız sınırlaması.
* **Otomatik Uygunluk Motoru (`EligibilityMatcher`):**
  * Şirketin belgeleri (ISO 9001/27001, TSE, CE…), iş deneyimi kapasitesi, hedef iller/türler ve anahtar kelimeleri ↔ ilan gereksinimleri.
  * Çıktı: **0–100 Uygunluk Skoru**, **Karar (`Uygun` / `Koşullu Uygun` / `Uygun Değil`)**, **Eksik Belgeler** ve **Engeller**.
* **Teklif Takip CRM (Kanban):** `İnceleniyor → Hazırlanıyor → Teklif Verildi → Kazanıldı` süreç takibi.
* Yüklenen PDF/DOCX şartnamelerde de şirket oturumu açıksa **kişisel uygunluk skoru** otomatik hesaplanır.

<!--
Konuşmacı Notu (Kişi 3 — ~1 dk):
v2.0'ın en güçlü farkı bu: artık her firma kendi profilini oluşturup hangi ihaleye kaç puanla uygun olduğunu ve hangi belgesinin eksik olduğunu tek ekranda görüyor.
-->

---

## 8. Canlı EKAP Piyasa İstihbaratı (İhaleGlobal API) & Fiyat Prototipi

* **Hibrit Veri Mimarisi:** `ilan.gov.tr` (bireysel aktif ilanlar) + **`ihaleglobal.com/veri-api`** (PostgREST, **CC BY 4.0**, 2019–2026 gerçek EKAP agrega istatistikleri).
* **Canlı Gerçek EKAP Göstergeleri (`/piyasa/ozet`, `/piyasa/il/{il}`):**
  * Yıllık 140.000–160.000+ gerçek ihaleden ortalama tenzilat (`2024: %15,0`, `2025: %17,3`, `2026: %24,7`) ve tek teklif oranları.
  * İl×sektör harcama hacmi, yerli firma payı, doğrudan temin hacmi, Top-10 alıcı kurum/yüklenici ve ihale detayında anlık **EKAP il referans kartı**.
* **Tekil Kırım Tahmini Prototipi (`price.py`):** Kendi EKAP CSV'sini yükleme + **5 Katlı CV Ridge MAE `2,20` puan (`R² = 0,836`)**.

![Gerçek EKAP 2019–2026 Tenzilat ve Rekabet Trendi](../reports/ekap_gercek_trend.png)

<!--
Konuşmacı Notu (Kişi 2 — ~45 sn):
Gerçek EKAP sonuç dışa aktarımı yüklendiğinde hiçbir kod değişikliği gerekmeden kırım oranı ve sözleşme bedeli tahmini üretilebiliyor.
-->

---

## 9. Modern Web Arayüzü, Streamlit Paneli ve İnteraktif Telegram Botu

* **Özel Modern Web Arayüzü (`web/` — `http://localhost:8000`):**
  * Gündüz / Gece modu (Light/Dark theme), **Şirketime Uygun** sekmesi, sürükle/durum güncelleyebilen **Kanban Takip Panosu**, kayar **Detay Çekmecesi**, canlı veri çekim ve şartname analizi.
* **Streamlit Analiz Paneli (`dashboard/app.py` — `http://localhost:8501`):**
  * 7 sekme (Genel Bakış, İhaleler, Risk/Anomali, Model Performansı, Şartname+OCR, Fiyat/Kırım, Bildirimler) + tek tıkla canlı güncelleme.
* **İnteraktif Telegram Botu (`ihalebot/notify/telegram_bot.py`):**
  * `/start`, `/help`, `/istatistik`, `/ara <kelime>`, `/uygun [eposta]` (bağlı `chat_id` yetki korumalı) + şirket bazlı otomatik anlık bildirimler.

<!--
Konuşmacı Notu (Kişi 3 — ~1 dk):
Hem son kullanıcı firmalar için şık bir modern web uygulaması hem Ar-Ge ekibi için 7 sekmeli Streamlit paneli hem de mobil erişim için interaktif Telegram botu sunuyoruz.
-->

---

## 10. Canlı Demo Akışı (5 Dakika)

1. **Modern Web Arayüzü (`localhost:8000`):** Kayıt/giriş, Gece/Gündüz modu, **Şirketime Uygun** skorlama, Detay Çekmecesi ve **Kanban CRM**'e ihale ekleme.
2. **Canlı Veri Güncelleme & Şartname OCR:** Tek tıkla artımlı çekim + örnek şartname analizi (kişisel uygunluk skoruyla).
3. **Streamlit Ar-Ge & Fiyat Prototipi (`localhost:8501`):** 100 ilan v1→v2 grafiği + interaktif kırım/sözleşme bedeli tahmini.
4. **Telegram Bot & Bildirim:** `/istatistik`, `/ara yazılım`, `/uygun` komutları ve tek tıkla anlık bildirim.

*(Adım adım senaryo ve çevrimdışı B planı: `docs/CANLI_DEMO_SENARYOSU.md`)*

<!--
Konuşmacı Notu (Kişi 3 — ~30 sn + 5 dk canlı demo):
Şimdi canlı uygulamaya geçip bu akışı doğrudan tarayıcı ve Telegram üzerinden gösterelim.
-->

---

## 11. Doğrulama Özeti ve Kısıtlar

| Boyut | Mevcut Durum | Kısıt / Not |
|---|---|---|
| Gereksinim çıkarımı | **Macro-F1: 0,988** (100 ilan) | EKAP şablon değişikliklerinde kural güncellemesi gerekir |
| Kategori sınıflandırma | **%81,9 doğruluk** (51 sınıf) | Üst üste binen alt kategorilerde doğal belirsizlik |
| Anomali tespiti | 192 işaretli ilan (`%5,7`) | Denetimsiz sinyal + v2.0 geri bildirim döngüsüyle iyileşebilir |
| Fiyat / kırım tahmini | Prototip (**R²: 0,836**) | `ilan.gov.tr`'de yaklaşık maliyet yok; gerçek EKAP CSV gerekir |
| Otomatik test & CI | **GitHub Actions `19/19` ✅** | Parser, NLP v2, OCR, Fiyat, Auth, Uygunluk, CRM, Bot, API |

<!--
Konuşmacı Notu (Kişi 2 — ~45 sn):
Tüm kısıtlarımızı şeffafça belgeledik; sistemin tüm ana akışları 19 otomatik test ve GitHub Actions CI ile doğrulanıyor.
-->

---

## 12. Gelecek Çalışmalar ve Sonuç

* **Gelecek Adımlar:**
  1. EKAP sonuç ilanlarının doğrudan entegrasyonuyla canlı fiyat & rekabet modeli.
  2. Kural tabanlı NLP'nin Türkçe BERT NER (BERTurk) ile hibrit karşılaştırması.
  3. Yüksek trafikli canlı dağıtım için SQLite → PostgreSQL + Redis geçişi.
  4. Anomali geri bildirimleri ve Kanban kazanma geçmişiyle kişiselleştirilmiş öneri motoru.
* **Sonuç:** Kamu ihale ekosisteminde veri toplama, yapay zekâ analizi, şirket uygunluk eşleştirme, CRM ve mobil bot bildirimlerini bir araya getiren, Docker ile tek komutta çalışan bir dijital dönüşüm ürünü geliştirilmiştir.

**Teşekkürler — Sorularınızı alabiliriz.**

<!--
Konuşmacı Notu (Kapanış — ~30 sn):
Dinlediğiniz için teşekkür ederiz, sorularınızı memnuniyetle yanıtlarız.
-->
