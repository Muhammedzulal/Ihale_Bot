"""İhale Bot — Şirket Odaklı İhale Uygunluk ve Otomasyon Paneli (Streamlit).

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
from ihalebot.auth import AuthError, auth_service  # noqa: E402
from ihalebot.services.matcher import BELGE_SECENEKLERI, EligibilityMatcher  # noqa: E402

st.set_page_config(page_title="İhale Bot · Şirket İhale Platformu", page_icon="📑", layout="wide")

# ------------------------------------------------------------------ Tema (Gece / Gündüz) & Stil
if "dark_mode" not in st.session_state:
    st.session_state["dark_mode"] = False

DARK = st.sidebar.toggle("🌙 Gece Modu", key="dark_mode", help="Arayüzü gece veya gündüz temasına geçirir")

THEMES = {
    "light": {
        "bg": "#F6F5F0",
        "sidebar": "#EFECE4",
        "surface": "#FFFFFF",
        "surface_alt": "#FAF9F6",
        "border": "#E5E1D8",
        "text": "#1F2426",
        "text_body": "#384145",
        "muted": "#6B7479",
        "accent": "#1F5E5B",
        "accent_hover": "#174947",
        "accent_soft": "#E6F2F1",
        "accent_text": "#164A47",
        "shadow": "0 4px 18px rgba(24, 30, 34, 0.045)",
        "grid": "rgba(31, 36, 38, 0.08)",
        "ok_bg": "#E6F4EA", "ok_fg": "#186A3B",
        "warn_bg": "#FEF3DD", "warn_fg": "#9A5B13",
        "err_bg": "#FDE8E8", "err_fg": "#A61B1B",
    },
    "dark": {
        "bg": "#121518",
        "sidebar": "#171B20",
        "surface": "#1C2128",
        "surface_alt": "#222831",
        "border": "#2B333D",
        "text": "#EDF2F4",
        "text_body": "#CFD8DF",
        "muted": "#8E9BA6",
        "accent": "#4DB8AC",
        "accent_hover": "#3CA398",
        "accent_soft": "rgba(77, 184, 172, 0.14)",
        "accent_text": "#7CE0D5",
        "shadow": "0 6px 22px rgba(0, 0, 0, 0.28)",
        "grid": "rgba(237, 242, 244, 0.09)",
        "ok_bg": "rgba(34, 197, 94, 0.16)", "ok_fg": "#86EFAC",
        "warn_bg": "rgba(245, 158, 11, 0.16)", "warn_fg": "#FCD34D",
        "err_bg": "rgba(239, 68, 68, 0.16)", "err_fg": "#FCA5A5",
    },
}
T = THEMES["dark" if DARK else "light"]

CUSTOM_CSS = f"""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');

    html, body, [class*="css"], .stApp {{
        font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif !important;
    }}
    .stApp {{
        background-color: {T['bg']} !important;
        color: {T['text']} !important;
    }}
    [data-testid="stHeader"] {{
        background: transparent !important;
    }}
    section[data-testid="stSidebar"] {{
        background-color: {T['sidebar']} !important;
        border-right: 1px solid {T['border']} !important;
    }}
    section[data-testid="stSidebar"] * {{
        color: {T['text']} !important;
    }}
    .block-container {{
        padding-top: 1.4rem !important;
        padding-bottom: 2.5rem !important;
        max-width: 1380px !important;
    }}
    h1, h2, h3, h4 {{
        color: {T['text']} !important;
        letter-spacing: -0.02em !important;
        font-weight: 600 !important;
    }}
    p, li, label, .stMarkdown {{
        color: {T['text_body']} !important;
    }}
    [data-testid="stCaptionContainer"], .stCaption {{
        color: {T['muted']} !important;
    }}

    /* Yumuşak Hero Kartı */
    .hero-card {{
        background: {T['surface']};
        border: 1px solid {T['border']};
        border-left: 4px solid {T['accent']};
        border-radius: 18px;
        padding: 1.35rem 1.6rem;
        margin-bottom: 1.25rem;
        box-shadow: {T['shadow']};
    }}
    .hero-pill {{
        display: inline-block;
        background: {T['accent_soft']};
        color: {T['accent_text']};
        font-size: 0.76rem;
        font-weight: 600;
        padding: 0.24rem 0.72rem;
        border-radius: 999px;
        margin-bottom: 0.5rem;
        letter-spacing: 0.01em;
    }}
    .hero-card h2 {{
        margin: 0 0 0.35rem 0 !important;
        font-size: 1.45rem !important;
        color: {T['text']} !important;
    }}
    .hero-card p {{
        margin: 0 !important;
        color: {T['muted']} !important;
        font-size: 0.93rem !important;
        line-height: 1.5;
    }}

    /* Metrik Kartları */
    [data-testid="stMetric"] {{
        background: {T['surface']} !important;
        border: 1px solid {T['border']} !important;
        border-radius: 16px !important;
        padding: 0.95rem 1.15rem !important;
        box-shadow: {T['shadow']} !important;
    }}
    [data-testid="stMetricLabel"] p {{
        color: {T['muted']} !important;
        font-size: 0.82rem !important;
        font-weight: 500 !important;
    }}
    [data-testid="stMetricValue"] {{
        color: {T['text']} !important;
        font-weight: 700 !important;
        font-size: 1.55rem !important;
    }}

    /* Yumuşak Pill Sekmeler */
    .stTabs [data-baseweb="tab-list"] {{
        gap: 0.4rem;
        background: {T['surface']};
        padding: 0.4rem;
        border-radius: 14px;
        border: 1px solid {T['border']};
        box-shadow: {T['shadow']};
        flex-wrap: wrap;
    }}
    .stTabs [data-baseweb="tab"] {{
        border-radius: 10px !important;
        padding: 0.48rem 0.95rem !important;
        font-weight: 500 !important;
        font-size: 0.87rem !important;
        color: {T['muted']} !important;
        border: none !important;
        background: transparent !important;
    }}
    .stTabs [aria-selected="true"] {{
        background: {T['accent_soft']} !important;
        color: {T['accent_text']} !important;
        font-weight: 600 !important;
    }}
    .stTabs [data-baseweb="tab-highlight"] {{
        display: none !important;
    }}

    /* Butonlar, Girdiler ve Kartlar */
    .stButton > button, .stDownloadButton > button, [data-testid="stFormSubmitButton"] > button {{
        border-radius: 12px !important;
        font-weight: 600 !important;
        background-color: {T['surface']} !important;
        color: {T['text']} !important;
        border: 1px solid {T['border']} !important;
        transition: all 0.16s ease !important;
    }}
    .stButton > button p, .stDownloadButton > button p, [data-testid="stFormSubmitButton"] > button p {{
        color: inherit !important;
    }}
    .stButton > button[kind="primary"], [data-testid="stFormSubmitButton"] > button[kind="primary"] {{
        background-color: {T['accent']} !important;
        color: #FFFFFF !important;
        border-color: {T['accent']} !important;
    }}
    .stButton > button[kind="primary"]:hover, [data-testid="stFormSubmitButton"] > button[kind="primary"]:hover {{
        background-color: {T['accent_hover']} !important;
        border-color: {T['accent_hover']} !important;
    }}
    [data-testid="stExpander"] {{
        background: {T['surface']} !important;
        border: 1px solid {T['border']} !important;
        border-radius: 14px !important;
    }}
    [data-testid="stExpander"] summary, [data-testid="stExpander"] summary * {{
        color: {T['text']} !important;
    }}
    [data-testid="stForm"] {{
        background: {T['surface']} !important;
        border: 1px solid {T['border']} !important;
        border-radius: 16px !important;
        padding: 1.1rem 1.25rem !important;
    }}
    input, textarea, [data-baseweb="select"] > div, [data-baseweb="input"] > div {{
        border-radius: 11px !important;
        background-color: {T['surface_alt']} !important;
        color: {T['text']} !important;
        border-color: {T['border']} !important;
    }}
    [data-baseweb="popover"] ul, [data-baseweb="menu"] {{
        background-color: {T['surface']} !important;
        color: {T['text']} !important;
    }}
    [data-baseweb="popover"] li, [data-baseweb="menu"] li {{
        color: {T['text']} !important;
    }}
    [data-testid="stAlert"] {{
        background-color: {T['surface']} !important;
        border: 1px solid {T['border']} !important;
        border-radius: 14px !important;
    }}
    [data-testid="stAlert"] * {{
        color: {T['text']} !important;
    }}

    /* Rozetler */
    .badge {{
        display: inline-block;
        padding: 0.3rem 0.85rem;
        border-radius: 999px;
        font-weight: 600;
        font-size: 0.84rem;
        margin-bottom: 0.5rem;
    }}
    .badge-ok {{ background: {T['ok_bg']}; color: {T['ok_fg']}; }}
    .badge-warn {{ background: {T['warn_bg']}; color: {T['warn_fg']}; }}
    .badge-err {{ background: {T['err_bg']}; color: {T['err_fg']}; }}
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

SERIES = ["#1F5E5B", "#C96B3B", "#3B82A6", "#D49B35", "#8E6C9E", "#2E8B57", "#5B6AD0", "#D15B5B"]
if DARK:
    SERIES = ["#4DB8AC", "#E2955B", "#64B5D6", "#E6B85C", "#B497C9", "#52C788", "#8B98E8", "#EB7A7A"]

TUR_RENK = {
    "Mal Alımı": SERIES[0],
    "Kiralama ve Hizmet Alımı": SERIES[1],
    "Yapım İşi": SERIES[2],
    "Satış": SERIES[3],
    "Kiraya Verme": SERIES[4],
    "Belirtilmemiş": "#8E9BA6",
}
RISK_RENK = {"Düşük": SERIES[5], "Orta": SERIES[3], "Yüksek": SERIES[7]}
TAKIP_ETIKET = {
    "inceleniyor": "🔍 İnceleniyor",
    "hazirlaniyor": "📝 Teklif Hazırlanıyor",
    "teklif_verildi": "📤 Teklif Verildi",
    "katilinmayacak": "⛔ Katılınmayacak",
    "kazanildi": "🏆 Kazanıldı",
    "kaybedildi": "❌ Kaybedildi",
}
MATCHER = EligibilityMatcher()


def fig_style(fig, h: int = 340):
    fig.update_layout(
        height=h,
        margin=dict(l=12, r=12, t=44, b=12),
        legend_title_text="",
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Plus Jakarta Sans, sans-serif", size=12, color=T["text_body"]),
        title_font=dict(size=14, color=T["text"]),
    )
    fig.update_xaxes(showgrid=False, tickfont=dict(color=T["muted"]))
    fig.update_yaxes(gridcolor=T["grid"], tickfont=dict(color=T["muted"]))
    return fig


def fmt_tl(val: float) -> str:
    return f"{val:,.0f} TL".replace(",", ".")


def karar_badge_html(karar: str, skor: int | float) -> str:
    cls = "badge-ok" if karar == "Uygun" else "badge-warn" if karar == "Koşullu Uygun" else "badge-err"
    return f'<span class="badge {cls}">{karar} · %{int(round(skor))}</span>'


@st.cache_data(ttl=180)
def load_frame() -> pd.DataFrame:
    with db.connect() as conn:
        df = pd.read_sql_query(
            """SELECT i.id, i.ilan_no, i.ikn, i.baslik, i.kurum, i.il, i.ilce, i.yayin_tarihi, i.ihale_tarihi,
                      COALESCE(i.ihale_turu, 'Belirtilmemiş') AS ihale_turu, i.ihale_usulu, i.kategori,
                      i.alt_kategori, i.konu, i.url, a.tahmini_kategori, a.kategori_guven, a.gereksinimler,
                      a.risk_skoru, a.risk_seviye, a.anomali_mi, a.anomali_skoru
               FROM ihaleler i LEFT JOIN analizler a ON a.ihale_id = i.id""",
            conn,
        )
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


def get_current_company() -> dict | None:
    cid = st.session_state.get("sirket_id")
    if not cid:
        return None
    with db.connect() as conn:
        comp = db.CompanyRepository(conn).get_by_id(int(cid))
    if not comp:
        st.session_state.pop("sirket_id", None)
    return comp


def render_eligibility_card(match_dict: dict) -> None:
    st.markdown(f"{karar_badge_html(match_dict['karar'], match_dict['uygunluk_skoru'])}", unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    with c1:
        if match_dict.get("karsilananlar"):
            st.markdown("**✅ Karşılanan Şartlar**")
            for item in match_dict["karsilananlar"]:
                st.markdown(f"- {item}")
        if match_dict.get("uyarilar"):
            st.markdown("**⚠️ Dikkat Edilmesi Gerekenler**")
            for item in match_dict["uyarilar"]:
                st.markdown(f"- {item}")
    with c2:
        if match_dict.get("engeller"):
            st.error("**⛔ Kritik Engeller**\n\n" + "\n".join(f"- {x}" for x in match_dict["engeller"]))
        if match_dict.get("eksik_belgeler"):
            st.warning("**📋 Eksik Belgeler / Sertifikalar**\n\n" + "\n".join(f"- {x}" for x in match_dict["eksik_belgeler"]))
        if not match_dict.get("engeller") and not match_dict.get("eksik_belgeler"):
            st.success("Belirgin bir engel veya eksik belge tespit edilmedi.")


# ------------------------------------------------------------------ Veri Yükleme
df = load_frame()
company = get_current_company()

# ------------------------------------------------------------------ Kenar Çubuğu: Hesap & Filtreler
st.sidebar.title("📑 İhale Bot")

if company:
    st.sidebar.success(f"🏢 **{company['ad']}**\n\n`{company['eposta']}`")
    st.sidebar.caption(
        f"Belge: {len(company.get('belgeler') or [])} · İş deneyimi: ≤%{company.get('max_is_deneyim_orani', 50)} · "
        f"Max risk: {company.get('max_risk', 80)}"
    )
    if st.sidebar.button("🚪 Çıkış Yap", width="stretch"):
        st.session_state.pop("sirket_id", None)
        st.rerun()
else:
    with st.sidebar.expander("🔐 Şirket Girişi / Kayıt", expanded=True):
        auth_tab_login, auth_tab_reg = st.tabs(["Giriş", "Kayıt Ol"])
        with auth_tab_login:
            with st.form("sidebar_login"):
                l_mail = st.text_input("E-posta", placeholder="ihale@sirketiniz.com")
                l_pass = st.text_input("Şifre", type="password")
                if st.form_submit_button("Giriş Yap", type="primary", width="stretch"):
                    try:
                        comp, _ = auth_service.login(l_mail, l_pass)
                        st.session_state["sirket_id"] = comp["id"]
                        st.rerun()
                    except AuthError as e:
                        st.error(str(e))
        with auth_tab_reg:
            with st.form("sidebar_register"):
                r_ad = st.text_input("Şirket Ünvanı", placeholder="Örn: Anadolu Yazılım A.Ş.")
                r_mail = st.text_input("E-posta", placeholder="ihale@sirketiniz.com")
                r_pass = st.text_input("Şifre (en az 6 karakter)", type="password")
                r_kw = st.text_input("Faaliyet Anahtar Kelimeleri", placeholder="yazılım, sunucu, siber")
                r_docs = st.multiselect(
                    "Sahip Olunan Belgeler",
                    options=list(BELGE_SECENEKLERI.keys()),
                    format_func=lambda k: BELGE_SECENEKLERI[k],
                )
                if st.form_submit_button("Kayıt Ol ve Başla", type="primary", width="stretch"):
                    try:
                        kws = [k.strip() for k in r_kw.split(",") if k.strip()]
                        comp, _ = auth_service.register(
                            ad=r_ad,
                            eposta=r_mail,
                            sifre=r_pass,
                            anahtar_kelimeler=kws,
                            belgeler=r_docs,
                        )
                        st.session_state["sirket_id"] = comp["id"]
                        st.success("Şirket hesabı oluşturuldu!")
                        st.rerun()
                    except AuthError as e:
                        st.error(str(e))

st.sidebar.divider()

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

# ------------------------------------------------------------------ Tek Tıkla Canlı Güncelleme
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
    m = (
        f["baslik"].str.contains(q, case=False, na=False)
        | f["kurum"].str.contains(q, case=False, na=False)
        | f["ikn"].fillna("").str.contains(q, case=False)
    )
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

# ------------------------------------------------------------------ Üst Başlık Bandı
if company:
    st.markdown(
        f"""<div class="hero-card">
            <span class="hero-pill">Şirket Portalı · Aktif Oturum</span>
            <h2>{company['ad']}</h2>
            <p>Profilinize göre tüm aktif ihaleler otomatik puanlanır; eksik belgeler, kritik engeller ve takip süreciniz tek ekrandan yönetilir.</p>
        </div>""",
        unsafe_allow_html=True,
    )
else:
    st.markdown(
        """<div class="hero-card">
            <span class="hero-pill">İhale Bot · Karar Destek ve Otomasyon</span>
            <h2>Kamu İhale Analiz ve Şirket Uygunluk Platformu</h2>
            <p>Sol menüden şirket kaydı oluşturup giriş yaparak firmanıza en uygun ihaleleri, eksik belgelerinizi ve otomatik bildirim kurallarınızı yönetebilirsiniz.</p>
        </div>""",
        unsafe_allow_html=True,
    )

(
    tab_uygun,
    tab_profil,
    tab_genel,
    tab_liste,
    tab_analiz,
    tab_sartname,
    tab_fiyat,
    tab_bildirim,
    tab_model,
) = st.tabs([
    "🎯 Şirketime Uygun",
    "🏢 Profil & Takip",
    "📊 Genel Bakış",
    "📋 Tüm İhaleler",
    "⚠️ Risk & Anomali",
    "📄 Şartname Analizi",
    "💰 Fiyat & Kırım",
    "🔔 Bildirimler",
    "🧪 Model Performansı",
])

# ------------------------------------------------------------------ 1. ŞİRKETİME UYGUN İHALELER
with tab_uygun:
    if not company:
        st.info(
            "👈 **Şirketinize özel otomatik uygunluk analizi** için sol menüden giriş yapın veya 30 saniyede şirket kaydı oluşturun.\n\n"
            "Kayıt olduktan sonra sistem:\n"
            "- Sahip olduğunuz belgeleri (ISO, TSE, CE, yetki belgesi vb.) ihale şartlarıyla otomatik eşleştirir,\n"
            "- İş deneyimi oranı, yerli istekli, numune ve mali yeterlik engellerini anında işaretler,\n"
            "- Size 0–100 arası **Uygunluk Skoru** ve **Eksik Belge** raporu çıkarır."
        )
    else:
        col_f1, col_f2, col_f3 = st.columns([2, 2, 1])
        karar_sec = col_f1.multiselect(
            "Uygunluk Kararı",
            ["Uygun", "Koşullu Uygun", "Uygun Değil"],
            default=["Uygun", "Koşullu Uygun"],
        )
        min_skor = col_f2.slider("En düşük uygunluk skoru", 0, 100, 50)
        max_rows = col_f3.number_input("Gösterilecek kayıt", min_value=10, max_value=300, value=100, step=10)

        recs = f.to_dict("records")
        ranked = MATCHER.rank_tenders(company, recs, min_score=min_skor, limit=len(recs))
        if karar_sec:
            ranked = [r for r in ranked if r["uygunluk"]["karar"] in karar_sec]

        uygun_n = sum(1 for r in ranked if r["uygunluk"]["karar"] == "Uygun")
        kosullu_n = sum(1 for r in ranked if r["uygunluk"]["karar"] == "Koşullu Uygun")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Eşleşen İhale", len(ranked))
        m2.metric("✅ Doğrudan Uygun", uygun_n)
        m3.metric("📋 Koşullu Uygun", kosullu_n)
        m4.metric("Ort. Uygunluk", f"%{sum(r['uygunluk']['uygunluk_skoru'] for r in ranked) / len(ranked):.0f}" if ranked else "-")

        if not ranked:
            st.warning("Seçili kriterlere uyan ihale bulunamadı. 'Profil & Takip' sekmesinden anahtar kelimelerinizi veya belge profilinizi güncelleyebilirsiniz.")
        else:
            disp_rows = []
            for r in ranked[: int(max_rows)]:
                u = r["uygunluk"]
                disp_rows.append({
                    "id": r["id"],
                    "uygunluk_skoru": u["uygunluk_skoru"],
                    "karar": u["karar"],
                    "baslik": r["baslik"],
                    "kurum": r["kurum"],
                    "il": r["il"],
                    "ihale_turu": r["ihale_turu"],
                    "kalan_gun": r["kalan_gun"],
                    "risk_skoru": r["risk_skoru"],
                    "eksik_belge": ", ".join(u["eksik_belgeler"][:2]) if u["eksik_belgeler"] else "Yok",
                    "url": r["url"],
                })
            disp_df = pd.DataFrame(disp_rows)
            st.caption("Bir ihale satırına tıklayarak detaylı uygunluk karnesini görüntüleyin ve takibe alın.")
            ev_u = st.dataframe(
                disp_df,
                width="stretch",
                hide_index=True,
                height=380,
                on_select="rerun",
                selection_mode="single-row",
                column_config={
                    "id": None,
                    "uygunluk_skoru": st.column_config.ProgressColumn("Uygunluk", min_value=0, max_value=100, format="%d%%"),
                    "karar": "Karar",
                    "baslik": st.column_config.TextColumn("Başlık", width="large"),
                    "kurum": "Kurum",
                    "il": "İl",
                    "ihale_turu": "Tür",
                    "kalan_gun": "Kalan Gün",
                    "risk_skoru": st.column_config.ProgressColumn("Zorluk", min_value=0, max_value=100, format="%d"),
                    "eksik_belge": "Eksik Belgeler",
                    "url": st.column_config.LinkColumn("İlan", display_text="aç"),
                },
            )
            sel_u = ev_u.selection.rows if ev_u and hasattr(ev_u, "selection") else []
            if sel_u:
                chosen = ranked[sel_u[0]]
                d = detail(chosen["id"])
                st.divider()
                st.subheader(d["baslik"])
                st.markdown(
                    f"**{d['kurum']}** · {d.get('il') or ''} · İhale Tarihi: `{d.get('ihale_tarihi') or '-'}` · "
                    f"İKN: `{d.get('ikn') or '-'}` · [ilan.gov.tr'de aç]({d['url']})"
                )
                render_eligibility_card(chosen["uygunluk"])
                with st.form(f"takip_form_{d['id']}"):
                    tc1, tc2, tc3 = st.columns([2, 3, 1])
                    t_durum = tc1.selectbox(
                        "Takip Durumu",
                        options=list(TAKIP_ETIKET.keys()),
                        format_func=lambda k: TAKIP_ETIKET[k],
                    )
                    t_not = tc2.text_input("Ekip Notu", placeholder="Örn: Teknik şartname incelenecek, tedarikçi teklifi istenecek")
                    if tc3.form_submit_button("📌 Takibe Al", type="primary", width="stretch"):
                        with db.connect() as conn:
                            db.TrackingRepository(conn).upsert(
                                company["id"], d["id"], t_durum, t_not, float(chosen["uygunluk"]["uygunluk_skoru"])
                            )
                        st.success("İhale şirket takip listenize kaydedildi!")

# ------------------------------------------------------------------ 2. ŞİRKET PROFİLİ & TAKİP PANOSU
with tab_profil:
    if not company:
        st.info("Şirket profilinizi düzenlemek ve ihale takip panonuzu kullanmak için sol menüden giriş yapın.")
    else:
        st.subheader("🏢 Şirket Uygunluk Profili")
        st.caption("Bu bilgiler tüm aktif ihalelerle otomatik eşleştirilir ve insan gücü gerektiren ön eleme sürecini otomatize eder.")
        with st.form("profil_guncelle"):
            pc1, pc2 = st.columns(2)
            p_ad = pc1.text_input("Şirket Ünvanı", value=company.get("ad") or "")
            p_vno = pc2.text_input("Vergi No (isteğe bağlı)", value=company.get("vergi_no") or "")

            p_kw = st.text_input(
                "Faaliyet Anahtar Kelimeleri (virgülle ayırın)",
                value=", ".join(company.get("anahtar_kelimeler") or []),
                placeholder="yazılım, bilgi sistemi, sunucu, bakım, danışmanlık",
            )
            pc3, pc4 = st.columns(2)
            p_iller = pc3.multiselect(
                "Hedef İller (boş = Türkiye geneli)",
                sorted(df["il"].dropna().unique()),
                default=[i for i in (company.get("iller") or []) if i in set(df["il"].dropna().unique())],
            )
            p_turler = pc4.multiselect(
                "Hedef İhale Türleri (boş = tümü)",
                sorted(df["ihale_turu"].unique()),
                default=[t for t in (company.get("turler") or []) if t in set(df["ihale_turu"].unique())],
            )
            p_kat = st.multiselect(
                "Hedef Alt Kategoriler (boş = tümü)",
                sorted(df["alt_kategori"].dropna().unique()),
                default=[k for k in (company.get("kategoriler") or []) if k in set(df["alt_kategori"].dropna().unique())],
            )
            p_docs = st.multiselect(
                "Şirketin Sahip Olduğu Belgeler / Sertifikalar",
                options=list(BELGE_SECENEKLERI.keys()),
                default=[b for b in (company.get("belgeler") or []) if b in BELGE_SECENEKLERI],
                format_func=lambda k: BELGE_SECENEKLERI[k],
            )
            pc5, pc6 = st.columns(2)
            p_ido = pc5.slider("Karşılayabildiğiniz Azami İş Deneyimi Oranı (%)", 0, 100, int(company.get("max_is_deneyim_orani", 50)))
            p_risk = pc6.slider("Kabul Edilebilir Azami Zorluk (Risk) Skoru", 0, 100, int(company.get("max_risk", 80)))

            cb1, cb2, cb3 = st.columns(3)
            p_yerli = cb1.checkbox("Yerli İstekliyiz (T.C. şirketi)", value=bool(company.get("yerli_istekli", True)))
            p_numune = cb2.checkbox("Numune sunabiliriz", value=bool(company.get("numune_verebilir", True)))
            p_mali = cb3.checkbox("Bilanço / İş hacmi (mali yeterlik) sağlayabiliriz", value=bool(company.get("mali_yeterlik_var", True)))

            nc1, nc2 = st.columns(2)
            p_tg = nc1.text_input("Şirket Telegram Chat ID (isteğe bağlı)", value=company.get("telegram_chat_id") or "")
            p_mail = nc2.text_input("Bildirim E-posta Adresi", value=company.get("bildirim_eposta") or company.get("eposta") or "")

            if st.form_submit_button("💾 Profili Kaydet", type="primary"):
                with db.connect() as conn:
                    db.CompanyRepository(conn).update_profile(
                        company["id"],
                        {
                            "ad": p_ad.strip() or company["ad"],
                            "vergi_no": p_vno.strip() or None,
                            "anahtar_kelimeler": [k.strip() for k in p_kw.split(",") if k.strip()],
                            "iller": p_iller,
                            "turler": p_turler,
                            "kategoriler": p_kat,
                            "belgeler": p_docs,
                            "max_is_deneyim_orani": p_ido,
                            "max_risk": p_risk,
                            "yerli_istekli": p_yerli,
                            "numune_verebilir": p_numune,
                            "mali_yeterlik_var": p_mali,
                            "telegram_chat_id": p_tg.strip() or None,
                            "bildirim_eposta": p_mail.strip() or company["eposta"],
                        },
                    )
                st.success("Şirket profili güncellendi! Uygunluk skorları yeni profilinize göre yeniden hesaplandı.")
                st.rerun()

        st.divider()
        st.subheader("📌 İhale Takip Panosu (CRM)")
        with db.connect() as conn:
            tracked = db.TrackingRepository(conn).list_for_company(company["id"])
        if not tracked:
            st.info("Henüz takip ettiğiniz bir ihale yok. '🎯 Şirketime Uygun' veya '📋 Tüm İhaleler' sekmesinden ihaleleri takibe alabilirsiniz.")
        else:
            t_df = pd.DataFrame(tracked)
            s1, s2, s3, s4 = st.columns(4)
            s1.metric("Toplam Takip", len(t_df))
            s2.metric("🔍 İnceleniyor", int((t_df["durum"] == "inceleniyor").sum()))
            s3.metric("📝 Hazırlanıyor", int((t_df["durum"] == "hazirlaniyor").sum()))
            s4.metric("📤 Teklif Verildi", int((t_df["durum"] == "teklif_verildi").sum()))

            t_show = t_df[["ihale_id", "durum", "uygunluk_skoru", "baslik", "kurum", "il", "ihale_tarihi", "notlar", "url"]].copy()
            t_show["durum"] = t_show["durum"].map(lambda k: TAKIP_ETIKET.get(k, k))
            st.dataframe(
                t_show,
                width="stretch",
                hide_index=True,
                column_config={
                    "ihale_id": None,
                    "durum": "Durum",
                    "uygunluk_skoru": st.column_config.ProgressColumn("Uygunluk", min_value=0, max_value=100, format="%d%%"),
                    "baslik": st.column_config.TextColumn("Başlık", width="large"),
                    "kurum": "Kurum",
                    "il": "İl",
                    "ihale_tarihi": "İhale Tarihi",
                    "notlar": "Notlar",
                    "url": st.column_config.LinkColumn("İlan", display_text="aç"),
                },
            )
            sec_id = st.selectbox(
                "Durumunu güncellemek veya silmek istediğiniz ihale",
                options=[r["ihale_id"] for r in tracked],
                format_func=lambda iid: next((f"{r['baslik'][:70]} ({r['il']})" for r in tracked if r["ihale_id"] == iid), iid),
            )
            sec_rec = next(r for r in tracked if r["ihale_id"] == sec_id)
            uc1, uc2, uc3, uc4 = st.columns([2, 3, 1, 1])
            yeni_durum = uc1.selectbox(
                "Yeni Durum",
                options=list(TAKIP_ETIKET.keys()),
                index=list(TAKIP_ETIKET.keys()).index(sec_rec["durum"]),
                format_func=lambda k: TAKIP_ETIKET[k],
            )
            yeni_not = uc2.text_input("Not", value=sec_rec.get("notlar") or "")
            if uc3.button("Güncelle", type="primary", width="stretch"):
                with db.connect() as conn:
                    db.TrackingRepository(conn).upsert(company["id"], sec_id, yeni_durum, yeni_not)
                st.success("Takip kaydı güncellendi.")
                st.rerun()
            if uc4.button("🗑️ Kaldır", width="stretch"):
                with db.connect() as conn:
                    db.TrackingRepository(conn).delete(company["id"], sec_id)
                st.success("İhale takip listesinden kaldırıldı.")
                st.rerun()

# ------------------------------------------------------------------ 3. GENEL BAKIŞ
with tab_genel:
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Filtrelenen İhale", f"{len(f):,}".replace(",", "."))
    c2.metric("Kurum", f"{f['kurum'].nunique():,}".replace(",", "."))
    c3.metric("İl", f["il"].nunique())
    c4.metric("Ortalama Zorluk", f"{f['risk_skoru'].mean():.0f}/100" if len(f) else "-")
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

# ------------------------------------------------------------------ 4. TÜM İHALELER + DETAY
with tab_liste:
    show = f.sort_values("yayin_tarihi", ascending=False)[
        ["id", "baslik", "kurum", "il", "ihale_turu", "alt_kategori", "yayin_tarihi", "ihale_tarihi", "kalan_gun",
         "risk_skoru", "risk_seviye", "anomali_mi", "url"]
    ]
    st.caption(f"{len(show)} kayıt. Bir satır seçerek ayrıntıları görün.")
    ev = st.dataframe(
        show,
        width="stretch",
        hide_index=True,
        height=420,
        on_select="rerun",
        selection_mode="single-row",
        column_config={
            "id": None,
            "baslik": st.column_config.TextColumn("Başlık", width="large"),
            "kurum": "Kurum",
            "il": "İl",
            "ihale_turu": "Tür",
            "alt_kategori": "Kategori",
            "yayin_tarihi": st.column_config.DateColumn("Yayın", format="DD.MM.YYYY"),
            "ihale_tarihi": "İhale tarihi",
            "kalan_gun": "Kalan gün",
            "risk_skoru": st.column_config.ProgressColumn("Zorluk", min_value=0, max_value=100, format="%d"),
            "risk_seviye": "Seviye",
            "anomali_mi": st.column_config.CheckboxColumn("Anomali"),
            "url": st.column_config.LinkColumn("İlan", display_text="aç"),
        },
    )
    st.download_button(
        "CSV indir",
        show.drop(columns=["id"]).to_csv(index=False).encode("utf-8-sig"),
        "ihaleler.csv",
        "text/csv",
    )
    sel = ev.selection.rows if ev and hasattr(ev, "selection") else []
    if sel:
        d = detail(show.iloc[sel[0]]["id"])
        st.divider()
        st.subheader(d["baslik"])
        st.markdown(
            f"**{d['kurum']}** · {d.get('il') or ''} {('/ ' + d['ilce']) if d.get('ilce') else ''} · "
            f"İKN: `{d.get('ikn') or '-'}` · [ilan.gov.tr'de aç]({d['url']})"
        )
        if company:
            m_res = MATCHER.evaluate(company, d).to_dict()
            render_eligibility_card(m_res)
            if st.button("📌 Bu İhaleyi Takibe Al", key=f"quick_track_{d['id']}"):
                with db.connect() as conn:
                    db.TrackingRepository(conn).upsert(company["id"], d["id"], "inceleniyor", "", float(m_res["uygunluk_skoru"]))
                st.success("İhale takip listenize eklendi!")

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("İhale tarihi", d.get("ihale_tarihi") or "-")
        c2.metric("Usul", (d.get("ihale_usulu") or "-")[:28])
        c3.metric("Katılım zorluğu", f"{(d.get('risk_skoru') or 0):.0f}/100", d.get("risk_seviye"), delta_color="off")
        c4.metric(
            "Model kategorisi",
            (d.get("tahmini_kategori") or "-")[:28],
            f"güven %{(d.get('kategori_guven') or 0) * 100:.0f}",
            delta_color="off",
        )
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

    if len(show) >= 2:
        with st.expander("⚖️ İki İhaleyi Yan Yana Kıyasla"):
            id_list = show["id"].head(100).tolist()
            lbl_map = {r["id"]: f"{str(r['baslik'])[:65]} ({r['il'] or '-'})" for _, r in show.head(100).iterrows()}
            ca, cb = st.columns(2)
            id_a = ca.selectbox("1. İhale", id_list, index=0, format_func=lambda x: lbl_map[x], key="cmp_a")
            id_b = cb.selectbox("2. İhale", id_list, index=1, format_func=lambda x: lbl_map[x], key="cmp_b")
            if id_a != id_b:
                da, db_rec = detail(id_a), detail(id_b)
                if da and db_rec:
                    ra, rb = da.get("gereksinimler") or {}, db_rec.get("gereksinimler") or {}
                    cmp_rows = [
                        {"Kriter": "Kurum", "1. İhale": da.get("kurum") or "-", "2. İhale": db_rec.get("kurum") or "-"},
                        {"Kriter": "İl / Tür", "1. İhale": f"{da.get('il') or '-'} · {da.get('ihale_turu') or '-'}", "2. İhale": f"{db_rec.get('il') or '-'} · {db_rec.get('ihale_turu') or '-'}"},
                        {"Kriter": "İhale Tarihi", "1. İhale": da.get("ihale_tarihi") or "-", "2. İhale": db_rec.get("ihale_tarihi") or "-"},
                        {"Kriter": "Katılım Zorluğu", "1. İhale": f"{(da.get('risk_skoru') or 0):.0f}/100 ({da.get('risk_seviye') or '-'})", "2. İhale": f"{(db_rec.get('risk_skoru') or 0):.0f}/100 ({db_rec.get('risk_seviye') or '-'})"},
                        {"Kriter": "İş Deneyimi %", "1. İhale": f"%{ra['is_deneyim_orani']}" if ra.get("is_deneyim_orani") else "-", "2. İhale": f"%{rb['is_deneyim_orani']}" if rb.get("is_deneyim_orani") else "-"},
                        {"Kriter": "Belge Sayısı", "1. İhale": str(len(ra.get("belgeler") or [])), "2. İhale": str(len(rb.get("belgeler") or []))},
                        {"Kriter": "Numune / Yerli / Kısmi", "1. İhale": f"{'Evet' if ra.get('numune') else 'Hayır'} / {'Yerli' if ra.get('sadece_yerli') else 'Açık'} / {'Evet' if ra.get('kismi_teklif_verilebilir') else 'Hayır'}",
                         "2. İhale": f"{'Evet' if rb.get('numune') else 'Hayır'} / {'Yerli' if rb.get('sadece_yerli') else 'Açık'} / {'Evet' if rb.get('kismi_teklif_verilebilir') else 'Hayır'}"},
                    ]
                    if company:
                        ma, mb = MATCHER.evaluate(company, da), MATCHER.evaluate(company, db_rec)
                        cmp_rows.insert(3, {
                            "Kriter": f"Uygunluk ({company['ad']})",
                            "1. İhale": f"%{ma.uygunluk_skoru} ({ma.karar})",
                            "2. İhale": f"%{mb.uygunluk_skoru} ({mb.karar})",
                        })
                    st.dataframe(pd.DataFrame(cmp_rows), hide_index=True, width="stretch")

# ------------------------------------------------------------------ 5. RİSK & ANOMALİ + GERİ BİLDİRİM
with tab_analiz:
    a, b = st.columns(2)
    rs = f["risk_seviye"].value_counts().reindex(["Düşük", "Orta", "Yüksek"]).fillna(0).reset_index()
    rs.columns = ["seviye", "ilan"]
    fig = px.bar(rs, x="seviye", y="ilan", color="seviye", color_discrete_map=RISK_RENK, text="ilan",
                 title="Katılım zorluğu seviyeleri")
    fig.update_layout(showlegend=False)
    a.plotly_chart(fig_style(fig), width="stretch")
    fig = px.histogram(f, x="risk_skoru", nbins=20, color_discrete_sequence=[SERIES[0]], title="Zorluk skoru dağılımı")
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
               ORDER BY a.anomali_skoru DESC""",
            conn,
        )
    an = an[an["id"].isin(f["id"])]
    an["anomali_nedenleri"] = an["anomali_nedenleri"].map(lambda s: " · ".join(json.loads(s or "[]")))
    st.dataframe(
        an.drop(columns=["id"]),
        width="stretch",
        hide_index=True,
        column_config={
            "url": st.column_config.LinkColumn("İlan", display_text="aç"),
            "anomali_skoru": st.column_config.NumberColumn("Skor", format="%.2f"),
            "anomali_nedenleri": st.column_config.TextColumn("Nedenler", width="large"),
        },
    )
    if not an.empty:
        with st.expander("📝 Anomali Geri Bildirimi Gönder (Model İyileştirme)"):
            with st.form("anomali_fb_form"):
                fb_id = st.selectbox(
                    "İhale seçin",
                    options=an["id"].tolist(),
                    format_func=lambda x: an.loc[an["id"] == x, "baslik"].iloc[0][:80],
                )
                fb_etiket = st.radio(
                    "Değerlendirme",
                    ["gercek_anomali", "normal"],
                    format_func=lambda v: "⚠️ Gerçekten riskli / olağandışı" if v == "gercek_anomali" else "✅ Normal ilan (yanlış alarm)",
                    horizontal=True,
                )
                fb_not = st.text_input("Kısa açıklama (isteğe bağlı)")
                if st.form_submit_button("Geri Bildirimi Kaydet"):
                    with db.connect() as conn:
                        db.FeedbackRepository(conn).add(fb_id, fb_etiket, company["id"] if company else None, fb_not)
                    st.success("Geri bildiriminiz kaydedildi. Teşekkürler!")

# ------------------------------------------------------------------ 6. ŞARTNAME ANALİZİ (+ OCR + ŞİRKET UYGUNLUĞU + DİREKT İHALE SEÇİMİ)
with tab_sartname:
    from ihalebot.collector.documents import ocr_available

    st.info(
        "💡 **PDF Bulma Kolaylığı:** `ilan.gov.tr` sayfasında PDF şartname paylaşılmaz; tam teknik/idari şartname PDF'i "
        "[EKAP İhale Arama](https://ekap.kik.gov.tr/EKAP/Ortak/IhaleArama/index.html) üzerinden İKN ile indirilir. "
        "İndirme yapmadan aşağıdan **sistemdeki herhangi bir ihaleyi seçip** veya **hazır örnek şartnameyi** yükleyerek anında analiz edebilirsiniz."
    )
    ocr_info = ocr_available()
    use_ocr = st.checkbox(
        f"Taranmış PDF'lerde OCR dene ({'Tesseract hazır ✅' if ocr_info['hazir'] else 'Tesseract kurulu değil'})",
        value=ocr_info["hazir"],
    )
    s_mode = st.radio(
        "Analiz Kaynağı",
        ["📄 Dosya Yükle (PDF/DOCX/TXT)", "⚡ Sistemdeki İhaleden Seç", "📝 Metin Yapıştır / Hazır Örnek"],
        horizontal=True,
    )

    up = None
    txt = ""
    chosen_tender_rec = None
    run_spec = False

    if s_mode.startswith("📄"):
        up = st.file_uploader("Dosya", type=["pdf", "docx", "txt", "html"])
        run_spec = st.button("Analiz Et", type="primary", key="spec_btn_file") and bool(up)
    elif s_mode.startswith("⚡"):
        st_q = st.text_input("İhale ara (başlık, kurum veya İKN)", placeholder="Örn: yazılım, çelik, 2026/")
        cand_df = f.copy()
        if st_q.strip():
            cand_df = cand_df[
                cand_df["baslik"].str.contains(st_q.strip(), case=False, na=False)
                | cand_df["kurum"].str.contains(st_q.strip(), case=False, na=False)
                | cand_df["ikn"].fillna("").str.contains(st_q.strip(), case=False)
            ]
        cand_list = cand_df.head(40).to_dict("records")
        if cand_list:
            sel_tid = st.selectbox(
                "Analiz edilecek ihaleyi seçin",
                options=[r["id"] for r in cand_list],
                format_func=lambda tid: next(
                    (f"{r['baslik'][:75]} ({r['il'] or '-'} · İKN: {r['ikn'] or '-'})" for r in cand_list if r["id"] == tid),
                    tid,
                ),
            )
            if st.button("⚡ Seçili İhaleyi Doğrudan Analiz Et", type="primary", key="spec_btn_tender"):
                chosen_tender_rec = detail(sel_tid)
                run_spec = bool(chosen_tender_rec)
        else:
            st.warning("Eşleşen ihale bulunamadı.")
    else:
        demo_path = config.DATA_DIR / "ornek" / "ornek_sartname_demo.txt"
        if demo_path.exists() and st.button("✨ Hazır Örnek Şartnameyi Doldur"):
            st.session_state["spec_demo_txt"] = demo_path.read_text(encoding="utf-8")
        txt = st.text_area("Şartname / ilan metnini yapıştırın", value=st.session_state.get("spec_demo_txt", ""), height=170)
        run_spec = st.button("Metni Analiz Et", type="primary", key="spec_btn_txt") and bool(txt.strip())

    if run_spec:
        from ihalebot.analysis import analyze_text
        from ihalebot.collector.documents import extract_text_with_info

        if up:
            info = extract_text_with_info(up.read(), up.name, use_ocr=use_ocr)
            text = info["metin"]
            src_title = up.name
            if info.get("ocr_kullanildi"):
                st.info("Taranmış PDF tespit edildi; Tesseract OCR ile metin çıkarıldı.")
        elif chosen_tender_rec:
            info = {"uyari": None}
            text = chosen_tender_rec.get("metin") or chosen_tender_rec.get("konu") or ""
            src_title = chosen_tender_rec.get("baslik") or chosen_tender_rec["id"]
            st.caption(
                f"İKN: `{chosen_tender_rec.get('ikn') or '-'}` · "
                f"[ilan.gov.tr]({chosen_tender_rec.get('url')}) · "
                f"[EKAP'ta PDF Ara](https://ekap.kik.gov.tr/EKAP/Ortak/IhaleArama/index.html)"
            )
        else:
            info = {"uyari": None}
            text = txt
            src_title = "Yapıştırılan Şartname"

        if not text.strip():
            st.error(f"Metin çıkarılamadı ({info.get('uyari') or 'taranmış PDF olabilir'}).")
        else:
            res = analyze_text(text)
            if company:
                eval_target = (
                    {**chosen_tender_rec, "gereksinimler": res.get("gereksinimler") or {}}
                    if chosen_tender_rec
                    else {
                        "id": "sartname",
                        "baslik": src_title,
                        "konu": text[:2000],
                        "tahmini_kategori": res.get("tahmini_kategori"),
                        "gereksinimler": res.get("gereksinimler") or {},
                    }
                )
                st.markdown(f"### 🎯 {company['ad']} İçin Uygunluk Sonucu")
                render_eligibility_card(MATCHER.evaluate(company, eval_target).to_dict())
                st.divider()
            if res.get("tahmini_kategori"):
                st.metric("Tahmini kategori", res["tahmini_kategori"], f"güven %{res['kategori_guven'] * 100:.0f}", delta_color="off")
            st.markdown("**Kritik gereksinimler**")
            for s in res["ozet"] or ["Belirgin bir şart bulunamadı."]:
                st.markdown(f"- {s}")
            if res.get("benzer_ihaleler"):
                st.markdown("**Benzer ihaleler**")
                st.dataframe(pd.DataFrame(res["benzer_ihaleler"]), hide_index=True, width="stretch")
            with st.expander("Ham çıktı (JSON)"):
                st.json(res["gereksinimler"])

# ------------------------------------------------------------------ 7. FİYAT, KIRIM & CANLI EKAP PİYASA (İHALEGLOBAL + CSV)
with tab_fiyat:
    from ihalebot.analysis.price import DEFAULT_RESULTS_CSV, PriceModel, evaluate_price_models, load_results_csv, summarize_results
    from ihalebot.collector.ihaleglobal_api import ihaleglobal_client

    sub_ig, sub_csv = st.tabs([
        "🌐 Canlı EKAP Piyasa Verisi (İhaleGlobal — CC BY 4.0)",
        "🎯 Kırım Tahmin Prototipi (CSV)",
    ])

    with sub_ig:
        st.caption(
            "Türkiye kamu alımlarının gerçek EKAP agrega göstergeleri (tenzilat/kırım oranı, tek teklif oranı, "
            "doğrudan temin, il×sektör harcama ve Top-10 kurum/yüklenici). Kaynak: İhaleGlobal Açık Veri API (CC BY 4.0)."
        )
        try:
            ig_ov = ihaleglobal_client.get_overview()
            sec_yil = st.selectbox("Yıl seçin", options=list(reversed(ig_ov["yillar"])), index=0, key="ig_yil")
            if sec_yil != ig_ov["aktif_yil"]:
                ig_ov = ihaleglobal_client.get_overview(yil=sec_yil)
            sg = ig_ov.get("son_genel") or {}
            sdt = ig_ov.get("son_dogrudan_temin") or {}

            m1, m2, m3, m4 = st.columns(4)
            m1.metric(f"{sec_yil} EKAP İhale Kısmı", f"{int(sg.get('ihale_sayisi') or 0):,}".replace(",", "."),
                      f"sürüm {ig_ov.get('surum') or '-'}", delta_color="off")
            m2.metric("Gerçek Ort. Kırım (Tenzilat)", f"%{float(sg.get('tenzilat_ort') or 0):.1f}")
            m3.metric("Tek Teklif Oranı", f"%{float(sg.get('tek_teklif_pct') or 0):.1f}")
            m4.metric(f"{sec_yil} Doğrudan Temin", f"{int(sdt.get('islem_sayisi') or 0):,}".replace(",", "."),
                      f"medyan {fmt_tl(sdt.get('medyan_bedel') or 0)}", delta_color="off")

            ig_c1, ig_c2 = st.columns(2)
            df_yr = pd.DataFrame(ig_ov.get("yillik_rekabet") or [])
            if not df_yr.empty:
                df_melt = df_yr.melt(
                    id_vars=["yil"], value_vars=["tenzilat_ort", "tek_teklif_pct"],
                    var_name="gosterge", value_name="yuzde",
                )
                df_melt["gosterge"] = df_melt["gosterge"].map({"tenzilat_ort": "Ort. Tenzilat (%)", "tek_teklif_pct": "Tek Teklif (%)"})
                fig_yr = px.line(
                    df_melt, x="yil", y="yuzde", color="gosterge", markers=True,
                    color_discrete_sequence=[SERIES[0], SERIES[1]],
                    title="Yıllık Gerçek EKAP Tenzilat ve Tek Teklif Trendi (2019–2026)",
                    labels={"yil": "Yıl", "yuzde": "Oran (%)", "gosterge": ""},
                )
                ig_c1.plotly_chart(fig_style(fig_yr, 360), width="stretch")

            df_sk = pd.DataFrame(ig_ov.get("sektor_rekabet") or []).head(12)
            if not df_sk.empty:
                df_sk = df_sk.sort_values("tenzilat_ort")
                fig_sk = px.bar(
                    df_sk, x="tenzilat_ort", y="deger", orientation="h", text="tenzilat_ort",
                    color_discrete_sequence=[SERIES[2]],
                    title=f"{sec_yil} Sektör Bazlı Gerçek Ortalama Tenzilat (%)",
                    labels={"tenzilat_ort": "Ort. Tenzilat (%)", "deger": ""},
                )
                fig_sk.update_traces(texttemplate="%%%{text:.1f}", textposition="outside")
                ig_c2.plotly_chart(fig_style(fig_sk, 360), width="stretch")

            st.divider()
            il_secenek = sorted({r.get("deger") for r in (ig_ov.get("il_rekabet") or []) if r.get("deger")})
            if il_secenek:
                def_idx = il_secenek.index("ANKARA") if "ANKARA" in il_secenek else 0
                sec_il = st.selectbox("📍 İl Bazlı Detaylı EKAP Piyasa İstihbaratı", il_secenek, index=def_idx, key="ig_il")
                p_sum = ihaleglobal_client.get_province_summary(sec_il, yil=sec_yil)
                p_gr = p_sum.get("guncel_rekabet") or {}
                p1, p2, p3, p4 = st.columns(4)
                p1.metric(f"{sec_il} İhale ({sec_yil})", f"{int(p_gr.get('ihale_sayisi') or 0):,}".replace(",", "."))
                p2.metric("İl Ort. Tenzilat", f"%{float(p_gr.get('tenzilat_ort') or 0):.1f}")
                p3.metric("İl Tek Teklif Oranı", f"%{float(p_gr.get('tek_teklif_pct') or 0):.1f}")
                p4.metric("Yerli Firma Payı", f"%{p_sum['ortalama_yerlilik_pct']}" if p_sum.get("ortalama_yerlilik_pct") is not None else "-")

                t1, t2 = st.columns(2)
                if p_sum.get("top_kurumlar"):
                    t1.markdown("**🏛 En Büyük 10 Alıcı Kurum**")
                    t1.dataframe(pd.DataFrame(p_sum["top_kurumlar"])[["sira", "kurum", "sozlesme_sayisi", "bedel"]],
                                 hide_index=True, width="stretch")
                if p_sum.get("top_firmalar"):
                    t2.markdown("**🏗️ En Büyük 10 Yüklenici Firma**")
                    t2.dataframe(pd.DataFrame(p_sum["top_firmalar"])[["sira", "firma", "firma_il", "sozlesme_sayisi", "bedel"]],
                                 hide_index=True, width="stretch")
        except Exception as e:  # noqa: BLE001
            st.warning(f"İhaleGlobal canlı verisi şu an alınamadı (çevrimdışı olabilirsiniz): {e}")

    with sub_csv:
        st.markdown(
            "EKAP sonuç ilanları (yaklaşık maliyet, sözleşme bedeli, teklif sayısı) üzerinden "
            "**kırım oranı (%)**, **rekabet yoğunluğu** ve **sözleşme bedeli tahmini** prototipi."
        )
        up_csv = st.file_uploader("Kendi EKAP sonuç CSV dosyanızı yükleyin (isteğe bağlı)", type=["csv"], key="ekap_csv")
        df_fiyat = None
        try:
            df_fiyat = load_results_csv(up_csv.read() if up_csv else DEFAULT_RESULTS_CSV)
        except Exception as e:  # noqa: BLE001
            st.error(f"Fiyat verisi yüklenemedi: {e}")

        if df_fiyat is not None and not df_fiyat.empty:
            ozet = summarize_results(df_fiyat)
            ev_fiyat = evaluate_price_models(df_fiyat)
            k1, k2, k3, k4 = st.columns(4)
            k1.metric("Sonuç kaydı", ozet["kayit_sayisi"])
            k2.metric("Ortalama kırım", f"%{ozet['ortalama_kirim_orani']:.1f}")
            k3.metric("Ort. teklif sayısı", f"{ozet['ortalama_teklif_sayisi']:.1f}")
            k4.metric("Toplam kamu tasarrufu", fmt_tl(ozet["toplam_tasarruf"]))

            g1, g2 = st.columns(2)
            fig_k = px.box(
                df_fiyat, x="ihale_turu", y="kirim_orani", color="ihale_turu",
                color_discrete_map=TUR_RENK, title="İhale türüne göre kırım oranı (%) dağılımı",
                labels={"ihale_turu": "İhale türü", "kirim_orani": "Kırım oranı (%)"},
            )
            fig_k.update_layout(showlegend=False)
            g1.plotly_chart(fig_style(fig_k, 360), width="stretch")

            corr = ozet.get("teklif_kirim_korelasyon")
            corr_txt = f" (r = {corr:.2f})" if corr is not None else ""
            fig_sc = px.scatter(
                df_fiyat, x="teklif_sayisi", y="kirim_orani", color="ihale_turu",
                color_discrete_map=TUR_RENK,
                hover_data=[c for c in ("kurum", "alt_kategori", "il") if c in df_fiyat.columns],
                title=f"Rekabet (teklif sayısı) vs kırım oranı{corr_txt}",
                labels={"teklif_sayisi": "Teklif sayısı", "kirim_orani": "Kırım oranı (%)"},
            )
            g2.plotly_chart(fig_style(fig_sc, 360), width="stretch")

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
                ref = ihaleglobal_client.get_province_benchmark(f_il)
                if ref:
                    st.info(
                        f"📊 **Canlı EKAP İl Referansı ({ref['il']} · {ref['yil']}):** "
                        f"Gerçek ortalama kırım **%{float(ref.get('tenzilat_ort') or 0):.1f}** · "
                        f"Tek teklif oranı **%{float(ref.get('tek_teklif_pct') or 0):.1f}** "
                        f"({int(ref.get('ihale_sayisi') or 0):,} EKAP ihalesi — {ref['kaynak']}).".replace(",", ".")
                    )

# ------------------------------------------------------------------ 8. BİLDİRİMLER & KURAL YÖNETİMİ
with tab_bildirim:
    from ihalebot.notify import (
        discover_telegram_chat_id,
        load_rules,
        notify,
        notify_companies,
        save_rules,
        send_test_notification,
    )

    config.reload_env()
    b1, b2, b3 = st.columns(3)
    tok_ok = bool(config.TELEGRAM_BOT_TOKEN)
    cid_ok = bool(config.TELEGRAM_CHAT_ID or (company and company.get("telegram_chat_id")))
    mail_ok = bool(config.SMTP_HOST and (config.MAIL_TO or (company and company.get("bildirim_eposta"))))
    b1.metric("Telegram Bot Token", "Tanımlı ✅" if tok_ok else "Eksik (.env)", delta_color="off")
    b2.metric("Telegram Chat ID", (company.get("telegram_chat_id") if company and company.get("telegram_chat_id") else config.TELEGRAM_CHAT_ID) or "Eksik", delta_color="off")
    b3.metric("E-posta (SMTP)", (company.get("bildirim_eposta") if company else config.MAIL_TO) or "Tanımsız", delta_color="off")

    col_btn1, col_btn2, col_btn3 = st.columns(3)
    if col_btn1.button("🔍 Bot & Chat ID Sorgula"):
        try:
            info = discover_telegram_chat_id()
            st.success(f"Bot doğrulandı: @{info.get('bot_kullanici_adi')} ({info.get('bot_adi')})")
            if info["sohbetler"]:
                st.info("Bulunan sohbetler: " + ", ".join(f"`{c['chat_id']}` ({c['ad']})" for c in info["sohbetler"]))
            else:
                st.warning("Henüz bota mesaj atılmamış. Telegram'da botunuza `/start` yazıp tekrar deneyin.")
        except Exception as e:  # noqa: BLE001
            st.error(str(e))
    if col_btn2.button("📨 Telegram Test Bildirimi", type="primary"):
        try:
            cid_target = company.get("telegram_chat_id") if company else None
            res_t = send_test_notification("telegram", chat_id=cid_target)
            st.success(f"Telegram test mesajı gönderildi (`chat_id={res_t['chat_id']}`): {res_t['baslik']}")
        except Exception as e:  # noqa: BLE001
            st.error(str(e))
    if col_btn3.button("✉️ E-posta Test Bildirimi"):
        try:
            res_e = send_test_notification("email")
            st.success(f"E-posta gönderildi ({res_e['alici']}): {res_e['baslik']}")
        except Exception as e:  # noqa: BLE001
            st.error(str(e))

    st.divider()
    if company:
        st.subheader(f"🏢 {company['ad']} — Otomatik Bildirim Kuralları")
        with db.connect() as conn:
            c_rules = db.RuleRepository(conn).list_for_company(company["id"])
        if c_rules:
            st.dataframe(
                pd.DataFrame(c_rules)[["id", "ad", "anahtar_kelimeler", "iller", "turler", "min_uygunluk", "max_risk", "kanallar", "aktif"]],
                hide_index=True,
                width="stretch",
            )
            del_c1, del_c2 = st.columns([3, 1])
            del_rule_id = del_c1.selectbox(
                "Silmek istediğiniz kural",
                options=[r["id"] for r in c_rules],
                format_func=lambda rid: next((r["ad"] for r in c_rules if r["id"] == rid), str(rid)),
            )
            if del_c2.button("🗑️ Kuralı Sil", width="stretch"):
                with db.connect() as conn:
                    db.RuleRepository(conn).delete(del_rule_id, company["id"])
                st.success("Kural silindi.")
                st.rerun()
        else:
            st.info("Şirketinize ait bildirim kuralı henüz yok. Aşağıdan ekleyebilirsiniz.")

        with st.expander("➕ Şirket İçin Yeni Bildirim Kuralı Ekle"):
            with st.form("sirket_yeni_kural"):
                r_ad = st.text_input("Kural adı", placeholder="Örn: Yüksek Uygunluklu Yazılım İhaleleri")
                r_kw = st.text_input("Anahtar kelimeler (virgülle ayırın)", value=", ".join(company.get("anahtar_kelimeler") or []))
                r_iller = st.multiselect("İller (boş = tümü)", sorted(df["il"].dropna().unique()), default=company.get("iller") or [])
                r_turler = st.multiselect("İhale türleri (boş = tümü)", sorted(df["ihale_turu"].unique()), default=company.get("turler") or [])
                rc1, rc2 = st.columns(2)
                r_min_uyg = rc1.slider("En düşük şirket uygunluk skoru (%)", 0, 100, 65)
                r_risk = rc2.slider("En yüksek katılım zorluğu (max_risk)", 0, 100, int(company.get("max_risk", 80)))
                r_kanallar = st.multiselect("Kanallar", ["telegram", "email"], default=["telegram"])
                if st.form_submit_button("Kuralı Kaydet", type="primary") and r_ad.strip():
                    with db.connect() as conn:
                        db.RuleRepository(conn).create(
                            company["id"],
                            {
                                "ad": r_ad.strip(),
                                "anahtar_kelimeler": [k.strip() for k in r_kw.split(",") if k.strip()],
                                "iller": r_iller,
                                "turler": r_turler,
                                "kategoriler": [],
                                "max_risk": r_risk,
                                "min_uygunluk": r_min_uyg,
                                "kanallar": r_kanallar or ["telegram"],
                            },
                        )
                    st.success(f"'{r_ad.strip()}' kuralı kaydedildi.")
                    st.rerun()

        prev_c = notify_companies(dry_run=True, limit=5)
        st.caption(f"Şirket kurallarıyla eşleşen bekleyen bildirim sayısı: **{prev_c.get('eslesen', 0)}**")
        for item in prev_c.get("onizleme", [])[:5]:
            if item.get("sirket_id") == company["id"]:
                with st.expander(f"[{item['kanal'].upper()}] %{item['uygunluk_skoru']} Uygun · {item['kural']} — {item.get('baslik', '')}"):
                    st.code(item["mesaj"], language="text")
    else:
        rules = load_rules()
        st.subheader(f"Global bildirim kuralları ({len(rules)})")
        if rules:
            st.dataframe(pd.DataFrame(rules), hide_index=True, width="stretch")
        r_add, r_del = st.columns(2)
        with r_add.expander("➕ Global bildirim kuralı ekle"):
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
            with r_del.expander("🗑️ Global bildirim kuralı sil"):
                sil_ad = st.selectbox("Silinecek kural", [r["ad"] for r in rules])
                if st.button("Seçili kuralı sil"):
                    save_rules([r for r in rules if r["ad"] != sil_ad])
                    st.success(f"'{sil_ad}' kuralı silindi.")
                    st.rerun()

        st.subheader("Global kurallarla eşleşen aktif ihaleler (önizleme)")
        prev = notify(dry_run=True, limit=10)
        st.caption(f"Toplam **{prev.get('eslesen', 0)}** bekleyen bildirim eşleşmesi bulundu.")
        for item in prev.get("onizleme", [])[:5]:
            with st.expander(f"[{item['kanal'].upper()}] {item['kural']} — {item.get('baslik', '')}"):
                st.code(item["mesaj"], language="text")

# ------------------------------------------------------------------ 9. MODEL PERFORMANSI
with tab_model:
    p = config.REPORT_DIR / "metrics.json"
    if not p.exists():
        st.info("Model metrikleri yok. `python -m ihalebot experiment` komutunu çalıştırın.")
    else:
        m = json.loads(p.read_text(encoding="utf-8"))
        best = m["en_iyi"]
        GIRDI = {"baslik": "Yalnız başlık", "konu": "Başlık + konu", "tam": "Başlık + konu + tam metin"}
        st.markdown(
            f"**En iyi model (alt kategori):** {best['model']} · girdi: {GIRDI.get(best['girdi'], best['girdi'])} "
            f"· {best['sinif']} sınıf, {best['ornek']} örnek"
        )
        c1, c2, c3 = st.columns(3)
        c1.metric("Macro F1", f"{best['macro_f1']:.3f}")
        c2.metric("Doğruluk", f"{best['accuracy']:.3f}")
        c3.metric(
            "Çoğunluk sınıfı tabanı",
            f"{m['veri']['alt_kategori']['cogunluk_taban_accuracy']:.3f}",
            help="Her ilana en sık görülen kategoriyi atayan basit tahminin doğruluğu",
        )
        res = pd.DataFrame(m["deneyler"])
        res["girdi"] = res["girdi"].map(lambda g: GIRDI.get(g, g))
        for hedef, ad in (("alt_kategori", "Alt kategori"), ("ihale_turu", "İhale türü")):
            sub = res[res["hedef"] == hedef]
            fig = px.bar(
                sub,
                x="macro_f1",
                y="model",
                color="girdi",
                barmode="group",
                orientation="h",
                color_discrete_sequence=SERIES,
                title=f"{ad} sınıflandırma — Macro F1 (5 katlı CV)",
                hover_data=["accuracy", "weighted_f1", "ornek", "sinif"],
            )
            st.plotly_chart(fig_style(fig, 380), width="stretch")

        dog = (m.get("gereksinim") or {}).get("dogrulama_100")
        if dog:
            st.divider()
            st.subheader(f"Gereksinim çıkarımı doğrulaması ({dog['ilan_sayisi']} elle etiketlenmiş ilan)")
            d1, d2, d3, d4 = st.columns(4)
            v1_f1 = dog.get("v1_macro_f1")
            d1.metric("Macro F1 (v2)", f"{dog['macro_f1']:.3f}", f"+{dog['macro_f1'] - v1_f1:.3f} (v1: {v1_f1:.3f})" if v1_f1 else None)
            d2.metric("Micro F1", f"{dog['micro_f1']:.3f}")
            d3.metric("Macro Precision", f"{dog['macro_precision']:.3f}")
            d4.metric("Macro Recall", f"{dog['macro_recall']:.3f}")
            df_dog = pd.DataFrame(dog["alan_bazli"])
            st.dataframe(
                df_dog[["ad", "destek", "tp", "fp", "fn", "precision", "recall", "f1", "accuracy"]],
                hide_index=True,
                width="stretch",
            )
