"""
conftest.py — Pytest fixtures untuk A&S Farm BI Dashboard test suite.
Semua fixture bersifat standalone; tidak bergantung pada file eksternal.
"""

from __future__ import annotations

import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Dict

import pandas as pd
import pytest

# ── Path manipulation ──────────────────────────────────────────────────────────
# Tambahkan root proyek ke sys.path agar import app.core.* bekerja.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# ── DDL minimal untuk test database ───────────────────────────────────────────
_DDL = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS dim_item (
    id_item TEXT PRIMARY KEY, nama_item TEXT, lini TEXT, kategori TEXT, satuan_dasar TEXT
);
CREATE TABLE IF NOT EXISTS dim_lini (lini TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS konversi_satuan (
    id_item TEXT, satuan TEXT, faktor_ke_dasar REAL,
    PRIMARY KEY (id_item, satuan)
);
CREATE TABLE IF NOT EXISTS fact_stok (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tanggal TEXT, id_item TEXT, jenis_transaksi TEXT,
    qty_dasar REAL, qty_original REAL, satuan_original TEXT,
    nilai REAL, lini TEXT, lini_tujuan TEXT,
    no_ref TEXT, keterangan TEXT, periode TEXT, _row INTEGER
);
CREATE TABLE IF NOT EXISTS fact_transfer (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tanggal TEXT, id_item TEXT, qty_dasar REAL,
    qty_original REAL, satuan_original TEXT,
    lini_asal TEXT, lini_tujuan TEXT, sisi TEXT,
    no_ref TEXT, nilai REAL, periode TEXT, _row INTEGER
);
CREATE TABLE IF NOT EXISTS fact_penjualan (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tanggal TEXT, id_item TEXT, qty_dasar REAL,
    qty_original REAL, satuan_original TEXT,
    harga_satuan REAL, harga_satuan_dasar REAL, total_nilai REAL,
    pembeli_tipe TEXT, lini TEXT, periode TEXT, _row INTEGER
);
CREATE TABLE IF NOT EXISTS fact_biaya (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tanggal TEXT, jenis_biaya TEXT, nilai REAL,
    lini_penanggung TEXT, periode TEXT, _row INTEGER
);
CREATE TABLE IF NOT EXISTS fact_opname (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tanggal TEXT, id_item TEXT, qty_fisik_dasar REAL,
    qty_fisik_original REAL, satuan_original TEXT,
    periode TEXT, _row INTEGER
);
CREATE TABLE IF NOT EXISTS param (
    parameter TEXT PRIMARY KEY, nilai TEXT, keterangan TEXT
);
CREATE TABLE IF NOT EXISTS laba_dilaporkan (
    periode TEXT, lini TEXT, laba REAL, PRIMARY KEY (periode, lini)
);
CREATE TABLE IF NOT EXISTS alokasi_config (
    jenis_biaya TEXT PRIMARY KEY, kunci TEXT,
    bobot_ayam REAL, bobot_telur REAL, bobot_pakan REAL, bobot_vitamin REAL
);
CREATE TABLE IF NOT EXISTS hasil_anomali (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    jenis TEXT, tingkat TEXT, id_item TEXT, lini TEXT,
    periode TEXT, tanggal TEXT, selisih REAL, nilai_rp REAL,
    keterangan TEXT, sheet TEXT, _row TEXT
);
CREATE TABLE IF NOT EXISTS hasil_laba (
    lini TEXT, periode TEXT, skenario TEXT,
    pendapatan_eksternal REAL DEFAULT 0, pendapatan_internal REAL DEFAULT 0,
    hpp REAL DEFAULT 0, biaya_transfer_masuk REAL DEFAULT 0,
    beban_langsung REAL DEFAULT 0, beban_bersama REAL DEFAULT 0,
    nilai_susut REAL DEFAULT 0, kerugian_selisih REAL DEFAULT 0,
    laba_rekonsiliasi REAL DEFAULT 0, laba_dilaporkan REAL,
    selisih_laba REAL, PRIMARY KEY (lini, periode, skenario)
);
CREATE TABLE IF NOT EXISTS hasil_alokasi (
    periode TEXT, jenis_biaya TEXT, lini TEXT, nilai_alokasi REAL,
    PRIMARY KEY (periode, jenis_biaya, lini)
);
CREATE TABLE IF NOT EXISTS meta_etl (kunci TEXT PRIMARY KEY, nilai TEXT);
"""

_PARAM_DEFAULT = {
    "toleransi_stok_persen": "2.0",
    "toleransi_stok_abs_default": "0.0",
    "toleransi_tanggal_transfer_hari": "1",
    "toleransi_qty_transfer_persen": "0.0",
    "skenario_harga_transfer": "POKOK",
    "hitung_kerugian_selisih_stok": "ya",
    "harga_transfer_pasar_default": "0",
}


# ── Helper ─────────────────────────────────────────────────────────────────────

def _init_db(conn: sqlite3.Connection) -> None:
    """Buat semua tabel dan isi parameter default."""
    for stmt in _DDL.strip().split(";"):
        stmt = stmt.strip()
        if stmt:
            conn.execute(stmt)
    param_rows = [
        {"parameter": k, "nilai": v, "keterangan": ""}
        for k, v in _PARAM_DEFAULT.items()
    ]
    pd.DataFrame(param_rows).to_sql("param", conn, if_exists="append", index=False)
    conn.commit()


def _set_param(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO param (parameter, nilai, keterangan) VALUES (?,?,'')",
        (key, value),
    )
    conn.commit()


# ── DataFrames fixtures ────────────────────────────────────────────────────────

@pytest.fixture
def sample_master_item() -> pd.DataFrame:
    """DataFrame master_item minimal untuk testing (4 lini)."""
    return pd.DataFrame(
        {
            "id_item": ["AYM-001", "TLR-001", "PKN-001", "VIT-001"],
            "nama_item": ["Ayam Broiler", "Telur Ayam", "Pakan Starter", "Vitamin B-Complex"],
            "lini": ["AYAM", "TELUR", "PAKAN", "VITAMIN"],
            "kategori": ["TERNAK", "PRODUKSI", "PAKAN", "SUPLEMEN"],
            "satuan_dasar": ["ekor", "butir", "kg", "liter"],
        }
    )


@pytest.fixture
def sample_konversi_satuan() -> pd.DataFrame:
    """DataFrame konversi_satuan: karung=50 kg, tray=30 butir, lusin=12 butir."""
    return pd.DataFrame(
        {
            "id_item": ["PKN-001", "TLR-001", "TLR-001", "PKN-001"],
            "satuan": ["karung", "tray", "lusin", "kg"],
            "faktor_ke_dasar": [50.0, 30.0, 12.0, 1.0],
        }
    )


@pytest.fixture
def sample_transaksi_stok() -> pd.DataFrame:
    """DataFrame transaksi_stok minimal untuk satu periode."""
    return pd.DataFrame(
        {
            "tanggal": [
                "2024-01-05", "2024-01-10", "2024-01-15",
                "2024-01-20", "2024-01-25",
            ],
            "id_item": ["PKN-001", "PKN-001", "TLR-001", "TLR-001", "AYM-001"],
            "jenis_transaksi": ["BELI", "JUAL", "PRODUKSI", "JUAL", "BELI"],
            "qty_dasar": [1000.0, 300.0, 5000.0, 1500.0, 50.0],
            "qty_original": [20.0, 300.0, 5000.0, 50.0, 50.0],
            "satuan_original": ["karung", "kg", "butir", "tray", "ekor"],
            "nilai": [
                5_000_000.0, None, None, None, 15_000_000.0
            ],
            "lini": ["PAKAN", "PAKAN", "TELUR", "TELUR", "AYAM"],
            "lini_tujuan": [None, None, None, None, None],
            "no_ref": ["BL-001", None, None, None, "BL-002"],
            "keterangan": [None, None, None, None, None],
            "periode": ["2024-01", "2024-01", "2024-01", "2024-01", "2024-01"],
            "_row": [2, 3, 4, 5, 6],
        }
    )


@pytest.fixture
def sample_transfer_df() -> pd.DataFrame:
    """DataFrame transfer_antar_lini: satu pasang KELUAR-MASUK yang cocok."""
    return pd.DataFrame(
        {
            "tanggal": ["2024-01-12", "2024-01-12"],
            "id_item": ["PKN-001", "PKN-001"],
            "qty_dasar": [200.0, 200.0],
            "qty_original": [4.0, 4.0],
            "satuan_original": ["karung", "karung"],
            "lini_asal": ["PAKAN", "PAKAN"],
            "lini_tujuan": ["AYAM", "AYAM"],
            "sisi": ["KELUAR", "MASUK"],
            "no_ref": ["TR-001", "TR-001"],
            "nilai": [1_000_000.0, 1_000_000.0],
            "periode": ["2024-01", "2024-01"],
            "_row": [2, 3],
        }
    )


@pytest.fixture
def sample_opname_df() -> pd.DataFrame:
    """DataFrame fact_opname: dua titik opname PKN-001."""
    return pd.DataFrame(
        {
            "tanggal": ["2024-01-01", "2024-01-31"],
            "id_item": ["PKN-001", "PKN-001"],
            "qty_fisik_dasar": [0.0, 700.0],
            "qty_fisik_original": [0.0, 14.0],
            "satuan_original": ["karung", "karung"],
            "periode": ["2024-01", "2024-01"],
            "_row": [2, 3],
        }
    )


# ── Database fixtures ──────────────────────────────────────────────────────────

@pytest.fixture
def temp_db(tmp_path: Path) -> Path:
    """Temporary SQLite database (dibuat baru, dihapus setelah test)."""
    db_path = tmp_path / "test_as_farm.db"
    return db_path


@pytest.fixture
def empty_db(temp_db: Path) -> sqlite3.Connection:
    """Koneksi ke database kosong yang sudah diinisialisasi skema + param."""
    conn = sqlite3.connect(str(temp_db))
    _init_db(conn)
    yield conn
    conn.close()


@pytest.fixture
def populated_db(
    temp_db: Path,
    sample_master_item: pd.DataFrame,
    sample_konversi_satuan: pd.DataFrame,
    sample_transaksi_stok: pd.DataFrame,
    sample_transfer_df: pd.DataFrame,
    sample_opname_df: pd.DataFrame,
) -> sqlite3.Connection:
    """
    Database lengkap dengan semua sample data yang sudah di-load.
    Cocok untuk pengujian rekonsiliasi stok, transfer, alokasi, dan laba.
    """
    conn = sqlite3.connect(str(temp_db))
    _init_db(conn)

    # dim_item
    sample_master_item.to_sql("dim_item", conn, if_exists="append", index=False)

    # dim_lini
    pd.DataFrame({"lini": ["AYAM", "TELUR", "PAKAN", "VITAMIN"]}).to_sql(
        "dim_lini", conn, if_exists="append", index=False
    )

    # konversi_satuan
    sample_konversi_satuan.to_sql("konversi_satuan", conn, if_exists="append", index=False)

    # fact_stok
    sample_transaksi_stok.to_sql("fact_stok", conn, if_exists="append", index=False)

    # fact_transfer
    sample_transfer_df.to_sql("fact_transfer", conn, if_exists="append", index=False)

    # fact_opname
    sample_opname_df.to_sql("fact_opname", conn, if_exists="append", index=False)

    # fact_penjualan — telur terjual ke luar
    penjualan = pd.DataFrame(
        {
            "tanggal": ["2024-01-20", "2024-01-20", "2024-01-20", "2024-01-20"],
            "id_item": ["TLR-001", "PKN-001", "AYM-001", "VIT-001"],
            "qty_dasar": [1500.0, 300.0, 10.0, 5.0],
            "qty_original": [50.0, 300.0, 10.0, 5.0],
            "satuan_original": ["tray", "kg", "ekor", "liter"],
            "harga_satuan": [60_000.0, 10_000.0, 80_000.0, 50_000.0],
            "harga_satuan_dasar": [2_000.0, 10_000.0, 80_000.0, 50_000.0],
            "total_nilai": [
                3_000_000.0, 3_000_000.0, 800_000.0, 250_000.0
            ],
            "pembeli_tipe": ["LUAR", "LUAR", "LUAR", "LUAR"],
            "lini": ["TELUR", "PAKAN", "AYAM", "VITAMIN"],
            "periode": ["2024-01", "2024-01", "2024-01", "2024-01"],
            "_row": [2, 3, 4, 5],
        }
    )
    penjualan.to_sql("fact_penjualan", conn, if_exists="append", index=False)

    # fact_biaya — satu biaya BERSAMA dan satu per lini
    biaya = pd.DataFrame(
        {
            "tanggal": ["2024-01-31", "2024-01-31"],
            "jenis_biaya": ["LISTRIK", "GAJI_KANDANG"],
            "nilai": [400_000.0, 2_000_000.0],
            "lini_penanggung": ["BERSAMA", "AYAM"],
            "periode": ["2024-01", "2024-01"],
            "_row": [2, 3],
        }
    )
    biaya.to_sql("fact_biaya", conn, if_exists="append", index=False)

    # alokasi_config — LISTRIK dibagi SAMA_RATA
    alokasi_cfg = pd.DataFrame(
        {
            "jenis_biaya": ["LISTRIK"],
            "kunci": ["SAMA_RATA"],
            "bobot_ayam": [25.0],
            "bobot_telur": [25.0],
            "bobot_pakan": [25.0],
            "bobot_vitamin": [25.0],
        }
    )
    alokasi_cfg.to_sql("alokasi_config", conn, if_exists="append", index=False)

    # hasil_alokasi — pre-computed supaya hitung_laba bisa berjalan
    alokasi_hasil = pd.DataFrame(
        {
            "periode": ["2024-01"] * 4,
            "jenis_biaya": ["LISTRIK"] * 4,
            "lini": ["AYAM", "TELUR", "PAKAN", "VITAMIN"],
            "nilai_alokasi": [100_000.0, 100_000.0, 100_000.0, 100_000.0],
        }
    )
    alokasi_hasil.to_sql("hasil_alokasi", conn, if_exists="append", index=False)

    # laba_dilaporkan
    laba_dil = pd.DataFrame(
        {
            "periode": ["2024-01"] * 4,
            "lini": ["AYAM", "TELUR", "PAKAN", "VITAMIN"],
            "laba": [500_000.0, 2_500_000.0, 1_500_000.0, 100_000.0],
        }
    )
    laba_dil.to_sql("laba_dilaporkan", conn, if_exists="append", index=False)

    conn.commit()
    yield conn
    conn.close()


# ── Helper sheet dicts untuk validator tests ───────────────────────────────────

@pytest.fixture
def valid_sheets(
    sample_master_item: pd.DataFrame,
    sample_konversi_satuan: pd.DataFrame,
    sample_transaksi_stok: pd.DataFrame,
) -> Dict[str, pd.DataFrame]:
    """Dict sheet lengkap dan valid untuk validator."""
    penjualan = pd.DataFrame(
        {
            "tanggal": ["2024-01-20"],
            "id_item": ["TLR-001"],
            "qty": [50.0],
            "satuan": ["tray"],
            "harga_satuan": [60_000.0],
            "pembeli_tipe": ["LUAR"],
        }
    )
    biaya = pd.DataFrame(
        {
            "tanggal": ["2024-01-31"],
            "jenis_biaya": ["LISTRIK"],
            "nilai": [400_000.0],
            "lini_penanggung": ["BERSAMA"],
        }
    )
    opname = pd.DataFrame(
        {
            "tanggal": ["2024-01-31"],
            "id_item": ["PKN-001"],
            "qty_fisik": [700.0],
            "satuan": ["kg"],
        }
    )
    parameter = pd.DataFrame(
        {"parameter": ["toleransi_stok_persen"], "nilai": ["2.0"]}
    )
    laba_dil = pd.DataFrame(
        {
            "periode": ["2024-01"] * 4,
            "lini": ["AYAM", "TELUR", "PAKAN", "VITAMIN"],
            "laba": [500_000.0, 2_500_000.0, 1_500_000.0, 100_000.0],
        }
    )

    stok = sample_transaksi_stok.rename(
        columns={"qty_dasar": "qty", "satuan_original": "satuan"}
    ).copy()
    stok["qty"] = stok.get("qty_original", stok.get("qty_dasar", stok.get("qty")))
    stok = sample_transaksi_stok[
        ["tanggal", "id_item", "jenis_transaksi", "qty_dasar",
         "satuan_original", "lini", "_row"]
    ].copy()
    stok = stok.rename(columns={"qty_dasar": "qty", "satuan_original": "satuan"})

    return {
        "master_item": sample_master_item.copy(),
        "konversi_satuan": sample_konversi_satuan.copy(),
        "transaksi_stok": stok,
        "penjualan": penjualan,
        "biaya": biaya,
        "stock_opname": opname,
        "parameter": parameter,
        "laba_dilaporkan": laba_dil,
    }
