"""İhale Bot paneli (Streamlit).

Çalıştırma:  streamlit run dashboard/app.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ihalebot import config, db  # noqa: E402
from ihalebot.analysis.requirements import summary_lines  # noqa: E402

st.set_page_config(page_title="İhale Bot", page_icon="📑", layout="wide")

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
TUR_RENK = {"Mal Alımı": SERIES[0], "Kiralama ve Hizmet Alımı": SERIES[1], "Yapım İşi": SERIES[2],
            "Satış": SERIES[3], "Kiraya Verme": SERIES[4], "Belirtilmemiş": "#9c9c9c"}
RISK_RENK = {"Düşük": "#008a17", "Orta": "#f2a600", "Yüksek": "#ec4647"}


def fig_style(fig, h=340):
    fig.update_layout(height=h, margin=dict(l=10, r=10, t=40, b=10), legend_title_text="",
                      plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)", font=dict(size=12))
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="rgba(128,128,128,0.15)")
    return fig


def fmt_tl(val: float) -> str:
    return f"{val:,.0f} TL".replace(",", ".")


@st.cache_data(ttl=300)
def load_frame() -> pd.DataFrame:
    with db.connect() as conn:
        df = pd.read_sql_query(
            """SELECT i.id, i.ilan_no, i.ikn, i.baslik, i.kurum, i.il, i.ilce, i.yayin_tarihi, i.ihale_tarihi,
                      COALESCE(i.ihale_turu, 'Belirtilmemiş') AS ihale_turu, i.ihale_usulu, i.kategori,
                      i.alt_kategori, i.url, a.tahmini_kategori, a.kategori_guven, a.risk_skoru, a.risk_seviye,
                      a.anomali_mi, a.anomali_skoru
               FROM ihaleler i LEFT JOIN analizler a ON a.ihale_id = i.id""", conn)
    df["yayin_tarihi"] = pd.to_datetime(df["yayin_tarihi"], errors="coerce")
    df["ihale_tarihi_dt"] = pd.to_datetime(df["ihale_tarihi"], errors="coerce")
    df["kalan_gun"] = (df["ihale_tarihi_dt"] - pd.Timestamp.now()).dt.days
    return df


def last_run_info() -> dict | None:
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM calisma_log ORDER BY id DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def detail(iid: str) -> dict | None:
    with db.connect() as conn:
        return db.get_ihale(conn, iid)


df = load_frame()
if df.empty:
    st.title("📑 İhale Bot")
    st.info("Veri tabanı henüz boş. Aşağıdan tek tıkla hazır veri setini yükleyebilir veya canlı veri çekebilirsiniz.")
    e1, e2 = st.columns(2)
    sample_gz = config.DATA_DIR / "ornek" / "ihaleler_2026-12-04.json.gz"
    if sample_gz.exists() and e1.button("📦 Hazır Veri Setini Yükle & Analiz Et (4.033 ilan)", type="primary"):
        from ihalebot.analysis import run_analysis
        from ihalebot.collector import import_export
        with st.spinner("Hazır veri seti içe aktarılıyor ve analiz ediliyor…"):
            imp = import_export(sample_gz)
            an = run_analysis(retrain=True)
        load_frame.clear()
        st.success(f"{imp['kayit']} ilan içe aktarıldı, {an.get('analiz_edilen', 0)} ilan analiz edildi.")
        st.rerun()
    if e2.button("🔄 ilan.gov.tr'den Canlı İhale Çek (5 sayfa)"):
        from ihalebot.__main__ import run_once
        with st.spinner("ilan.gov.tr'den güncel ihaleler çekiliyor ve analiz ediliyor…"):
            res = run_once(pages=5, mode="requests")
        load_frame.clear()
        st.session_state["son_gorev"] = res
        st.rerun()
    st.stop()

# ------------------------------------------------------------------ filtreler (kenar çubuğu)
st.sidebar.title("📑 İhale Bot")
st.sidebar.caption(f"{len(df):,} ihale · son yayın {df['yayin_tarihi'].max():%d.%m.%Y}".replace(",", "."))
q = st.sidebar.text_input("Ara (başlık, kurum, İKN)")
turler = st.sidebar.multiselect("İhale türü", sorted(df["ihale_turu"].unique()))
iller = st.sidebar.multiselect("İl", sorted(df["il"].dropna().unique()))
kategoriler = st.sidebar.multiselect("Kategori", sorted(df["alt_kategori"].dropna().unique()))
dmin, dmax = df["yayin_tarihi"].min().date(), df["yayin_tarihi"].max().date()
tarih = st.sidebar.date_input("Yayın tarihi", (dmin, dmax), min_value=dmin, max_value=dmax)
risk = st.sidebar.slider("Katılım zorluğu (risk) aralığı", 0, 100, (0, 100))
aktif = st.sidebar.checkbox("Sadece tarihi geçmemiş ihaleler", value=True)
anomali = st.sidebar.checkbox("Sadece anomali işaretliler")

# ------------------------------------------------------------------ tek tıkla canlı güncelleme
st.sidebar.divider()
st.sidebar.subheader("⚙️ Canlı Veri Güncelleme")
son_log = last_run_info()
if son_log:
    st.sidebar.caption(
        f"Son işlem: `{son_log.get('is_adi')}` · {son_log.get('bitis')} "
        f"(yeni: {son_log.get('yeni', 0)}, güncellenen: {son_log.get('guncellenen', 0)})"
    )
cek_sayfa = st.sidebar.number_input("Taranacak sayfa (×20 ilan)", min_value=1, max_value=30, value=5, step=1)
if st.sidebar.button("🔄 Yeni İhaleleri Çek & Analiz Et", type="primary", width="stretch"):
    from ihalebot.__main__ import run_once
    with st.spinner(f"ilan.gov.tr'den en fazla {cek_sayfa} sayfa artımlı çekiliyor ve analiz ediliyor…"):
        try:
            st.session_state["son_gorev"] = run_once(pages=int(cek_sayfa), mode="requests")
            st.session_state.pop("son_gorev_hata", None)
            load_frame.clear()
            st.rerun()
        except Exception as e:  # noqa: BLE001
            st.session_state["son_gorev_hata"] = str(e)

if st.session_state.get("son_gorev_hata"):
    st.sidebar.error(f"Güncelleme hatası: {st.session_state['son_gorev_hata']}")
elif st.session_state.get("son_gorev"):
    sg = st.session_state["son_gorev"]
    t_info = sg.get("toplama") or {}
    a_info = sg.get("analiz") or {}
    b_info = sg.get("bildirim") or {}
    st.sidebar.success(
        f"Tamamlandı — Yeni ilan: **{t_info.get('yeni', 0)}**, "
        f"Analiz: **{a_info.get('analiz_edilen', a_info.get('atlandi', '-'))}**, "
        f"Bildirim: **{b_info.get('gonderilen', 0)}**"
    )

f = df.copy()
if q:
    m = f["baslik"].str.contains(q, case=False, na=False) | f["kurum"].str.contains(q, case=False, na=False) \
        | f["ikn"].fillna("").str.contains(q, case=False)
    f = f[m]
if turler:
    f = f[f["ihale_turu"].isin(turler)]
if iller:
    f = f[f["il"].isin(iller)]
if kategoriler:
    f = f[f["alt_kategori"].isin(kategoriler)]
if isinstance(tarih, tuple) and len(tarih) == 2:
    f = f[(f["yayin_tarihi"].dt.date >= tarih[0]) & (f["yayin_tarihi"].dt.date <= tarih[1])]
f = f[f["risk_skoru"].fillna(0).between(*risk)]
if aktif:
    f = f[f["kalan_gun"].fillna(0) >= 0]
if anomali:
    f = f[f["anomali_mi"] == 1]

tab_genel, tab_liste, tab_analiz, tab_model, tab_sartname, tab_fiyat, tab_bildirim = st.tabs([
    "📊 Genel bakış",
    "📋 İhaleler",
    "⚠️ Risk & anomali",
    "🧪 Model performansı",
    "📄 Şartname analizi",
    "💰 Fiyat & kırım (Prototip)",
    "🔔 Bildirimler",
])

# ------------------------------------------------------------------ genel bakış
with tab_genel:
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Filtrelenen ihale", f"{len(f):,}".replace(",", "."))
    c2.metric("Kurum", f"{f['kurum'].nunique():,}".replace(",", "."))
    c3.metric("İl", f["il"].nunique())
    c4.metric("Ortalama zorluk", f"{f['risk_skoru'].mean():.0f}/100" if len(f) else "-")
    c5.metric("Anomali", int(f["anomali_mi"].fillna(0).sum()))

    gun = f.groupby([f["yayin_tarihi"].dt.date, "ihale_turu"]).size().reset_index(name="ilan")
    gun.columns = ["gün", "tür", "ilan"]
    fig = px.line(gun, x="gün", y="ilan", color="tür", color_discrete_map=TUR_RENK, markers=True,
                  title="Günlük yayımlanan ihale sayısı")
    fig.update_traces(line_width=2)
    st.plotly_chart(fig_style(fig), width="stretch")

    a, b = st.columns(2)
    il_say = f["il"].value_counts().head(20).sort_values().reset_index()
    il_say.columns = ["il", "ilan"]
    fig = px.bar(il_say, x="ilan", y="il", orientation="h", title="İl bazlı ihale yoğunluğu (ilk 20)",
                 color_discrete_sequence=[SERIES[0]])
    a.plotly_chart(fig_style(fig, 520), width="stretch")
    kat = f["alt_kategori"].value_counts().head(15).sort_values().reset_index()
    kat.columns = ["kategori", "ilan"]
    fig = px.bar(kat, x="ilan", y="kategori", orientation="h", title="Sektör / kategori dağılımı (ilk 15)",
                 color_discrete_sequence=[SERIES[0]])
    b.plotly_chart(fig_style(fig, 520), width="stretch")

    a, b = st.columns(2)
    tur = f["ihale_turu"].value_counts().reset_index()
    tur.columns = ["tür", "ilan"]
    fig = px.bar(tur, x="tür", y="ilan", color="tür", color_discrete_map=TUR_RENK, title="İhale türleri", text="ilan")
    fig.update_layout(showlegend=False)
    a.plotly_chart(fig_style(fig), width="stretch")
    kurum = f["kurum"].value_counts().head(12).sort_values().reset_index()
    kurum.columns = ["kurum", "ilan"]
    fig = px.bar(kurum, x="ilan", y="kurum", orientation="h", title="En çok ihaleye çıkan kurumlar",
                 color_discrete_sequence=[SERIES[0]])
    b.plotly_chart(fig_style(fig), width="stretch")

# ------------------------------------------------------------------ liste + detay
with tab_liste:
    show = f.sort_values("yayin_tarihi", ascending=False)[
        ["id", "baslik", "kurum", "il", "ihale_turu", "alt_kategori", "yayin_tarihi", "ihale_tarihi", "kalan_gun",
         "risk_skoru", "risk_seviye", "anomali_mi", "url"]]
    st.caption(f"{len(show)} kayıt. Bir satır seçerek ayrıntıları görün.")
    ev = st.dataframe(
        show, width="stretch", hide_index=True, height=420, on_select="rerun", selection_mode="single-row",
        column_config={
            "id": None,
            "baslik": st.column_config.TextColumn("Başlık", width="large"),
            "kurum": "Kurum", "il": "İl", "ihale_turu": "Tür", "alt_kategori": "Kategori",
            "yayin_tarihi": st.column_config.DateColumn("Yayın", format="DD.MM.YYYY"),
            "ihale_tarihi": "İhale tarihi", "kalan_gun": "Kalan gün",
            "risk_skoru": st.column_config.ProgressColumn("Zorluk", min_value=0, max_value=100, format="%d"),
            "risk_seviye": "Seviye",
            "anomali_mi": st.column_config.CheckboxColumn("Anomali"),
            "url": st.column_config.LinkColumn("İlan", display_text="aç"),
        })
    st.download_button("CSV indir", show.drop(columns=["id"]).to_csv(index=False).encode("utf-8-sig"),
                       "ihaleler.csv", "text/csv")
    sel = ev.selection.rows if ev and hasattr(ev, "selection") else []
    if sel:
        d = detail(show.iloc[sel[0]]["id"])
        st.divider()
        st.subheader(d["baslik"])
        st.markdown(f"**{d['kurum']}** · {d.get('il') or ''} {('/ ' + d['ilce']) if d.get('ilce') else ''} · "
                    f"İKN: `{d.get('ikn') or '-'}` · [ilan.gov.tr'de aç]({d['url']})")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("İhale tarihi", d.get("ihale_tarihi") or "-")
        c2.metric("Usul", (d.get("ihale_usulu") or "-")[:28])
        c3.metric("Katılım zorluğu", f"{(d.get('risk_skoru') or 0):.0f}/100", d.get("risk_seviye"),
                  delta_color="off")
        c4.metric("Model kategorisi", (d.get("tahmini_kategori") or "-")[:28],
                  f"güven %{(d.get('kategori_guven') or 0) * 100:.0f}", delta_color="off")
        l, r = st.columns([3, 2])
        with l:
            st.markdown("**İhale konusu**")
            st.write(d.get("konu") or "-")
            st.markdown("**Çıkarılan gereksinimler**")
            for s in summary_lines(d.get("gereksinimler") or {}) or ["Belirgin bir yeterlik şartı bulunamadı."]:
                st.markdown(f"- {s}")
            if d.get("risk_nedenleri"):
                st.markdown("**Zorluk gerekçeleri**")
                for s in d["risk_nedenleri"]:
                    st.markdown(f"- {s}")
            if d.get("anomali_nedenleri"):
                st.warning("**Anomali nedenleri**\n\n" + "\n".join(f"- {s}" for s in d["anomali_nedenleri"]))
        with r:
            st.markdown("**Benzer ihaleler**")
            for b in d.get("benzerler") or []:
                st.markdown(f"- {b.get('baslik', b['id'])} — *{b.get('kurum', '')}* ({b.get('il', '')}) · benzerlik {b['skor']:.2f}")
        with st.expander("İlan metni"):
            st.text(d.get("metin") or "")

# ------------------------------------------------------------------ risk & anomali
with tab_analiz:
    a, b = st.columns(2)
    rs = f["risk_seviye"].value_counts().reindex(["Düşük", "Orta", "Yüksek"]).fillna(0).reset_index()
    rs.columns = ["seviye", "ilan"]
    fig = px.bar(rs, x="seviye", y="ilan", color="seviye", color_discrete_map=RISK_RENK, text="ilan",
                 title="Katılım zorluğu seviyeleri")
    fig.update_layout(showlegend=False)
    a.plotly_chart(fig_style(fig), width="stretch")
    fig = px.histogram(f, x="risk_skoru", nbins=20, color_discrete_sequence=[SERIES[0]],
                       title="Zorluk skoru dağılımı")
    fig.update_traces(marker_line_width=2, marker_line_color="white")
    b.plotly_chart(fig_style(fig), width="stretch")

    tr = f.groupby("ihale_turu")["risk_skoru"].mean().sort_values().reset_index()
    tr.columns = ["tür", "ortalama zorluk"]
    fig = px.bar(tr, x="ortalama zorluk", y="tür", orientation="h", color_discrete_sequence=[SERIES[0]],
                 title="Türe göre ortalama katılım zorluğu")
    st.plotly_chart(fig_style(fig, 280), width="stretch")

    st.subheader("Anomali işaretli ihaleler")
    with db.connect() as conn:
        an = pd.read_sql_query(
            """SELECT i.id, i.baslik, i.kurum, i.il, i.ihale_turu, a.anomali_skoru, a.anomali_nedenleri, i.url
               FROM analizler a JOIN ihaleler i ON i.id = a.ihale_id WHERE a.anomali_mi = 1
               ORDER BY a.anomali_skoru DESC""", conn)
    an = an[an["id"].isin(f["id"])]
    an["anomali_nedenleri"] = an["anomali_nedenleri"].map(lambda s: " · ".join(json.loads(s or "[]")))
    st.dataframe(an.drop(columns=["id"]), width="stretch", hide_index=True,
                 column_config={"url": st.column_config.LinkColumn("İlan", display_text="aç"),
                                "anomali_skoru": st.column_config.NumberColumn("Skor", format="%.2f"),
                                "anomali_nedenleri": st.column_config.TextColumn("Nedenler", width="large")})

# ------------------------------------------------------------------ model performansı
with tab_model:
    p = config.REPORT_DIR / "metrics.json"
    if not p.exists():
        st.info("Model metrikleri yok. `python -m ihalebot experiment` komutunu çalıştırın.")
    else:
        m = json.loads(p.read_text(encoding="utf-8"))
        best = m["en_iyi"]
        GIRDI = {"baslik": "Yalnız başlık", "konu": "Başlık + konu", "tam": "Başlık + konu + tam metin"}
        st.markdown(f"**En iyi model (alt kategori):** {best['model']} · girdi: {GIRDI.get(best['girdi'], best['girdi'])} "
                    f"· {best['sinif']} sınıf, {best['ornek']} örnek")
        c1, c2, c3 = st.columns(3)
        c1.metric("Macro F1", f"{best['macro_f1']:.3f}")
        c2.metric("Doğruluk", f"{best['accuracy']:.3f}")
        c3.metric("Çoğunluk sınıfı tabanı", f"{m['veri']['alt_kategori']['cogunluk_taban_accuracy']:.3f}",
                  help="Her ilana en sık görülen kategoriyi atayan basit tahminin doğruluğu")
        res = pd.DataFrame(m["deneyler"])
        res["girdi"] = res["girdi"].map(lambda g: GIRDI.get(g, g))
        for hedef, ad in (("alt_kategori", "Alt kategori"), ("ihale_turu", "İhale türü")):
            sub = res[res["hedef"] == hedef]
            fig = px.bar(sub, x="macro_f1", y="model", color="girdi", barmode="group", orientation="h",
                         color_discrete_sequence=SERIES, title=f"{ad} sınıflandırma — Macro F1 (5 katlı CV)",
                         hover_data=["accuracy", "weighted_f1", "ornek", "sinif"],
                         labels={"macro_f1": "Macro F1", "model": "", "girdi": "Girdi", "accuracy": "Doğruluk",
                                 "weighted_f1": "Ağırlıklı F1", "ornek": "Örnek", "sinif": "Sınıf"})
            st.plotly_chart(fig_style(fig, 380), width="stretch")
        st.markdown("**Sınıf bazlı sonuçlar (en iyi model)**")
        st.dataframe(pd.DataFrame(m["ayrinti"]["sinif_bazli"]).sort_values("f1"), hide_index=True,
                     width="stretch")
        st.markdown("**En çok karıştırılan kategori çiftleri**")
        st.dataframe(pd.DataFrame(m["ayrinti"]["en_cok_karisan"]), hide_index=True, width="stretch")
        with st.expander("Tüm deney tablosu"):
            st.dataframe(res, hide_index=True, width="stretch")

        dog = (m.get("gereksinim") or {}).get("dogrulama_100")
        if dog:
            st.divider()
            st.subheader(f"Gereksinim çıkarımı doğrulaması ({dog['ilan_sayisi']} elle etiketlenmiş ilan)")
            d1, d2, d3, d4 = st.columns(4)
            v1_f1 = dog.get("v1_macro_f1")
            d1.metric("Macro F1 (v2)", f"{dog['macro_f1']:.3f}",
                      f"+{dog['macro_f1'] - v1_f1:.3f} (v1: {v1_f1:.3f})" if v1_f1 else None)
            d2.metric("Micro F1", f"{dog['micro_f1']:.3f}")
            d3.metric("Macro Precision", f"{dog['macro_precision']:.3f}")
            d4.metric("Macro Recall", f"{dog['macro_recall']:.3f}")
            df_dog = pd.DataFrame(dog["alan_bazli"])
            if dog.get("v1_f1"):
                v1_map = dog["v1_f1"]
                comp = pd.concat([
                    pd.DataFrame({"Alan": df_dog["ad"], "F1": df_dog["alan"].map(v1_map), "Sürüm": "İlk kural seti (v1)"}),
                    pd.DataFrame({"Alan": df_dog["ad"], "F1": df_dog["f1"], "Sürüm": "İyileştirilmiş kural seti (v2)"}),
                ])
                fig_d = px.bar(comp, x="F1", y="Alan", color="Sürüm", barmode="group", orientation="h",
                               color_discrete_sequence=["#b8c4d0", SERIES[0]],
                               title="Alan bazlı F1 karşılaştırması (100 ilan doğrulama seti)")
                st.plotly_chart(fig_style(fig_d, 420), width="stretch")
            st.dataframe(
                df_dog[["ad", "destek", "tp", "fp", "fn", "precision", "recall", "f1", "accuracy"]],
                hide_index=True, width="stretch",
                column_config={"ad": "Alan", "destek": "Pozitif örnek", "precision": "Precision",
                               "recall": "Recall", "f1": "F1", "accuracy": "Doğruluk"},
            )

# ------------------------------------------------------------------ şartname analizi
with tab_sartname:
    from ihalebot.collector.documents import extract_text_with_info, ocr_available

    st.markdown("Bir **şartname veya ilan dosyası** (PDF, DOCX, TXT) yükleyin ya da metni yapıştırın; "
                "kritik gereksinimler, tahmini kategori ve geçmişteki benzer ihaleler çıkarılır.")
    ocr_info = ocr_available()
    st.caption(f"OCR durumu: {'✅' if ocr_info['hazir'] else 'ℹ️'} {ocr_info['mesaj']}")
    s_col1, s_col2 = st.columns([3, 1])
    up = s_col1.file_uploader("Dosya", type=["pdf", "docx", "txt", "html"])
    use_ocr = s_col2.checkbox("Taranmış PDF için OCR dene", value=True,
                              help="Metin katmanı olmayan (görüntü) PDF'lerde Tesseract OCR çalıştırır.")

    demo_sartname = config.DATA_DIR / "ornek" / "ornek_sartname_demo.txt"
    if demo_sartname.exists() and st.button("📎 Canlı Demo İçin Örnek Şartnameyi Doldur"):
        st.session_state["sartname_txt"] = demo_sartname.read_text(encoding="utf-8")

    txt = st.text_area("veya metni yapıştırın", height=160, key="sartname_txt")
    if st.button("Analiz et", type="primary") and (up or txt.strip()):
        from ihalebot.analysis import analyze_text
        if up:
            info = extract_text_with_info(up.read(), up.name, use_ocr=use_ocr)
            text = info["metin"]
        else:
            info = {"metin": txt, "yontem": "text", "ocr_kullanildi": False, "uyari": None}
            text = txt
        if not text.strip():
            st.error(f"Metin çıkarılamadı. {info.get('uyari') or 'Taranmış PDF olabilir.'}")
        else:
            st.caption(f"Metin çıkarma yöntemi: `{info['yontem']}` · uzunluk: {len(text):,} karakter".replace(",", "."))
            res = analyze_text(text)
            if res.get("tahmini_kategori"):
                st.metric("Tahmini kategori", res["tahmini_kategori"], f"güven %{res['kategori_guven'] * 100:.0f}",
                          delta_color="off")
            st.markdown("**Kritik gereksinimler**")
            for s in res["ozet"] or ["Belirgin bir şart bulunamadı."]:
                st.markdown(f"- {s}")
            if res.get("benzer_ihaleler"):
                st.markdown("**Benzer ihaleler**")
                st.dataframe(pd.DataFrame(res["benzer_ihaleler"]), hide_index=True, width="stretch")
            with st.expander("Ham çıktı (JSON)"):
                st.json(res["gereksinimler"])

# ------------------------------------------------------------------ fiyat & kırım (prototip)
with tab_fiyat:
    from ihalebot.analysis.price import (
        DEFAULT_RESULTS_CSV,
        PriceModel,
        evaluate_price_models,
        load_results_csv,
        summarize_results,
    )

    st.info(
        "**Prototip notu:** `ilan.gov.tr` aktif ilanlarında yaklaşık maliyet ve sonuç bedeli yayımlanmadığından "
        "bu modül EKAP sonuç ilanı şemasına uygun örnek veri setiyle (`data/ornek/ekap_sonuc_ornek.csv`) çalışır. "
        "Kendi EKAP sonuç CSV dosyanızı aşağıdan yükleyerek aynı analiz ve tahmini gerçek verinizde çalıştırabilirsiniz."
    )
    csv_up = st.file_uploader("Özel EKAP sonuç CSV yükle (opsiyonel)", type=["csv"],
                              help="Zorunlu sütunlar: ihale_turu, yaklasik_maliyet, sozlesme_bedeli. "
                                   "Opsiyonel: alt_kategori, il, teklif_sayisi, kurum, sonuc_tarihi")
    try:
        df_fiyat = load_results_csv(csv_up.read() if csv_up else DEFAULT_RESULTS_CSV)
    except Exception as e:  # noqa: BLE001
        st.error(f"EKAP sonuç verisi yüklenemedi: {e}")
        df_fiyat = None

    if df_fiyat is not None:
        ozet = summarize_results(df_fiyat)
        ev_fiyat = evaluate_price_models(df_fiyat)
        en_iyi = ev_fiyat["en_iyi"]

        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("Sonuç kaydı", ozet["kayit_sayisi"])
        k2.metric("Ortalama kırım", f"%{ozet['ortalama_kirim_orani']:.1f}",
                  f"medyan %{ozet['medyan_kirim_orani']:.1f}", delta_color="off")
        k3.metric("Ort. teklif sayısı", f"{ozet['ortalama_teklif_sayisi']:.1f}")
        k4.metric("Toplam tasarruf", fmt_tl(ozet["toplam_tasarruf"]))
        k5.metric(f"Model ({en_iyi['model']})", f"MAE {en_iyi['mae']:.2f} puan",
                  f"R² {en_iyi['r2']:.2f}", delta_color="off")

        g1, g2 = st.columns(2)
        fig_box = px.box(
            df_fiyat, x="ihale_turu", y="kirim_orani", color="ihale_turu", color_discrete_map=TUR_RENK,
            points="all", title="İhale türüne göre kırım oranı (%) dağılımı",
            labels={"ihale_turu": "İhale türü", "kirim_orani": "Kırım oranı (%)"},
        )
        fig_box.update_layout(showlegend=False)
        g1.plotly_chart(fig_style(fig_box, 360), width="stretch")

        corr_txt = f" (r = {ozet['teklif_kirim_korelasyon']:.2f})" if ozet["teklif_kirim_korelasyon"] is not None else ""
        fig_sc = px.scatter(
            df_fiyat, x="teklif_sayisi", y="kirim_orani", color="ihale_turu", color_discrete_map=TUR_RENK,
            size="yaklasik_maliyet", hover_data=[c for c in ("ikn", "alt_kategori", "il") if c in df_fiyat.columns],
            title=f"Rekabet (teklif sayısı) vs kırım oranı{corr_txt}",
            labels={"teklif_sayisi": "Teklif sayısı", "kirim_orani": "Kırım oranı (%)"},
        )
        g2.plotly_chart(fig_style(fig_sc, 360), width="stretch")

        m1, m2 = st.columns([3, 2])
        kat_df = pd.DataFrame(ozet["kategori_bazli"]).sort_values("ortalama_kirim")
        fig_kat = px.bar(
            kat_df, x="ortalama_kirim", y="alt_kategori", orientation="h", text="ortalama_kirim",
            color_discrete_sequence=[SERIES[0]], title="Kategori bazlı ortalama kırım oranı (%)",
            labels={"ortalama_kirim": "Ort. kırım (%)", "alt_kategori": ""},
        )
        fig_kat.update_traces(texttemplate="%%%{text:.1f}", textposition="outside")
        m1.plotly_chart(fig_style(fig_kat, 380), width="stretch")

        with m2:
            st.markdown(f"**Regresyon modeli karşılaştırması ({ev_fiyat['folds']} katlı CV)**")
            st.dataframe(
                pd.DataFrame(ev_fiyat["modeller"]), hide_index=True, width="stretch",
                column_config={"model": "Model", "mae": "MAE (puan)", "rmse": "RMSE (puan)", "r2": "R²"},
            )
            st.caption(
                f"Aşırı düşük teklif sinyali (≥%{ozet['asiri_dusuk_esik']:.0f} kırım): "
                f"**{ozet['asiri_dusuk_adet']}** ihale."
            )

        st.divider()
        st.subheader("🎯 İnteraktif Kırım Oranı & Sözleşme Bedeli Tahmini")
        with st.form("fiyat_tahmin_form"):
            p1, p2, p3, p4, p5 = st.columns(5)
            f_tur = p1.selectbox("İhale türü", sorted(df_fiyat["ihale_turu"].unique()))
            f_kat = p2.selectbox("Alt kategori", sorted(df_fiyat["alt_kategori"].unique()))
            f_il = p3.selectbox("İl", sorted(df_fiyat["il"].unique()))
            f_ym = p4.number_input("Yaklaşık maliyet (TL)", min_value=50_000.0, value=2_500_000.0, step=100_000.0)
            f_teklif = p5.slider("Beklenen teklif sayısı", min_value=1, max_value=20, value=6)
            submit_pred = st.form_submit_button("Tahmin Hesapla", type="primary")

        if submit_pred:
            model_f = PriceModel().fit(df_fiyat)
            pred = model_f.predict(f_tur, f_ym, f_kat, f_teklif, f_il)
            r1, r2, r3, r4 = st.columns(4)
            r1.metric("Tahmini kırım oranı", f"%{pred['tahmini_kirim_orani']:.2f}",
                      f"aralık %{pred['guven_araligi_kirim'][0]:.1f}–%{pred['guven_araligi_kirim'][1]:.1f}",
                      delta_color="off")
            r2.metric("Tahmini sözleşme bedeli", fmt_tl(pred["tahmini_sozlesme_bedeli"]))
            r3.metric("Beklenen kamu tasarrufu", fmt_tl(pred["tahmini_tasarruf"]))
            r4.metric("Benzer sonuç ort.", f"%{pred['benzer_ortalama_kirim']:.1f}" if pred["benzer_ortalama_kirim"] is not None else "-",
                      f"{pred['benzer_sonuc_sayisi']} kayıt", delta_color="off")
            if pred["asiri_dusuk_risk"]:
                st.warning("Tahmini kırım oranı %25 eşiğini aşıyor — 4734 m.38 aşırı düşük teklif sorgulaması ihtimali yüksek.")

        with st.expander("Ham EKAP sonuç tablosu"):
            st.dataframe(df_fiyat, hide_index=True, width="stretch")

# ------------------------------------------------------------------ bildirimler & demo
with tab_bildirim:
    from ihalebot.notify import discover_telegram_chat_id, load_rules, notify, save_rules, send_test_notification
    config.reload_env()
    st.markdown("`config/bildirim_kurallari.json` içindeki kriterlere uyan yeni ihaleler için **Telegram** ve **e-posta** "
                "bildirimlerini buradan önizleyebilir ve canlı sunumda test edebilirsiniz.")

    b1, b2, b3 = st.columns(3)
    tok_ok = bool(config.TELEGRAM_BOT_TOKEN)
    cid_ok = bool(config.TELEGRAM_CHAT_ID)
    mail_ok = bool(config.SMTP_HOST and config.MAIL_TO)
    b1.metric("Telegram Bot Token", "Tanımlı ✅" if tok_ok else "Eksik (.env)", delta_color="off")
    b2.metric("Telegram Chat ID", config.TELEGRAM_CHAT_ID if cid_ok else "Eksik (.env)", delta_color="off")
    b3.metric("E-posta (SMTP)", config.MAIL_TO if mail_ok else "Tanımsız", delta_color="off")

    col_btn1, col_btn2, col_btn3 = st.columns(3)
    if col_btn1.button("🔍 Bot & Chat ID Sorgula"):
        try:
            info = discover_telegram_chat_id()
            st.success(f"Bot doğrulandı: @{info.get('bot_kullanici_adi')} ({info.get('bot_adi')})")
            if info["sohbetler"]:
                st.info("Bulunan sohbetler (`.env` içindeki `TELEGRAM_CHAT_ID=` karşısına yazın): "
                        + ", ".join(f"`{c['chat_id']}` ({c['ad']})" for c in info["sohbetler"]))
            else:
                st.warning("Henüz bota mesaj atılmamış. Telegram'da botunuza `/start` yazıp tekrar deneyin.")
        except Exception as e:  # noqa: BLE001
            st.error(str(e))
    if col_btn2.button("📨 Telegram Test Bildirimi Gönder", type="primary"):
        try:
            res_t = send_test_notification("telegram")
            st.success(f"Telegram test mesajı gönderildi (`chat_id={res_t['chat_id']}`): {res_t['baslik']}")
        except Exception as e:  # noqa: BLE001
            st.error(str(e))
    if col_btn3.button("✉️ E-posta Test Bildirimi Gönder"):
        try:
            res_e = send_test_notification("email")
            st.success(f"E-posta gönderildi ({res_e['alici']}): {res_e['baslik']}")
        except Exception as e:  # noqa: BLE001
            st.error(str(e))

    rules = load_rules()
    st.subheader(f"Tanımlı bildirim kuralları ({len(rules)})")
    if rules:
        st.dataframe(pd.DataFrame(rules), hide_index=True, width="stretch")

    r_add, r_del = st.columns(2)
    with r_add.expander("➕ Yeni bildirim kuralı ekle"):
        with st.form("yeni_kural"):
            r_ad = st.text_input("Kural adı", placeholder="Örn: Ankara Yapım İhaleleri")
            r_kw = st.text_input("Anahtar kelimeler (virgülle ayırın)", placeholder="inşaat, onarım, güçlendirme")
            r_iller = st.multiselect("İller (boş = tümü)", sorted(df["il"].dropna().unique()))
            r_turler = st.multiselect("İhale türleri (boş = tümü)", sorted(df["ihale_turu"].unique()))
            r_risk = st.slider("En yüksek katılım zorluğu (max_risk)", 0, 100, 60)
            r_kanallar = st.multiselect("Kanallar", ["telegram", "email"], default=["telegram"])
            if st.form_submit_button("Kuralı kaydet") and r_ad.strip():
                rules.append({
                    "ad": r_ad.strip(),
                    "anahtar_kelimeler": [k.strip() for k in r_kw.split(",") if k.strip()],
                    "iller": r_iller,
                    "turler": r_turler,
                    "kategoriler": [],
                    "max_risk": r_risk,
                    "kanallar": r_kanallar or ["telegram"],
                })
                save_rules(rules)
                st.success(f"'{r_ad.strip()}' kuralı kaydedildi.")
                st.rerun()

    if rules:
        with r_del.expander("🗑️ Bildirim kuralı sil"):
            sil_ad = st.selectbox("Silinecek kural", [r["ad"] for r in rules])
            if st.button("Seçili kuralı sil"):
                yeni_kurallar = [r for r in rules if r["ad"] != sil_ad]
                save_rules(yeni_kurallar)
                st.success(f"'{sil_ad}' kuralı silindi.")
                st.rerun()

    st.subheader("Kurallarla eşleşen aktif ihaleler (önizleme)")
    prev = notify(dry_run=True, limit=10)
    st.caption(f"Toplam **{prev.get('eslesen', 0)}** bekleyen bildirim eşleşmesi bulundu (ilk {len(prev.get('onizleme', []))} tanesi gösteriliyor).")
    for item in prev.get("onizleme", [])[:5]:
        with st.expander(f"[{item['kanal'].upper()}] {item['kural']} — {item.get('baslik', '')}"):
            st.code(item["mesaj"], language="text")

    with db.connect() as conn:
        sent_df = pd.read_sql_query("SELECT * FROM bildirimler ORDER BY gonderim_zamani DESC LIMIT 25", conn)
    if not sent_df.empty:
        st.subheader("Son gönderilen bildirimler")
        st.dataframe(sent_df, hide_index=True, width="stretch")
