"""
p08_ekspor.py — Unduh Laporan Excel & PDF (tanpa emoji).
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.db import close_conn, read_sql_df
from app.core.etl import DB_PATH, get_connection
from app.core.report import ekspor_excel, ekspor_pdf
from app.core.ui_theme import render_empty_state


def render(embedded: bool = False):
    if not embedded:
        st.title("Unduh Laporan")

    if not st.session_state.get("data_siap"):
        render_empty_state()
        return

    st.markdown(
        "Unduh laporan usaha A&S Farm dalam format **Excel (.xlsx)** untuk diolah lebih lanjut "
        "atau **PDF (.pdf)** untuk dicetak dan dibagikan ke pemilik."
    )

    tanggal_str = datetime.now().strftime("%Y%m%d_%H%M")
    st.markdown("---")
    col1, col2 = st.columns(2)

    with col1:
        st.markdown("#### Laporan Excel")
        st.markdown(
            """
            Berisi lembar kerja lengkap:
            - **Ringkasan** — Angka utama penjualan, keuntungan, dan stok
            - **Laba_Lini** — Keuntungan bersih per lini per bulan
            - **Anomali** — Seluruh catatan stok bermasalah
            - **Selisih_Stok** — Rincian selisih stok fisik
            - **Transfer** — Catatan pemakaian antar lini
            """
        )
        conn = get_connection(DB_PATH)
        try:
            excel_bytes = ekspor_excel(conn)
            st.download_button(
                label="Unduh Laporan Excel (.xlsx)",
                data=excel_bytes,
                file_name=f"laporan_as_farm_{tanggal_str}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
                width="stretch",
            )
        except Exception as e:
            st.error(f"Gagal membuat laporan Excel: {e}")
        finally:
            close_conn(conn)

    with col2:
        st.markdown("#### Laporan PDF (Ringkasan Cetak)")
        st.markdown(
            """
            Ringkasan siap cetak 1-2 halaman berisi:
            - **Ringkasan Utama** — Total penjualan, keuntungan, margin, dan catatan stok
            - **Tabel Keuntungan per Lini** — Perbandingan tiap lini usaha
            - **10 Catatan Stok Prioritas** — Daftar barang yang perlu segera dicek
            """
        )
        conn = get_connection(DB_PATH)
        try:
            pdf_bytes = ekspor_pdf(conn)
            st.download_button(
                label="Unduh Laporan PDF (.pdf)",
                data=pdf_bytes,
                file_name=f"laporan_as_farm_{tanggal_str}.pdf",
                mime="application/pdf",
                type="primary",
                width="stretch",
            )
        except ImportError:
            st.error("ReportLab belum terpasang. Jalankan: pip install reportlab")
        except Exception as e:
            st.error(f"Gagal membuat laporan PDF: {e}")
        finally:
            close_conn(conn)

    st.markdown("---")
    with st.expander("Pratinjau Data yang Akan Diekspor"):
        conn = get_connection(DB_PATH)
        try:
            tab1, tab2, tab3 = st.tabs(["Keuntungan per Lini", "Catatan Stok Bermasalah", "Pemakaian Antar Lini"])

            with tab1:
                df = read_sql_df(
                    "SELECT * FROM hasil_laba WHERE skenario='POKOK' ORDER BY lini, periode LIMIT 50",
                    conn,
                )
                st.dataframe(df, width="stretch", hide_index=True)

            with tab2:
                df2 = read_sql_df(
                    "SELECT * FROM hasil_anomali ORDER BY tingkat DESC, jenis LIMIT 50",
                    conn,
                )
                st.dataframe(df2, width="stretch", hide_index=True)

            with tab3:
                df3 = read_sql_df("SELECT * FROM fact_transfer ORDER BY tanggal LIMIT 50", conn)
                st.dataframe(df3, width="stretch", hide_index=True)
        except Exception as e:
            st.warning(f"Pratinjau tidak dapat dimuat: {e}")
        finally:
            close_conn(conn)
