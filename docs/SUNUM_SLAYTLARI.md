---
marp: true
theme: default
paginate: true
title: İhale Bot — Dijital Dönüşüm Proje Sunumu
---

# İhale Bot
### Kamu İhale İlanlarının Otomatik Toplanması, NLP/ML Analizi ve Karar Destek Sistemi

**Ders:** Dijital Dönüşüm  
**Ekip (3 Kişi):** Veri Toplama & Pipeline · Ar-Ge & Yapay Zekâ · Backend, Panel & Bildirimler  
**Veri Kaynağı:** `ilan.gov.tr` (4.033 aktif ilan, 81 il, 2.009 kamu idaresi)

<!--
Konuşmacı Notu (Açılış — ~30 sn):
Projemiz, kamu ihale sürecini firmalar için baştan sona dijitalleştiren uçtan uca bir veri toplama, yapay zekâ destekli analiz ve anlık bildirim sistemidir.
-->

---

## 1. Problem ve Motivasyon

* Kamu idareleri iş günü başına ortalama **~200 yeni ihale ilanı** yayımlıyor.
* Firmaların günlük karşılaştığı darboğazlar:
  * İlgili sektör ve ildeki ilanları manuel tarama yükü
  * Uzun KİK/DİK metinlerinden iş deneyimi, sertifika, numune ve süre şartlarını tek tek okuma
  * Riskli veya olağandışı şartlar içeren ilanları geç fark etme
  * Yeni açılan fırsatları kaçırma
* **Hedef:** Toplama → Yapılandırma → NLP/ML Analiz → Görselleştirme → Anlık Bildirim döngüsünü tamamen otomatikleştirmek.

<!--
Konuşmacı Notu (Kişi 1 — ~45 sn):
KOBİ'lerin ve tedarikçilerin her gün saatler harcadığı manuel ihale takibini ve şartname ön incelemesini saniyelere indirmeyi hedefledik.
-->

---

## 2. Uçtan Uca Sistem Mimarisi

```text
ilan.gov.tr JSON API ──► Collector (requests / Playwright) ──► SQLite DB
        ▲                      │                                   │
   APScheduler           PDF/DOCX + OCR                    NLP / ML Analiz
   (periyodik)                                             ├ Gereksinim çıkarımı (v2)
                                                           ├ Kategori modeli (51 sınıf)
  FastAPI REST ◄────────────────────────────────────────── ├ Benzerlik + Anomali + Risk
  Streamlit Panel (7 sekme) ◄───────────────────────────── └ Fiyat/Kırım Prototipi (EKAP)
  Telegram & E-posta ◄── Kural Motoru (bildirim_kurallari.json)
```

* **Tamamen yerel, hafif ve modüler:** CPU'da 4.033 ilanın tamamının analizi **~10 saniye**, harici API maliyeti **0 TL**.

<!--
Konuşmacı Notu (Kişi 1 — ~45 sn):
Sistem 3 ana katmandan oluşuyor: veri toplama, yapay zekâ analizi ve sunum/bildirim katmanı. Tüm bileşenler ortak SQLite veri tabanı üzerinden haberleşiyor.
-->

---

## 3. Veri Toplama Evrimi ve Veri Seti

* **İlk prototip (Playwright DOM kazıma):** Yalnızca başlık/link, yavaş ve menü linkleri karışıyordu.
* **Nihai çözüm (JSON API + 3 kademeli yedek):**
  1. `RequestsBackend`: Doğrudan `AdsByFilter` + `GetAdDetail` (5 sayfa = 100 ilan **~9 saniye**, 10x hızlı).
  2. `PlaywrightBackend` (`--mode playwright`): Anti-bot koruması artarsa gerçek Chromium içinden `fetch()`.
  3. `tools/browser_export.js` + `import`: Çevrimdışı / son çare dışa aktarım.
* **Artımlı (Incremental) çekim:** Bilinen ilanlara ulaşınca otomatik durur; panelden tek tıkla veya `APScheduler` ile periyodik çalışır.
* **Veri Seti:** **4.033 ilan** · **2.009 kurum** · **81 il** (3.388 KİK 4734, 345 DİK 2886, 300 diğer).

![Günlük ilan sayısı](../reports/gunluk_ilan.png)

<!--
Konuşmacı Notu (Kişi 1 — ~1 dk):
Hafta sonları ilan yayımlanmadığı ve Pazartesi günleri belirgin bir yığılma olduğu grafikte net biçimde görülüyor. Ayrıca taranmış PDF şartnameler için opsiyonel Tesseract OCR desteği eklendi.
-->

---

## 4. Gereksinim Çıkarımı ve 100 İlan Doğrulaması

* 4734 KİK yeterlik maddelerinden **23 belge/şart türü** (iş deneyimi `%`, ISO 9001/27001, TSE/HYB, numune, mali yeterlik, fiyat dışı unsur, kısmi teklif, marka ifadesi) ve 2886 DİK tablo/metinlerinden **muhammen bedel (%79,9 kapsam)** çıkarılır.
* **100 İlanlık Elle Etiketlenmiş Doğrulama Seti (`seed=42`):**
  * Hata analizinde gerçek EKAP şablon farkları yakalandı: `"kısmı teklif"` yazımı, `"TÜRKAK Akreditasyon Markası"` yanlış pozitifi, `"fiyat dışındaki unsurlar"` kalıbı ve 2886 çok sütunlu tablo okuyucu.
  * **Sonuç:** 11 alanda **Macro-F1: 0,609 → 0,988** · **Micro-F1: 0,992**.

![Gereksinim doğruluk grafiği](../reports/gereksinim_dogruluk.png)

<!--
Konuşmacı Notu (Kişi 2 — ~1 dk):
Elle etiketlediğimiz 100 gerçek ilanlık test seti sayesinde EKAP şablonundaki "kısmı teklif" gibi gerçek saha hatalarını yakaladık ve F1 skorunu 0,609'dan 0,988'e yükselttik.
-->

---

## 5. Metin Sınıflandırma Deneyleri (24 Model × 5 Katlı CV)

* **Görev A:** İhale türü (5 sınıf, 4.014 örnek) → En iyi **Macro-F1: 0,959** (tam metin).
* **Görev B:** Alt kategori (51 sınıf, 2.861 örnek; çoğunluk tabanı **%10,3**) →
  * En iyi model: **Kelime + Karakter (3–5 gram) TF-IDF + LinearSVC (`başlık + konu`)**
  * **Doğruluk: %81,9** · **Macro-F1: 0,757** · Canlı sistemde `CalibratedClassifierCV` ile güven skoru.
* **Kritik Ar-Ge Bulgusu:** Alt kategoride tam metin eklemek skoru düşürüyor (`0,757 → 0,742`), çünkü yasal KİK kalıp cümleleri sinyali seyreltiyor. Karakter n-gramları Türkçenin eklemeli yapısını stemmer gerekmeden yakalıyor.

![Alt kategori karşılaştırması](../reports/model_karsilastirma_alt_kategori.png)

<!--
Konuşmacı Notu (Kişi 2 — ~1 dk):
Neden LLM/BERT yerine bu mimariyi seçtiğimizi sorarsanız: sıfır API maliyeti, ~10 saniye eğitim+tahmin hızı ve 51 sınıflı zorlu bir görevde %81,9 doğruluk elde ettik.
-->

---

## 6. Benzerlik, Anomali ve Katılım Zorluğu Skoru

* **Benzer İhale Arama:** `başlık + konu` TF-IDF kosinüs benzerliğiyle her ihale ve yüklenen şartname için en benzer 5 ihale (`skor ≥ 0,25`).
* **Anomali Tespiti (3.356 KİK ilanı):**
  * **İstatistiksel:** İhale türü bazında Z-skor standartlaştırma + 9 özellikte `IsolationForest` (`contamination=0.05`) + Türkçe gerekçe üretimi.
  * **Kural tabanlı:** 7 günden kısa süre, 4734/12 marka ifadesi ve **olası ihale bölme** (aynı idare + aynı tür + `≥0,80` benzerlikte en az 2 başka ilan).
  * **Sonuç:** **192 ilan (%5,7)** anomali işaretli (17'si olası ihale bölme). *Not: Denetimsiz önceliklendirme sinyalidir.*
* **Katılım Zorluğu (Risk) Skoru (0–100):** Firma gözüyle açıklanabilir puanlama (Düşük: 3.363 · Orta: 609 · Yüksek: 61).

<!--
Konuşmacı Notu (Kişi 2 — ~1 dk):
Anomali skoru kesin usulsüzlük iddiası değil, insan incelemesini hızlandıran açıklanabilir bir erken uyarı sinyalidir.
-->

---

## 7. Fiyat & Kırım Oranı Analizi Prototipi (EKAP Şeması)

* **Kısıt:** `ilan.gov.tr` aktif KİK ilanlarında yaklaşık maliyet (`attrEstimatedPrice`) ve sözleşme bedeli yayımlanmıyor.
* **Prototip Çözüm (`ihalebot/analysis/price.py`):**
  * EKAP sonuç ilanı şemasına uygun 120 kayıtlık örnek veri seti (`data/ornek/ekap_sonuc_ornek.csv`) + kullanıcının kendi EKAP CSV'sini yükleme desteği.
  * Rekabet (`teklif_sayisi`) ↔ kırım oranı korelasyonu (`r = 0,532`); `≥%25` aşırı düşük teklif sinyali.
  * **5 Katlı CV (Kırım Oranı Tahmini):** Taban MAE `5,28` puan → **Ridge Regresyon MAE `2,20` puan (`R² = 0,836`)**, Random Forest MAE `2,88`.

![Fiyat ve kırım prototipi](../reports/fiyat_kirim_prototip.png)

<!--
Konuşmacı Notu (Kişi 2 / Kişi 3 — ~45 sn):
ilan.gov.tr verisindeki kısıtı aşmak için EKAP sonuç CSV'si takıldığında anında çalışacak uçtan uca fiyat ve kırım tahmini prototipini de sisteme entegre ettik.
-->

---

## 8. Backend, REST API, Panel ve Bildirimler

* **SQLite Katmanı (`db.py`):** 4 tablo (`ihaleler`, `analizler`, `bildirimler`, `calisma_log`), idempotent `upsert`, mükerrer bildirim engeli.
* **FastAPI REST (`api/main.py`):** 14 uç nokta (`/ihaleler`, `/anomaliler`, `/sartname/analiz`, `/ocr/durum`, `/fiyat/*`, `/gorevler/calistir`, `/bildirimler/*`) + otomatik Swagger (`/docs`).
* **Streamlit Paneli (`dashboard/app.py` — 7 Sekme):**
  * Genel Bakış · İhaleler & Detay · Risk & Anomali · Model Performansı · Şartname Analizi (+ OCR) · Fiyat & Kırım Prototipi · Bildirimler
  * Sol kenar çubuğundan **tek tıkla "Yeni İhaleleri Çek & Analiz Et"**.
* **Bildirim Motoru (`notify/`):** JSON kuralları, Türkçe büyük/küçük harf uyumu, Telegram Bot API (`--check-bot`, `--test`, `--limit`) ve SMTP e-posta.

<!--
Konuşmacı Notu (Kişi 3 — ~1 dk):
Tüm arka uç, 14 uç noktalı REST API, 7 sekmeli etkileşimli panel ve Telegram/e-posta bildirimleri 13 otomatik pytest testiyle doğrulandı.
-->

---

## 9. Canlı Demo Akışı (5 Dakika)

1. **Tek Tıkla Canlı Çekim:** Kenar çubuğundan artımlı ihale çekimi ve analiz güncelleme.
2. **Filtreleme & Risk/Anomali:** Aktif Mal Alımı ilanında yeterlik şartları, zorluk skoru ve benzer ihaleler.
3. **Şartname Yükleme + OCR:** Örnek şartnamenin anlık analizi (gereksinimler + kategori + benzer ihaleler).
4. **Fiyat & Kırım Prototipi:** İnteraktif sözleşme bedeli ve kırım oranı tahmini.
5. **Telegram Anlık Bildirim:** Panelden tek tıkla canlı Telegram test mesajı.

*(Detaylı zaman planı ve çevrimdışı B planı: `docs/CANLI_DEMO_SENARYOSU.md`)*

<!--
Konuşmacı Notu (Kişi 3 — ~30 sn + 5 dk canlı demo):
Şimdi canlı uygulamaya geçip bu 5 adımı doğrudan Streamlit paneli ve Telegram üzerinden gösterelim.
-->

---

## 10. Kısıtlar ve Doğrulama Özeti

| Boyut | Mevcut Durum | Kısıt / Açıklama |
|---|---|---|
| Gereksinim çıkarımı | **Macro-F1: 0,988** (100 ilan) | EKAP şablon değişikliklerinde kural güncellemesi gerekir |
| Kategori sınıflandırma | **%81,9 doğruluk** (51 sınıf) | Üst üste binen alt kategorilerde doğal belirsizlik |
| Anomali tespiti | 192 işaretli ilan (%5,7) | Etiketli usulsüzlük seti olmadığı için denetimsiz sinyal |
| Fiyat / kırım tahmini | Prototip hazır (**R²: 0,836**) | `ilan.gov.tr`'de yaklaşık maliyet yok; gerçek EKAP CSV gerekir |
| Şartname PDF / OCR | `pdfplumber` + `pypdf` + opsiyonel OCR | EKAP şartname dosyaları oturum gerektirir; kullanıcı yükler |
| Test kapsamı | **pytest 13/13 geçiyor** | Parser, NLP v2, OCR, DB, Fiyat modeli, Bildirim ve API |

<!--
Konuşmacı Notu (Kişi 2 — ~45 sn):
Akademik dürüstlük gereği sistemin sınırlarını ve veri kaynağı kaynaklı kısıtları şeffaf biçimde raporladık.
-->

---

## 11. Gelecek Çalışmalar ve Sonuç

* **Gelecek Adımlar:**
  1. EKAP sonuç ilanlarının otomatik bağlanmasıyla gerçek zamanlı fiyat & rekabet tahmini.
  2. Kural tabanlı gereksinim çıkarımının Türkçe BERT NER (BERTurk) ile hibrit karşılaştırması.
  3. Kullanıcı geri bildirimleriyle ("ilgili / ilgisiz") kişiselleştirilmiş ihale öneri motoru.
  4. Zamanlayıcı ile biriken çok aylık veri üzerinden mevsimsel trend ve kurum bazlı analiz.
* **Sonuç:** `ilan.gov.tr` ihale ekosisteminde veri toplamadan NLP/ML analizine, REST API'den 7 sekmeli panele ve Telegram bildirimlerine kadar çalışan, test edilmiş ve genişletilebilir bir dijital dönüşüm ürünü geliştirilmiştir.

**Teşekkürler — Sorularınızı alabiliriz.**

<!--
Konuşmacı Notu (Kapanış — ~30 sn):
Dinlediğiniz için teşekkür ederiz. Modüllerimiz veya teknik kararlarımız hakkında sorularınızı memnuniyetle yanıtlarız.
-->
