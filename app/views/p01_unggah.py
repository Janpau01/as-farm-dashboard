"""
p01_unggah.py — Unggah & Pemeriksaan Berkas Excel (tanpa emoji).
Mendukung Template Sederhana (4 sheet inti) dan Template Lengkap (10 sheet).
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.allocation import jalankan_alokasi
from app.core.db import close_conn, is_postgres_mode, rollback_conn
from app.core.etl import DB_PATH, get_connection, jalankan_etl, reset_db
from app.core.profit import jalankan_hitung_laba
from app.core.reconcile_stock import jalankan_rekonsiliasi_stok
from app.core.reconcile_transfer import jalankan_rekonsiliasi_transfer
from app.core.schema import (
    SHEET_OPSIONAL,
    SHEET_WAJIB,
    SIMPLE_OPTIONAL_SHEETS,
    SIMPLE_REQUIRED_SHEETS,
)
from app.core.ui_theme import clean_html, get_theme_tokens, render_empty_state
from app.core.validator import deteksi_format_excel
from app.templates.make_template import buat_template_excel
from app.templates.make_template_sederhana import buat_template_sederhana_excel


def _hapus_data_tersimpan() -> None:
    """Hapus seluruh data tersimpan (Supabase PostgreSQL / SQLite lokal) dan reset state sesi."""
    try:
        reset_db(DB_PATH)
    except Exception as exc:
        st.error(
            f"Gagal menghapus data tersimpan dari database: {exc}. "
            "Periksa koneksi database lalu coba lagi."
        )
        return
    if not is_postgres_mode(DB_PATH) and DB_PATH.exists():
        try:
            DB_PATH.unlink()
        except Exception as exc:
            st.error(f"Gagal menghapus berkas database lokal: {exc}")
            return
    st.cache_data.clear()
    st.session_state["data_siap"] = False
    st.session_state["temuan_etl"] = []
    st.session_state["pesan_etl"] = ""
    st.session_state["etl_summary_msg"] = ""
    st.session_state["etl_anomali_msg"] = ""
    st.session_state["daftar_periode_db"] = []
    st.session_state["filter_periode_start"] = None
    st.session_state["filter_periode_end"] = None
    st.session_state["filter_lini"] = []
    st.session_state["filter_item"] = []
    for wk in ("filter_periode_start_sel", "filter_periode_end_sel", "filter_lini_sel"):
        if wk in st.session_state:
            del st.session_state[wk]
    st.session_state["_state_bootstrapped"] = True
    st.rerun()


def render(embedded: bool = False):
    if not embedded:
        st.title("Unggah Data Excel")

    st.markdown(
        "Unggah berkas Excel A&S Farm (**Template Sederhana 4 Sheet** maupun **Template Lengkap 10 Sheet**) "
        "untuk memperbarui laporan usaha, audit stok fisik, dan perhitungan keuntungan."
    )

    tok = get_theme_tokens()

    col_tmpl, col_up = st.columns([1, 2])
    with col_tmpl:
        st.markdown(
            clean_html(
                f"""
                <div class="as-panel">
                    <div style="font-weight: 700; color: {tok['accent']}; margin-bottom: 6px; font-size: 0.95rem;">Template Excel A&amp;S Farm</div>
                    <div style="font-size: 0.84rem; color: {tok['text_muted']}; margin-bottom: 12px; line-height: 1.45;"><b>Template Sederhana</b> direkomendasikan untuk catatan harian kandang (4 lembar utama + pilihan dropdown otomatis).</div>
                </div>
                """
            ),
            unsafe_allow_html=True,
        )
        try:
            tmpl_sederhana_bytes = buat_template_sederhana_excel()
            st.download_button(
                label="Unduh Template Excel Sederhana",
                data=tmpl_sederhana_bytes,
                file_name="template_as_farm_sederhana.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                help="Template ringkas 4 sheet inti dengan dropdown pilihan.",
                type="primary",
                width="stretch",
            )
        except Exception as e:
            st.error(f"Gagal membuat template sederhana: {e}")

        try:
            tmpl_bytes = buat_template_excel()
            st.download_button(
                label="Unduh Template Lengkap (10 Sheet)",
                data=tmpl_bytes,
                file_name="template_as_farm.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                help="Template standar 10 sheet terpisah.",
                width="stretch",
            )
        except Exception as e:
            st.error(f"Gagal membuat template lengkap: {e}")

    with col_up:
        uploaded = st.file_uploader(
            "Pilih berkas pembukuan Excel (.xlsx)",
            type=["xlsx"],
            help=(
                "Mendukung Template Sederhana (Daftar_Barang, Catat_Harian, Biaya_Operasional, Cek_Stok_Fisik) "
                "maupun Template Lengkap 10 sheet."
            ),
        )

    if uploaded is None:
        if st.session_state.get("etl_summary_msg"):
            st.success(st.session_state["etl_summary_msg"])
        if st.session_state.get("etl_anomali_msg"):
            st.info(st.session_state["etl_anomali_msg"])
        if st.session_state.get("data_siap"):
            c_info, c_del = st.columns([3, 1])
            with c_info:
                st.success(
                    "[Data Aktif] Data usaha saat ini sudah tersimpan di sistem. "
                    "Anda dapat langsung membuka menu Ringkasan Usaha, Laba & Biaya Usaha, atau Cek Stok & Pemakaian."
                )
            with c_del:
                if st.button("Hapus Data Tersimpan", key="btn_reset_db_active", width="stretch"):
                    _hapus_data_tersimpan()
            temuan = st.session_state.get("temuan_etl", [])
            if temuan:
                st.markdown("#### Catatan Pemeriksaan Kualitas Data")
                _tampilkan_temuan(temuan)
        else:
            render_empty_state(
                judul="Berkas Pembukuan Belum Diunggah",
                deskripsi=(
                    "Unduh Template Excel Sederhana di samping kiri, isi catatan peternakan, "
                    "lalu unggah berkas .xlsx untuk memulai analisis."
                ),
            )
        return

    file_bytes = uploaded.read()
    file_obj = io.BytesIO(file_bytes)

    try:
        sheets_raw = pd.read_excel(file_obj, sheet_name=None, nrows=0, engine="openpyxl")
        sheet_names = set(k.strip().lower().replace(" ", "_") for k in sheets_raw.keys())
    except Exception as e:
        st.error(
            f"Gagal membaca berkas: {e}. Pastikan berkas adalah .xlsx yang valid dan tidak terproteksi sandi."
        )
        return

    fmt = deteksi_format_excel({k: pd.DataFrame() for k in sheet_names})
    if fmt == "SEDERHANA":
        if "pengaturan_awal" in sheet_names and "pengaturan_sistem" not in sheet_names:
            sheet_names.add("pengaturan_sistem")
        req_sheets = SIMPLE_REQUIRED_SHEETS
        opt_sheets = SIMPLE_OPTIONAL_SHEETS
        st.info("[Format Terdeteksi] Template Sederhana (4 Sheet Inti + Pengaturan Default)")
    else:
        req_sheets = SHEET_WAJIB
        opt_sheets = SHEET_OPSIONAL
        st.info("[Format Terdeteksi] Template Lengkap (10 Sheet Standar)")

    sheet_all = req_sheets + opt_sheets

    st.markdown("#### Status Kelengkapan Lembar Kerja")
    n_cols = min(5, len(sheet_all))
    cols = st.columns(n_cols)
    for i, nama in enumerate(sheet_all):
        ada = nama in sheet_names
        wajib = nama in req_sheets
        badge = "[Ada]" if ada else ("[Wajib]" if wajib else "[Opsional]")
        border_col = tok["accent"] if ada else ("#DC2626" if wajib else tok["border"])

        with cols[i % n_cols]:
            st.markdown(
                clean_html(
                    f"""
                    <div style="background: {tok['bg_card']}; border: 1px solid {tok['border']}; border-left: 3px solid {border_col}; border-radius: 8px; padding: 10px 12px; margin-bottom: 8px;">
                        <div style="font-size: 0.72rem; color: {tok['text_muted']}; font-weight: 700;">{badge}</div>
                        <div style="font-size: 0.85rem; font-weight: 700; color: {tok['text_primary']}; word-break: break-all;">{nama}</div>
                    </div>
                    """
                ),
                unsafe_allow_html=True,
            )

    st.markdown("---")

    col_proses, col_reset = st.columns([2, 1])
    with col_proses:
        proses_clicked = st.button(
            "Proses & Hitung Ulang Data",
            type="primary",
            width="stretch",
            help="Membaca berkas Excel, memeriksa stok fisik, menghitung pembagian biaya, dan menyusun laporan keuntungan.",
        )
    with col_reset:
        if st.button("Hapus Data Tersimpan", key="btn_reset_db_upload", width="stretch"):
            _hapus_data_tersimpan()

    if proses_clicked:
        file_obj.seek(0)

        with st.spinner("Sedang memproses data usaha..."):
            progress = st.progress(0, text="Langkah 1/5: Membaca dan memeriksa berkas Excel...")
            try:
                temuan, ada_error, pesan = jalankan_etl(io.BytesIO(file_bytes), DB_PATH)
            except Exception as e:
                st.error(f"Gagal memproses berkas: {e}")
                return

            st.session_state["temuan_etl"] = temuan
            st.session_state["ada_error_fatal"] = ada_error
            st.session_state["pesan_etl"] = pesan

            if ada_error:
                st.error(f"Proses dihentikan karena struktur berkas belum lengkap:\n{pesan}")
                _tampilkan_temuan(temuan, hanya_error=True)
                return

            progress.progress(25, text="Langkah 2/5: Memeriksa stok fisik...")
            conn = get_connection(DB_PATH)
            try:
                n_stok = jalankan_rekonsiliasi_stok(conn)
            except Exception as e:
                rollback_conn(conn)
                st.warning(f"Pemeriksaan stok terkendala: {e}")
                n_stok = 0
            finally:
                close_conn(conn)

            progress.progress(50, text="Langkah 3/5: Mencocokkan pemakaian antar lini...")
            conn = get_connection(DB_PATH)
            try:
                n_transfer = jalankan_rekonsiliasi_transfer(conn)
            except Exception as e:
                rollback_conn(conn)
                st.warning(f"Pencocokan pemakaian antar lini terkendala: {e}")
                n_transfer = 0
            finally:
                close_conn(conn)

            progress.progress(70, text="Langkah 4/5: Membagi biaya bersama...")
            conn = get_connection(DB_PATH)
            try:
                n_alokasi = jalankan_alokasi(conn)
            except Exception as e:
                rollback_conn(conn)
                st.warning(f"Pembagian biaya bersama terkendala: {e}")
                n_alokasi = 0
            finally:
                close_conn(conn)

            progress.progress(85, text="Langkah 5/5: Menghitung keuntungan per lini...")
            conn = get_connection(DB_PATH)
            try:
                konsisten, pesan_k = jalankan_hitung_laba(conn)
                st.session_state["konsistensi_laba"] = konsisten
                st.session_state["pesan_konsistensi"] = pesan_k
            except Exception as e:
                rollback_conn(conn)
                st.warning(f"Perhitungan keuntungan terkendala: {e}")
                konsisten = True
            finally:
                close_conn(conn)

            progress.progress(100, text="Selesai.")
            st.cache_data.clear()
            st.session_state["data_siap"] = True
            st.session_state["_state_bootstrapped"] = True
            # Reset filter bulan agar menyesuaikan rentang bulan aktual dataset baru
            st.session_state["filter_periode_start"] = None
            st.session_state["filter_periode_end"] = None
            st.session_state["filter_periode_start_sel"] = "(Semua)"
            st.session_state["filter_periode_end_sel"] = "(Semua)"
            st.session_state["daftar_periode_db"] = None

        total_masalah = n_stok + n_transfer
        st.session_state["etl_summary_msg"] = f"[Berhasil] {pesan}"
        st.session_state["etl_anomali_msg"] = (
            "Semua catatan stok dan pemakaian antar lini sesuai."
            if total_masalah == 0
            else (
                f"Ringkasan pemeriksaan: ditemukan {n_stok} catatan stok dan {n_transfer} pemakaian antar lini yang perlu dicek, "
                f"serta {n_alokasi} pembagian biaya bersama."
            )
        )
        st.rerun()

    temuan = st.session_state.get("temuan_etl", [])
    if temuan:
        st.markdown("#### Catatan Pemeriksaan Kualitas Data")
        _tampilkan_temuan(temuan)


def _tampilkan_temuan(temuan: list, hanya_error: bool = False):
    """Tampilkan tabel temuan kualitas data tanpa emoji."""
    if not temuan:
        return

    records = []
    for t in temuan:
        if hasattr(t, "to_dict"):
            records.append(t.to_dict())
        elif isinstance(t, dict):
            records.append(dict(t))
        elif hasattr(t, "__dataclass_fields__"):
            records.append({f: getattr(t, f) for f in t.__dataclass_fields__})
        else:
            records.append({
                "sheet": getattr(t, "sheet", ""),
                "row": getattr(t, "row", getattr(t, "_row", None)),
                "_row": getattr(t, "_row", getattr(t, "row", None)),
                "kolom": getattr(t, "kolom", ""),
                "pesan": getattr(t, "pesan", str(t)),
                "level": getattr(t, "level", getattr(t, "tingkat", "INFO")),
                "tingkat": getattr(t, "tingkat", getattr(t, "level", "INFO")),
            })

    df = pd.DataFrame(records)
    if df.empty:
        return

    if "tingkat" in df.columns and "level" not in df.columns:
        df["level"] = df["tingkat"]
    if "row" in df.columns and "_row" not in df.columns:
        df["_row"] = df["row"]
    if "level" not in df.columns:
        df["level"] = "INFO"

    n_error = int((df["level"] == "ERROR").sum())
    n_warn = int((df["level"] == "PERINGATAN").sum())

    col1, col2 = st.columns(2)
    col1.metric("Kesalahan Struktur", n_error)
    col2.metric("Catatan Peringatan", n_warn)

    if hanya_error:
        df = df[df["level"] == "ERROR"]

    if df.empty:
        if hanya_error:
            st.info("Tidak ada kesalahan struktur.")
        return

    tampil_cols = [c for c in ["level", "sheet", "_row", "kolom", "pesan"] if c in df.columns]
    df_tampil = df[tampil_cols].rename(columns={
        "level": "Status",
        "sheet": "Lembar Kerja",
        "_row": "Baris Excel",
        "kolom": "Kolom",
        "pesan": "Petunjuk Perbaikan",
    })

    st.dataframe(
        df_tampil,
        width="stretch",
        hide_index=True,
        column_config={
            "Status": st.column_config.TextColumn("Status", width="small"),
            "Lembar Kerja": st.column_config.TextColumn("Lembar Kerja", width="medium"),
            "Baris Excel": st.column_config.NumberColumn("Baris", format="%d", width="small"),
            "Kolom": st.column_config.TextColumn("Nama Kolom", width="medium"),
            "Petunjuk Perbaikan": st.column_config.TextColumn("Petunjuk Perbaikan", width="large"),
        },
        height=min(400, 50 + 35 * len(df_tampil)),
    )
