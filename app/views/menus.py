"""
menus.py — 4 Menu Utama Dashboard A&S Farm menggunakan st.tabs (tanpa emoji).
"""

from __future__ import annotations

import streamlit as st

from app.views import (
    p01_unggah,
    p02_ringkasan,
    p03_kartu_lini,
    p04_rekonsiliasi_stok,
    p05_transfer,
    p06_laba,
    p07_parameter,
    p08_ekspor,
)


def render_ringkasan_usaha() -> None:
    """Menu 1: Ringkasan Usaha (Gambaran Umum + Kinerja per Lini)."""
    st.title("Ringkasan Usaha")
    tab1, tab2 = st.tabs(["Gambaran Umum", "Kinerja per Lini"])
    with tab1:
        p02_ringkasan.render(embedded=True)
    with tab2:
        p03_kartu_lini.render(embedded=True)


def render_laba_biaya() -> None:
    """Menu 2: Laba & Biaya Usaha (Perbandingan Laba + Rincian Transaksi & Biaya)."""
    st.title("Laba & Biaya Usaha")
    tab1, tab2 = st.tabs(["Perbandingan Laba", "Rincian Transaksi & Biaya"])
    with tab1:
        p06_laba.render_perbandingan(embedded=True)
    with tab2:
        p06_laba.render_rincian_biaya(embedded=True)


def render_stok_pemakaian() -> None:
    """Menu 3: Cek Stok & Pemakaian (Audit Stok Fisik + Pemakaian Antar Lini)."""
    st.title("Cek Stok & Pemakaian")
    tab1, tab2 = st.tabs(["Audit Stok Fisik", "Pemakaian Antar Lini"])
    with tab1:
        p04_rekonsiliasi_stok.render(embedded=True)
    with tab2:
        p05_transfer.render(embedded=True)


def render_kelola_data() -> None:
    """Menu 4: Kelola Data & Pengaturan (Unggah Excel + Aturan Hitung + Unduh Laporan)."""
    st.title("Kelola Data & Pengaturan")
    tab1, tab2, tab3 = st.tabs(["Unggah Data Excel", "Aturan Hitung", "Unduh Laporan"])
    with tab1:
        p01_unggah.render(embedded=True)
    with tab2:
        p07_parameter.render(embedded=True)
    with tab3:
        p08_ekspor.render(embedded=True)
