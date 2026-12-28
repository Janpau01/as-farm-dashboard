"""
schema.py — Definisi skema dan konstanta workbook Excel A&S Farm.
Sesuai persis dengan spesifikasi Kerja Praktek A&S Farm.
"""

from __future__ import annotations

from typing import Dict, List, Set

# ── Sheet Wajib dan Opsional ─────────────────────────────────────────────────
REQUIRED_SHEETS: List[str] = [
    "master_item",
    "konversi_satuan",
    "transaksi_stok",
    "penjualan",
    "biaya",
    "stock_opname",
    "parameter",
    "laba_dilaporkan",
]

OPTIONAL_SHEETS: List[str] = [
    "transfer_antar_lini",
    "alokasi_biaya",
]

SHEET_WAJIB = REQUIRED_SHEETS
SHEET_OPSIONAL = OPTIONAL_SHEETS

ALL_SHEETS: List[str] = REQUIRED_SHEETS + OPTIONAL_SHEETS

# ── Spesifikasi Kolom Wajib per Sheet ─────────────────────────────────────────
SHEET_COLUMNS: Dict[str, List[str]] = {
    "master_item": [
        "id_item",
        "nama_item",
        "lini",
        "kategori",
        "satuan_dasar",
    ],
    "konversi_satuan": [
        "id_item",
        "satuan",
        "faktor_ke_dasar",
    ],
    "transaksi_stok": [
        "tanggal",
        "id_item",
        "jenis_transaksi",
        "qty",
        "satuan",
    ],
    "transfer_antar_lini": [
        "tanggal",
        "id_item",
        "qty",
        "satuan",
        "lini_asal",
        "lini_tujuan",
        "sisi",
    ],
    "penjualan": [
        "tanggal",
        "id_item",
        "qty",
        "satuan",
        "harga_satuan",
        "pembeli_tipe",
    ],
    "biaya": [
        "tanggal",
        "jenis_biaya",
        "nilai",
        "lini_penanggung",
    ],
    "stock_opname": [
        "tanggal",
        "id_item",
        "qty_fisik",
        "satuan",
    ],
    "alokasi_biaya": [
        "jenis_biaya",
        "kunci",
        "bobot_ayam",
        "bobot_telur",
        "bobot_pakan",
        "bobot_vitamin",
    ],
    "parameter": [
        "parameter",
        "nilai",
    ],
    "laba_dilaporkan": [
        "periode",
        "lini",
        "laba",
    ],
}

# ── Nilai Enum yang Valid ────────────────────────────────────────────────────
JENIS_LINI_VALID: Set[str] = {"AYAM", "TELUR", "PAKAN", "VITAMIN"}

JENIS_TRANSAKSI_VALID: Set[str] = {
    "BELI",
    "PRODUKSI",
    "JUAL",
    "PAKAI_INTERNAL",
    "TRANSFER_MASUK",
    "TRANSFER_KELUAR",
    "SUSUT",
}

SUSUT_KETERANGAN_VALID: Set[str] = {
    "mati",
    "afkir",
    "pecah",
    "kedaluwarsa",
    "hilang",
}

SISI_VALID: Set[str] = {"KELUAR", "MASUK"}

PEMBELI_TIPE_VALID: Set[str] = {"LUAR", "INTERNAL"}

KUNCI_ALOKASI_VALID: Set[str] = {"MANUAL", "PENDAPATAN", "SAMA_RATA"}

SKENARIO_HARGA_TRANSFER: Set[str] = {"POKOK", "PASAR"}

# ── Parameter Default ─────────────────────────────────────────────────────────
DEFAULT_PARAMS: Dict[str, object] = {
    "toleransi_stok_persen": 2.0,
    "toleransi_stok_abs_default": 0.0,
    "toleransi_tanggal_transfer_hari": 1,
    "toleransi_qty_transfer_persen": 0.0,
    "skenario_harga_transfer": "POKOK",
    "hitung_kerugian_selisih_stok": "ya",
}

PARAMETER_DEFAULT = DEFAULT_PARAMS

# ── Palet Warna Lini Usaha ───────────────────────────────────────────────────
LINI_COLORS: Dict[str, str] = {
    "AYAM": "#D97706",     # Amber / Oranye Hangat
    "TELUR": "#0284C7",    # Biru Langit
    "PAKAN": "#059669",    # Hijau Emerald
    "VITAMIN": "#7C3AED",  # Ungu Indigo
}

WARNA_LINI = LINI_COLORS
LINI_COLORS_LIGHT: Dict[str, str] = {
    "AYAM": "rgba(217, 119, 6, 0.15)",
    "TELUR": "rgba(2, 132, 199, 0.15)",
    "PAKAN": "rgba(5, 150, 105, 0.15)",
    "VITAMIN": "rgba(124, 58, 237, 0.15)",
}

# ── Skema Format Template Sederhana (4 Sheet Inti + Panduan + Pengaturan) ───
SIMPLE_REQUIRED_SHEETS: List[str] = [
    "daftar_barang",
    "catat_harian",
    "biaya_operasional",
    "cek_stok_fisik",
]

SIMPLE_OPTIONAL_SHEETS: List[str] = [
    "pengaturan_sistem",
]

SIMPLE_ALL_SHEETS: List[str] = SIMPLE_REQUIRED_SHEETS + SIMPLE_OPTIONAL_SHEETS

SIMPLE_SHEET_COLUMNS: Dict[str, List[str]] = {
    "daftar_barang": [
        "kode_barang",
        "nama_barang",
        "lini_usaha",
        "satuan_dasar",
    ],
    "catat_harian": [
        "tanggal",
        "aktivitas",
        "nama_barang",
        "jumlah",
        "satuan",
    ],
    "biaya_operasional": [
        "tanggal",
        "keterangan_biaya",
        "nominal_rp",
        "untuk_lini",
    ],
    "cek_stok_fisik": [
        "tanggal_cek",
        "nama_barang",
        "stok_fisik_aktual",
        "satuan",
    ],
    "pengaturan_sistem": [
        "parameter",
        "nilai",
    ],
}

# Mapping aktivitas bahasa awam -> jenis_transaksi internal
AKTIVITAS_MAP: Dict[str, str] = {
    "beli stok masuk": "BELI",
    "panen produksi": "PRODUKSI",
    "jual ke pembeli": "JUAL",
    "dipakai kandang ayam": "PAKAI_INTERNAL",
    "dipakai kandang telur": "PAKAI_INTERNAL",
    "mati / pecah / rusak": "SUSUT",
    "mati/pecah/rusak": "SUSUT",
}

AKTIVITAS_VALID_LABELS: List[str] = [
    "Beli Stok Masuk",
    "Panen Produksi",
    "Jual ke Pembeli",
    "Dipakai Kandang Ayam",
    "Dipakai Kandang Telur",
    "Mati / Pecah / Rusak",
]

SATUAN_SEDERHANA_VALID: List[str] = [
    "ekor",
    "butir",
    "tray",
    "kg",
    "karung",
    "sachet",
    "box",
    "botol",
    "dus",
]

UNTUK_LINI_VALID_LABELS: List[str] = [
    "SEMUA LINI (BERSAMA)",
    "AYAM",
    "TELUR",
    "PAKAN",
    "VITAMIN",
]

UNTUK_LINI_MAP: Dict[str, str] = {
    "SEMUA LINI (BERSAMA)": "BERSAMA",
    "SEMUA LINI": "BERSAMA",
    "BERSAMA": "BERSAMA",
    "AYAM": "AYAM",
    "TELUR": "TELUR",
    "PAKAN": "PAKAN",
    "VITAMIN": "VITAMIN",
}

SKENARIO_SEDERHANA_MAP: Dict[str, str] = {
    "HARGA_POKOK": "POKOK",
    "POKOK": "POKOK",
    "HARGA_PASAR": "PASAR",
    "PASAR": "PASAR",
}

PARAM_SEDERHANA_ALIAS: Dict[str, str] = {
    "toleransi selisih stok (%)": "toleransi_stok_persen",
    "toleransi_stok_persen": "toleransi_stok_persen",
    "toleransi selisih stok (unit)": "toleransi_stok_abs_default",
    "toleransi_stok_abs_default": "toleransi_stok_abs_default",
    "toleransi beda hari transfer": "toleransi_tanggal_transfer_hari",
    "toleransi_tanggal_transfer_hari": "toleransi_tanggal_transfer_hari",
    "toleransi beda qty transfer (%)": "toleransi_qty_transfer_persen",
    "toleransi_qty_transfer_persen": "toleransi_qty_transfer_persen",
    "skenario harga transfer": "skenario_harga_transfer",
    "skenario_harga_transfer": "skenario_harga_transfer",
    "hitung kerugian selisih stok": "hitung_kerugian_selisih_stok",
    "hitung_kerugian_selisih_stok": "hitung_kerugian_selisih_stok",
    "harga_transfer_pasar_default": "harga_transfer_pasar_default",
}
