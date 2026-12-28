"""
p02_ringkasan.py — Gambaran Umum Ringkasan Usaha (tanpa emoji, bahasa awam, grafik adaptif 1-bulan).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.db import close_conn, read_sql_df
from app.core.etl import DB_PATH, get_connection
from app.core.formatting import format_persen, format_rupiah, singkat_rupiah
from app.core.schema import WARNA_LINI
from app.core.ui_theme import (
    apply_plotly_theme,
    get_active_theme,
    render_empty_state,
    render_insight_box,
    render_kpi_card,
)


@st.cache_data(ttl=300)
def _load_data() -> dict:
    conn = get_connection(DB_PATH)
    try:
        laba = read_sql_df("SELECT * FROM hasil_laba WHERE skenario='POKOK'", conn)
        anomali = read_sql_df("SELECT jenis, tingkat, periode FROM hasil_anomali", conn)
        penjualan = read_sql_df(
            "SELECT lini, periode, SUM(total_nilai) AS pendapatan FROM fact_penjualan "
            "WHERE pembeli_tipe='LUAR' GROUP BY lini, periode",
            conn,
        )
        return {"laba": laba, "anomali": anomali, "penjualan": penjualan}
    except Exception:
        return {"laba": pd.DataFrame(), "anomali": pd.DataFrame(), "penjualan": pd.DataFrame()}
    finally:
        close_conn(conn)


def _filter_df(df: pd.DataFrame) -> pd.DataFrame:
    """Terapkan filter periode dan lini dari session_state."""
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


def render(embedded: bool = False):
    if not embedded:
        st.title("Ringkasan Usaha")

    if not st.session_state.get("data_siap"):
        render_empty_state()
        return

    data = _load_data()
    laba = _filter_df(data["laba"].copy())
    anomali = _filter_df(data["anomali"].copy())
    penjualan = _filter_df(data["penjualan"].copy())

    total_penjualan = float(laba["pendapatan_eksternal"].sum()) if not laba.empty else 0.0
    keuntungan_bersih = float(laba["laba_rekonsiliasi"].sum()) if not laba.empty else 0.0
    margin = (keuntungan_bersih / total_penjualan * 100) if total_penjualan != 0 else 0.0
    selisih_pemilik = (
        float(laba["selisih_laba"].dropna().abs().sum())
        if not laba.empty and "selisih_laba" in laba.columns and laba["selisih_laba"].notna().any()
        else None
    )
    n_masalah = len(anomali) if not anomali.empty else 0

    # ── 4 Kartu KPI Utama yang Lega & Bahasa Awam ───────────────────────────
    c1, c2, c3, c4 = st.columns(4)
    render_kpi_card(
        c1,
        "Total Penjualan",
        singkat_rupiah(total_penjualan),
        f"Penjualan ke pembeli luar ({format_rupiah(total_penjualan)})",
    )
    render_kpi_card(
        c2,
        "Keuntungan Bersih",
        singkat_rupiah(keuntungan_bersih),
        f"Margin keuntungan {format_persen(margin)} dari total penjualan",
    )
    render_kpi_card(
        c3,
        "Selisih Catatan Pemilik",
        singkat_rupiah(selisih_pemilik),
        "Selisih catatan pemilik dibanding hitungan sistem",
    )
    ket_stok = "Semua stok sesuai" if n_masalah == 0 else f"Ada {n_masalah} catatan perlu dicek"
    render_kpi_card(
        c4,
        "Catatan Stok Bermasalah",
        str(n_masalah),
        ket_stok,
    )

    if not st.session_state.get("konsistensi_laba", True):
        st.error(st.session_state.get("pesan_konsistensi", ""))

    # ── Kotak Kalimat Ringkasan Kondisi Usaha ───────────────────────────────
    n_bulan = int(laba["periode"].nunique()) if not laba.empty and "periode" in laba.columns else 0
    waktu_label = "bulan ini" if n_bulan <= 1 else f"{n_bulan} bulan terakhir"

    if not penjualan.empty:
        top_row = penjualan.groupby("lini")["pendapatan"].sum().sort_values(ascending=False)
        top_lini = str(top_row.index[0]).title()
        top_val = singkat_rupiah(float(top_row.iloc[0]))
        status_kalimat = (
            "Semua catatan stok sesuai."
            if n_masalah == 0
            else f"Terdapat {n_masalah} catatan stok yang perlu dicek di menu Cek Stok & Pemakaian."
        )
        ringkasan_kalimat = (
            f"Penjualan terbesar {waktu_label} berasal dari lini <b>{top_lini}</b> sebesar "
            f"<b>{top_val}</b>, dengan keuntungan bersih keseluruhan <b>{singkat_rupiah(keuntungan_bersih)}</b>. "
            f"{status_kalimat}"
        )
    else:
        ringkasan_kalimat = (
            f"Keuntungan bersih keseluruhan {waktu_label} tercatat sebesar "
            f"<b>{singkat_rupiah(keuntungan_bersih)}</b>."
        )

    render_insight_box("Ringkasan Kondisi Usaha", ringkasan_kalimat)

    st.markdown("---")

    # ── Visualisasi Utama (Adaptif 1 Bulan vs Multi-Bulan) ──────────────────
    col_left, col_right = st.columns([1, 1])

    if n_bulan <= 1:
        # Mode 1 Bulan: hindari line chart 1 titik, tampilkan Donut Kontribusi & Bar Perbandingan Lini
        with col_left:
            st.markdown("#### Kontribusi Penjualan per Lini")
            if not penjualan.empty:
                pj_lini = penjualan.groupby("lini")["pendapatan"].sum().reset_index()
                fig_donut = px.pie(
                    pj_lini,
                    names="lini",
                    values="pendapatan",
                    hole=0.52,
                    color="lini",
                    color_discrete_map=WARNA_LINI,
                )
                fig_donut.update_traces(
                    textinfo="percent+label",
                    hovertemplate="<b>%{label}</b><br>Penjualan: Rp%{value:,.0f} (%{percent})<extra></extra>",
                )
                apply_plotly_theme(fig_donut, height=360, showlegend=True)
                fig_donut.update_layout(margin=dict(t=20, b=10, l=10, r=10))
                st.plotly_chart(fig_donut, width="stretch", theme=None)
            else:
                st.info("Belum ada data penjualan pada periode ini.")

        with col_right:
            st.markdown("#### Perbandingan Keuntungan Bersih per Lini")
            if not laba.empty:
                laba_lini = laba.groupby("lini")["laba_rekonsiliasi"].sum().reset_index()
                vals = pd.to_numeric(laba_lini["laba_rekonsiliasi"], errors="coerce").fillna(0.0)
                y_min = min(0.0, float(vals.min()))
                y_max = max(0.0, float(vals.max()))
                span = max(y_max - y_min, 1000.0)
                pad = span * 0.22
                y_range = [y_min - pad if y_min < 0 else 0.0, y_max + pad]
                zero_line_col = "#475569" if get_active_theme() == "Gelap" else "#94A3B8"

                fig_bar = px.bar(
                    laba_lini,
                    x="lini",
                    y="laba_rekonsiliasi",
                    color="lini",
                    color_discrete_map=WARNA_LINI,
                    labels={"lini": "Lini Usaha", "laba_rekonsiliasi": "Keuntungan Bersih (Rp)"},
                    text=vals.apply(singkat_rupiah),
                )
                fig_bar.update_traces(
                    textposition="outside",
                    cliponaxis=False,
                    hovertemplate="<b>%{x}</b><br>Keuntungan Bersih: Rp%{y:,.0f}<extra></extra>",
                )
                fig_bar.add_hline(y=0, line_width=1.5, line_color=zero_line_col)
                apply_plotly_theme(fig_bar, height=380, showlegend=False)
                fig_bar.update_layout(
                    margin=dict(l=70, r=20, t=35, b=40),
                    yaxis=dict(
                        range=y_range,
                        automargin=True,
                        zeroline=True,
                        zerolinewidth=1.5,
                        zerolinecolor=zero_line_col,
                    ),
                    xaxis=dict(automargin=True),
                )
                st.plotly_chart(fig_bar, width="stretch", theme=None)
            else:
                st.info("Belum ada data keuntungan pada periode ini.")
    else:
        # Mode Multi-Bulan: Stacked Bar Penjualan per Bulan & Tren Keuntungan Bersih per Bulan
        with col_left:
            st.markdown("#### Penjualan per Lini per Bulan")
            if not penjualan.empty and "periode" in penjualan.columns:
                fig = px.bar(
                    penjualan,
                    x="periode",
                    y="pendapatan",
                    color="lini",
                    color_discrete_map=WARNA_LINI,
                    barmode="stack",
                    labels={"periode": "Bulan", "pendapatan": "Total Penjualan (Rp)", "lini": "Lini Usaha"},
                    custom_data=["lini"],
                )
                fig.update_traces(
                    hovertemplate="<b>%{customdata[0]}</b><br>Bulan: %{x}<br>Penjualan: Rp%{y:,.0f}<extra></extra>"
                )
                apply_plotly_theme(fig, height=360, showlegend=True)
                fig.update_layout(legend_title_text="Lini Usaha", margin=dict(l=70, r=20, t=30, b=40))
                st.plotly_chart(fig, width="stretch", theme=None)
            else:
                st.info("Tidak ada data penjualan untuk ditampilkan.")

        with col_right:
            st.markdown("#### Tren Keuntungan Bersih per Bulan")
            if not laba.empty and "periode" in laba.columns:
                laba_per_bln = laba.groupby("periode")["laba_rekonsiliasi"].sum().reset_index()
                laba_per_bln.columns = ["periode", "laba"]

                fig2 = go.Figure()
                fig2.add_trace(
                    go.Scatter(
                        x=laba_per_bln["periode"],
                        y=laba_per_bln["laba"],
                        mode="lines+markers",
                        line=dict(color="#0F766E", width=3),
                        marker=dict(size=9),
                        name="Keuntungan Bersih",
                        hovertemplate="Bulan: %{x}<br>Keuntungan Bersih: Rp%{y:,.0f}<extra></extra>",
                    )
                )
                fig2.add_hline(y=0, line_dash="dot", line_color="#94A3B8", annotation_text="Titik Impas")
                apply_plotly_theme(fig2, height=360, showlegend=False)
                fig2.update_layout(
                    xaxis_title="Bulan",
                    yaxis_title="Keuntungan Bersih (Rp)",
                    margin=dict(l=70, r=20, t=30, b=40),
                )
                st.plotly_chart(fig2, width="stretch", theme=None)
            else:
                st.info("Tidak ada data keuntungan untuk ditampilkan.")

    # ── Ringkasan Keuntungan & Catatan per Lini ─────────────────────────────
    if not laba.empty:
        st.markdown("---")
        st.markdown("#### Ringkasan Performa per Lini Usaha")
        ringkas_lini = (
            laba.groupby("lini")
            .agg(
                total_penjualan=("pendapatan_eksternal", "sum"),
                pemakaian_internal=("pendapatan_internal", "sum"),
                keuntungan_bersih=("laba_rekonsiliasi", "sum"),
                catatan_pemilik=("laba_dilaporkan", lambda s: s.sum(min_count=1)),
                selisih=("selisih_laba", lambda s: s.sum(min_count=1)),
            )
            .reset_index()
        )
        tampil = pd.DataFrame({
            "Lini Usaha": ringkas_lini["lini"],
            "Total Penjualan": ringkas_lini["total_penjualan"].apply(format_rupiah),
            "Nilai Kirim Internal": ringkas_lini["pemakaian_internal"].apply(format_rupiah),
            "Keuntungan Bersih": ringkas_lini["keuntungan_bersih"].apply(format_rupiah),
            "Catatan Pemilik": ringkas_lini["catatan_pemilik"].apply(lambda v: "-" if pd.isna(v) else format_rupiah(v)),
            "Selisih Catatan Pemilik": ringkas_lini["selisih"].apply(lambda v: "-" if pd.isna(v) else format_rupiah(v)),
        })
        st.dataframe(tampil, width="stretch", hide_index=True)
