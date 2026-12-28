"""
p03_kartu_lini.py — Kinerja per Lini Usaha (tanpa emoji, bahasa awam).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.db import close_conn, read_sql_df
from app.core.etl import DB_PATH, get_connection
from app.core.formatting import format_persen, format_rupiah, format_tanggal, warna_lini
from app.core.ui_theme import (
    apply_plotly_theme,
    get_theme_tokens,
    render_empty_state,
    render_kpi_card,
)

LINI_LIST = ["AYAM", "TELUR", "PAKAN", "VITAMIN"]


@st.cache_data(ttl=300)
def _load_laba() -> pd.DataFrame:
    conn = get_connection(DB_PATH)
    try:
        return read_sql_df("SELECT * FROM hasil_laba WHERE skenario='POKOK'", conn)
    except Exception:
        return pd.DataFrame()
    finally:
        close_conn(conn)


@st.cache_data(ttl=300)
def _load_anomali() -> pd.DataFrame:
    conn = get_connection(DB_PATH)
    try:
        return read_sql_df("SELECT jenis, lini FROM hasil_anomali", conn)
    except Exception:
        return pd.DataFrame()
    finally:
        close_conn(conn)


@st.cache_data(ttl=300)
def _load_stok_akhir() -> pd.DataFrame:
    """Ambil stok akhir (dari cek fisik terakhir) per barang per lini."""
    conn = get_connection(DB_PATH)
    try:
        return read_sql_df(
            """
            SELECT fo.id_item, di.nama_item, di.lini, fo.qty_fisik_dasar, di.satuan_dasar, fo.tanggal
            FROM fact_opname fo
            JOIN dim_item di ON fo.id_item = di.id_item
            WHERE fo.tanggal = (
                SELECT MAX(tanggal) FROM fact_opname WHERE id_item = fo.id_item
            )
            ORDER BY di.nama_item
            """,
            conn,
        )
    except Exception:
        return pd.DataFrame()
    finally:
        close_conn(conn)


@st.cache_data(ttl=300)
def _load_proporsi_dual_use() -> pd.DataFrame:
    """Hitung proporsi penjualan luar vs pemakaian internal (transfer keluar) per lini."""
    conn = get_connection(DB_PATH)
    try:
        df_jual = read_sql_df(
            "SELECT lini, 'Penjualan ke Pembeli' AS kategori, SUM(total_nilai) AS nilai "
            "FROM fact_penjualan WHERE pembeli_tipe='LUAR' GROUP BY lini",
            conn,
        )
        df_int = read_sql_df(
            "SELECT lini_asal AS lini, 'Pemakaian Internal' AS kategori, SUM(nilai) AS nilai "
            "FROM fact_transfer WHERE sisi='KELUAR' GROUP BY lini_asal",
            conn,
        )
        df_pj_int = read_sql_df(
            "SELECT lini, 'Pemakaian Internal' AS kategori, SUM(total_nilai) AS nilai "
            "FROM fact_penjualan WHERE pembeli_tipe='INTERNAL' GROUP BY lini",
            conn,
        )
        frames = [f for f in (df_jual, df_int, df_pj_int) if not f.empty]
        if not frames:
            return pd.DataFrame(columns=["lini", "kategori", "nilai"])
        df_all = pd.concat(frames, ignore_index=True)
        return df_all.groupby(["lini", "kategori"], as_index=False)["nilai"].sum()
    except Exception:
        return pd.DataFrame(columns=["lini", "kategori", "nilai"])
    finally:
        close_conn(conn)


def render(embedded: bool = False):
    if not embedded:
        st.title("Kinerja per Lini Usaha")

    if not st.session_state.get("data_siap"):
        render_empty_state()
        return

    laba_df = _load_laba()
    anomali_df = _load_anomali()
    stok_df = _load_stok_akhir()
    dual_df = _load_proporsi_dual_use()

    p_start = st.session_state.get("filter_periode_start")
    p_end = st.session_state.get("filter_periode_end")
    if not laba_df.empty and "periode" in laba_df.columns:
        if p_start:
            laba_df = laba_df[laba_df["periode"] >= p_start]
        if p_end:
            laba_df = laba_df[laba_df["periode"] <= p_end]

    lini_aktif = st.segmented_control(
        "Pilih Lini Usaha",
        options=LINI_LIST,
        default="AYAM",
        key="kartu_lini_selector",
    )
    if not lini_aktif:
        lini_aktif = "AYAM"

    _render_kartu(lini_aktif, laba_df, anomali_df, stok_df, dual_df)


def _render_kartu(lini: str, laba_df, anomali_df, stok_df, dual_df):
    """Render detail kinerja satu lini usaha tanpa emoji."""
    warna = warna_lini(lini)
    tok = get_theme_tokens()

    laba_lini = laba_df[laba_df["lini"] == lini] if not laba_df.empty else pd.DataFrame()
    pend_eks = float(laba_lini["pendapatan_eksternal"].sum()) if not laba_lini.empty else 0.0
    pend_int = float(laba_lini["pendapatan_internal"].sum()) if not laba_lini.empty else 0.0
    pend_total = pend_eks + pend_int
    laba = float(laba_lini["laba_rekonsiliasi"].sum()) if not laba_lini.empty else 0.0
    margin = (laba / pend_total * 100) if pend_total != 0 else 0.0
    n_masalah = int(anomali_df[anomali_df["lini"] == lini].shape[0]) if not anomali_df.empty else 0

    st.markdown(
        f"""
        <div style="
            background: {tok['bg_card']};
            border: 1px solid {tok['border']};
            border-left: 5px solid {warna};
            border-radius: 10px;
            padding: 14px 20px;
            margin: 10px 0 16px 0;
        ">
            <div style="font-size: 0.74rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em; color: {tok['text_muted']};">
                Profil Lini Usaha
            </div>
            <div style="font-size: 1.35rem; font-weight: 700; color: {warna}; margin-top: 2px;">
                Lini {lini}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    c1, c2, c3, c4 = st.columns(4)
    render_kpi_card(c1, "Total Penjualan", format_rupiah(pend_eks), f"Termasuk kirim internal: {format_rupiah(pend_int)}")
    render_kpi_card(c2, "Keuntungan Bersih", format_rupiah(laba), "Hasil perhitungan sistem")
    render_kpi_card(c3, "Margin Keuntungan", format_persen(margin), "Keuntungan dibanding total nilai")
    render_kpi_card(
        c4,
        "Catatan Stok Bermasalah",
        str(n_masalah),
        "Semua stok sesuai" if n_masalah == 0 else f"Ada {n_masalah} catatan perlu dicek",
    )

    st.markdown("---")
    col_left, col_right = st.columns([1, 1])

    with col_left:
        st.markdown("#### Stok Akhir Fisik per Barang")
        stok_lini = stok_df[stok_df["lini"] == lini].copy() if not stok_df.empty else pd.DataFrame()
        if not stok_lini.empty:
            stok_lini["tanggal_fmt"] = stok_lini["tanggal"].apply(format_tanggal)
            st.dataframe(
                stok_lini[["nama_item", "qty_fisik_dasar", "satuan_dasar", "tanggal_fmt"]].rename(
                    columns={
                        "nama_item": "Nama Barang",
                        "qty_fisik_dasar": "Stok Fisik",
                        "satuan_dasar": "Satuan",
                        "tanggal_fmt": "Tanggal Cek",
                    }
                ),
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("Belum ada catatan cek stok fisik untuk lini ini.")

    with col_right:
        if lini in ("PAKAN", "VITAMIN"):
            st.markdown("#### Rasio Pemakaian Internal vs Penjualan Luar")
            sub_dual = dual_df[(dual_df["lini"] == lini) & (dual_df["nilai"] > 0)] if not dual_df.empty else pd.DataFrame()
            if not sub_dual.empty:
                fig = px.pie(
                    sub_dual,
                    names="kategori",
                    values="nilai",
                    hole=0.52,
                    color_discrete_sequence=[warna, "#94A3B8"],
                )
                fig.update_traces(
                    textinfo="percent+label",
                    hovertemplate="<b>%{label}</b><br>Nilai: Rp%{value:,.0f} (%{percent})<extra></extra>",
                )
                apply_plotly_theme(fig, height=320, showlegend=True)
                fig.update_layout(margin=dict(t=15, b=15))
                st.plotly_chart(fig, width="stretch", theme=None)
            else:
                st.info("Belum ada data penjualan atau pemakaian internal untuk lini ini.")
        else:
            st.markdown("#### Keuntungan Bersih per Bulan")
            if not laba_lini.empty and "periode" in laba_lini.columns:
                fig = px.bar(
                    laba_lini,
                    x="periode",
                    y="laba_rekonsiliasi",
                    color_discrete_sequence=[warna],
                    labels={"periode": "Bulan", "laba_rekonsiliasi": "Keuntungan Bersih (Rp)"},
                )
                fig.update_traces(
                    hovertemplate="Bulan: %{x}<br>Keuntungan Bersih: Rp%{y:,.0f}<extra></extra>"
                )
                apply_plotly_theme(fig, height=320, showlegend=False)
                fig.update_layout(margin=dict(l=70, r=20, t=25, b=40))
                st.plotly_chart(fig, width="stretch", theme=None)

    if not laba_lini.empty:
        st.markdown("#### Rincian Perhitungan Keuntungan")
        komponen_tampil = pd.DataFrame({
            "Bulan": laba_lini["periode"],
            "Penjualan Luar": laba_lini["pendapatan_eksternal"].apply(format_rupiah),
            "Kirim Internal": laba_lini["pendapatan_internal"].apply(format_rupiah),
            "Modal Barang (HPP)": laba_lini["hpp"].apply(format_rupiah),
            "Biaya Pakan/Vitamin Masuk": laba_lini["biaya_transfer_masuk"].apply(format_rupiah),
            "Biaya Langsung": laba_lini["beban_langsung"].apply(format_rupiah),
            "Pembagian Biaya Bersama": laba_lini["beban_bersama"].apply(format_rupiah),
            "Susut & Selisih": (laba_lini["nilai_susut"] + laba_lini["kerugian_selisih"]).apply(format_rupiah),
            "Keuntungan Bersih": laba_lini["laba_rekonsiliasi"].apply(format_rupiah),
        })
        st.dataframe(komponen_tampil, width="stretch", hide_index=True)
