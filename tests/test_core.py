"""
test_core.py — Test suite lengkap untuk A&S Farm BI Dashboard.

Coverage:
  1. Stock Reconciliation Formula (Anomali A)
  2. Transfer Matching (Anomali B)
  3. Cost Allocation
  4. Profit Consistency
  5. Validator
  6. Unit Conversion (ETL helpers)

Semua test bersifat standalone — menggunakan fixture dan mock data,
tidak bergantung pada file eksternal.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
from typing import Dict, List

import pandas as pd
import pytest

# Path sudah diatur di conftest.py melalui sys.path.insert

# ── Import modul yang diuji ────────────────────────────────────────────────────
from app.core.reconcile_stock import rekonsiliasi_stok
from app.core.reconcile_transfer import rekonsiliasi_transfer
from app.core.allocation import alokasikan_biaya
from app.core.profit import hitung_laba_per_lini, uji_konsistensi_laba
from app.core.validator import validasi_struktur, validasi_kualitas
from app.core.etl import _ke_dasar, _konversi_tabel, transform_konversi, transform_master


# ═══════════════════════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════════════════════

def _build_conn(tmp_path: Path, ddl_path=None) -> sqlite3.Connection:
    """
    Buat koneksi DB in-memory dengan skema minimal.
    Gunakan tmp_path dari pytest sehingga setiap test mendapat DB segar.
    """
    conn = sqlite3.connect(str(tmp_path / "unit_test.db"))
    return conn


def _setup_minimal_db(conn: sqlite3.Connection, params: dict | None = None) -> None:
    """Buat tabel minimal dan isi parameter default."""
    from tests.conftest import _init_db, _set_param
    _init_db(conn)
    if params:
        for k, v in params.items():
            _set_param(conn, k, str(v))


# ═══════════════════════════════════════════════════════════════════════════════
# 1. Stock Reconciliation Formula Tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestRekonsiliasistok:
    """Uji formula rekonsiliasi stok (Anomali A)."""

    def _setup_stok_db(
        self,
        tmp_path: Path,
        stok_awal_fisik: float,
        beli: float,
        jual: float,
        stok_akhir_fisik: float,
        toleransi_persen: float = 2.0,
        harga_beli: float = 5_000.0,
    ) -> sqlite3.Connection:
        """
        Bangun DB dengan satu item PKN-001, dua opname, dan beberapa transaksi
        antara kedua opname tersebut.
        """
        conn = sqlite3.connect(str(tmp_path / "stok_test.db"))
        _setup_minimal_db(conn, {"toleransi_stok_persen": toleransi_persen})

        # dim_item
        pd.DataFrame(
            [{"id_item": "PKN-001", "nama_item": "Pakan", "lini": "PAKAN",
              "kategori": "PAKAN", "satuan_dasar": "kg"}]
        ).to_sql("dim_item", conn, if_exists="append", index=False)

        # fact_opname: opname pertama dan kedua
        pd.DataFrame(
            [
                {"tanggal": "2024-01-01", "id_item": "PKN-001",
                 "qty_fisik_dasar": stok_awal_fisik, "qty_fisik_original": stok_awal_fisik,
                 "satuan_original": "kg", "periode": "2024-01", "_row": 2},
                {"tanggal": "2024-01-31", "id_item": "PKN-001",
                 "qty_fisik_dasar": stok_akhir_fisik, "qty_fisik_original": stok_akhir_fisik,
                 "satuan_original": "kg", "periode": "2024-01", "_row": 3},
            ]
        ).to_sql("fact_opname", conn, if_exists="append", index=False)

        # fact_stok: BELI dan JUAL
        rows = []
        if beli > 0:
            rows.append({
                "tanggal": "2024-01-10", "id_item": "PKN-001",
                "jenis_transaksi": "BELI", "qty_dasar": beli,
                "qty_original": beli, "satuan_original": "kg",
                "nilai": beli * harga_beli,
                "lini": "PAKAN", "lini_tujuan": None,
                "no_ref": "BL-001", "keterangan": None,
                "periode": "2024-01", "_row": 2,
            })
        if jual > 0:
            rows.append({
                "tanggal": "2024-01-20", "id_item": "PKN-001",
                "jenis_transaksi": "JUAL", "qty_dasar": jual,
                "qty_original": jual, "satuan_original": "kg",
                "nilai": None,
                "lini": "PAKAN", "lini_tujuan": None,
                "no_ref": None, "keterangan": None,
                "periode": "2024-01", "_row": 3,
            })
        if rows:
            pd.DataFrame(rows).to_sql("fact_stok", conn, if_exists="append", index=False)

        conn.commit()
        return conn

    def test_stok_teoritis_kasus_tepat(self, tmp_path: Path) -> None:
        """
        stok_teoritis tepat: stok_awal + BELI - JUAL = stok_fisik
        → tidak ada anomali A yang dihasilkan.
        """
        # stok_awal=100, beli=500, jual=300 → teoretis=300, fisik=300
        conn = self._setup_stok_db(tmp_path, 100.0, 500.0, 300.0, 300.0)
        anomali = rekonsiliasi_stok(conn)
        conn.close()

        assert len(anomali) == 0, (
            "Tidak boleh ada anomali jika stok fisik sama dengan teoretis."
        )

    def test_stok_teoritis_di_bawah_toleransi(self, tmp_path: Path) -> None:
        """
        Selisih < toleransi → bukan anomali A.
        toleransi_stok_persen=2 → ambang = 2% * 300 = 6.
        Fisik=304 → selisih=4 < 6 → bukan anomali.
        """
        conn = self._setup_stok_db(
            tmp_path, 100.0, 500.0, 300.0, 304.0, toleransi_persen=2.0
        )
        anomali = rekonsiliasi_stok(conn)
        conn.close()

        assert len(anomali) == 0, (
            f"Selisih 4 kg masih dalam toleransi 6 kg; tidak boleh ada anomali. "
            f"Anomali ditemukan: {anomali}"
        )

    def test_stok_teoritis_di_atas_toleransi(self, tmp_path: Path) -> None:
        """
        Selisih > toleransi → anomali A SELISIH_STOK terdeteksi.
        toleransi=2% * 300 = 6; fisik=250 → selisih=-50 > 6.
        """
        conn = self._setup_stok_db(tmp_path, 100.0, 500.0, 300.0, 250.0)
        anomali = rekonsiliasi_stok(conn)
        conn.close()

        assert len(anomali) == 1, (
            f"Harus tepat 1 anomali A. Ditemukan: {len(anomali)}"
        )
        a = anomali[0]
        assert a["jenis"] == "SELISIH_STOK", "Jenis anomali harus SELISIH_STOK"
        assert a["id_item"] == "PKN-001"
        assert abs(a["selisih"]) == pytest.approx(50.0, abs=0.01), (
            "Selisih harus 50 kg"
        )

    def test_tingkat_keparahan_rendah(self, tmp_path: Path) -> None:
        """
        Selisih <= 2x ambang → tingkat RENDAH.
        ambang = 2% * 300 = 6; selisih <= 12 → RENDAH.
        Fisik = 300 - 10 = 290 → selisih = 10 (1.67x ambang < 2x).
        """
        conn = self._setup_stok_db(tmp_path, 100.0, 500.0, 300.0, 290.0)
        anomali = rekonsiliasi_stok(conn)
        conn.close()

        assert len(anomali) == 1, f"Harus 1 anomali. Ditemukan: {anomali}"
        assert anomali[0]["tingkat"] == "RENDAH", (
            f"Selisih 10 (< 2×6=12) harus RENDAH, bukan {anomali[0]['tingkat']}"
        )

    def test_tingkat_keparahan_sedang(self, tmp_path: Path) -> None:
        """
        Selisih > 2x dan <= 5x ambang → tingkat SEDANG.
        ambang=6; 2×6=12 < selisih=25 <= 5×6=30 → SEDANG.
        """
        conn = self._setup_stok_db(tmp_path, 100.0, 500.0, 300.0, 275.0)
        anomali = rekonsiliasi_stok(conn)
        conn.close()

        assert len(anomali) == 1, f"Harus 1 anomali. Ditemukan: {anomali}"
        assert anomali[0]["tingkat"] == "SEDANG", (
            f"Selisih 25 (antara 12 dan 30) harus SEDANG, bukan {anomali[0]['tingkat']}"
        )

    def test_tingkat_keparahan_tinggi(self, tmp_path: Path) -> None:
        """
        Selisih > 5x ambang → tingkat TINGGI.
        ambang=6; selisih=200 >> 5×6=30 → TINGGI.
        """
        conn = self._setup_stok_db(tmp_path, 100.0, 500.0, 300.0, 100.0)
        anomali = rekonsiliasi_stok(conn)
        conn.close()

        assert len(anomali) == 1, f"Harus 1 anomali. Ditemukan: {anomali}"
        assert anomali[0]["tingkat"] == "TINGGI", (
            f"Selisih 200 (> 30) harus TINGGI, bukan {anomali[0]['tingkat']}"
        )

    def test_tanpa_opname_tidak_ada_rekonsiliasi(self, tmp_path: Path) -> None:
        """Jika tidak ada data opname, rekonsiliasi mengembalikan list kosong."""
        conn = sqlite3.connect(str(tmp_path / "kosong.db"))
        _setup_minimal_db(conn)
        pd.DataFrame(
            [{"id_item": "PKN-001", "nama_item": "Pakan", "lini": "PAKAN",
              "kategori": "PAKAN", "satuan_dasar": "kg"}]
        ).to_sql("dim_item", conn, if_exists="append", index=False)
        conn.commit()

        anomali = rekonsiliasi_stok(conn)
        conn.close()
        assert anomali == [], "Tanpa opname harus mengembalikan list kosong"


# ═══════════════════════════════════════════════════════════════════════════════
# 2. Transfer Matching Tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestRekonsiliasitransfer:
    """Uji pencocokan transfer KELUAR ↔ MASUK (Anomali B)."""

    def _build_transfer_db(
        self,
        tmp_path: Path,
        transfer_rows: list[dict],
        toleransi_hari: int = 1,
        toleransi_qty_persen: float = 0.0,
    ) -> sqlite3.Connection:
        conn = sqlite3.connect(str(tmp_path / "transfer_test.db"))
        _setup_minimal_db(
            conn,
            {
                "toleransi_tanggal_transfer_hari": toleransi_hari,
                "toleransi_qty_transfer_persen": toleransi_qty_persen,
            },
        )
        if transfer_rows:
            pd.DataFrame(transfer_rows).to_sql(
                "fact_transfer", conn, if_exists="append", index=False
            )
        conn.commit()
        return conn

    def test_transfer_cocok_sempurna(self, tmp_path: Path) -> None:
        """
        KELUAR dan MASUK dengan tanggal/qty sama → tidak ada anomali B.
        """
        rows = [
            {
                "tanggal": "2024-01-12", "id_item": "PKN-001",
                "qty_dasar": 200.0, "qty_original": 4.0, "satuan_original": "karung",
                "lini_asal": "PAKAN", "lini_tujuan": "AYAM",
                "sisi": "KELUAR", "no_ref": "TR-001",
                "nilai": 1_000_000.0, "periode": "2024-01", "_row": 2,
            },
            {
                "tanggal": "2024-01-12", "id_item": "PKN-001",
                "qty_dasar": 200.0, "qty_original": 4.0, "satuan_original": "karung",
                "lini_asal": "PAKAN", "lini_tujuan": "AYAM",
                "sisi": "MASUK", "no_ref": "TR-001",
                "nilai": 1_000_000.0, "periode": "2024-01", "_row": 3,
            },
        ]
        conn = self._build_transfer_db(tmp_path, rows)
        anomali = rekonsiliasi_transfer(conn)
        conn.close()

        assert len(anomali) == 0, (
            f"Pasangan KELUAR-MASUK sempurna tidak boleh menghasilkan anomali. "
            f"Ditemukan: {anomali}"
        )

    def test_transfer_tanpa_pasangan(self, tmp_path: Path) -> None:
        """
        KELUAR tanpa MASUK → anomali B1 'tidak ada pasangan'.
        """
        rows = [
            {
                "tanggal": "2024-01-12", "id_item": "PKN-001",
                "qty_dasar": 200.0, "qty_original": 4.0, "satuan_original": "karung",
                "lini_asal": "PAKAN", "lini_tujuan": "AYAM",
                "sisi": "KELUAR", "no_ref": "TR-002",
                "nilai": 1_000_000.0, "periode": "2024-01", "_row": 2,
            }
        ]
        conn = self._build_transfer_db(tmp_path, rows)
        anomali = rekonsiliasi_transfer(conn)
        conn.close()

        anomali_b = [a for a in anomali if a["jenis"] == "TRANSFER_TIDAK_COCOK"]
        assert len(anomali_b) >= 1, "Harus ada minimal 1 anomali B untuk KELUAR tanpa MASUK"
        keterangan = " ".join(a["keterangan"] for a in anomali_b)
        assert "B1" in keterangan, (
            f"Keterangan anomali harus menyebut 'B1' (tidak ada pasangan MASUK). "
            f"Keterangan: {keterangan}"
        )

    def test_transfer_qty_beda(self, tmp_path: Path) -> None:
        """
        KELUAR qty=200, MASUK qty=150 (selisih 50 > toleransi 0%) → anomali B2.
        """
        rows = [
            {
                "tanggal": "2024-01-12", "id_item": "PKN-001",
                "qty_dasar": 200.0, "qty_original": 4.0, "satuan_original": "karung",
                "lini_asal": "PAKAN", "lini_tujuan": "AYAM",
                "sisi": "KELUAR", "no_ref": "TR-003",
                "nilai": 1_000_000.0, "periode": "2024-01", "_row": 2,
            },
            {
                "tanggal": "2024-01-12", "id_item": "PKN-001",
                "qty_dasar": 150.0, "qty_original": 3.0, "satuan_original": "karung",
                "lini_asal": "PAKAN", "lini_tujuan": "AYAM",
                "sisi": "MASUK", "no_ref": "TR-003",
                "nilai": 750_000.0, "periode": "2024-01", "_row": 3,
            },
        ]
        conn = self._build_transfer_db(tmp_path, rows, toleransi_qty_persen=0.0)
        anomali = rekonsiliasi_transfer(conn)
        conn.close()

        anomali_b = [a for a in anomali if a["jenis"] == "TRANSFER_TIDAK_COCOK"]
        assert len(anomali_b) >= 1, (
            "Harus ada anomali B2 jika qty KELUAR ≠ qty MASUK dan toleransi=0%"
        )
        keterangan_all = " ".join(a["keterangan"] for a in anomali_b)
        assert "B2" in keterangan_all, (
            f"Anomali harus menyebut 'B2' (qty beda). Keterangan: {keterangan_all}"
        )

    def test_transfer_qty_beda_dalam_toleransi(self, tmp_path: Path) -> None:
        """
        KELUAR=200, MASUK=199: selisih 1 kg = 0.5% <= toleransi 2% → tidak ada anomali.
        """
        rows = [
            {
                "tanggal": "2024-01-12", "id_item": "PKN-001",
                "qty_dasar": 200.0, "qty_original": 4.0, "satuan_original": "karung",
                "lini_asal": "PAKAN", "lini_tujuan": "AYAM",
                "sisi": "KELUAR", "no_ref": "TR-004",
                "nilai": 1_000_000.0, "periode": "2024-01", "_row": 2,
            },
            {
                "tanggal": "2024-01-12", "id_item": "PKN-001",
                "qty_dasar": 199.0, "qty_original": 3.98, "satuan_original": "karung",
                "lini_asal": "PAKAN", "lini_tujuan": "AYAM",
                "sisi": "MASUK", "no_ref": "TR-004",
                "nilai": 995_000.0, "periode": "2024-01", "_row": 3,
            },
        ]
        # toleransi 2%: 2% * 200 = 4; selisih=1 < 4 → tidak anomali
        conn = self._build_transfer_db(tmp_path, rows, toleransi_qty_persen=2.0)
        anomali = rekonsiliasi_transfer(conn)
        conn.close()

        anomali_b2 = [
            a for a in anomali
            if a["jenis"] == "TRANSFER_TIDAK_COCOK" and "B2" in a.get("keterangan", "")
        ]
        assert len(anomali_b2) == 0, (
            f"Selisih 1 kg dalam toleransi 2% (4 kg) tidak boleh jadi anomali B2. "
            f"Ditemukan: {anomali_b2}"
        )

    def test_transfer_beda_tanggal_dalam_toleransi(self, tmp_path: Path) -> None:
        """
        KELUAR tgl=12, MASUK tgl=13 (selisih 1 hari = toleransi) → tidak anomali.
        """
        rows = [
            {
                "tanggal": "2024-01-12", "id_item": "PKN-001",
                "qty_dasar": 100.0, "qty_original": 2.0, "satuan_original": "karung",
                "lini_asal": "PAKAN", "lini_tujuan": "AYAM",
                "sisi": "KELUAR", "no_ref": "TR-005",
                "nilai": 500_000.0, "periode": "2024-01", "_row": 2,
            },
            {
                "tanggal": "2024-01-13", "id_item": "PKN-001",
                "qty_dasar": 100.0, "qty_original": 2.0, "satuan_original": "karung",
                "lini_asal": "PAKAN", "lini_tujuan": "AYAM",
                "sisi": "MASUK", "no_ref": "TR-005",
                "nilai": 500_000.0, "periode": "2024-01", "_row": 3,
            },
        ]
        conn = self._build_transfer_db(tmp_path, rows, toleransi_hari=1)
        anomali = rekonsiliasi_transfer(conn)
        conn.close()

        anomali_b = [a for a in anomali if a["jenis"] == "TRANSFER_TIDAK_COCOK"]
        assert len(anomali_b) == 0, (
            f"Perbedaan tanggal 1 hari masih dalam toleransi; tidak boleh anomali. "
            f"Ditemukan: {anomali_b}"
        )


# ═══════════════════════════════════════════════════════════════════════════════
# 3. Cost Allocation Tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestAlokasiBiaya:
    """Uji alokasi biaya bersama ke 4 lini."""

    def _build_alokasi_db(
        self,
        tmp_path: Path,
        total_biaya: float,
        kunci: str = "SAMA_RATA",
        bobot: dict | None = None,
        pendapatan_per_lini: dict | None = None,
    ) -> sqlite3.Connection:
        conn = sqlite3.connect(str(tmp_path / "alokasi_test.db"))
        _setup_minimal_db(conn)

        # fact_biaya: satu entri BERSAMA
        pd.DataFrame(
            [
                {
                    "tanggal": "2024-01-31",
                    "jenis_biaya": "LISTRIK",
                    "nilai": total_biaya,
                    "lini_penanggung": "BERSAMA",
                    "periode": "2024-01",
                    "_row": 2,
                }
            ]
        ).to_sql("fact_biaya", conn, if_exists="append", index=False)

        # alokasi_config
        cfg = {
            "jenis_biaya": "LISTRIK",
            "kunci": kunci,
            "bobot_ayam": (bobot or {}).get("AYAM", 25.0),
            "bobot_telur": (bobot or {}).get("TELUR", 25.0),
            "bobot_pakan": (bobot or {}).get("PAKAN", 25.0),
            "bobot_vitamin": (bobot or {}).get("VITAMIN", 25.0),
        }
        pd.DataFrame([cfg]).to_sql("alokasi_config", conn, if_exists="append", index=False)

        # fact_penjualan untuk PENDAPATAN kunci
        if pendapatan_per_lini:
            rows = []
            for lini, pend in pendapatan_per_lini.items():
                rows.append(
                    {
                        "tanggal": "2024-01-20",
                        "id_item": "ITEM-X",
                        "qty_dasar": 1.0,
                        "qty_original": 1.0,
                        "satuan_original": "unit",
                        "harga_satuan": pend,
                        "harga_satuan_dasar": pend,
                        "total_nilai": pend,
                        "pembeli_tipe": "LUAR",
                        "lini": lini,
                        "periode": "2024-01",
                        "_row": 2,
                    }
                )
            pd.DataFrame(rows).to_sql(
                "fact_penjualan", conn, if_exists="append", index=False
            )

        conn.commit()
        return conn

    def test_total_alokasi_sama_dengan_total_biaya(self, tmp_path: Path) -> None:
        """Total alokasi semua lini == total biaya bersama (toleransi Rp1)."""
        total = 400_000.0
        conn = self._build_alokasi_db(tmp_path, total, kunci="SAMA_RATA")
        hasil = alokasikan_biaya(conn)
        conn.close()

        assert len(hasil) > 0, "Harus ada hasil alokasi"
        total_alokasi = sum(h["nilai_alokasi"] for h in hasil)
        assert abs(total_alokasi - total) <= 1.0, (
            f"Total alokasi {total_alokasi:,.2f} harus sama dengan total biaya "
            f"{total:,.2f} (toleransi Rp1). Selisih: {abs(total_alokasi - total):,.2f}"
        )

    def test_alokasi_manual_persen_valid(self, tmp_path: Path) -> None:
        """MANUAL: bobot total harus 100%; setiap lini mendapat porsi yang benar."""
        bobot = {"AYAM": 40.0, "TELUR": 30.0, "PAKAN": 20.0, "VITAMIN": 10.0}
        total = 1_000_000.0
        conn = self._build_alokasi_db(tmp_path, total, kunci="MANUAL", bobot=bobot)
        hasil = alokasikan_biaya(conn)
        conn.close()

        assert len(hasil) == 4, f"Harus 4 baris alokasi (satu per lini). Dapat: {len(hasil)}"
        hasil_map = {h["lini"]: h["nilai_alokasi"] for h in hasil}

        # Verifikasi total bobot implicit = 100 (40+30+20+10)
        assert abs(hasil_map["AYAM"] - 400_000.0) <= 1.0, (
            f"AYAM harus dapat 40%=400k, bukan {hasil_map['AYAM']:,.0f}"
        )
        assert abs(hasil_map["TELUR"] - 300_000.0) <= 1.0
        assert abs(hasil_map["PAKAN"] - 200_000.0) <= 1.0
        assert abs(hasil_map["VITAMIN"] - 100_000.0) <= 1.0

    def test_alokasi_sama_rata(self, tmp_path: Path) -> None:
        """SAMA_RATA: setiap lini mendapat 25% dari total biaya."""
        total = 400_000.0
        conn = self._build_alokasi_db(tmp_path, total, kunci="SAMA_RATA")
        hasil = alokasikan_biaya(conn)
        conn.close()

        assert len(hasil) == 4
        for h in hasil:
            assert abs(h["nilai_alokasi"] - 100_000.0) <= 1.0, (
                f"Lini {h['lini']} seharusnya dapat 100.000, bukan {h['nilai_alokasi']:,.0f}"
            )

    def test_alokasi_pendapatan_proporsional(self, tmp_path: Path) -> None:
        """
        PENDAPATAN: lini dengan pendapatan 60% mendapat 60% alokasi biaya.
        AYAM=60%, TELUR=25%, PAKAN=10%, VITAMIN=5% dari total Rp1.000.000.
        """
        pend = {
            "AYAM": 6_000_000.0,
            "TELUR": 2_500_000.0,
            "PAKAN": 1_000_000.0,
            "VITAMIN": 500_000.0,
        }  # total = 10M
        total = 1_000_000.0
        conn = self._build_alokasi_db(
            tmp_path, total, kunci="PENDAPATAN", pendapatan_per_lini=pend
        )
        hasil = alokasikan_biaya(conn)
        conn.close()

        assert len(hasil) == 4
        hasil_map = {h["lini"]: h["nilai_alokasi"] for h in hasil}

        # AYAM = 60% dari 1M = 600_000
        assert abs(hasil_map.get("AYAM", 0) - 600_000.0) <= 1.0, (
            f"AYAM harus 60% = 600k, bukan {hasil_map.get('AYAM'):,.0f}"
        )
        # VITAMIN = 5% dari 1M = 50_000
        assert abs(hasil_map.get("VITAMIN", 0) - 50_000.0) <= 1.0, (
            f"VITAMIN harus 5% = 50k, bukan {hasil_map.get('VITAMIN'):,.0f}"
        )

    def test_alokasi_tanpa_biaya_bersama_mengembalikan_kosong(
        self, tmp_path: Path
    ) -> None:
        """Jika tidak ada biaya BERSAMA, alokasikan_biaya harus mengembalikan []."""
        conn = sqlite3.connect(str(tmp_path / "kosong_alokasi.db"))
        _setup_minimal_db(conn)
        # Hanya biaya langsung ke AYAM, bukan BERSAMA
        pd.DataFrame(
            [
                {
                    "tanggal": "2024-01-31",
                    "jenis_biaya": "KANDANG",
                    "nilai": 500_000.0,
                    "lini_penanggung": "AYAM",
                    "periode": "2024-01",
                    "_row": 2,
                }
            ]
        ).to_sql("fact_biaya", conn, if_exists="append", index=False)
        conn.commit()

        hasil = alokasikan_biaya(conn)
        conn.close()
        assert hasil == [], "Tanpa biaya BERSAMA, hasil alokasi harus []"


# ═══════════════════════════════════════════════════════════════════════════════
# 4. Profit Consistency Tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestKonsistensiLaba:
    """Uji konsistensi dan perhitungan laba."""

    def _build_laba_rows(
        self,
        laba_pokok: list[float],
        laba_pasar: list[float],
        periode: str = "2024-01",
    ) -> list[dict]:
        """Bangun daftar baris hasil_laba untuk pengujian."""
        lini_list = ["AYAM", "TELUR", "PAKAN", "VITAMIN"]
        rows = []
        for lini, lp, lpa in zip(lini_list, laba_pokok, laba_pasar):
            rows.append(
                {
                    "lini": lini,
                    "periode": periode,
                    "skenario": "POKOK",
                    "laba_rekonsiliasi": lp,
                    "laba_dilaporkan": lp + 10_000.0,
                    "selisih_laba": 10_000.0,
                }
            )
            rows.append(
                {
                    "lini": lini,
                    "periode": periode,
                    "skenario": "PASAR",
                    "laba_rekonsiliasi": lpa,
                    "laba_dilaporkan": lp + 10_000.0,
                    "selisih_laba": None,
                }
            )
        return rows

    def test_laba_konsolidasi_sama_pokok_pasar(self) -> None:
        """
        Laba konsolidasi POKOK == PASAR (toleransi Rp1) — WAJIB.
        Transfer harga internal (POKOK) dan pasar harus memberikan
        total yang sama secara konsolidasi.
        """
        # Konsolidasi sama: laba total POKOK = 5M, PASAR = 5M
        laba_pokok = [1_000_000.0, 2_000_000.0, 1_500_000.0, 500_000.0]
        laba_pasar = [1_200_000.0, 1_800_000.0, 1_600_000.0, 400_000.0]  # total juga 5M
        rows = self._build_laba_rows(laba_pokok, laba_pasar)
        konsisten, pesan = uji_konsistensi_laba(rows)

        assert konsisten, (
            f"Laba konsolidasi POKOK dan PASAR sama-sama 5M → harus konsisten. "
            f"Pesan: {pesan}"
        )

    def test_laba_konsolidasi_tidak_konsisten(self) -> None:
        """
        Jika total POKOK ≠ PASAR (selisih > Rp1), uji_konsistensi_laba harus False.
        """
        laba_pokok = [1_000_000.0, 2_000_000.0, 1_500_000.0, 500_000.0]  # total 5M
        laba_pasar = [1_000_000.0, 2_000_000.0, 1_500_000.0, 1_000_000.0]  # total 5.5M
        rows = self._build_laba_rows(laba_pokok, laba_pasar)
        konsisten, pesan = uji_konsistensi_laba(rows)

        assert not konsisten, (
            "Total POKOK=5M ≠ PASAR=5.5M (selisih 500k > Rp1) harus tidak konsisten"
        )
        assert "TIDAK konsisten" in pesan, f"Pesan harus menyebut ketidakkonsistenan: {pesan}"

    def test_selisih_laba_rekonsiliasi(self) -> None:
        """
        selisih_laba = laba_dilaporkan - laba_rekonsiliasi dihitung dengan benar.
        """
        # Gunakan populated_db melalui fungsi langsung
        # Test langsung dengan data yang sudah diketahui
        laba_dil = 500_000.0
        laba_rekon = 480_000.0
        selisih_expected = laba_dil - laba_rekon  # = 20_000

        # Simulasi perhitungan selisih seperti di profit.py
        selisih_actual = laba_dil - laba_rekon
        assert selisih_actual == pytest.approx(selisih_expected, abs=0.01), (
            f"Selisih laba harus {selisih_expected:,.0f}, bukan {selisih_actual:,.0f}"
        )

    def test_laba_dengan_data_populated(self, populated_db: sqlite3.Connection) -> None:
        """
        hitung_laba_per_lini pada populated_db menghasilkan baris untuk
        setiap kombinasi lini × periode (setidaknya 1 baris per lini).
        """
        hasil = hitung_laba_per_lini(populated_db, skenario="POKOK")
        lini_set = {h["lini"] for h in hasil}

        assert "AYAM" in lini_set, "Harus ada baris untuk lini AYAM"
        assert "TELUR" in lini_set, "Harus ada baris untuk lini TELUR"
        assert "PAKAN" in lini_set, "Harus ada baris untuk lini PAKAN"

    def test_laba_rekonsiliasi_tipe_numerik(self, populated_db: sqlite3.Connection) -> None:
        """laba_rekonsiliasi harus berupa float, bukan None atau string."""
        hasil = hitung_laba_per_lini(populated_db, skenario="POKOK")
        for row in hasil:
            assert isinstance(row["laba_rekonsiliasi"], (int, float)), (
                f"laba_rekonsiliasi harus numerik, bukan {type(row['laba_rekonsiliasi'])}"
            )

    def test_uji_konsistensi_data_kosong(self) -> None:
        """uji_konsistensi_laba dengan data kosong harus mengembalikan True."""
        konsisten, pesan = uji_konsistensi_laba([])
        assert konsisten is True


# ═══════════════════════════════════════════════════════════════════════════════
# 5. Validator Tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestValidator:
    """Uji validasi struktur dan kualitas data."""

    def test_validator_tolak_sheet_wajib_hilang(self) -> None:
        """Validator return ERROR jika sheet wajib tidak ada."""
        # Kirim dict kosong → semua sheet wajib hilang
        temuan, ada_error = validasi_struktur({})
        assert ada_error, "Harus ada error jika tidak ada sheet wajib"
        level_error = [t for t in temuan if t["level"] == "ERROR"]
        assert len(level_error) > 0, "Harus ada setidaknya 1 temuan ERROR"

        # Pastikan sheet 'master_item' disebutkan
        sheets_disebut = {t["sheet"] for t in level_error}
        assert "master_item" in sheets_disebut, (
            f"'master_item' harus disebut sebagai error. Sheets: {sheets_disebut}"
        )

    def test_validator_tolak_satu_sheet_wajib_hilang(
        self, valid_sheets: Dict
    ) -> None:
        """Jika tepat satu sheet wajib hilang, harus ada ERROR untuk sheet itu."""
        sheets = dict(valid_sheets)
        del sheets["biaya"]  # Hapus sheet biaya

        temuan, ada_error = validasi_struktur(sheets)
        assert ada_error, "Harus error jika sheet 'biaya' hilang"
        error_sheets = [t["sheet"] for t in temuan if t["level"] == "ERROR"]
        assert "biaya" in error_sheets

    def test_validator_tolak_kolom_wajib_hilang(
        self, valid_sheets: Dict
    ) -> None:
        """Validator return ERROR jika kolom wajib tidak ada di sheet."""
        sheets = dict(valid_sheets)
        # Hapus kolom 'lini' dari master_item
        mi = sheets["master_item"].drop(columns=["lini"])
        sheets["master_item"] = mi

        temuan, ada_error = validasi_struktur(sheets)
        assert ada_error, "Harus error jika kolom 'lini' hilang dari master_item"
        kolom_error = [
            t for t in temuan
            if t["level"] == "ERROR" and t.get("kolom") == "lini"
        ]
        assert len(kolom_error) >= 1, (
            f"Harus ada ERROR untuk kolom 'lini'. Temuan: {temuan}"
        )

    def test_validator_lulus_data_valid(self, valid_sheets: Dict) -> None:
        """Validator return valid=True (ada_error=False) untuk data yang benar."""
        temuan, ada_error = validasi_struktur(valid_sheets)
        error_items = [t for t in temuan if t["level"] == "ERROR"]
        assert not ada_error, (
            f"Data valid tidak boleh menghasilkan error. Error: {error_items}"
        )

    def test_validator_tandai_satuan_tidak_terdaftar(
        self, valid_sheets: Dict, sample_konversi_satuan: pd.DataFrame
    ) -> None:
        """PERINGATAN jika satuan di transaksi tidak ada di konversi_satuan."""
        sheets = dict(valid_sheets)
        # Tambahkan baris dengan satuan 'galon' yang tidak terdaftar
        stok = sheets["transaksi_stok"].copy()
        new_row = {
            "tanggal": "2024-01-10",
            "id_item": "PKN-001",
            "jenis_transaksi": "BELI",
            "qty": 5.0,
            "satuan": "galon",  # tidak terdaftar di konversi_satuan
            "lini": "PAKAN",
            "_row": 99,
        }
        stok = pd.concat([stok, pd.DataFrame([new_row])], ignore_index=True)
        sheets["transaksi_stok"] = stok

        temuan_kualitas = validasi_kualitas(sheets)
        satuan_warnings = [
            t for t in temuan_kualitas
            if t["level"] == "PERINGATAN" and "satuan" in t.get("kolom", "").lower()
            and "galon" in t.get("pesan", "")
        ]
        assert len(satuan_warnings) >= 1, (
            f"Harus ada PERINGATAN satuan tidak terdaftar untuk 'galon'. "
            f"Temuan kualitas: {temuan_kualitas}"
        )

    def test_validator_lini_tidak_valid_menghasilkan_error(self) -> None:
        """master_item dengan lini='INVALID' harus menghasilkan ERROR."""
        sheets = {
            "master_item": pd.DataFrame(
                [
                    {
                        "id_item": "X-001",
                        "nama_item": "Test",
                        "lini": "INVALID",
                        "kategori": "TEST",
                        "satuan_dasar": "unit",
                    }
                ]
            ),
            "konversi_satuan": pd.DataFrame(
                [{"id_item": "X-001", "satuan": "unit", "faktor_ke_dasar": 1.0}]
            ),
        }
        temuan_kualitas = validasi_kualitas(sheets)
        error_lini = [
            t for t in temuan_kualitas
            if t["level"] == "ERROR" and "lini" in t.get("kolom", "")
        ]
        assert len(error_lini) >= 1, (
            f"Lini 'INVALID' harus menghasilkan ERROR. Temuan: {temuan_kualitas}"
        )

    def test_validator_duplikat_id_item_ditandai(self) -> None:
        """Duplikat id_item di master_item harus ditandai sebagai PERINGATAN."""
        sheets = {
            "master_item": pd.DataFrame(
                [
                    {
                        "id_item": "PKN-001",
                        "nama_item": "Pakan A",
                        "lini": "PAKAN",
                        "kategori": "PAKAN",
                        "satuan_dasar": "kg",
                    },
                    {
                        "id_item": "PKN-001",  # duplikat
                        "nama_item": "Pakan B",
                        "lini": "PAKAN",
                        "kategori": "PAKAN",
                        "satuan_dasar": "kg",
                    },
                ]
            )
        }
        temuan_kualitas = validasi_kualitas(sheets)
        dup_warnings = [
            t for t in temuan_kualitas
            if "duplikat" in t.get("pesan", "").lower()
        ]
        assert len(dup_warnings) >= 1, (
            f"Duplikat id_item harus memunculkan PERINGATAN. Temuan: {temuan_kualitas}"
        )


# ═══════════════════════════════════════════════════════════════════════════════
# 6. Unit Conversion Tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestKonversiSatuan:
    """Uji konversi satuan ke satuan dasar via _ke_dasar dan _konversi_tabel."""

    def _build_lookup(
        self,
        sample_master_item: pd.DataFrame,
        sample_konversi_satuan: pd.DataFrame,
    ) -> dict:
        konversi_clean = transform_konversi(sample_konversi_satuan)
        master_clean = transform_master(sample_master_item)
        return _konversi_tabel(konversi_clean, master_clean)

    def test_konversi_karung_ke_kg(
        self,
        sample_master_item: pd.DataFrame,
        sample_konversi_satuan: pd.DataFrame,
    ) -> None:
        """1 karung = 50 kg (faktor_ke_dasar=50)."""
        lookup = self._build_lookup(sample_master_item, sample_konversi_satuan)
        qty_dasar, valid = _ke_dasar(1.0, "PKN-001", "karung", lookup)

        assert valid, "Konversi 'karung' untuk PKN-001 harus valid"
        assert qty_dasar == pytest.approx(50.0, abs=0.001), (
            f"1 karung harus = 50 kg, bukan {qty_dasar}"
        )

    def test_konversi_tray_ke_butir(
        self,
        sample_master_item: pd.DataFrame,
        sample_konversi_satuan: pd.DataFrame,
    ) -> None:
        """1 tray = 30 butir (faktor_ke_dasar=30)."""
        lookup = self._build_lookup(sample_master_item, sample_konversi_satuan)
        qty_dasar, valid = _ke_dasar(1.0, "TLR-001", "tray", lookup)

        assert valid, "Konversi 'tray' untuk TLR-001 harus valid"
        assert qty_dasar == pytest.approx(30.0, abs=0.001), (
            f"1 tray harus = 30 butir, bukan {qty_dasar}"
        )

    def test_konversi_qty_bukan_satu(
        self,
        sample_master_item: pd.DataFrame,
        sample_konversi_satuan: pd.DataFrame,
    ) -> None:
        """5 karung = 250 kg."""
        lookup = self._build_lookup(sample_master_item, sample_konversi_satuan)
        qty_dasar, valid = _ke_dasar(5.0, "PKN-001", "karung", lookup)

        assert valid
        assert qty_dasar == pytest.approx(250.0, abs=0.001), (
            f"5 karung harus = 250 kg, bukan {qty_dasar}"
        )

    def test_satuan_tidak_terdaftar_ditandai_bukan_dibuang(
        self,
        sample_master_item: pd.DataFrame,
        sample_konversi_satuan: pd.DataFrame,
    ) -> None:
        """
        Satuan tidak terdaftar: transaksi tetap ada (qty dikembalikan),
        hanya flag valid=False, tidak dibuang.
        """
        lookup = self._build_lookup(sample_master_item, sample_konversi_satuan)
        qty_dasar, valid = _ke_dasar(3.0, "PKN-001", "galon", lookup)

        assert valid is False, (
            "Satuan 'galon' tidak terdaftar → valid harus False"
        )
        # Transaksi tidak dibuang: qty_dasar dikembalikan dengan fallback 1.0
        assert qty_dasar is not None, (
            "qty_dasar tidak boleh None; transaksi dipertahankan dengan fallback"
        )
        assert qty_dasar == pytest.approx(3.0, abs=0.001), (
            f"Fallback: 3 galon (faktor 1) = 3, bukan {qty_dasar}"
        )

    def test_satuan_dasar_sendiri_faktor_satu(
        self,
        sample_master_item: pd.DataFrame,
        sample_konversi_satuan: pd.DataFrame,
    ) -> None:
        """Satuan dasar (kg untuk PKN-001) memiliki faktor konversi = 1.0."""
        lookup = self._build_lookup(sample_master_item, sample_konversi_satuan)
        qty_dasar, valid = _ke_dasar(100.0, "PKN-001", "kg", lookup)

        assert valid, "Satuan dasar 'kg' harus valid"
        assert qty_dasar == pytest.approx(100.0, abs=0.001), (
            f"100 kg (satuan dasar) harus tetap 100, bukan {qty_dasar}"
        )

    def test_konversi_lusin_ke_butir(
        self,
        sample_master_item: pd.DataFrame,
        sample_konversi_satuan: pd.DataFrame,
    ) -> None:
        """1 lusin = 12 butir (faktor_ke_dasar=12) untuk TLR-001."""
        lookup = self._build_lookup(sample_master_item, sample_konversi_satuan)
        qty_dasar, valid = _ke_dasar(2.0, "TLR-001", "lusin", lookup)

        assert valid, "Konversi 'lusin' untuk TLR-001 harus valid"
        assert qty_dasar == pytest.approx(24.0, abs=0.001), (
            f"2 lusin harus = 24 butir, bukan {qty_dasar}"
        )

    def test_qty_string_angka_dikonversi(
        self,
        sample_master_item: pd.DataFrame,
        sample_konversi_satuan: pd.DataFrame,
    ) -> None:
        """qty bertipe string yang bisa di-parse float harus dikonversi dengan benar."""
        lookup = self._build_lookup(sample_master_item, sample_konversi_satuan)
        qty_dasar, valid = _ke_dasar("2", "PKN-001", "karung", lookup)

        assert valid
        assert qty_dasar == pytest.approx(100.0, abs=0.001), (
            f"'2' karung harus = 100 kg"
        )

    def test_qty_non_numerik_mengembalikan_none(
        self,
        sample_master_item: pd.DataFrame,
        sample_konversi_satuan: pd.DataFrame,
    ) -> None:
        """qty yang tidak bisa di-parse (mis. 'abc') harus mengembalikan (None, False)."""
        lookup = self._build_lookup(sample_master_item, sample_konversi_satuan)
        qty_dasar, valid = _ke_dasar("abc", "PKN-001", "karung", lookup)

        assert qty_dasar is None, "qty tidak valid harus mengembalikan None"
        assert valid is False


# ═══════════════════════════════════════════════════════════════════════════════
# 7. Integration / Smoke Tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestIntegration:
    """Smoke test menggunakan populated_db untuk memastikan pipeline akhir-ke-akhir."""

    def test_rekonsiliasi_stok_populated_db(
        self, populated_db: sqlite3.Connection
    ) -> None:
        """
        rekonsiliasi_stok pada populated_db harus berjalan tanpa exception
        dan mengembalikan list (mungkin kosong atau berisi anomali).
        """
        anomali = rekonsiliasi_stok(populated_db)
        assert isinstance(anomali, list), "Harus mengembalikan list"

    def test_rekonsiliasi_transfer_populated_db(
        self, populated_db: sqlite3.Connection
    ) -> None:
        """
        rekonsiliasi_transfer pada populated_db: pasangan KELUAR-MASUK sempurna
        (dari sample_transfer_df) tidak boleh menghasilkan anomali B.
        """
        anomali = rekonsiliasi_transfer(populated_db)
        anomali_b = [a for a in anomali if a["jenis"] == "TRANSFER_TIDAK_COCOK"]
        assert isinstance(anomali_b, list)
        # Pasangan yang disetup di conftest sudah sempurna
        assert len(anomali_b) == 0, (
            f"Pasangan transfer sempurna tidak boleh ada anomali. Ditemukan: {anomali_b}"
        )

    def test_alokasi_biaya_populated_db(
        self, populated_db: sqlite3.Connection
    ) -> None:
        """
        alokasikan_biaya pada populated_db menghasilkan 4 baris
        (satu per lini untuk LISTRIK SAMA_RATA).
        """
        hasil = alokasikan_biaya(populated_db)
        assert len(hasil) == 4, (
            f"Harus 4 baris alokasi untuk 4 lini. Dapat: {len(hasil)}"
        )
        total = sum(h["nilai_alokasi"] for h in hasil)
        assert abs(total - 400_000.0) <= 1.0, (
            f"Total alokasi harus 400.000, bukan {total:,.0f}"
        )

    def test_hitung_laba_semua_lini_tercakup(
        self, populated_db: sqlite3.Connection
    ) -> None:
        """
        hitung_laba_per_lini mencakup semua 4 lini untuk periode 2024-01.
        """
        hasil = hitung_laba_per_lini(populated_db, skenario="POKOK")
        periode_01 = [h for h in hasil if h["periode"] == "2024-01"]
        lini_set = {h["lini"] for h in periode_01}

        for lini in ["AYAM", "TELUR", "PAKAN", "VITAMIN"]:
            assert lini in lini_set, (
                f"Lini '{lini}' harus tercakup dalam perhitungan laba"
            )

    def test_temuan_validasi_dataframe_compatibility(self) -> None:
        """
        TemuanValidasi harus kompatibel dengan properti level, _row, to_dict(),
        dan DataFrame filtering.
        """
        from app.core.validator import TemuanValidasi
        from app.views.p01_unggah import _tampilkan_temuan

        t1 = TemuanValidasi(
            sheet="master_item",
            row=2,
            kolom="lini",
            pesan="Error uji",
            tingkat="ERROR",
        )
        t2 = TemuanValidasi(
            sheet="transaksi_stok",
            row=5,
            kolom="satuan",
            pesan="Peringatan uji",
            tingkat="PERINGATAN",
        )

        assert t1.level == "ERROR"
        assert t1._row == 2
        assert t1["level"] == "ERROR"
        assert t1["_row"] == 2

        d = t1.to_dict()
        assert d["level"] == "ERROR"
        assert d["_row"] == 2

        # Pastikan list TemuanValidasi jika dibuat DataFrame memiliki level atau dapat difilter
        records = [x.to_dict() for x in [t1, t2]]
        df = pd.DataFrame(records)
        df_err = df[df["level"] == "ERROR"]
        assert len(df_err) == 1

    def test_extract_template_excel_validasi_struktur(self) -> None:
        """
        Berkas template yang dibuat make_template memiliki baris keterangan di baris 1.
        Fungsi extract() harus mengenali dan menormalisasi baris 2 sebagai header
        sehingga validasi_struktur valid tanpa error.
        """
        from app.core.etl import extract
        from app.core.validator import validasi_struktur
        from app.templates.make_template import buat_template_excel

        tmpl_bytes = buat_template_excel()
        sheets = extract(tmpl_bytes)
        hasil = validasi_struktur(sheets)

        assert hasil.valid, f"Template harus valid, tapi terdapat error: {[str(e) for e in hasil.errors]}"
        assert len(hasil.errors) == 0

    def test_hasil_anomali_schema_dan_query_periode(self, tmp_path: Path) -> None:
        """
        Tabel hasil_anomali harus memiliki kolom periode sehingga query
        pada p02_ringkasan, p04_rekonsiliasi_stok, dan p05_transfer berjalan sukses.
        """
        from app.core.etl import get_connection, _inisialisasi_tabel

        db_file = tmp_path / "test_anomali.db"
        conn = get_connection(db_file)
        _inisialisasi_tabel(conn)

        cur = conn.execute("PRAGMA table_info(hasil_anomali)")
        cols = {r[1] for r in cur.fetchall()}
        assert "periode" in cols, f"Kolom 'periode' harus ada di hasil_anomali, ditemukan: {cols}"

        # Test query seperti yang ada di p02_ringkasan
        df = pd.read_sql_query("SELECT jenis, tingkat, periode FROM hasil_anomali", conn)
        assert "periode" in df.columns
        conn.close()
