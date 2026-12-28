"""
p06_laba.py — Laba & Biaya Usaha (tanpa emoji, bahasa awam, dukungan Light/Dark Mode).
Menyediakan tampilan Perbandingan Laba serta Rincian Transaksi & Biaya.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.db import close_conn, list_tables, read_sql_df, rollback_conn
from app.core.etl import DB_PATH, get_connection
from app.core.formatting import format_persen, format_rupiah, format_tanggal
from app.core.schema import WARNA_LINI
from app.core.ui_theme import apply_plotly_theme, render_empty_state, render_kpi_card

logger = logging.getLogger(__name__)
LINI_LIST = ["AYAM", "TELUR", "PAKAN", "VITAMIN"]


@st.cache_data(ttl=300)
def _load_laba(skenario: str) -> pd.DataFrame:
    conn = get_connection(DB_PATH)
    try:
        return read_sql_df(
            "SELECT * FROM hasil_laba WHERE skenario = ? ORDER BY lini, periode",
            conn,
            params=(skenario,),
        )
    except Exception:
        return pd.DataFrame()
    finally:
        close_conn(conn)


@st.cache_data(ttl=300)
def _load_biaya_detail() -> tuple[pd.DataFrame, pd.DataFrame]:
    conn = get_connection(DB_PATH)
    try:
        tables = list_tables(conn)
        df_b = pd.DataFrame()
        df_al = pd.DataFrame()
        if "fact_biaya" in tables:
            try:
                df_b = read_sql_df("SELECT * FROM fact_biaya ORDER BY tanggal", conn)
            except Exception as exc:
                rollback_conn(conn)
                logger.warning("Gagal membaca fact_biaya: %s", exc)
        if "hasil_alokasi" in tables:
            try:
                df_al = read_sql_df("SELECT * FROM hasil_alokasi ORDER BY periode, jenis_biaya, lini", conn)
            except Exception as exc:
                rollback_conn(conn)
                logger.warning("Gagal membaca hasil_alokasi: %s", exc)
        return df_b, df_al
    finally:
        close_conn(conn)


def _num(row, key: str) -> float:
    """Ambil nilai numerik aman dari baris DataFrame/dict (ubah None/NaN menjadi 0.0)."""
    val = row.get(key, 0.0)
    if val is None or pd.isna(val):
        return 0.0
    try:
        return float(val)
    except Exception:
        return 0.0


def _apply_global_filters(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    p_start = st.session_state.get("filter_periode_start")
    p_end = st.session_state.get("filter_periode_end")
    lini_filter = st.session_state.get("filter_lini", [])
    if "periode" in df.columns:
        if p_start:
            df = df[df["periode"] >= p_start]
        if p_end:
            df = df[df["periode"] <= p_end]
    if lini_filter and "lini" in df.columns:
        df = df[df["lini"].isin(lini_filter)]
    return df


def render_perbandingan(embedded: bool = False):
    if not embedded:
        st.title("Laba & Biaya Usaha")

    if not st.session_state.get("data_siap"):
        render_empty_state()
        return

    if not st.session_state.get("konsistensi_laba", True):
        st.error(st.session_state.get("pesan_konsistensi", ""))

    skenario_label = st.radio(
        "Cara Hitung Harga Pakan & Vitamin yang Dipakai Sendiri:",
        options=["Harga Pokok (Modal)", "Harga Jual Pasar"],
        horizontal=True,
        key="laba_skenario_toggle_label",
        help=(
            "Harga Pokok (Modal): pakan/vitamin internal dinilai sesuai harga beli rata-rata. "
            "Harga Jual Pasar: dinilai sesuai harga jual ke pembeli luar."
        ),
    )
    skenario = "POKOK" if skenario_label.startswith("Harga Pokok") else "PASAR"

    laba_df = _apply_global_filters(_load_laba(skenario).copy())
    if laba_df.empty:
        st.info("Tidak ada data keuntungan untuk periode atau lini yang dipilih.")
        return

    st.markdown("#### Catatan Pemilik vs Hitungan Sistem per Lini")

    agg_laba = (
        laba_df.groupby("lini")
        .agg(
            laba_rekonsiliasi=("laba_rekonsiliasi", "sum"),
            laba_dilaporkan=("laba_dilaporkan", lambda s: s.sum(min_count=1)),
            selisih_laba=("selisih_laba", lambda s: s.sum(min_count=1)),
        )
        .reset_index()
    )
    agg_laba["selisih_persen"] = agg_laba.apply(
        lambda r: (
            (float(r["selisih_laba"]) / float(r["laba_dilaporkan"]) * 100.0)
            if pd.notna(r["laba_dilaporkan"]) and pd.notna(r["selisih_laba"]) and float(r["laba_dilaporkan"]) != 0.0
            else None
        ),
        axis=1,
    )

    df_show = pd.DataFrame({
        "Lini Usaha": agg_laba["lini"],
        "Keuntungan (Hitungan Sistem)": agg_laba["laba_rekonsiliasi"].apply(format_rupiah),
        "Catatan Pemilik": agg_laba["laba_dilaporkan"].apply(lambda v: "-" if pd.isna(v) else format_rupiah(v)),
        "Selisih Catatan Pemilik": agg_laba["selisih_laba"].apply(lambda v: "-" if pd.isna(v) else format_rupiah(v)),
        "Selisih (%)": agg_laba["selisih_persen"].apply(format_persen),
    })
    st.dataframe(df_show, width="stretch", hide_index=True)

    st.markdown("---")
    st.markdown("#### Alur Pembentukan Keuntungan Bersih per Lini")

    lini_opsi = [l for l in LINI_LIST if l in laba_df["lini"].unique()] or LINI_LIST
    lini_pilih = st.selectbox("Pilih Lini Usaha", options=lini_opsi, key="waterfall_lini")
    _render_waterfall(laba_df, lini_pilih, skenario_label)

    st.markdown("---")
    st.markdown("#### Selisih Catatan Pemilik per Lini")

    fig = go.Figure()
    sl_vals = []
    for _, r in agg_laba.iterrows():
        lini = r["lini"]
        sl = float(r["selisih_laba"]) if pd.notna(r.get("selisih_laba")) else 0.0
        sl_vals.append(sl)
        fig.add_trace(
            go.Bar(
                name=lini,
                x=[lini],
                y=[sl],
                marker_color=WARNA_LINI.get(lini, "#6B7280"),
                text=[format_rupiah(sl)],
                textposition="outside",
                cliponaxis=False,
                hovertemplate=f"<b>{lini}</b><br>Selisih: Rp%{{y:,.0f}}<extra></extra>",
            )
        )
    y_min_sl = min([0.0] + sl_vals)
    y_max_sl = max([0.0] + sl_vals)
    span_sl = max(y_max_sl - y_min_sl, 1000.0)
    pad_sl = span_sl * 0.22
    y_range_sl = [y_min_sl - pad_sl if y_min_sl < 0 else 0.0, y_max_sl + pad_sl]

    fig.add_hline(y=0, line_dash="dot", line_color="#94A3B8")
    apply_plotly_theme(fig, height=360, showlegend=False)
    fig.update_layout(
        xaxis_title="Lini Usaha",
        yaxis_title="Selisih (Rp)",
        yaxis=dict(range=y_range_sl, automargin=True),
        margin=dict(l=70, r=20, t=35, b=40),
    )
    st.plotly_chart(fig, width="stretch", theme=None)


def render_rincian_biaya(embedded: bool = False):
    if not embedded:
        st.title("Rincian Transaksi & Biaya")

    if not st.session_state.get("data_siap"):
        render_empty_state()
        return

    skenario = "POKOK"
    laba_df = _apply_global_filters(_load_laba(skenario).copy())
    df_biaya, df_alokasi = _load_biaya_detail()

    p_start = st.session_state.get("filter_periode_start")
    p_end = st.session_state.get("filter_periode_end")
    if not df_biaya.empty and "periode" in df_biaya.columns:
        if p_start:
            df_biaya = df_biaya[df_biaya["periode"] >= p_start]
        if p_end:
            df_biaya = df_biaya[df_biaya["periode"] <= p_end]
    if not df_alokasi.empty and "periode" in df_alokasi.columns:
        if p_start:
            df_alokasi = df_alokasi[df_alokasi["periode"] >= p_start]
        if p_end:
            df_alokasi = df_alokasi[df_alokasi["periode"] <= p_end]

    # Ringkasan biaya operasional
    total_biaya_langsung = (
        float(df_biaya[df_biaya["lini_penanggung"] != "BERSAMA"]["nilai"].sum())
        if not df_biaya.empty
        else 0.0
    )
    total_biaya_bersama = (
        float(df_biaya[df_biaya["lini_penanggung"] == "BERSAMA"]["nilai"].sum())
        if not df_biaya.empty
        else 0.0
    )

    c1, c2, c3 = st.columns(3)
    render_kpi_card(c1, "Total Biaya Operasional", format_rupiah(total_biaya_langsung + total_biaya_bersama), "Seluruh biaya periode terpilih")
    render_kpi_card(c2, "Biaya Langsung Lini", format_rupiah(total_biaya_langsung), "Ditanggung langsung masing-masing lini")
    render_kpi_card(c3, "Biaya Bersama", format_rupiah(total_biaya_bersama), "Dibagi ke 4 lini sesuai aturan")

    st.markdown("---")
    st.markdown("#### Telusuri Komponen Laba & Transaksi Pembentuk")

    if not laba_df.empty:
        lini_opsi_dd = [l for l in LINI_LIST if l in laba_df["lini"].unique()] or LINI_LIST
        c_dd1, c_dd2 = st.columns(2)
        with c_dd1:
            lini_dd = st.selectbox("Pilih Lini Usaha", lini_opsi_dd, key="dd_lini")
        with c_dd2:
            periode_opts = sorted(laba_df["periode"].dropna().unique().tolist())
            periode_dd = st.selectbox("Pilih Bulan", periode_opts, key="dd_periode") if periode_opts else None

        if lini_dd and periode_dd:
            sub = laba_df[(laba_df["lini"] == lini_dd) & (laba_df["periode"] == periode_dd)]
            if not sub.empty:
                r = sub.iloc[0]
                komponen = {
                    "Penjualan ke Pembeli Luar": _num(r, "pendapatan_eksternal"),
                    "Kirim Pakan/Vitamin ke Lini Lain": _num(r, "pendapatan_internal"),
                    "Modal Barang Terjual (HPP)": -_num(r, "hpp"),
                    "Biaya Pakan/Vitamin Diterima": -_num(r, "biaya_transfer_masuk"),
                    "Biaya Operasional Langsung": -_num(r, "beban_langsung"),
                    "Bagian Biaya Bersama": -_num(r, "beban_bersama"),
                    "Susut Barang (Mati/Pecah/Rusak)": -_num(r, "nilai_susut"),
                    "Kerugian Selisih Stok": -_num(r, "kerugian_selisih"),
                    "Keuntungan Bersih (Hitungan Sistem)": _num(r, "laba_rekonsiliasi"),
                }
                df_dd = pd.DataFrame([
                    {"Komponen Perhitungan": k, "Nilai (Rp)": format_rupiah(v)} for k, v in komponen.items()
                ])
                st.dataframe(df_dd, width="stretch", hide_index=True)

                with st.expander("Lihat Daftar Transaksi Barang Pembentuk"):
                    conn = get_connection(DB_PATH)
                    try:
                        trans_dd = read_sql_df(
                            """
                            SELECT tanggal, jenis_transaksi, id_item, qty_dasar, nilai, lini_tujuan, no_ref, keterangan, _row
                            FROM fact_stok
                            WHERE lini = ? AND periode = ?
                            ORDER BY tanggal
                            LIMIT 150
                            """,
                            conn,
                            params=(lini_dd, periode_dd),
                        )
                    except Exception:
                        trans_dd = pd.DataFrame()
                    finally:
                        close_conn(conn)
                    if not trans_dd.empty:
                        trans_dd["tanggal"] = trans_dd["tanggal"].apply(format_tanggal)
                        trans_dd["nilai"] = trans_dd["nilai"].apply(format_rupiah)
                        st.dataframe(
                            trans_dd.rename(columns={
                                "tanggal": "Tanggal",
                                "jenis_transaksi": "Aktivitas",
                                "id_item": "Kode Barang",
                                "qty_dasar": "Jumlah (Dasar)",
                                "nilai": "Nilai (Rp)",
                                "lini_tujuan": "Lini Tujuan",
                                "no_ref": "No. Ref",
                                "keterangan": "Catatan",
                                "_row": "Baris Excel",
                            }),
                            width="stretch",
                            hide_index=True,
                        )
                    else:
                        st.info("Tidak ada transaksi barang pada lini dan bulan ini.")
            else:
                st.info("Tidak ada data untuk kombinasi lini dan bulan ini.")

    st.markdown("---")
    col_b1, col_b2 = st.columns(2)
    with col_b1:
        st.markdown("#### Catatan Biaya Operasional")
        if not df_biaya.empty:
            b_show = df_biaya.copy()
            b_show["tanggal"] = b_show["tanggal"].apply(format_tanggal)
            b_show["nilai"] = b_show["nilai"].apply(format_rupiah)
            st.dataframe(
                b_show[["tanggal", "jenis_biaya", "nilai", "lini_penanggung", "_row"]].rename(
                    columns={
                        "tanggal": "Tanggal",
                        "jenis_biaya": "Keterangan Biaya",
                        "nilai": "Nominal (Rp)",
                        "lini_penanggung": "Untuk Lini",
                        "_row": "Baris Excel",
                    }
                ),
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("Tidak ada data biaya operasional.")

    with col_b2:
        st.markdown("#### Hasil Pembagian Biaya Bersama")
        if not df_alokasi.empty:
            al_show = df_alokasi.copy()
            al_show["nilai_alokasi"] = al_show["nilai_alokasi"].apply(format_rupiah)
            st.dataframe(
                al_show.rename(
                    columns={
                        "periode": "Bulan",
                        "jenis_biaya": "Keterangan Biaya",
                        "lini": "Ditanggung Lini",
                        "nilai_alokasi": "Nominal (Rp)",
                    }
                ),
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("Tidak ada biaya bersama yang dibagi.")


def render(embedded: bool = False):
    render_perbandingan(embedded=embedded)


def _render_waterfall(laba_df: pd.DataFrame, lini: str, skenario_label: str):
    """Render grafik waterfall pembentukan keuntungan untuk satu lini."""
    sub = laba_df[laba_df["lini"] == lini]
    if sub.empty:
        st.info(f"Tidak ada data keuntungan untuk lini {lini}.")
        return

    cols_num = [
        "pendapatan_eksternal",
        "pendapatan_internal",
        "hpp",
        "biaya_transfer_masuk",
        "beban_langsung",
        "beban_bersama",
        "nilai_susut",
        "kerugian_selisih",
        "laba_rekonsiliasi",
    ]
    sub_num = sub.reindex(columns=cols_num).apply(pd.to_numeric, errors="coerce").fillna(0.0)
    agg = sub_num.sum()

    komponen = [
        ("Penjualan Luar", float(agg["pendapatan_eksternal"]), "relative"),
        ("Kirim Internal", float(agg["pendapatan_internal"]), "relative"),
        ("Modal Barang", -float(agg["hpp"]), "relative"),
        ("Pakan/Vitamin Masuk", -float(agg["biaya_transfer_masuk"]), "relative"),
        ("Biaya Langsung", -float(agg["beban_langsung"]), "relative"),
        ("Biaya Bersama", -float(agg["beban_bersama"]), "relative"),
        ("Susut", -float(agg["nilai_susut"]), "relative"),
        ("Selisih Stok", -float(agg["kerugian_selisih"]), "relative"),
        ("Keuntungan Bersih", float(agg["laba_rekonsiliasi"]), "total"),
    ]

    # Hitung kumulatif waterfall agar rentang Y memiliki ruang label atas-bawah
    running = [0.0]
    cur_val = 0.0
    for _, val, tipe in komponen:
        if tipe == "relative":
            cur_val += val
            running.append(cur_val)
        else:
            running.append(val)
    y_min = min(running)
    y_max = max(running)
    span = max(y_max - y_min, 1000.0)
    pad = span * 0.22
    y_range = [y_min - pad if y_min < 0 else min(0.0, y_min) - pad * 0.1, y_max + pad]

    fig = go.Figure(
        go.Waterfall(
            name=f"Keuntungan {lini}",
            orientation="v",
            measure=[k[2] for k in komponen],
            x=[k[0] for k in komponen],
            y=[k[1] for k in komponen],
            text=[format_rupiah(k[1]) for k in komponen],
            textposition="outside",
            cliponaxis=False,
            connector=dict(line=dict(color="#94A3B8", dash="dot")),
            increasing=dict(marker_color="#059669"),
            decreasing=dict(marker_color="#DC2626"),
            totals=dict(marker_color=WARNA_LINI.get(lini, "#0F766E")),
            hovertemplate="%{x}<br>Rp%{y:,.0f}<extra></extra>",
        )
    )
    apply_plotly_theme(fig, height=430)
    fig.update_layout(
        title=f"Pembentukan Keuntungan Lini {lini} ({skenario_label})",
        xaxis_tickangle=-25,
        yaxis=dict(range=y_range, automargin=True),
        margin=dict(l=70, r=20, t=45, b=40),
    )
    st.plotly_chart(fig, width="stretch", theme=None)
