"""
test_sederhana.py — Pengujian unit & integrasi end-to-end untuk Template Excel Sederhana
dan ETL dual-format A&S Farm BI Dashboard.
"""

from __future__ import annotations

import io
import sqlite3
import sys
from pathlib import Path

import openpyxl
import pandas as pd
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.allocation import jalankan_alokasi
from app.core.etl import extract, jalankan_etl, load, run_etl, transform
from app.core.formatting import format_persen, singkat_rupiah
from app.core.profit import hitung_laba_per_lini, jalankan_hitung_laba, uji_konsistensi_laba
from app.core.reconcile_stock import jalankan_rekonsiliasi_stok, rekonsiliasi_stok
from app.core.reconcile_transfer import jalankan_rekonsiliasi_transfer, rekonsiliasi_transfer
from app.core.report import ekspor_excel, ekspor_pdf
from app.core.validator import deteksi_format_excel, validasi_kualitas, validasi_struktur
from app.templates.make_template_sederhana import buat_template_sederhana_excel


class TestTemplateSederhana:
    """Uji generator template sederhana, validasi Excel, dan dropdown."""

    def test_template_memiliki_sheet_dan_dropdown(self) -> None:
        raw = buat_template_sederhana_excel()
        wb = openpyxl.load_workbook(io.BytesIO(raw))

        assert set(["Panduan_Singkat", "Daftar_Barang", "Catat_Harian", "Biaya_Operasional", "Cek_Stok_Fisik", "Pengaturan_Sistem"]).issubset(
            set(wb.sheetnames)
        )
        assert len(wb["Daftar_Barang"].data_validations.dataValidation) >= 3
        assert len(wb["Catat_Harian"].data_validations.dataValidation) >= 3
        assert len(wb["Biaya_Operasional"].data_validations.dataValidation) >= 1
        assert len(wb["Cek_Stok_Fisik"].data_validations.dataValidation) >= 3

    def test_deteksi_format_otomatis(self) -> None:
        raw = buat_template_sederhana_excel()
        sheets = extract(raw)
        assert deteksi_format_excel(sheets) == "SEDERHANA"
        hasil = validasi_struktur(sheets)
        assert hasil.valid is True
        assert hasil.format_terdeteksi == "SEDERHANA"
        temuan_k = validasi_kualitas(sheets)
        errors = [t for t in temuan_k if t.tingkat == "ERROR"]
        assert len(errors) == 0


class TestETLSederhana:
    """Uji konversi aturan bisnis pada Template Sederhana."""

    def test_jual_dan_pakai_internal_otomatis(self, tmp_path: Path) -> None:
        raw = buat_template_sederhana_excel()
        db_path = tmp_path / "test_sederhana.db"

        temuan, ada_error, pesan = jalankan_etl(raw, db_path)
        assert ada_error is False, f"ETL gagal: {pesan}"

        conn = sqlite3.connect(str(db_path))
        try:
            # Cek Jual ke Pembeli masuk ke fact_stok (JUAL) dan fact_penjualan (LUAR)
            df_stok_jual = pd.read_sql_query(
                "SELECT * FROM fact_stok WHERE jenis_transaksi='JUAL'", conn
            )
            df_pj = pd.read_sql_query(
                "SELECT * FROM fact_penjualan WHERE pembeli_tipe='LUAR'", conn
            )
            assert len(df_stok_jual) == len(df_pj)
            assert len(df_pj) > 0

            # Cek harga otomatis saat Harga_Total_Rp kosong (Ayam Broiler 120 ekor * 35.000 = 4.200.000)
            ayam_pj = df_pj[df_pj["id_item"] == "AYM001"]
            assert not ayam_pj.empty
            assert ayam_pj["total_nilai"].iloc[0] == pytest.approx(4_200_000.0, abs=1.0)

            # Cek Dipakai Kandang membentuk PAKAI_INTERNAL dan pasangan KELUAR/MASUK di fact_transfer
            df_pi = pd.read_sql_query(
                "SELECT * FROM fact_stok WHERE jenis_transaksi='PAKAI_INTERNAL'", conn
            )
            df_trf = pd.read_sql_query("SELECT * FROM fact_transfer", conn)
            assert len(df_pi) > 0
            assert len(df_trf) == len(df_pi) * 2
            assert (df_trf["sisi"] == "KELUAR").sum() == (df_trf["sisi"] == "MASUK").sum()

            # Cek SEMUA LINI (BERSAMA) diubah menjadi BERSAMA
            df_biaya = pd.read_sql_query("SELECT * FROM fact_biaya", conn)
            assert "BERSAMA" in set(df_biaya["lini_penanggung"])
        finally:
            conn.close()

    def test_validasi_sederhana_tolak_sheet_hilang(self) -> None:
        raw = buat_template_sederhana_excel()
        sheets = extract(raw)
        del sheets["catat_harian"]
        hasil = validasi_struktur(sheets)
        assert hasil.valid is False
        assert "catat_harian" in hasil.sheets_hilang


class TestEndToEndIlustrasi3Bulan:
    """Uji end-to-end berkas data_ilustrasi_sederhana.xlsx dari ETL hingga ekspor & UI."""

    def test_pipeline_lengkap_data_ilustrasi(self, tmp_path: Path) -> None:
        sample_path = PROJECT_ROOT / "data" / "sample" / "data_ilustrasi_sederhana.xlsx"
        assert sample_path.exists(), f"File tidak ditemukan: {sample_path}"

        db_path = tmp_path / "e2e_sederhana.db"
        raw_bytes = sample_path.read_bytes()

        temuan, ada_error, pesan = jalankan_etl(raw_bytes, db_path)
        assert ada_error is False, f"ETL error: {pesan}"
        assert not [t for t in temuan if t.tingkat == "ERROR"]

        conn = sqlite3.connect(str(db_path))
        try:
            n_stok = jalankan_rekonsiliasi_stok(conn)
            n_trf = jalankan_rekonsiliasi_transfer(conn)
            n_alok = jalankan_alokasi(conn)
            konsisten, pesan_k = jalankan_hitung_laba(conn)

            assert n_stok > 0, "Harus mendeteksi anomali selisih stok & saldo negatif dari data ilustrasi"
            assert n_trf == 0, "Transfer otomatis dari template sederhana harus seimbang sempurna (0 anomali B)"
            assert n_alok > 0, "Alokasi biaya bersama harus terhitung"
            assert konsisten is True, f"Laba konsolidasi POKOK != PASAR: {pesan_k}"

            # Cek 3 bulan x 4 lini = 12 baris per skenario
            df_laba = pd.read_sql_query("SELECT * FROM hasil_laba WHERE skenario='POKOK'", conn)
            assert len(df_laba) == 12
            assert set(df_laba["periode"]) == {"2024-01", "2024-02", "2024-03"}
            assert set(df_laba["lini"]) == {"AYAM", "TELUR", "PAKAN", "VITAMIN"}

            # Cek ekspor Excel dan PDF
            excel_bytes = ekspor_excel(conn)
            pdf_bytes = ekspor_pdf(conn)
            assert len(excel_bytes) > 1000
            assert pdf_bytes[:4] == b"%PDF"
        finally:
            conn.close()


class TestAuditPerbaikan:
    """Uji perbaikan bug kritis dan menengah dari audit QA."""

    def test_report_excel_dan_pdf_terisi_akurat(self, tmp_path: Path) -> None:
        raw = buat_template_sederhana_excel()
        db_path = tmp_path / "report_audit.db"
        _, err, _ = jalankan_etl(raw, db_path)
        assert not err
        conn = sqlite3.connect(str(db_path))
        try:
            jalankan_rekonsiliasi_stok(conn)
            jalankan_rekonsiliasi_transfer(conn)
            jalankan_alokasi(conn)
            jalankan_hitung_laba(conn)

            wb = openpyxl.load_workbook(io.BytesIO(ekspor_excel(conn)))
            ring = dict(list(wb["Ringkasan"].iter_rows(values_only=True))[1:])
            assert ring.get("Total Penjualan ke Pembeli Luar") not in (None, "Rp0")
            assert ring.get("Total Keuntungan Bersih (Hitungan Sistem)") is not None
            assert wb["Transfer"].max_row > 1

            pdf_bytes = ekspor_pdf(conn)
            assert pdf_bytes[:4] == b"%PDF"
            assert b"Data laba belum tersedia" not in pdf_bytes
        finally:
            conn.close()

    def test_hpp_transfer_internal_dan_tanggal_campuran_serta_duplikat(self, tmp_path: Path) -> None:
        xlsx = buat_template_sederhana_excel(
            daftar_barang_rows=[
                ["PAK001", "Pakan Ayam Broiler", "PAKAN", "kg", "karung", 50, 10000, 12000],
                ["AYM001", "Ayam Broiler", "AYAM", "ekor", "", "", 22000, 35000],
            ],
            catat_harian_rows=[
                ["15/01/2024", "Beli Stok Masuk", "Pakan Ayam Broiler", 10, "karung", 5000000, "dd/mm/yyyy"],
                ["2024-01-16", "Dipakai Kandang Ayam", "Pakan Ayam Broiler", 4, "karung", "", "pakai"],
                ["2024-01-16", "Dipakai Kandang Ayam", "Pakan Ayam Broiler", 4, "karung", "", "pakai"],
                ["2024-01-20", "Jual ke Pembeli", "Ayam Broiler", 100, "ekor", 3500000, "jual"],
            ],
            biaya_rows=[],
            opname_rows=[],
            laba_pemilik_rows=[],
        )
        db_path = tmp_path / "hpp_mix.db"
        _, err, msg = jalankan_etl(xlsx, db_path)
        assert not err, msg
        assert "duplikat persis dibuang" in msg

        conn = sqlite3.connect(str(db_path))
        try:
            rows_fs = conn.execute("SELECT tanggal, periode FROM fact_stok").fetchall()
            assert len(rows_fs) == 3
            assert all(t is not None and p == "2024-01" for t, p in rows_fs)

            laba_pokok = {r["lini"]: r for r in hitung_laba_per_lini(conn, "POKOK")}
            assert laba_pokok["PAKAN"]["pendapatan_internal"] == pytest.approx(2_000_000.0)
            assert laba_pokok["PAKAN"]["hpp"] == pytest.approx(2_000_000.0)
            assert laba_pokok["PAKAN"]["laba_rekonsiliasi"] == pytest.approx(0.0)
            assert laba_pokok["PAKAN"]["selisih_laba"] is None
            assert laba_pokok["AYAM"]["laba_rekonsiliasi"] == pytest.approx(1_500_000.0)

            konsisten, _ = uji_konsistensi_laba(conn)
            assert konsisten is True
        finally:
            conn.close()

    def test_organik_c2_c3_crosscheck_typo_dan_nan(self, tmp_path: Path) -> None:
        assert singkat_rupiah(float("nan")) == "-"
        assert format_persen(float("nan")) == "-"

        # Typo aktivitas harus ditolak ERROR oleh jalankan_etl
        xlsx_typo = buat_template_sederhana_excel(
            catat_harian_rows=[["2024-01-15", "Salah Ketik Aktivitas", "Ayam Broiler", 5, "ekor", 100000, "typo"]]
        )
        _, err_t, _ = jalankan_etl(xlsx_typo, tmp_path / "typo.db")
        assert err_t is True

        # Uji C2 organik (lini_tujuan pada BELI), C3 organik (nama sama beda kategori), & cross-check B-SILANG
        from tests.conftest import _init_db
        db_org = tmp_path / "org.db"
        conn = sqlite3.connect(str(db_org))
        _init_db(conn)
        conn.execute("ALTER TABLE fact_stok ADD COLUMN kategori TEXT")
        conn.execute("ALTER TABLE fact_stok ADD COLUMN _satuan_dikonversi INTEGER DEFAULT 1")
        pd.DataFrame([
            {"id_item": "PAK001", "nama_item": "Pakan Broiler", "lini": "PAKAN", "kategori": "SAPRONAK", "satuan_dasar": "kg"},
            {"id_item": "PAK002", "nama_item": "Pakan Broiler", "lini": "PAKAN", "kategori": "TERNAK", "satuan_dasar": "kg"},
        ]).to_sql("dim_item", conn, if_exists="append", index=False)
        pd.DataFrame([
            {"tanggal": "2024-01-05", "id_item": "PAK001", "jenis_transaksi": "BELI", "qty_dasar": 100.0, "qty_original": 100.0, "satuan_original": "kg", "nilai": 800_000.0, "lini": "PAKAN", "lini_tujuan": "AYAM", "kategori": "SAPRONAK", "no_ref": "B1", "keterangan": "beli salah lini tujuan", "periode": "2024-01", "_row": 2, "_satuan_dikonversi": 1},
            {"tanggal": "2024-01-06", "id_item": "PAK001", "jenis_transaksi": "PAKAI_INTERNAL", "qty_dasar": 40.0, "qty_original": 40.0, "satuan_original": "kg", "nilai": 320_000.0, "lini": "PAKAN", "lini_tujuan": "AYAM", "kategori": "SAPRONAK", "no_ref": "PI1", "keterangan": "pakai tanpa pasangan transfer", "periode": "2024-01", "_row": 3, "_satuan_dikonversi": 1},
        ]).to_sql("fact_stok", conn, if_exists="append", index=False)
        conn.commit()

        anom_c = rekonsiliasi_stok(conn)
        assert any(a["jenis"] == "MIXED_INVENTORY" and "seharusnya di lini" in a["keterangan"] for a in anom_c)
        assert any(a["jenis"] == "MIXED_INVENTORY" and "kategori berbeda" in a["keterangan"].lower() for a in anom_c)

        anom_b = rekonsiliasi_transfer(conn)
        assert any("[B-SILANG]" in a["keterangan"] for a in anom_b)
        conn.close()
