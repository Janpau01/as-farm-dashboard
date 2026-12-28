"""
app.py — Entry point utama Dashboard BI A&S Farm.
Navigasi disederhanakan menjadi 4 menu utama dengan dukungan Light Mode & Dark Mode (tanpa emoji).
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
_APP_DIR = str(Path(__file__).resolve().parent)
_ROOT_STR = str(PROJECT_ROOT)
if _ROOT_STR in sys.path:
    sys.path.remove(_ROOT_STR)
sys.path.insert(0, _ROOT_STR)
if _APP_DIR in sys.path:
    sys.path.remove(_APP_DIR)
if "app" in sys.modules and not hasattr(sys.modules["app"], "__path__"):
    del sys.modules["app"]

import streamlit as st

st.set_page_config(
    page_title="A&S Farm — Sistem Manajemen Usaha",
    layout="wide",
    initial_sidebar_state="expanded" if st.session_state.get("authenticated", False) else "collapsed",
)

from app.core.auth import verify_credentials
from app.core.db import DB_PATH, is_postgres_mode
from app.core.etl import ambil_daftar_periode, cek_dan_muat_state_sqlite
from app.core.ui_theme import clean_html, get_theme_tokens, inject_custom_css
from app.views.menus import (
    render_kelola_data,
    render_laba_biaya,
    render_ringkasan_usaha,
    render_stok_pemakaian,
)


def init_session() -> None:
    """Inisialisasi session_state serta auto-load database bila pengguna sudah login."""
    defaults = {
        "authenticated": False,
        "auth_user": "",
        "auth_name": "",
        "data_siap": False,
        "temuan_etl": [],
        "ada_error_fatal": False,
        "pesan_etl": "",
        "konsistensi_laba": True,
        "pesan_konsistensi": "",
        "daftar_periode_db": None,
        "filter_periode_start": None,
        "filter_periode_end": None,
        "filter_lini": [],
        "filter_item": [],
        "skenario_aktif": "POKOK",
        "tema_tampilan": "Terang",
    }
    for k, v in defaults.items():
        if k not in st.session_state or (st.session_state[k] is None and k == "tema_tampilan"):
            st.session_state[k] = v

    # Auto-load dari database (Supabase PostgreSQL / SQLite lokal) hanya setelah login
    if st.session_state.get("authenticated", False) and not st.session_state.get("_state_bootstrapped"):
        info_db = cek_dan_muat_state_sqlite(DB_PATH)
        if info_db.get("data_siap"):
            st.session_state["data_siap"] = True
            st.session_state["daftar_periode_db"] = info_db.get("periodes", [])
            st.session_state["konsistensi_laba"] = info_db.get("konsistensi_laba", True)
            st.session_state["pesan_konsistensi"] = info_db.get("pesan_konsistensi", "")
            st.session_state["filter_periode_start"] = None
            st.session_state["filter_periode_end"] = None
        st.session_state["_state_bootstrapped"] = True


def render_login_gate() -> None:
    """Tampilkan satu kartu Login terpusat dan minimalis sebelum dashboard dimuat."""
    tok = get_theme_tokens()
    is_dark = st.session_state.get("tema_tampilan", "Terang") == "Gelap"
    shadow_css = "0 12px 32px rgba(0, 0, 0, 0.35)" if is_dark else "0 10px 30px rgba(15, 23, 42, 0.08)"
    input_bg = "#0F172A" if is_dark else "#FFFFFF"

    # Sembunyikan sidebar & pusatkan satu kartu Login di tengah layar
    st.markdown(
        f"""
        <style>
        [data-testid="stSidebar"],
        [data-testid="collapsedControl"],
        [data-testid="stSidebarCollapsedControl"] {{
            display: none !important;
        }}
        [data-testid="stHeader"] {{
            background: transparent !important;
        }}
        .block-container {{
            max-width: 448px !important;
            min-height: calc(100vh - 2rem) !important;
            margin: 0 auto !important;
            padding: 1.5rem 1rem !important;
            display: flex !important;
            flex-direction: column !important;
            justify-content: center !important;
        }}
        [data-testid="stForm"] {{
            max-width: 416px !important;
            width: 100% !important;
            margin: 0 auto !important;
            background-color: {tok['bg_card']} !important;
            border: 1px solid {tok['border']} !important;
            border-radius: 14px !important;
            padding: 32px 28px 28px 28px !important;
            box-shadow: {shadow_css} !important;
        }}
        [data-testid="stTextInput"] {{
            margin-bottom: 6px !important;
        }}
        [data-testid="stTextInput"] [data-baseweb="input"],
        [data-testid="stTextInput"] [data-baseweb="base-input"] {{
            min-height: 44px !important;
            border-radius: 8px !important;
            border: 1px solid {tok['border_strong']} !important;
            background-color: {input_bg} !important;
        }}
        [data-testid="stTextInput"] input {{
            min-height: 42px !important;
            padding: 8px 12px !important;
            font-size: 0.94rem !important;
            color: {tok['text_primary']} !important;
            background-color: transparent !important;
        }}
        [data-testid="stTextInput"] button {{
            height: 42px !important;
            color: {tok['text_muted']} !important;
        }}
        [data-testid="stTextInput"] svg {{
            fill: {tok['text_muted']} !important;
            color: {tok['text_muted']} !important;
        }}
        [data-testid="stFormSubmitButton"] {{
            margin-top: 12px !important;
        }}
        [data-testid="stBaseButton-primaryFormSubmit"] {{
            min-height: 44px !important;
            border-radius: 8px !important;
            font-weight: 600 !important;
            font-size: 0.95rem !important;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )

    with st.form("login_form", clear_on_submit=False):
        st.markdown(
            clean_html(
                f"""
                <div style="text-align: center; padding-bottom: 18px; margin-bottom: 18px; border-bottom: 1px solid {tok['border']};">
                    <div style="font-size: 1.55rem; font-weight: 800; color: {tok['accent']}; letter-spacing: 0.015em; line-height: 1.2;">A&amp;S Farm</div>
                    <div style="font-size: 0.88rem; color: {tok['text_muted']}; margin-top: 5px; font-weight: 500;">Sistem Manajemen &amp; Audit Usaha</div>
                </div>
                <div style="font-size: 1.02rem; font-weight: 700; color: {tok['text_primary']}; margin-bottom: 12px;">Masuk ke Dashboard</div>
                """
            ),
            unsafe_allow_html=True,
        )

        username = st.text_input("Username", placeholder="Masukkan username", key="login_username")
        password = st.text_input("Password", type="password", placeholder="Masukkan password", key="login_password")
        submit = st.form_submit_button("Masuk", type="primary", width="stretch")

        if submit:
            ok, canon_user, display_name = verify_credentials(username, password)
            if ok:
                st.session_state["authenticated"] = True
                st.session_state["auth_user"] = canon_user
                st.session_state["auth_name"] = display_name
                st.session_state["_state_bootstrapped"] = False
                st.rerun()
            else:
                st.error("Username atau password tidak sesuai. Silakan periksa kembali.")


init_session()
inject_custom_css()

if not st.session_state.get("authenticated", False):
    render_login_gate()
    st.stop()

tok = get_theme_tokens()

# ─── Navigasi 4 Menu Utama ───────────────────────────────────────────────────
data_ada = bool(st.session_state.get("data_siap", False))

halaman = [
    st.Page(render_ringkasan_usaha, title="Ringkasan Usaha", url_path="ringkasan-usaha", default=data_ada),
    st.Page(render_laba_biaya, title="Laba & Biaya Usaha", url_path="laba-biaya"),
    st.Page(render_stok_pemakaian, title="Cek Stok & Pemakaian", url_path="stok-pemakaian"),
    st.Page(render_kelola_data, title="Kelola Data & Pengaturan", url_path="kelola-data", default=not data_ada),
]

pg = st.navigation(halaman, position="hidden")

# ─── Sidebar Bersih ──────────────────────────────────────────────────────────
with st.sidebar:
    # 1. Brand paling atas
    st.markdown(
        clean_html(
            f"""
            <div style="padding: 2px 0 12px 0; border-bottom: 1px solid {tok['border']}; margin-bottom: 10px;">
                <div style="font-size: 1.35rem; font-weight: 800; color: {tok['accent']}; letter-spacing: 0.02em;">A&amp;S FARM</div>
                <div style="font-size: 0.8rem; color: {tok['text_muted']}; font-weight: 500; margin-top: 2px;">Sistem Manajemen &amp; Audit Usaha</div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )

    # 2. Daftar menu navigasi tepat di bawah brand
    for p in halaman:
        st.page_link(p, label=p.title, width="stretch")

    st.markdown("---")

    # 3. Filter Periode & Lini
    if st.session_state.get("data_siap"):
        try:
            periodes = st.session_state.get("daftar_periode_db")
            if not periodes:
                periodes = ambil_daftar_periode(DB_PATH)
                st.session_state["daftar_periode_db"] = periodes

            st.markdown(
                clean_html(
                    f"""
                    <div style="font-size: 0.74rem; font-weight: 700; text-transform: uppercase; color: {tok['text_muted']}; letter-spacing: 0.05em; margin-bottom: 6px;">Filter Periode &amp; Lini</div>
                    """
                ),
                unsafe_allow_html=True,
            )

            if periodes:
                opsi_periode = ["(Semua)"] + periodes
                if st.session_state.get("filter_periode_start_sel") not in opsi_periode:
                    st.session_state["filter_periode_start_sel"] = "(Semua)"
                if st.session_state.get("filter_periode_end_sel") not in opsi_periode:
                    st.session_state["filter_periode_end_sel"] = "(Semua)"

                p_start = st.selectbox(
                    "Bulan Awal",
                    options=opsi_periode,
                    index=0,
                    key="filter_periode_start_sel",
                )
                p_end = st.selectbox(
                    "Bulan Akhir",
                    options=opsi_periode,
                    index=0,
                    key="filter_periode_end_sel",
                )
                st.session_state["filter_periode_start"] = None if p_start == "(Semua)" else p_start
                st.session_state["filter_periode_end"] = None if p_end == "(Semua)" else p_end

            lini_dipilih = st.multiselect(
                "Lini Usaha",
                options=["AYAM", "TELUR", "PAKAN", "VITAMIN"],
                default=st.session_state.get("filter_lini", []),
                key="filter_lini_sel",
                help="Kosongkan untuk menampilkan seluruh lini usaha.",
            )
            st.session_state["filter_lini"] = lini_dipilih

            if st.button("Reset Filter", width="stretch"):
                st.session_state["filter_periode_start"] = None
                st.session_state["filter_periode_end"] = None
                st.session_state["filter_lini"] = []
                st.session_state["filter_item"] = []
                st.session_state["filter_periode_start_sel"] = "(Semua)"
                st.session_state["filter_periode_end_sel"] = "(Semua)"
                st.session_state["filter_lini_sel"] = []
                st.rerun()
        except Exception as e:
            st.warning(f"Filter tidak dapat dimuat: {e}")

        st.markdown(
            clean_html(
                f"""
                <div style="margin-top: 10px; padding: 9px 12px; background: {tok['bg_card']}; border: 1px solid {tok['border']}; border-left: 3px solid {tok['accent']}; border-radius: 6px; font-size: 0.8rem; color: {tok['text_primary']}; font-weight: 600;">[Terhubung] Data usaha siap</div>
                """
            ),
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            clean_html(
                f"""
                <div style="padding: 10px 12px; background: {tok['bg_card']}; border: 1px solid {tok['border']}; border-radius: 8px; font-size: 0.82rem; color: {tok['text_muted']};">Unggah berkas Excel pada menu <b>Kelola Data &amp; Pengaturan</b>.</div>
                """
            ),
            unsafe_allow_html=True,
        )

    # 4. Pengaturan ringkas & info pengguna di bagian bawah sidebar
    st.markdown("---")
    mode_gelap_aktif = st.toggle(
        "Mode Gelap",
        value=(st.session_state.get("tema_tampilan", "Terang") == "Gelap"),
        key="tema_gelap_toggle",
    )
    tema_baru = "Gelap" if mode_gelap_aktif else "Terang"
    if tema_baru != st.session_state.get("tema_tampilan"):
        st.session_state["tema_tampilan"] = tema_baru
        st.rerun()

    mode_db_label = "Supabase PostgreSQL" if is_postgres_mode(DB_PATH) else "SQLite Lokal"
    auth_name = st.session_state.get("auth_name") or st.session_state.get("auth_user") or "Pengguna"
    auth_user = st.session_state.get("auth_user") or ""
    st.markdown(
        clean_html(
            f"""
            <div style="padding: 10px 12px; background: {tok['bg_card']}; border: 1px solid {tok['border']}; border-radius: 8px; margin-top: 6px; margin-bottom: 10px;">
                <div style="font-size: 0.72rem; font-weight: 700; text-transform: uppercase; color: {tok['text_muted']}; letter-spacing: 0.04em;">Pengguna Aktif</div>
                <div style="font-size: 0.88rem; font-weight: 700; color: {tok['text_primary']}; margin-top: 2px;">{auth_name}</div>
                <div style="font-size: 0.76rem; color: {tok['text_muted']}; margin-top: 2px;">@{auth_user} · {mode_db_label}</div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )
    if st.button("Keluar", key="btn_logout", width="stretch"):
        st.session_state["authenticated"] = False
        st.session_state["auth_user"] = ""
        st.session_state["auth_name"] = ""
        st.session_state["data_siap"] = False
        st.session_state["_state_bootstrapped"] = False
        st.session_state["daftar_periode_db"] = None
        st.session_state["filter_periode_start"] = None
        st.session_state["filter_periode_end"] = None
        st.session_state["filter_lini"] = []
        for wk in (
            "filter_periode_start_sel",
            "filter_periode_end_sel",
            "filter_lini_sel",
            "login_password",
            "temuan_etl",
            "etl_summary_msg",
            "etl_anomali_msg",
            "pesan_etl",
            "ada_error_fatal",
            "konsistensi_laba",
            "pesan_konsistensi",
        ):
            if wk in st.session_state:
                del st.session_state[wk]
        st.rerun()

    st.caption("A&S Farm Management Dashboard")

pg.run()
