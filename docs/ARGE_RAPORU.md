# İhale Bot (v2.0) — Ar-Ge ve Proje Raporu

**Ders:** Dijital Dönüşüm  
**Proje:** Kamu İhale İlanlarının Otomatik Toplanması, Yapay Zekâ Destekli Analizi ve Şirket İhale Uygunluk Platformu  
**Veri Tarihi:** 4 Aralık 2026 (sınıflandırma ve gereksinim metrikleri `python -m ihalebot experiment` çıktısından — `reports/metrics.json` — alınmıştır)

---

## Özet

Kamu ihale ilanlarının manuel taranması, şartnamelerdeki yeterlik kriterlerinin okunması ve firmaya uygun fırsatların zamanında yakalanması yüksek zaman ve iş gücü maliyeti doğurmaktadır. Bu çalışmada, **ilan.gov.tr** üzerindeki kamu ihale ilanlarını JSON API üzerinden artımlı olarak toplayan, Türkçe doğal dil işleme (NLP) ve makine öğrenmesi (ML) yöntemleriyle analiz eden, kayıtlı şirketlerin profiline göre **0–100 otomatik ihale uygunluk skoru** üreten, sonuçları modern web arayüzü, Streamlit analiz paneli ve REST API üzerinden sunan ve interaktif Telegram botu + e-posta bildirimleri sağlayan uçtan uca bir platform (**İhale Bot v2.0**) geliştirilmiştir. 4.033 gerçek ihale ilanı üzerinde yürütülen deneylerde: (i) 51 alt kategorili sınıflandırmada kelime+karakter n-gram TF-IDF + LinearSVC modeli `%81,9` doğruluk (`Macro-F1: 0,757`; çoğunluk sınıfı tabanı `%10,3`) elde etmiş, (ii) elle etiketlenmiş 100 ilanlık doğrulama setinde kural tabanlı gereksinim çıkarımının Macro-F1 skoru hata analizi sonrası `0,609`'dan `0,988`'e yükseltilmiş, (iii) `IsolationForest` + kural tabanlı hibrit yapı ile 3.356 KİK ilanının `%5,7`'si (192 ilan) öncelikli inceleme sinyali olarak işaretlenmiştir. Ayrıca taranmış PDF şartnameler için opsiyonel Tesseract OCR desteği, EKAP sonuç ilanı şemasına uygun fiyat/kırım oranı tahmini prototipi, şirketlere özel Kanban teklif takip CRM'i ve Docker + GitHub Actions CI/CD altyapısı sisteme entegre edilmiştir.

---

## 1. Problem ve Amaç

Kamu ihaleleri her gün yüzlerce ilanla yayımlanıyor (veri setimizde iş günü başına ortalama ~200 ihale ilanı). Firmaların kendileriyle ilgili ihaleleri bulması, şartlarını (iş deneyimi oranı, istenen belgeler, numune vb.) okuyup katılıp katılamayacağına karar vermesi el ile yapıldığında saatler alıyor. Projenin amacı bu süreci uçtan uca dijitalleştirmek:

1. İlanları düzenli olarak toplamak ve yapılandırılmış veriye dönüştürmek,
2. İlan ve şartname metinlerinden kritik yeterlik gereksinimlerini otomatik çıkarmak (PDF/DOCX + opsiyonel OCR),
3. İlanları içeriğine göre sınıflandırmak ve benzer geçmiş ihaleleri eşleştirmek,
4. Olağandışı (anomali) ilanları ve katılımı zor ihaleleri açıklanabilir gerekçelerle işaretlemek ve kullanıcı geri bildirimi toplamak,
5. Şirket profilleriyle (belgeler, iş deneyimi kapasitesi, hedef iller/sektörler) ilan şartlarını otomatik eşleştirerek **Uygun / Koşullu Uygun / Uygun Değil** kararı ve eksik belge listesi üretmek,
6. EKAP sonuç verisi eklendiğinde kırım oranı ve sözleşme bedeli tahminine hazır bir fiyat analizi prototipi sunmak,
7. Şirket bazlı kurallara uyan yeni ihaleleri Telegram/e-posta ile anında bildirmek ve interaktif Telegram botu (`/ara`, `/uygun`, `/istatistik`) üzerinden sorgulama imkânı vermek.

## 2. Veri Seti ve Toplama Mimarisi

| Özellik | Değer |
|---|---|
| Kaynak | ilan.gov.tr (Basın İlan Kurumu) JSON API'si — ihale ilanları (`ats=3`) |
| Kayıt | **4.033 ihale ilanı** (çekim anında yayında olan ilanların tamamı) |
| Kurum / il | 2.009 farklı idare, 81 il |
| Tür | Mal Alımı 1.653 · Hizmet Alımı 1.306 · Yapım İşi 637 · Satış 239 · Kiraya Verme 179 |
| Usul | 4734 KİK açık ihale 3.388 · 2886 DİK 345 · diğer yönetmelikler 300 |

Her ilan için liste ve detay uç noktası çağrılır; HTML ilan metni düz metne çevrilir, İKN, ihale tarihi/saati, usul, tür, kategori ağacı ve ihale konusu (işin adı + niteliği) ayrıştırılır. Etiketler (ihale türü ve 51 alt kategori) sitenin kendi kategori ağacından gelir; bu sayede elle etiketleme yapmadan denetimli öğrenme mümkün olmuştur.

![Günlük ilan sayısı](../reports/gunluk_ilan.png)

*Hafta sonları ilan yayımlanmıyor; Pazartesi günleri belirgin bir birikme var.*

**Mimari karar:** İlk prototip Playwright ile sayfadaki linkleri topluyordu (yalnızca başlık + link, menü linkleri de karışıyordu). Sitenin arayüzünün kullandığı JSON API'si bulunarak doğrudan çağrıldı; bu, hem 10 kattan fazla hızlı hem de alan bazında yapısal veri sağlıyor. Bot korumasına karşı yedek olarak aynı istekleri gerçek bir Chromium oturumunun içinden yapan Playwright modu ve tarayıcı konsolu dışa aktarımı (`tools/browser_export.js`) korunmuştur. Metni bulunmayıp yalnızca afiş görseli içeren ilanların görsel bağlantıları `dosyalar` alanına alınmaktadır.

## 3. Yöntemler ve Ar-Ge Bulguları

### 3.1 Gereksinim Çıkarımı (Kural Tabanlı NLP), 100 İlan Doğrulaması ve OCR

KİK standart ilan formundaki yeterlik maddeleri (4.x) düzenli ifadeler ve anahtar kelime sözlükleri ile yapılandırılmış alanlara dönüştürülür: iş deneyimi oranı, 23 belge türü (ISO 9001/14001/45001/27001/22000, TSE/HYB, CE, yetki belgesi, kapasite raporu, bilanço, iş hacmi…), numune, yerli istekli sınırlaması, fiyat dışı unsur, kısmi teklif, marka ifadesi; 2886 ilanlarında ise hem düz metin hem çok sütunlu tablo düzeninden muhammen bedel ve geçici teminat. Aynı modül PDF/DOCX şartnamelere de uygulanır (`sartname` komutu, API ve panel). Metin katmanı bulunmayan taranmış (görüntü) PDF şartnameler için `documents.py` içinde opsiyonel **Tesseract OCR** (`tur+eng`, `pdfplumber`/`pdf2image` sayfa görselleştirme) yedeği eklenmiştir (Docker imajında hazır kurulu gelir).

3.356 KİK ilanında bulunma oranları:

| Gereksinim | Oran |
|---|---|
| Sadece yerli istekliler | %81,7 |
| İş deneyimi belgesi (oranı çıkarılabilen) | %58,1 |
| Yerli malı belgesi | %46,0 |
| Yetki / faaliyet belgesi | %38,8 |
| Kısmi teklif verilebilir | %17,6 |
| Numune | %11,4 |
| Yetkili satıcı / servis belgesi | %7,7 |
| TSE / Hizmet Yeterlilik belgesi | %7,5 |
| Bilanço / iş hacmi (mali yeterlik) | %7,1 / %6,9 |
| Fiyat dışı unsur | %4,3 |
| Marka ifadesi | %2,1 |

İş deneyimi oranı dağılımı belirgin biçimde `%25` (759 ilan) ve `%50` (345) değerlerinde yoğunlaşıyor; `%80` ve üzeri oran isteyen 222 ilan, katılım zorluğu skorunda ağırlıklandırılmıştır. 353 adet 2886 DİK ilanının 282'sinde (`%79,9`) muhammen/tahmini bedel, 292'sinde (`%82,7`) geçici teminat tutarı çıkarılabilmiştir.

**Elle etiketlenmiş 100 ilan doğrulaması (`data/ornek/gereksinim_etiketli_100.json`):** İhale türlerine göre tabakalı seçilen 100 ilan (38 Mal, 30 Hizmet, 17 Yapım KİK + 15 DİK 2886; `seed=42`) tek tek okunarak 11 alan için referans etiketler oluşturulmuştur. İlk kural setinin (v1) hata analizi önemli şablon bulguları ortaya koymuştur:

* EKAP standart şablonunda yazım farkı olarak *"kısmi"* yerine **`"kısmı teklif verilebilir"`** yazıldığı için v1'de kısmi teklif duyarlılığı `%0` kalmaktaydı.
* Madde 5'te **`"fiyat dışındaki unsurlar"`** ibaresi kullanılırken Madde 4.1 şablon başlığında sabit olarak *"fiyat dışı unsurlara ilişkin"* geçtiğinden, Madde 5 `sadece fiyat esasına göre` kontrolü eklenmiştir.
* Kalite maddesindeki standart akreditasyon paragrafında geçen **`"TÜRKAK Akreditasyon Markası"`** ifadesinin yanlışlıkla teknik şartnamede marka belirtme (`marka_ifadesi`) sayılması önlenmiştir.
* 2886 DİK ilanlarında tablo başlıkları ve yasal teminat oranı bağıntısı (`%3` ve `%10–%30`) kullanılarak çok sütunlu tablolardan bedel çıkarımı eklenmiştir.

Bu iyileştirmelerle (v2) 100 ilanlık doğrulama setinde 11 alanın **Macro-F1 skoru 0,609'dan 0,988'e** (Micro-F1: **0,992**) yükselmiştir:

![Gereksinim çıkarımı doğruluk karşılaştırması](../reports/gereksinim_dogruluk.png)

### 3.2 Metin Sınıflandırma

* **Görev A:** ihale türü (5 sınıf, 4.014 örnek; çoğunluk sınıfı taban doğruluğu 0,412)
* **Görev B:** alt kategori (≥15 örneği olan 51 sınıf, 2.861 örnek; taban doğruluğu 0,103)
* **Girdi seviyeleri:** yalnız başlık · başlık + ihale konusu · başlık + konu + tam metin
* **Modeller:** TF-IDF (kelime 1-2 gram) + Complement Naive Bayes / Logistic Regression / LinearSVC, ve kelime + karakter (3-5 gram) TF-IDF birleşimi + LinearSVC
* **Değerlendirme:** 5 katlı tabakalı çapraz doğrulama; doğruluk, macro-F1, ağırlıklı F1

![Alt kategori karşılaştırması](../reports/model_karsilastirma_alt_kategori.png)

![İhale türü karşılaştırması](../reports/model_karsilastirma_ihale_turu.png)

**Bulgular**

* En iyi alt kategori modeli **kelime+karakter TF-IDF + LinearSVC, başlık + konu girdisi: doğruluk 0,819, macro-F1 0,757** (taban 0,103). Bu model canlı sistemde olasılık kalibrasyonu (`CalibratedClassifierCV`) ile kullanılır ve her tahmine bir güven değeri verir.
* İhale türünde tam metin en iyi sonucu veriyor (macro-F1 0,959), çünkü metindeki "mal alımı / yapım işi" kalıpları türü doğrudan ele veriyor. Alt kategoride ise **tam metin eklemek sonucu kötüleştiriyor** (0,757 → 0,742): ilan metinlerinin büyük kısmı tüm ilanlarda ortak olan yasal kalıp cümlelerden oluşuyor ve ayırt edici sinyali sulandırıyor.
* Karakter n-gramları, Türkçenin eklemeli yapısından kaynaklanan kelime biçimi çeşitliliğini (alım/alımı/alımları) kök bulucu kullanmadan yakaladığı için her girdi seviyesinde en iyi sonucu verdi.

### 3.3 Benzer İhale Eşleştirme

İhale konusu metinlerinin TF-IDF vektörleri arasında kosinüs benzerliği ile her ilan için en benzer 5 ilan (benzerlik ≥ 0,25) bulunur. Aynı yöntem yüklenen bir şartnameye en benzer geçmiş ihaleleri getirmek için de kullanılır (`ihalebot/services/analyzer_cache.py` ile bellek içi önbelleklenir). Bu eşleştirme anomali modülündeki "olası ihale bölme" kuralının da temelidir.

### 3.4 Anomali Tespiti ve Geri Bildirim Döngüsü

Kapsam: 3.356 KİK ilanı (düzeltme ve iptal duyuruları hariç). Her ihale türü için ayrı ayrı:

* **İstatistiksel:** 9 özellik (ilan süresi, metin uzunluğu, belge sayısı, iş deneyimi oranı, yeterlik madde sayısı, numune, marka ifadesi, fiyat dışı unsur, mali yeterlik) standartlaştırılıp **IsolationForest** (300 ağaç, `%5` kontaminasyon) uygulanır.
* **Kural tabanlı:** 7 günden kısa ilan süresi; metinde marka ifadesi (4734/12); **olası ihale bölme** (aynı idarenin, aynı türde, ≥0,8 benzerlikte en az 2 ilanı daha).
* **İnsan-döngüde geri bildirim (v2.0):** `POST /anomaliler/{id}/geri-bildirim` uç noktasıyla uzman kullanıcılar işaretli ihaleleri `normal / supheli / dogrulandi` olarak etiketleyebilmekte, böylece ileride denetimli anomali modeli eğitmek için referans veri birikmektedir.

Sonuç: **192 ilan (%5,7)** anomali olarak işaretlendi; 17'si olası ihale bölme örüntüsü taşıyor.

### 3.5 Katılım Zorluğu / Risk Skoru

Firma bakış açısıyla 0–100 arası açıklanabilir bir skor: kısa teklif hazırlama süresi (<10 gün +20, <15 gün +10), iş deneyimi oranı (≥%80 +25, ≥%50 +15), numune (+10), ek belge sayısı (belge başına +5, en fazla +20), mali yeterlik (+10), fiyat dışı unsur (+10), marka ifadesi (+5), anomali (+15). Dağılım: **Düşük 3.363 · Orta 609 · Yüksek 61.**

### 3.6 Gerçek EKAP Piyasa İstihbaratı (İhaleGlobal API) ve Fiyat/Kırım Prototipi

`ilan.gov.tr` üzerindeki aktif KİK ilanlarında yaklaşık maliyet ve sonuç sözleşme bedeli yayımlanmamaktadır. Bu kısıt iki katmanlı **hibrit mimari** ile aşılmıştır:

1. **Canlı Gerçek EKAP Piyasa Verisi (`ihalebot/collector/ihaleglobal_api.py`):** **İhaleGlobal Araştırma Enstitüsü Açık Veri API** (`https://ihaleglobal.com/rest/v1/`, PostgREST, **CC BY 4.0**) sisteme 2. canlı veri kaynağı olarak bağlanmıştır. 2019–2026 dönemine ait yıllık 140.000–160.000+ gerçek EKAP ihalesinden üretilen **ortalama tenzilat (kırım) oranları** (`2024: %15,0`, `2025: %17,3`, `2026: %24,7`), **tek teklif (rekabet) oranları**, doğrudan temin hacimleri, il×sektör harcama ve yerli firma payları ile il bazlı Top-10 alıcı kurum/yüklenici verileri önbellekli (çevrimdışı disk yedeğiyle) olarak hem Modern Web UI'a (`/piyasa/*`), hem ihale detay çekmecesine (`?piyasa=true`) hem de Streamlit paneline entegre edilmiştir.
2. **Tekil Sözleşme Bedeli Tahmini Prototipi (`ihalebot/analysis/price.py`):** Kullanıcının kendi gerçek EKAP sonuç CSV dosyasını yükleyebilmesi için 120 kayıtlık şema-uyumlu örnek veri seti (`data/ornek/ekap_sonuc_ornek.csv`) ile 5 katlı CV regresyon boru hattı doğrulanmıştır.

| Model (5 Katlı CV, 120 Kayıt) | MAE (puan) | RMSE (puan) | R² |
|---|---|---|---|
| Taban (Ortalama) | 5,28 | 6,60 | -0,008 |
| **Ridge Regresyon** | **2,20** | **2,66** | **0,836** |
| Random Forest | 2,88 | 3,41 | 0,731 |

![Gerçek EKAP 2019–2026 Tenzilat ve Rekabet Trendi](../reports/ekap_gercek_trend.png)

*Kaynak: İhaleGlobal Açık Veri API (CC BY 4.0) — 2024→2026 döneminde tek teklif oranı `%36,4`'ten `%15,0`'e gerilerken rekabet artışı ortalama tenzilatı `%15,0`'ten `%24,7`'ye taşımıştır.*

![Fiyat ve kırım oranı analizi prototipi](../reports/fiyat_kirim_prototip.png)

### 3.7 Şirket Profili & Otomatik İhale Uygunluk Motoru (v2.0)

v2.0 ile sistem genel bir analiz aracından **çok kullanıcılı şirket karar destek platformuna** dönüştürülmüştür (`ihalebot/services/matcher.py`, `ihalebot/auth.py`):

* **Profil Eşleştirme (`EligibilityMatcher`):** Şirketin sahip olduğu sertifikalar (ISO 9001/27001/14001/45001, TSE, CE, yetki belgesi vb.), maksimum iş deneyimi kapasitesi, yerli istekli/numune/mali yeterlik durumu, hedef il/tür/kategori ve anahtar kelimeleri ilanın NLP gereksinimleriyle otomatik karşılaştırılır.
* **Açıklanabilir Karar Çıktısı:** Her ihale için **0–100 Uygunluk Skoru**, **Karar (`Uygun` / `Koşullu Uygun` / `Uygun Değil`)**, karşılanan şartlar, **eksik belgeler** ve katılım engelleri üretilir. Aynı motor yüklenen PDF/DOCX şartnamelere de anında uygulanır.
* **Teklif Takip CRM (Kanban):** Şirketler ilgilendikleri ihaleleri `İnceleniyor → Hazırlanıyor → Teklif Verildi → Kazanıldı / Kaybedildi / Vazgeçildi` aşamalarında notlarıyla takip edebilir.
* **Güvenlik:** PBKDF2-SHA256 (260.000 tur) parola hashleme, HMAC-SHA256 imzalı Bearer token, çıkışta token iptali (`POST /auth/cikis`), giriş kaba kuvvet hız sınırlaması ve Telegram `chat_id` eşleştirme koruması.

## 4. Sistem Mimarisi (v2.0)

| Katman | Teknoloji |
|---|---|
| Toplama | `requests` (JSON API), Playwright (yedek), `APScheduler` (periyodik), artımlı çekim |
| Doküman & OCR | `pdfplumber` / `pypdf`, `python-docx`, opsiyonel Tesseract OCR (`tur+eng`) |
| Depolama | SQLite WAL (`ihaleler`, `analizler`, `sirketler`, `sirket_takip`, `sirket_kurallar`, `anomali_geribildirim`, `bildirimler`, `calisma_log`) |
| Analiz | `scikit-learn` (TF-IDF, LinearSVC, LogisticRegression, ComplementNB, IsolationForest, Ridge, RandomForest) + `EligibilityMatcher` |
| Backend & Güvenlik | FastAPI (REST + Swagger), PBKDF2-SHA256 + HMAC-SHA256 Bearer token, hız sınırlama, token iptali |
| Kullanıcı Arayüzleri | **Özel Modern Web Arayüzü** (`web/`: Gece/Gündüz modu, Şirketime Uygun, Kanban, Detay Çekmecesi) + **Streamlit Analiz Paneli** (7 sekme + tek tıkla veri çekim) |
| Bildirim & Bot | Çok kiracılı Telegram/SMTP bildirimleri + İnteraktif Telegram Botu (`/start`, `/help`, `/istatistik`, `/ara`, `/uygun`) |
| DevOps & Test | `Dockerfile` (Tesseract dahil), `docker-compose.yml` (4 servis: `api`, `dashboard`, `scheduler`, `bot`), GitHub Actions CI (`pytest 19/19`) |

## 5. Kısıtlar

* **Fiyat tahmini gerçek EKAP sonuç verisine bağlıdır.** `ilan.gov.tr` KİK ilanlarında yaklaşık maliyet ve sonuç bedeli yayımlanmıyor; muhammen bedel yalnızca 2886 DİK ilanlarında çıkarılabiliyor (`%79,9`).
* **Şartname dosyaları** EKAP oturumu arkasında olduğundan kullanıcı tarafından yüklenir (taranmış PDF'ler için Tesseract OCR desteklenir).
* **Zaman serisi kısa.** Site yalnızca yayındaki ilanları sunduğu için ilk çekim ~4 haftalık; zamanlayıcı çalıştıkça geçmiş birikir.
* **Anomali etiketi eksikliği:** Resmi "usulsüz ihale" seti olmadığından anomali skoru denetimsiz önceliklendirme sinyalidir; v2.0'da eklenen geri bildirim mekanizmasıyla zamanla etiketli veri toplanabilmektedir.

## 6. Sonuç ve Gelecek Çalışmalar

Bu projede kamu ihale takibi, şartname analizi ve şirket-ihale uygunluk değerlendirmesi için uçtan uca çalışan, test edilmiş ve konteynerize edilmiş bir dijital dönüşüm platformu ortaya konulmuştur.

1. EKAP sonuç ilanlarının otomatik bağlanmasıyla gerçek sözleşme bedeli ve rekabet tahmini.
2. Gereksinim çıkarımında kural tabanlı yöntemin Türkçe BERT NER (BERTurk) ile hibrit karşılaştırması.
3. Çok kullanıcılı üretim ölçeğinde SQLite'tan PostgreSQL + Redis kuyruk mimarisine geçiş.
4. Toplanan anomali geri bildirimleri ve şirket takip geçmişiyle denetimli anomali ve kişiselleştirilmiş öneri modelleri.

## 7. Kaynakça

1. 4734 Sayılı Kamu İhale Kanunu ve İhale Uygulama Yönetmelikleri, Mevzuat Bilgi Sistemi.
2. 2886 Sayılı Devlet İhale Kanunu, Mevzuat Bilgi Sistemi.
3. Basın İlan Kurumu Resmi İlan Portalı (`ilan.gov.tr`) — Kamuya açık ihale duyuruları.
4. Pedregosa, F. et al. (2011). *Scikit-learn: Machine Learning in Python*, JMLR, 12, 2825–2830.
5. Liu, F. T., Ting, K. M., & Zhou, Z. H. (2008). *Isolation Forest*, IEEE ICDM.
