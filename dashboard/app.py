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


def detail(iid: str) -> dict | None:
    with db.connect() as conn:
        return db.get_ihale(conn, iid)


df = load_frame()
if df.empty:
    st.title("📑 İhale Bot")
    st.info("Veri tabanı boş. Önce `python -m ihalebot collect` (veya `import`) ve `python -m ihalebot analyze` çalıştırın.")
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

tab_genel, tab_liste, tab_analiz, tab_model, tab_sartname, tab_bildirim = st.tabs(
    ["📊 Genel bakış", "📋 İhaleler", "⚠️ Risk & anomali", "🧪 Model performansı", "📄 Şartname analizi", "🔔 Bildirimler"])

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
    st.markdown("Bir **şartname veya ilan dosyası** (PDF, DOCX, TXT) yükleyin ya da metni yapıştırın; "
                "kritik gereksinimler, tahmini kategori ve geçmişteki benzer ihaleler çıkarılır.")
    up = st.file_uploader("Dosya", type=["pdf", "docx", "txt", "html"])
    txt = st.text_area("veya metni yapıştırın", height=150)
    if st.button("Analiz et", type="primary") and (up or txt.strip()):
        from ihalebot.analysis import analyze_text
        from ihalebot.collector.documents import extract_text
        text = extract_text(up.read(), up.name) if up else txt
        if not text.strip():
            st.error("Metin çıkarılamadı (taranmış PDF olabilir).")
        else:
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

    with st.expander("➕ Yeni bildirim kuralı ekle"):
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
