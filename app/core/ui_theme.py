"""
ui_theme.py — Modul terpusat styling, tema Terang/Gelap, kartu KPI, dan komponen UI polos.
Tanpa emoji atau simbol kartun.
"""

from __future__ import annotations

from typing import Dict, Optional
import streamlit as st

# ─── Palet Warna Standar Lini Usaha ───────────────────────────────────────────
WARNA_LINI: Dict[str, str] = {
    "AYAM": "#D97706",     # Amber
    "TELUR": "#0284C7",    # Biru
    "PAKAN": "#059669",    # Hijau
    "VITAMIN": "#7C3AED",  # Ungu
}

WARNA_LINI_BG: Dict[str, str] = {
    "AYAM": "rgba(217, 119, 6, 0.10)",
    "TELUR": "rgba(2, 132, 199, 0.10)",
    "PAKAN": "rgba(5, 150, 105, 0.10)",
    "VITAMIN": "rgba(124, 58, 237, 0.10)",
}

# Definisi token warna Mode Terang & Mode Gelap
THEME_TOKENS: Dict[str, Dict[str, str]] = {
    "Terang": {
        "bg_main": "#F8FAFC",
        "bg_sidebar": "#F8FAFC",
        "bg_card": "#FFFFFF",
        "bg_subtle": "#F1F5F9",
        "bg_insight": "#F0FDFA",
        "border": "#E2E8F0",
        "border_strong": "#CBD5E1",
        "text_primary": "#0F172A",
        "text_body": "#1E293B",
        "text_muted": "#64748B",
        "accent": "#0F766E",
        "accent_soft": "#CCFBF1",
        "plotly_template": "plotly_white",
        "grid_color": "#E2E8F0",
    },
    "Gelap": {
        "bg_main": "#0F172A",
        "bg_sidebar": "#0F172A",
        "bg_card": "#1E293B",
        "bg_subtle": "#334155",
        "bg_insight": "#132A2E",
        "border": "#334155",
        "border_strong": "#475569",
        "text_primary": "#F8FAFC",
        "text_body": "#E2E8F0",
        "text_muted": "#94A3B8",
        "accent": "#14B8A6",
        "accent_soft": "#115E59",
        "plotly_template": "plotly_dark",
        "grid_color": "#334155",
    },
}


def get_active_theme() -> str:
    """Ambil nama tema aktif dari session_state ('Terang' atau 'Gelap')."""
    tema = st.session_state.get("tema_tampilan", "Terang")
    return tema if tema in THEME_TOKENS else "Terang"


def get_theme_tokens() -> Dict[str, str]:
    """Kembalikan dictionary token warna sesuai tema aktif."""
    return THEME_TOKENS[get_active_theme()]


def apply_plotly_theme(fig, height: Optional[int] = None, showlegend: Optional[bool] = None):
    """Terapkan tema Plotly (plotly_white / plotly_dark) dengan latar transparan."""
    tok = get_theme_tokens()
    is_dark = get_active_theme() == "Gelap"
    zero_col = "#475569" if is_dark else "#CBD5E1"
    layout_kwargs = dict(
        template=tok["plotly_template"],
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=tok["text_body"], family="sans-serif"),
        margin=dict(l=70, r=20, t=35, b=40),
        xaxis=dict(
            gridcolor=tok["grid_color"],
            zeroline=True,
            zerolinecolor=zero_col,
            automargin=True,
        ),
        yaxis=dict(
            gridcolor=tok["grid_color"],
            zeroline=True,
            zerolinewidth=1.5,
            zerolinecolor=zero_col,
            automargin=True,
        ),
    )
    if height is not None:
        layout_kwargs["height"] = height
    if showlegend is not None:
        layout_kwargs["showlegend"] = showlegend
    fig.update_layout(**layout_kwargs)
    return fig


def inject_custom_css() -> None:
    """Injeksi CSS dinamis sesuai tema Terang atau Gelap."""
    tok = get_theme_tokens()
    is_dark = get_active_theme() == "Gelap"

    st.markdown(
        f"""
        <style>
        /* Latar utama aplikasi */
        .stApp,
        [data-testid="stAppViewContainer"],
        [data-testid="stMain"],
        [data-testid="stHeader"] {{
            background-color: {tok['bg_main']} !important;
            color: {tok['text_body']} !important;
        }}

        .block-container {{
            padding-top: 1.75rem !important;
            padding-bottom: 2.5rem !important;
            max-width: 1220px;
        }}

        /* Sidebar */
        [data-testid="stSidebar"],
        [data-testid="stSidebarContent"] {{
            background-color: {tok['bg_sidebar']} !important;
            border-right: 1px solid {tok['border']} !important;
            color: {tok['text_body']} !important;
        }}

        [data-testid="stSidebar"] h1,
        [data-testid="stSidebar"] h2,
        [data-testid="stSidebar"] h3,
        [data-testid="stSidebar"] .stMarkdown p,
        [data-testid="stSidebar"] .stMarkdown span,
        [data-testid="stSidebar"] [data-testid="stWidgetLabel"] p,
        [data-testid="stSidebar"] [data-testid="stWidgetLabel"] label,
        [data-testid="stSidebar"] [data-testid="stRadio"] label p,
        [data-testid="stSidebar"] [data-testid="stCaptionContainer"] p {{
            color: {tok['text_body']} !important;
        }}

        /* Tipografi umum (hanya elemen konten, jangan menimpa teks tombol) */
        h1, h2, h3, h4, h5, h6 {{
            color: {tok['text_primary']} !important;
            letter-spacing: -0.015em;
        }}
        .stMarkdown p,
        .stMarkdown li,
        [data-testid="stText"],
        [data-testid="stWidgetLabel"] p,
        [data-testid="stWidgetLabel"] label,
        [data-testid="stExpander"] summary p,
        [data-testid="stCheckbox"] label p,
        [data-testid="stRadio"] label p {{
            color: {tok['text_body']} !important;
        }}
        [data-testid="stCaptionContainer"] p {{
            color: {tok['text_muted']} !important;
        }}

        /* Kartu st.metric */
        [data-testid="stMetric"] {{
            background-color: {tok['bg_card']} !important;
            border: 1px solid {tok['border']} !important;
            border-radius: 12px;
            padding: 16px 20px;
            box-shadow: 0 1px 2px rgba(0, 0, 0, 0.04);
        }}
        [data-testid="stMetricLabel"] p {{
            font-size: 0.78rem !important;
            font-weight: 700 !important;
            color: {tok['text_muted']} !important;
            text-transform: uppercase;
            letter-spacing: 0.04em;
        }}
        [data-testid="stMetricValue"] {{
            font-size: 1.65rem !important;
            font-weight: 700 !important;
            color: {tok['text_primary']} !important;
            margin-top: 4px !important;
        }}

        /* Kartu KPI Kustom */
        .as-kpi-card {{
            background-color: {tok['bg_card']};
            border: 1px solid {tok['border']};
            border-radius: 12px;
            padding: 18px 20px;
            margin-bottom: 10px;
            min-height: 118px;
        }}
        .as-kpi-label {{
            color: {tok['text_muted']};
            font-size: 0.76rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.05em;
        }}
        .as-kpi-value {{
            color: {tok['text_primary']};
            font-size: 1.7rem;
            font-weight: 700;
            margin: 8px 0 6px 0;
            line-height: 1.2;
        }}
        .as-kpi-sub {{
            color: {tok['text_muted']};
            font-size: 0.82rem;
            line-height: 1.35;
        }}

        /* Panel / Kartu kontainer */
        .as-panel {{
            background-color: {tok['bg_card']};
            border: 1px solid {tok['border']};
            border-radius: 12px;
            padding: 18px 20px;
            margin-bottom: 14px;
        }}

        /* Kotak ringkasan polos */
        .as-insight-box {{
            background-color: {tok['bg_insight']};
            border: 1px solid {tok['border']};
            border-left: 4px solid {tok['accent']};
            border-radius: 10px;
            padding: 14px 18px;
            margin-bottom: 1.25rem;
        }}
        .as-insight-title {{
            font-size: 0.76rem;
            font-weight: 700;
            text-transform: uppercase;
            color: {tok['accent']};
            letter-spacing: 0.05em;
            margin-bottom: 4px;
        }}
        .as-insight-text {{
            font-size: 0.95rem;
            color: {tok['text_primary']};
            line-height: 1.5;
            margin: 0;
        }}

        /* Garis pemisah tipis */
        hr {{
            margin: 1.25rem 0 !important;
            border: none !important;
            border-top: 1px solid {tok['border']} !important;
        }}

        /* Tab styling */
        .stTabs [data-baseweb="tab-list"] {{
            gap: 8px;
            border-bottom: 1px solid {tok['border']};
        }}
        .stTabs [data-baseweb="tab"] {{
            border-radius: 6px 6px 0 0;
            padding: 8px 16px;
            font-weight: 600;
            color: {tok['text_muted']};
        }}
        .stTabs [aria-selected="true"] {{
            background-color: transparent !important;
            color: {tok['accent']} !important;
            border-bottom: 2px solid {tok['accent']} !important;
        }}

        /* Tombol Primary (st.button, st.download_button, st.form_submit_button) */
        .stButton button[kind="primary"],
        .stDownloadButton button[kind="primary"],
        .stFormSubmitButton button[kind="primary"],
        [data-testid="stBaseButton-primary"],
        [data-testid="stBaseButton-primaryFormSubmit"] {{
            background-color: #0F766E !important;
            border: 1px solid #0F766E !important;
            color: #FFFFFF !important;
        }}
        .stButton button[kind="primary"] *,
        .stDownloadButton button[kind="primary"] *,
        .stFormSubmitButton button[kind="primary"] *,
        [data-testid="stBaseButton-primary"] *,
        [data-testid="stBaseButton-primary"] p,
        [data-testid="stBaseButton-primary"] span,
        [data-testid="stBaseButton-primaryFormSubmit"] *,
        [data-testid="stBaseButton-primaryFormSubmit"] p {{
            color: #FFFFFF !important;
        }}
        .stButton button[kind="primary"]:hover,
        .stDownloadButton button[kind="primary"]:hover,
        .stFormSubmitButton button[kind="primary"]:hover,
        [data-testid="stBaseButton-primary"]:hover,
        [data-testid="stBaseButton-primary"]:focus,
        [data-testid="stBaseButton-primary"]:active,
        [data-testid="stBaseButton-primaryFormSubmit"]:hover,
        [data-testid="stBaseButton-primaryFormSubmit"]:focus {{
            background-color: #115E59 !important;
            border-color: #115E59 !important;
            color: #FFFFFF !important;
        }}
        .stButton button[kind="primary"]:hover *,
        .stDownloadButton button[kind="primary"]:hover *,
        .stFormSubmitButton button[kind="primary"]:hover *,
        [data-testid="stBaseButton-primary"]:hover *,
        [data-testid="stBaseButton-primary"]:focus *,
        [data-testid="stBaseButton-primary"]:active *,
        [data-testid="stBaseButton-primaryFormSubmit"]:hover * {{
            color: #FFFFFF !important;
        }}

        /* Tombol Secondary (Tema Terang & Tema Gelap) */
        .stButton button[kind="secondary"],
        .stDownloadButton button[kind="secondary"],
        .stFormSubmitButton button[kind="secondary"],
        [data-testid="stBaseButton-secondary"],
        [data-testid="stBaseButton-secondaryFormSubmit"] {{
            background-color: {tok['bg_card']} !important;
            border: 1px solid {tok['border_strong']} !important;
            color: {tok['text_primary']} !important;
        }}
        .stButton button[kind="secondary"] *,
        .stDownloadButton button[kind="secondary"] *,
        .stFormSubmitButton button[kind="secondary"] *,
        [data-testid="stBaseButton-secondary"] *,
        [data-testid="stBaseButton-secondary"] p,
        [data-testid="stBaseButton-secondary"] span,
        [data-testid="stBaseButton-secondaryFormSubmit"] *,
        [data-testid="stBaseButton-secondaryFormSubmit"] p {{
            color: {tok['text_primary']} !important;
        }}
        .stButton button[kind="secondary"]:hover,
        .stDownloadButton button[kind="secondary"]:hover,
        .stFormSubmitButton button[kind="secondary"]:hover,
        [data-testid="stBaseButton-secondary"]:hover,
        [data-testid="stBaseButton-secondary"]:focus,
        [data-testid="stBaseButton-secondary"]:active {{
            background-color: {tok['bg_subtle']} !important;
            border-color: {tok['accent']} !important;
            color: {tok['text_primary']} !important;
        }}
        .stButton button[kind="secondary"]:hover *,
        .stDownloadButton button[kind="secondary"]:hover *,
        [data-testid="stBaseButton-secondary"]:hover *,
        [data-testid="stBaseButton-secondary"]:focus *,
        [data-testid="stBaseButton-secondary"]:active * {{
            color: {tok['text_primary']} !important;
        }}

        /* Segmented Control (Pemilih Tema Terang / Gelap & Pilihan Lini) */
        [data-testid="stButtonGroup"],
        [data-baseweb="button-group"] {{
            background-color: {tok['bg_card']} !important;
            border-radius: 8px;
        }}
        [data-testid="stButtonGroup"] button,
        [data-testid="stBaseButton-segmented_control"],
        [data-baseweb="button-group"] button {{
            background-color: {"#1E293B" if is_dark else "#FFFFFF"} !important;
            border: 1px solid {"#334155" if is_dark else "#CBD5E1"} !important;
            color: {"#CBD5E1" if is_dark else "#1E293B"} !important;
        }}
        [data-testid="stButtonGroup"] button *,
        [data-testid="stBaseButton-segmented_control"] *,
        [data-baseweb="button-group"] button * {{
            color: {"#CBD5E1" if is_dark else "#1E293B"} !important;
        }}
        [data-testid="stButtonGroup"] button:hover,
        [data-testid="stBaseButton-segmented_control"]:hover {{
            background-color: {"#334155" if is_dark else "#F1F5F9"} !important;
            color: {"#F8FAFC" if is_dark else "#0F172A"} !important;
        }}
        [data-testid="stButtonGroup"] button:hover *,
        [data-testid="stBaseButton-segmented_control"]:hover * {{
            color: {"#F8FAFC" if is_dark else "#0F172A"} !important;
        }}
        [data-testid="stBaseButton-segmented_controlActive"],
        [data-testid="stButtonGroup"] button[aria-checked="true"],
        [data-testid="stButtonGroup"] button[aria-pressed="true"],
        [data-baseweb="button-group"] button[aria-checked="true"],
        [data-baseweb="button-group"] button[aria-pressed="true"] {{
            background-color: #0F766E !important;
            border-color: #0F766E !important;
            color: #FFFFFF !important;
        }}
        [data-testid="stBaseButton-segmented_controlActive"] *,
        [data-testid="stButtonGroup"] button[aria-checked="true"] *,
        [data-testid="stButtonGroup"] button[aria-pressed="true"] *,
        [data-baseweb="button-group"] button[aria-checked="true"] *,
        [data-baseweb="button-group"] button[aria-pressed="true"] * {{
            color: #FFFFFF !important;
        }}

        /* Menu Navigasi Sidebar (st.navigation / stSidebarNav) */
        [data-testid="stSidebarNav"],
        [data-testid="stSidebarNavItems"] {{
            background-color: transparent !important;
        }}
        [data-testid="stSidebarNavLink"] {{
            border-radius: 8px !important;
            margin-bottom: 2px !important;
            background-color: transparent !important;
            color: {"#E2E8F0" if is_dark else "#1E293B"} !important;
        }}
        [data-testid="stSidebarNavLink"] *,
        [data-testid="stSidebarNavLink"] span,
        [data-testid="stSidebarNavLink"] p,
        [data-testid="stSidebarNavLink"] svg {{
            color: {"#E2E8F0" if is_dark else "#1E293B"} !important;
            fill: {"#E2E8F0" if is_dark else "#1E293B"} !important;
        }}
        [data-testid="stSidebarNavLink"]:hover {{
            background-color: {"#1E293B" if is_dark else "#F1F5F9"} !important;
        }}
        [data-testid="stSidebarNavLink"]:hover * {{
            color: {"#FFFFFF" if is_dark else "#0F172A"} !important;
        }}
        [data-testid="stSidebarNavLink"][aria-current="page"] {{
            background-color: {"#0F766E" if is_dark else "#CCFBF1"} !important;
            font-weight: 700 !important;
        }}
        [data-testid="stSidebarNavLink"][aria-current="page"] *,
        [data-testid="stSidebarNavLink"][aria-current="page"] span,
        [data-testid="stSidebarNavLink"][aria-current="page"] p {{
            color: {"#FFFFFF" if is_dark else "#1E293B"} !important;
            font-weight: 700 !important;
        }}
        [data-testid="stSidebarNavSeparator"] {{
            border-color: {tok['border']} !important;
        }}

        /* Tooltip & Popover */
        [data-testid="stTooltipContent"],
        [role="tooltip"] {{
            background-color: #0F172A !important;
            color: #F8FAFC !important;
            border: 1px solid #334155 !important;
        }}
        [data-testid="stTooltipContent"] *,
        [role="tooltip"] * {{
            color: #F8FAFC !important;
        }}

        /* Form & Input Umum */
        [data-testid="stForm"] {{
            background-color: {tok['bg_card']} !important;
            border: 1px solid {tok['border']} !important;
            border-radius: 14px !important;
            padding: 24px !important;
        }}
        [data-testid="stTextInput"] input::placeholder {{
            color: {tok['text_muted']} !important;
        }}

        /* Komponen input, selectbox, multiselect, popover, header & expander pada Mode Gelap */
        {"" if not is_dark else f'''
        [data-testid="stHeader"] button,
        [data-testid="stHeader"] svg,
        [data-testid="stSidebarCollapseButton"] svg,
        [data-testid="collapsedControl"] svg,
        [data-testid="stTextInput"] button,
        [data-testid="stTextInput"] svg {{
            color: #E2E8F0 !important;
            fill: #E2E8F0 !important;
        }}
        [data-testid="stSidebar"] [data-baseweb="select"] > div,
        [data-baseweb="select"] > div,
        [data-baseweb="input"] > div,
        [data-baseweb="base-input"] > div,
        [data-testid="stNumberInput"] input,
        [data-testid="stTextInput"] input,
        [data-testid="stFileUploaderDropzone"],
        [data-testid="stExpander"],
        [data-testid="stExpander"] details {{
            background-color: #1E293B !important;
            border-color: #334155 !important;
            color: #F8FAFC !important;
        }}
        [data-testid="stSidebar"] [data-baseweb="select"] span,
        [data-testid="stSidebar"] [data-baseweb="select"] div,
        [data-baseweb="select"] span,
        [data-baseweb="select"] input,
        [data-testid="stFileUploaderDropzone"] *,
        [data-testid="stFileUploader"] section * {{
            color: #F8FAFC !important;
        }}
        [data-baseweb="select"] svg {{
            fill: #E2E8F0 !important;
            color: #E2E8F0 !important;
        }}
        [data-baseweb="tag"] {{
            background-color: #0F766E !important;
            color: #FFFFFF !important;
        }}
        [data-baseweb="tag"] *,
        [data-baseweb="tag"] svg {{
            color: #FFFFFF !important;
            fill: #FFFFFF !important;
        }}
        [data-baseweb="popover"],
        [data-baseweb="popover"] > div,
        [data-baseweb="menu"],
        [role="listbox"] {{
            background-color: #1E293B !important;
            border: 1px solid #334155 !important;
            color: #F8FAFC !important;
        }}
        [role="option"],
        [data-baseweb="menu"] li,
        [data-baseweb="menu"] li div,
        [data-baseweb="menu"] li span {{
            background-color: #1E293B !important;
            color: #F8FAFC !important;
        }}
        [role="option"]:hover,
        [role="option"][aria-selected="true"],
        [data-baseweb="menu"] li:hover {{
            background-color: #334155 !important;
            color: #FFFFFF !important;
        }}
        '''}
        </style>
        """,
        unsafe_allow_html=True,
    )


def clean_html(raw_html: str) -> str:
    """Ratakan setiap baris HTML ke kolom 0 tanpa baris kosong agar tidak terbaca sebagai blok kode Markdown."""
    return "\n".join(line.lstrip() for line in raw_html.splitlines() if line.strip())


def render_kpi_card(col, judul: str, nilai: str, keterangan: str) -> None:
    """Render kartu KPI bersih tanpa emoji."""
    html = clean_html(
        f"""
        <div class="as-kpi-card">
            <div class="as-kpi-label">{judul}</div>
            <div class="as-kpi-value">{nilai}</div>
            <div class="as-kpi-sub">{keterangan}</div>
        </div>
        """
    )
    with col:
        st.markdown(html, unsafe_allow_html=True)


def render_insight_box(title: str, message: str, badge: Optional[str] = None) -> None:
    """Render kotak ringkasan eksekutif polos tanpa emoji."""
    tok = get_theme_tokens()
    badge_html = (
        f'<span style="background-color: {tok["accent"]}; color: #FFFFFF; '
        f'padding: 2px 8px; border-radius: 4px; font-size: 0.72rem; margin-left: 8px;">'
        f'{badge}</span>'
        if badge
        else ""
    )
    html = clean_html(
        f"""
        <div class="as-insight-box">
            <div class="as-insight-title">{title}{badge_html}</div>
            <p class="as-insight-text">{message}</p>
        </div>
        """
    )
    st.markdown(html, unsafe_allow_html=True)


def render_empty_state(
    judul: str = "Belum Ada Data yang Diproses",
    deskripsi: str = "Unggah berkas pembukuan Excel A&S Farm untuk memulai analisis dan pencocokan data usaha.",
) -> None:
    """Tampilkan panduan 3 langkah ketika data belum tersedia (tanpa emoji)."""
    tok = get_theme_tokens()
    html = clean_html(
        f"""
        <div style="background-color: {tok['bg_card']}; border: 1px solid {tok['border']}; border-radius: 12px; padding: 32px 24px; text-align: center; margin: 20px 0;">
            <div style="font-size: 0.78rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em; color: {tok['accent']}; margin-bottom: 8px;">[Belum Ada Data]</div>
            <h3 style="color: {tok['text_primary']}; margin-bottom: 8px; font-weight: 700;">{judul}</h3>
            <p style="color: {tok['text_muted']}; max-width: 600px; margin: 0 auto 24px auto; font-size: 0.94rem;">{deskripsi}</p>
            <div style="display: flex; justify-content: center; gap: 14px; flex-wrap: wrap; text-align: left; max-width: 780px; margin: 0 auto;">
                <div style="background: {tok['bg_main']}; border: 1px solid {tok['border']}; border-radius: 10px; padding: 14px 18px; flex: 1; min-width: 210px;">
                    <div style="font-weight: 700; color: {tok['accent']}; margin-bottom: 4px; font-size: 0.85rem;">Langkah 1</div>
                    <div style="font-size: 0.85rem; color: {tok['text_body']};">Buka menu <b>Kelola Data &amp; Pengaturan</b> lalu unduh Template Excel Sederhana.</div>
                </div>
                <div style="background: {tok['bg_main']}; border: 1px solid {tok['border']}; border-radius: 10px; padding: 14px 18px; flex: 1; min-width: 210px;">
                    <div style="font-weight: 700; color: {tok['accent']}; margin-bottom: 4px; font-size: 0.85rem;">Langkah 2</div>
                    <div style="font-size: 0.85rem; color: {tok['text_body']};">Isi daftar barang, catatan harian, biaya operasional, dan cek stok fisik.</div>
                </div>
                <div style="background: {tok['bg_main']}; border: 1px solid {tok['border']}; border-radius: 10px; padding: 14px 18px; flex: 1; min-width: 210px;">
                    <div style="font-weight: 700; color: {tok['accent']}; margin-bottom: 4px; font-size: 0.85rem;">Langkah 3</div>
                    <div style="font-size: 0.85rem; color: {tok['text_body']};">Unggah berkas Excel lalu klik tombol proses untuk melihat seluruh laporan.</div>
                </div>
            </div>
        </div>
        """
    )
    st.markdown(html, unsafe_allow_html=True)
