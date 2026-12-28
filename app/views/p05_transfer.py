"""
p05_transfer.py — Pemakaian Pakan & Vitamin Antar Lini (tanpa emoji).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.db import close_conn, read_sql_df
from app.core.etl import DB_PATH, get_connection
from app.core.formatting import format_rupiah, format_tanggal, label_tingkat
from app.core.schema import WARNA_LINI
from app.core.ui_theme import apply_plotly_theme, get_theme_tokens, render_empty_state


@st.cache_data(ttl=300)
def _load_transfer() -> pd.DataFrame:
    conn = get_connection(DB_PATH)
    try:
        return read_sql_df("SELECT * FROM fact_transfer ORDER BY tanggal", conn)
    except Exception:
        return pd.DataFrame()
    finally:
        close_conn(conn)


@st.cache_data(ttl=300)
def _load_anomali_b() -> pd.DataFrame:
    conn = get_connection(DB_PATH)
    try:
        return read_sql_df(
            "SELECT * FROM hasil_anomali WHERE jenis='TRANSFER_TIDAK_COCOK' ORDER BY periode",
            conn,
        )
    except Exception:
        return pd.DataFrame()
    finally:
        close_conn(conn)


def render(embedded: bool = False):
    if not embedded:
        st.title("Pemakaian Antar Lini")

    if not st.session_state.get("data_siap"):
        render_empty_state()
        return

    transfer_df = _load_transfer()
    anomali_b = _load_anomali_b()
    tok = get_theme_tokens()

    p_start = st.session_state.get("filter_periode_start")
    p_end = st.session_state.get("filter_periode_end")
    lini_filter = st.session_state.get("filter_lini", [])

    if not transfer_df.empty and "periode" in transfer_df.columns:
        if p_start:
            transfer_df = transfer_df[transfer_df["periode"] >= p_start]
        if p_end:
            transfer_df = transfer_df[transfer_df["periode"] <= p_end]
    if lini_filter and not transfer_df.empty:
        transfer_df = transfer_df[
            transfer_df["lini_asal"].isin(lini_filter) | transfer_df["lini_tujuan"].isin(lini_filter)
        ]

    if not anomali_b.empty and "periode" in anomali_b.columns:
        if p_start:
            anomali_b = anomali_b[anomali_b["periode"] >= p_start]
        if p_end:
            anomali_b = anomali_b[anomali_b["periode"] <= p_end]
    if lini_filter and not anomali_b.empty and "lini" in anomali_b.columns:
        anomali_b = anomali_b[anomali_b["lini"].isin(lini_filter)]

    st.markdown("#### Aliran Pemakaian Pakan & Vitamin Antar Lini")

    if not transfer_df.empty:
        sankey_data = (
            transfer_df[transfer_df["sisi"] == "KELUAR"]
            .groupby(["lini_asal", "lini_tujuan"])
            .agg(volume=("qty_dasar", "sum"), nilai=("nilai", "sum"))
            .reset_index()
        )
        sankey_data = sankey_data[pd.to_numeric(sankey_data["volume"], errors="coerce").fillna(0) > 0]

        if not sankey_data.empty:
            lini_semua = list(dict.fromkeys(sankey_data["lini_asal"].tolist() + sankey_data["lini_tujuan"].tolist()))
            lini_idx = {l: i for i, l in enumerate(lini_semua)}
            warna_node = [WARNA_LINI.get(l, "#6B7280") for l in lini_semua]

            fig = go.Figure(
                go.Sankey(
                    arrangement="snap",
                    node=dict(
                        pad=18,
                        thickness=22,
                        line=dict(color=tok["border_strong"], width=1),
                        label=lini_semua,
                        color=warna_node,
                    ),
                    link=dict(
                        source=[lini_idx[r["lini_asal"]] for _, r in sankey_data.iterrows()],
                        target=[lini_idx[r["lini_tujuan"]] for _, r in sankey_data.iterrows()],
                        value=sankey_data["volume"].tolist(),
                        customdata=sankey_data["nilai"].apply(lambda x: format_rupiah(x)).tolist(),
                        hovertemplate=(
                            "%{source.label} -> %{target.label}<br>"
                            "Volume: %{value:,.1f}<br>"
                            "Nilai: %{customdata}<extra></extra>"
                        ),
                        color=["rgba(15, 118, 110, 0.28)"] * len(sankey_data),
                    ),
                )
            )
            apply_plotly_theme(fig, height=380)
            fig.update_layout(margin=dict(t=15, b=10, l=10, r=10))
            st.plotly_chart(fig, width="stretch", theme=None)
        else:
            st.info("Tidak ada aliran transfer keluar untuk ditampilkan.")
    else:
        st.info("Belum ada data pemakaian antar lini.")

    st.markdown("---")
    st.markdown("#### Pencocokan Catatan Keluar & Masuk")

    col_tab1, col_tab2 = st.tabs(["Semua Pemakaian Internal", "Catatan Tidak Cocok"])

    with col_tab1:
        if not transfer_df.empty:
            anom_rows = set()
            if not anomali_b.empty:
                if "_row" in anomali_b.columns:
                    for rv in anomali_b["_row"].dropna():
                        anom_rows.update(s.strip() for s in str(rv).split("|") if s.strip())
                if "rows_terkait" in anomali_b.columns:
                    for rt in anomali_b["rows_terkait"].dropna():
                        try:
                            parsed = json.loads(str(rt))
                            if isinstance(parsed, list):
                                anom_rows.update(str(x).strip() for x in parsed)
                        except Exception:
                            anom_rows.update(s.strip() for s in str(rt).split("|") if s.strip())

            df_show = transfer_df.copy()
            if "_row" in df_show.columns:
                df_show["status"] = df_show["_row"].apply(
                    lambda r: "[Perlu Dicek]" if pd.notna(r) and str(r).strip() in anom_rows else "[Sesuai]"
                )
            df_show["tanggal_fmt"] = df_show["tanggal"].apply(format_tanggal)
            df_show["nilai_fmt"] = df_show["nilai"].apply(format_rupiah)

            tampil_cols = [
                c
                for c in [
                    "tanggal_fmt", "id_item", "sisi", "lini_asal", "lini_tujuan",
                    "qty_dasar", "satuan_original", "nilai_fmt", "no_ref", "status", "_row",
                ]
                if c in df_show.columns
            ]
            st.dataframe(
                df_show[tampil_cols].rename(
                    columns={
                        "tanggal_fmt": "Tanggal",
                        "id_item": "Kode Barang",
                        "sisi": "Sisi",
                        "lini_asal": "Dari Lini",
                        "lini_tujuan": "Dipakai Lini",
                        "qty_dasar": "Jumlah (Dasar)",
                        "satuan_original": "Satuan Input",
                        "nilai_fmt": "Nilai (Rp)",
                        "no_ref": "No. Ref",
                        "status": "Status",
                        "_row": "Baris Excel",
                    }
                ),
                width="stretch",
                hide_index=True,
                height=380,
            )
        else:
            st.info("Tidak ada data pemakaian antar lini.")

    with col_tab2:
        if not anomali_b.empty:
            st.metric("Catatan Tidak Cocok", len(anomali_b))
            df_b = anomali_b.copy()
            df_b["tingkat"] = df_b["tingkat"].apply(label_tingkat)
            tampil_b = [
                c
                for c in ["tingkat", "id_item", "lini", "periode", "selisih", "keterangan", "_row"]
                if c in df_b.columns
            ]
            st.dataframe(
                df_b[tampil_b].rename(
                    columns={
                        "tingkat": "Status",
                        "id_item": "Kode Barang",
                        "lini": "Lini",
                        "periode": "Bulan",
                        "selisih": "Selisih Jumlah",
                        "keterangan": "Penjelasan",
                        "_row": "Baris Excel",
                    }
                ),
                width="stretch",
                hide_index=True,
                height=380,
            )
        else:
            st.success("[Sesuai] Seluruh pemakaian pakan dan vitamin antar lini sudah cocok.")

    if not transfer_df.empty and "periode" in transfer_df.columns:
        st.markdown("---")
        st.markdown("#### Ringkasan Pemakaian Internal per Bulan")
        count_col = "id" if "id" in transfer_df.columns else ("_row" if "_row" in transfer_df.columns else "tanggal")
        stat = (
            transfer_df[transfer_df["sisi"] == "KELUAR"]
            .groupby("periode")
            .agg(volume_total=("qty_dasar", "sum"), nilai_total=("nilai", "sum"), n_transaksi=(count_col, "count"))
            .reset_index()
        )
        if not stat.empty:
            stat["nilai_fmt"] = stat["nilai_total"].apply(format_rupiah)
            st.dataframe(
                stat[["periode", "volume_total", "nilai_fmt", "n_transaksi"]].rename(
                    columns={
                        "periode": "Bulan",
                        "volume_total": "Total Jumlah (Dasar)",
                        "nilai_fmt": "Total Nilai (Rp)",
                        "n_transaksi": "Jumlah Catatan",
                    }
                ),
                width="stretch",
                hide_index=True,
            )
