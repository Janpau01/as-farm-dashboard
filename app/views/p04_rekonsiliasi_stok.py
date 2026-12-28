"""
p04_rekonsiliasi_stok.py — Audit Stok Fisik & Catatan Stok Bermasalah (tanpa emoji).
"""

from __future__ import annotations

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
from app.core.formatting import format_rupiah, format_tanggal, label_jenis_anomali, label_tingkat
from app.core.ui_theme import apply_plotly_theme, render_empty_state, render_kpi_card


@st.cache_data(ttl=300)
def _load_anomali_stok() -> pd.DataFrame:
    conn = get_connection(DB_PATH)
    try:
        return read_sql_df(
            "SELECT * FROM hasil_anomali WHERE jenis IN ('SELISIH_STOK', 'MIXED_INVENTORY') ORDER BY tingkat DESC, periode",
            conn,
        )
    except Exception:
        return pd.DataFrame()
    finally:
        close_conn(conn)


@st.cache_data(ttl=300)
def _load_selisih_stok() -> pd.DataFrame:
    """Ambil data stok fisik per barang dari database."""
    conn = get_connection(DB_PATH)
    try:
        return read_sql_df(
            """
            SELECT
                fo.id_item,
                di.nama_item,
                di.lini,
                di.satuan_dasar,
                fo.qty_fisik_dasar AS stok_fisik,
                fo.tanggal AS tanggal_opname,
                fo._row
            FROM fact_opname fo
            JOIN dim_item di ON fo.id_item = di.id_item
            ORDER BY fo.id_item, fo.tanggal
            """,
            conn,
        )
    except Exception:
        return pd.DataFrame()
    finally:
        close_conn(conn)


def _load_transaksi_item(item_id: str) -> pd.DataFrame:
    """Load semua transaksi untuk satu item (drill-down)."""
    conn = get_connection(DB_PATH)
    try:
        return read_sql_df(
            """
            SELECT tanggal, jenis_transaksi, qty_dasar, satuan_original,
                   nilai, lini, lini_tujuan, no_ref, keterangan, _row
            FROM fact_stok
            WHERE id_item = ?
            ORDER BY tanggal
            """,
            conn,
            params=(item_id,),
        )
    except Exception:
        return pd.DataFrame()
    finally:
        close_conn(conn)


def render(embedded: bool = False):
    if not embedded:
        st.title("Audit Stok Fisik")

    if not st.session_state.get("data_siap"):
        render_empty_state()
        return

    anomali_df = _load_anomali_stok()
    stok_df = _load_selisih_stok()

    col_f1, col_f2 = st.columns(2)
    with col_f1:
        jenis_filter = st.multiselect(
            "Saring Jenis Catatan",
            options=["SELISIH_STOK", "MIXED_INVENTORY"],
            default=[],
            format_func=label_jenis_anomali,
            key="stok_jenis_filter",
        )
    with col_f2:
        tingkat_filter = st.multiselect(
            "Saring Tingkat Prioritas",
            options=["TINGGI", "SEDANG", "RENDAH"],
            default=[],
            format_func=label_tingkat,
            key="stok_tingkat_filter",
        )

    lini_filter = st.session_state.get("filter_lini", [])
    p_start = st.session_state.get("filter_periode_start")
    p_end = st.session_state.get("filter_periode_end")

    anom_tampil = anomali_df.copy() if not anomali_df.empty else pd.DataFrame()
    if not anom_tampil.empty and "periode" in anom_tampil.columns:
        if p_start:
            anom_tampil = anom_tampil[anom_tampil["periode"] >= p_start]
        if p_end:
            anom_tampil = anom_tampil[anom_tampil["periode"] <= p_end]
    if jenis_filter and not anom_tampil.empty:
        anom_tampil = anom_tampil[anom_tampil["jenis"].isin(jenis_filter)]
    if tingkat_filter and not anom_tampil.empty:
        anom_tampil = anom_tampil[anom_tampil["tingkat"].isin(tingkat_filter)]
    if lini_filter and not anom_tampil.empty:
        anom_tampil = anom_tampil[anom_tampil["lini"].isin(lini_filter)]

    n_total = len(anom_tampil)
    n_tinggi = int((anom_tampil["tingkat"] == "TINGGI").sum()) if not anom_tampil.empty else 0
    n_sedang = int((anom_tampil["tingkat"] == "SEDANG").sum()) if not anom_tampil.empty else 0
    n_rendah = int((anom_tampil["tingkat"] == "RENDAH").sum()) if not anom_tampil.empty else 0

    c1, c2, c3, c4 = st.columns(4)
    render_kpi_card(
        c1,
        "Catatan Stok Bermasalah",
        str(n_total),
        "Semua stok sesuai" if n_total == 0 else f"Ada {n_total} catatan perlu dicek",
    )
    render_kpi_card(c2, "Prioritas Tinggi", str(n_tinggi), "Status [Selisih Tinggi]")
    render_kpi_card(c3, "Prioritas Sedang", str(n_sedang), "Status [Perlu Dicek]")
    render_kpi_card(c4, "Prioritas Rendah", str(n_rendah), "Status [Normal]")

    st.markdown("#### Daftar Catatan Stok Bermasalah")
    if not anom_tampil.empty:
        df_show = anom_tampil.copy()
        df_show["tingkat"] = df_show["tingkat"].apply(label_tingkat)
        df_show["jenis"] = df_show["jenis"].apply(label_jenis_anomali)
        if "nilai_rp" in df_show.columns:
            df_show["nilai_rp_fmt"] = df_show["nilai_rp"].apply(format_rupiah)

        tampil_cols = [
            c for c in ["jenis", "tingkat", "id_item", "lini", "periode", "selisih", "nilai_rp_fmt", "keterangan", "sheet", "_row"]
            if c in df_show.columns
        ]

        col_rename = {
            "jenis": "Jenis Catatan",
            "tingkat": "Status",
            "id_item": "Kode Barang",
            "lini": "Lini",
            "periode": "Bulan",
            "selisih": "Selisih Unit",
            "nilai_rp_fmt": "Perkiraan Nilai (Rp)",
            "keterangan": "Penjelasan",
            "sheet": "Lembar Excel",
            "_row": "Baris Excel",
        }

        event = st.dataframe(
            df_show[tampil_cols].rename(columns=col_rename),
            width="stretch",
            on_select="rerun",
            selection_mode="single-row",
            height=340,
            hide_index=True,
        )

        if event and event.selection and event.selection.get("rows"):
            row_idx = int(event.selection["rows"][0])
            if 0 <= row_idx < len(anom_tampil):
                item_id = anom_tampil.iloc[row_idx]["id_item"]
                st.markdown(f"---\n#### Rincian Transaksi Barang `{item_id}`")
                df_trans = _load_transaksi_item(item_id)
                if not df_trans.empty:
                    df_trans["tanggal"] = df_trans["tanggal"].apply(format_tanggal)
                    df_trans["nilai"] = df_trans["nilai"].apply(format_rupiah)
                    st.dataframe(
                        df_trans.rename(columns={
                            "tanggal": "Tanggal",
                            "jenis_transaksi": "Aktivitas",
                            "qty_dasar": "Jumlah (Satuan Dasar)",
                            "satuan_original": "Satuan Input",
                            "nilai": "Nilai (Rp)",
                            "lini": "Lini",
                            "lini_tujuan": "Lini Tujuan",
                            "no_ref": "No. Ref",
                            "keterangan": "Catatan",
                            "_row": "Baris Excel",
                        }),
                        width="stretch",
                        hide_index=True,
                    )
                else:
                    st.info("Tidak ada transaksi ditemukan untuk barang ini.")
    else:
        st.success("[Sesuai] Tidak ada catatan stok bermasalah pada filter yang dipilih.")

    st.markdown("---")
    st.markdown("#### Perbandingan Stok Hitungan Sistem vs Stok Fisik")

    anom_selisih = anom_tampil[anom_tampil["jenis"] == "SELISIH_STOK"].copy() if not anom_tampil.empty else pd.DataFrame()

    if not anom_selisih.empty:
        nama_map = {}
        if not stok_df.empty and "id_item" in stok_df.columns and "nama_item" in stok_df.columns:
            nama_map = (
                stok_df[["id_item", "nama_item"]]
                .dropna(subset=["id_item"])
                .drop_duplicates("id_item")
                .set_index("id_item")["nama_item"]
                .to_dict()
            )

        chart_df = anom_selisih.copy()
        chart_df["stok_fisik"] = pd.to_numeric(
            chart_df["stok_fisik"] if "stok_fisik" in chart_df.columns else 0.0, errors="coerce"
        ).fillna(0.0)
        chart_df["selisih"] = pd.to_numeric(
            chart_df["selisih"] if "selisih" in chart_df.columns else 0.0, errors="coerce"
        ).fillna(0.0)
        if "stok_teoritis" in chart_df.columns:
            teo_num = pd.to_numeric(chart_df["stok_teoritis"], errors="coerce")
            chart_df["stok_teoritis"] = teo_num.fillna(chart_df["stok_fisik"] - chart_df["selisih"])
        else:
            chart_df["stok_teoritis"] = chart_df["stok_fisik"] - chart_df["selisih"]

        tgl_col = next((c for c in ("tanggal", "periode_akhir", "periode") if c in chart_df.columns), None)

        fig = go.Figure()
        x_labels = []
        y_teo = []
        y_fis = []
        colors_fis = []
        for _, r in chart_df.iterrows():
            nama_val = r.get("nama_item") if pd.notna(r.get("nama_item")) else nama_map.get(r["id_item"], r["id_item"])
            tgl_val = r.get(tgl_col) if tgl_col else None
            lbl = f"{nama_val} ({tgl_val})" if tgl_col and pd.notna(tgl_val) and str(tgl_val).strip() else str(nama_val)
            x_labels.append(lbl)
            y_teo.append(float(r["stok_teoritis"]))
            y_fis.append(float(r["stok_fisik"]))
            colors_fis.append("#DC2626" if float(r["selisih"]) < 0 else "#059669")

        fig.add_trace(
            go.Bar(
                name="Stok Hitungan Sistem",
                x=x_labels,
                y=y_teo,
                marker_color="#0284C7",
                hovertemplate="%{x}<br>Hitungan Sistem: %{y:,.1f}<extra></extra>",
            )
        )
        fig.add_trace(
            go.Bar(
                name="Stok Fisik Aktual",
                x=x_labels,
                y=y_fis,
                marker_color=colors_fis,
                hovertemplate="%{x}<br>Stok Fisik: %{y:,.1f}<extra></extra>",
            )
        )

        apply_plotly_theme(fig, height=380, showlegend=True)
        fig.update_layout(
            barmode="group",
            xaxis_title="Barang (Tanggal Cek)",
            yaxis_title="Jumlah (Satuan Dasar)",
            margin=dict(t=20, b=10),
        )
        st.plotly_chart(fig, width="stretch", theme=None)
        st.caption("Biru: Hitungan Sistem | Hijau: Fisik Surplus | Merah: Fisik Kurang")
    else:
        st.info("Tidak ada selisih stok fisik yang perlu digambarkan.")
