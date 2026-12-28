"""
etl.py — Modul Extract-Transform-Load untuk Dashboard BI A&S Farm.
Mendukung Format Lengkap (10 sheet) dan Format Sederhana (4 sheet inti).
"""

from __future__ import annotations

import io
import logging
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import numpy as np
import pandas as pd

from app.core.db import (
    DB_PATH,
    close_conn,
    commit_conn,
    ensure_column,
    exec_sql,
    fetchall_sql,
    fetchone_sql,
    get_connection as _db_get_connection,
    is_postgres_mode,
    list_tables,
    rollback_conn,
    write_df,
)
from app.core.schema import (
    AKTIVITAS_MAP,
    DEFAULT_PARAMS,
    JENIS_LINI_VALID,
    PARAM_SEDERHANA_ALIAS,
    SHEET_COLUMNS,
    SIMPLE_SHEET_COLUMNS,
    SKENARIO_SEDERHANA_MAP,
    UNTUK_LINI_MAP,
)
from app.core.validator import deteksi_format_excel, validasi_kualitas, validasi_struktur

logger = logging.getLogger(__name__)


def get_connection(db_path: Optional[Union[Path, str]] = DB_PATH):
    """Buat dan kembalikan koneksi ke database aktif (Supabase PostgreSQL atau SQLite lokal)."""
    conn = _db_get_connection(db_path)
    try:
        if "hasil_anomali" in list_tables(conn):
            ensure_column(conn, "hasil_anomali", "periode", "TEXT")
            # Backfill kolom periode jika tabel berasal dari skema lama
            rows_empty = fetchone_sql(
                conn,
                "SELECT COUNT(*) FROM hasil_anomali WHERE periode IS NULL OR periode = ''",
            )
            if rows_empty and int(rows_empty[0] or 0) > 0:
                exec_sql(
                    conn,
                    "UPDATE hasil_anomali SET periode = SUBSTR(COALESCE(periode_awal, ''), 1, 7) "
                    "WHERE periode IS NULL OR periode = ''",
                )
        commit_conn(conn)
    except Exception as exc:
        rollback_conn(conn)
        logger.warning("Gagal memeriksa/migrasi skema awal tabel hasil_anomali: %s", exc)
    return conn


def _inisialisasi_tabel(conn: sqlite3.Connection) -> None:
    """Inisialisasi semua tabel di SQLite."""
    ddls = [
        """
        CREATE TABLE IF NOT EXISTS dim_item (
            id_item TEXT PRIMARY KEY,
            nama_item TEXT,
            lini TEXT,
            kategori TEXT,
            satuan_dasar TEXT,
            harga_beli REAL DEFAULT 0
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS dim_lini (
            lini TEXT PRIMARY KEY
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS dim_tanggal (
            tanggal_id TEXT PRIMARY KEY,
            tahun INTEGER,
            bulan INTEGER,
            hari INTEGER,
            nama_hari TEXT,
            nama_bulan TEXT,
            kuartal INTEGER,
            semester INTEGER,
            periode TEXT
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS konversi_satuan (
            id_item TEXT,
            satuan TEXT,
            faktor_ke_dasar REAL,
            PRIMARY KEY (id_item, satuan)
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS fact_stok (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            _row INTEGER,
            tanggal TEXT,
            id_item TEXT,
            jenis_transaksi TEXT,
            qty_dasar REAL,
            qty_original REAL,
            satuan_original TEXT,
            nilai REAL,
            lini TEXT,
            lini_tujuan TEXT,
            kategori TEXT,
            no_ref TEXT,
            keterangan TEXT,
            periode TEXT,
            _satuan_dikonversi INTEGER DEFAULT 1
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS fact_transfer (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            _row INTEGER,
            tanggal TEXT,
            id_item TEXT,
            qty_dasar REAL,
            qty_original REAL,
            satuan_original TEXT,
            lini_asal TEXT,
            lini_tujuan TEXT,
            sisi TEXT,
            no_ref TEXT,
            nilai REAL,
            periode TEXT,
            _satuan_dikonversi INTEGER DEFAULT 1
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS fact_penjualan (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            _row INTEGER,
            tanggal TEXT,
            id_item TEXT,
            qty_dasar REAL,
            qty_original REAL,
            satuan_original TEXT,
            harga_satuan REAL,
            harga_satuan_dasar REAL,
            total_nilai REAL,
            pembeli_tipe TEXT,
            lini TEXT,
            periode TEXT,
            _satuan_dikonversi INTEGER DEFAULT 1
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS fact_biaya (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            _row INTEGER,
            tanggal TEXT,
            jenis_biaya TEXT,
            nilai REAL,
            lini_penanggung TEXT,
            periode TEXT
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS fact_opname (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            _row INTEGER,
            tanggal TEXT,
            id_item TEXT,
            qty_fisik_dasar REAL,
            qty_fisik_original REAL,
            satuan_original TEXT,
            periode TEXT,
            _satuan_dikonversi INTEGER DEFAULT 1
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS alokasi_config (
            jenis_biaya TEXT PRIMARY KEY,
            kunci TEXT,
            bobot_ayam REAL,
            bobot_telur REAL,
            bobot_pakan REAL,
            bobot_vitamin REAL
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS param (
            parameter TEXT PRIMARY KEY,
            nilai TEXT,
            keterangan TEXT
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS laba_dilaporkan (
            periode TEXT,
            lini TEXT,
            laba REAL,
            PRIMARY KEY (periode, lini)
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS hasil_anomali (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            jenis TEXT,
            tingkat TEXT,
            id_item TEXT,
            nama_item TEXT,
            lini TEXT,
            periode TEXT,
            periode_awal TEXT,
            periode_akhir TEXT,
            stok_awal REAL,
            stok_teoritis REAL,
            stok_fisik REAL,
            selisih REAL,
            selisih_stok REAL,
            nilai_rp REAL,
            nilai_selisih_rp REAL,
            keterangan TEXT,
            sheet TEXT,
            _row TEXT,
            rows_terkait TEXT,
            dibuat_pada TEXT DEFAULT (datetime('now','localtime'))
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS hasil_laba (
            lini TEXT,
            periode TEXT,
            skenario TEXT,
            pendapatan_eksternal REAL DEFAULT 0,
            pendapatan_internal REAL DEFAULT 0,
            hpp REAL DEFAULT 0,
            biaya_transfer_masuk REAL DEFAULT 0,
            beban_langsung REAL DEFAULT 0,
            beban_bersama REAL DEFAULT 0,
            nilai_susut REAL DEFAULT 0,
            kerugian_selisih REAL DEFAULT 0,
            laba_rekonsiliasi REAL DEFAULT 0,
            laba_dilaporkan REAL,
            selisih_laba REAL,
            PRIMARY KEY (lini, periode, skenario)
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS hasil_alokasi (
            periode TEXT,
            jenis_biaya TEXT,
            lini TEXT,
            nilai_alokasi REAL,
            PRIMARY KEY (periode, jenis_biaya, lini)
        );
        """,
    ]
    for ddl in ddls:
        exec_sql(conn, ddl)
    commit_conn(conn)


# ── Transformasi Helper untuk Satuan & Master ─────────────────────────────────

def transform_master(df: pd.DataFrame) -> pd.DataFrame:
    """Bersihkan master_item: rapikan nama_item dan lini."""
    df = df.copy()
    col_id = "id_item" if "id_item" in df.columns else "kode_item"
    df["id_item"] = df[col_id].astype(str).str.strip()
    if "nama_item" in df.columns:
        df["nama_item"] = df["nama_item"].astype(str).str.strip()
    if "lini" in df.columns:
        df["lini"] = df["lini"].astype(str).str.strip().str.upper()
    if "satuan_dasar" in df.columns:
        df["satuan_dasar"] = df["satuan_dasar"].astype(str).str.strip().str.lower()
    return df


def transform_konversi(df: pd.DataFrame) -> pd.DataFrame:
    """Bersihkan konversi_satuan."""
    df = df.copy()
    col_id = "id_item" if "id_item" in df.columns else "kode_item"
    df["id_item"] = df[col_id].astype(str).str.strip()
    df["satuan"] = df["satuan"].astype(str).str.strip().str.lower()
    df["faktor_ke_dasar"] = pd.to_numeric(df["faktor_ke_dasar"], errors="coerce").fillna(1.0)
    return df


def _konversi_tabel(konversi_clean: pd.DataFrame, master_clean: pd.DataFrame) -> dict:
    """Bangun lookup dict (id_item, satuan) -> faktor_ke_dasar dan satuan_dasar."""
    lookup = {}
    master_dict = {}
    for _, r in master_clean.iterrows():
        i_id = str(r["id_item"]).strip()
        sat_dasar = str(r.get("satuan_dasar", "")).strip().lower()
        master_dict[i_id] = sat_dasar
        lookup[(i_id, sat_dasar)] = 1.0

    for _, r in konversi_clean.iterrows():
        i_id = str(r["id_item"]).strip()
        sat = str(r["satuan"]).strip().lower()
        faktor = float(r.get("faktor_ke_dasar", 1.0))
        lookup[(i_id, sat)] = faktor

    lookup["_master_dasar"] = master_dict
    return lookup


def _ke_dasar(qty: Any, id_item: str, satuan: str, lookup: dict) -> Tuple[Optional[float], bool]:
    """
    Konversi nilai qty ke satuan dasar menggunakan lookup.
    Return: (qty_dasar, valid).
    Jika satuan tidak terdaftar, qty_dasar = qty * 1.0, valid = False.
    Jika qty bukan numerik, return (None, False).
    """
    try:
        if pd.isna(qty):
            return None, False
        qty_num = float(qty)
    except (ValueError, TypeError):
        return None, False

    i_id = str(id_item).strip()
    sat = str(satuan).strip().lower()

    key = (i_id, sat)
    if key in lookup:
        return qty_num * lookup[key], True

    master_dasar = lookup.get("_master_dasar", {})
    if sat and sat == master_dasar.get(i_id, ""):
        return qty_num, True

    return qty_num, False


# ── Normalisasi & Ekstraksi Sheet ─────────────────────────────────────────────

def _norm_text_key(val: Any) -> str:
    """Normalisasi teks nama barang menjadi huruf kecil spasi tunggal."""
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return ""
    return " ".join(str(val).strip().lower().split())


def _drop_empty_rows(df: pd.DataFrame) -> pd.DataFrame:
    """Hapus baris yang seluruh kolom datanya kosong (kecuali _row)."""
    if df.empty:
        return df
    data_cols = [c for c in df.columns if c != "_row"]
    if not data_cols:
        return df.iloc[0:0]
    mask_non_empty = pd.Series(False, index=df.index)
    for col in data_cols:
        s = df[col]
        col_has_val = s.notna() & (~s.astype(str).str.strip().isin(["", "nan", "None", "NaT"]))
        mask_non_empty = mask_non_empty | col_has_val
    return df[mask_non_empty].reset_index(drop=True)


def _normalize_sheet_df(df: pd.DataFrame) -> pd.DataFrame:
    """Normalisasi header sheet Excel, menangani baris banner/keterangan di baris pertama."""
    df = df.copy()
    if len(df.columns) > 0:
        df.columns = [str(c).strip() for c in df.columns]
    if df.empty:
        df.columns = [str(c).strip().lower() for c in df.columns]
        return df

    first_col = str(df.columns[0]).strip()
    all_known = {c for cols in SHEET_COLUMNS.values() for c in cols} | {
        c for cols in SIMPLE_SHEET_COLUMNS.values() for c in cols
    } | {"bulan", "lini_usaha", "laba_versi_pemilik_rp", "keterangan_biaya", "cara_bagi"}

    cur_match = sum(1 for c in df.columns if str(c).strip().lower() in all_known)
    r0_match = 0
    if len(df) > 0:
        r0_vals = [str(x).strip().lower() for x in df.iloc[0].values if pd.notna(x)]
        r0_match = sum(1 for c in r0_vals if c in all_known)

    row_offset = 2
    if first_col.startswith("#") or (cur_match == 0 and r0_match > 0):
        new_cols = [
            str(x).strip() if pd.notna(x) else f"unnamed_{i}"
            for i, x in enumerate(df.iloc[0])
        ]
        df = df.iloc[1:].copy()
        df.columns = new_cols
        df.reset_index(drop=True, inplace=True)
        row_offset = 3

    df.columns = [str(c).strip().lower() for c in df.columns]

    # Tambahkan nomor baris Excel asli sebelum filter baris kosong
    df["_row"] = df.index + row_offset

    # Hapus baris komentar sisa jika ada (diawali '#')
    if not df.empty and len(df.columns) > 0:
        first_col_name = df.columns[0]
        mask_komentar = df[first_col_name].astype(str).str.strip().str.startswith("#")
        if mask_komentar.any():
            df = df[~mask_komentar].reset_index(drop=True)

    return _drop_empty_rows(df)


def _split_cek_stok_fisik(df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Pisahkan sheet Cek_Stok_Fisik menjadi:
    - Bagian A: Tabel Opname (tanggal_cek, nama_barang, stok_fisik_aktual, satuan, _row)
    - Bagian B: Tabel Laba Pemilik (bulan, lini_usaha, laba_versi_pemilik_rp)
    Mendukung tata letak berdampingan (side-by-side) maupun bertumpuk.
    """
    cols_a = [c for c in ["tanggal_cek", "nama_barang", "stok_fisik_aktual", "satuan", "_row"] if c in df.columns]
    cols_b = [c for c in ["bulan", "lini_usaha", "laba_versi_pemilik_rp"] if c in df.columns]

    df_a = df[cols_a].copy() if cols_a else pd.DataFrame()
    if not df_a.empty:
        check_a = [c for c in ["tanggal_cek", "nama_barang", "stok_fisik_aktual"] if c in df_a.columns]
        if check_a:
            df_a = df_a[df_a[check_a].notna().any(axis=1)].reset_index(drop=True)

    df_b = pd.DataFrame()
    if cols_b:
        df_b = df[cols_b].copy()
        df_b = _drop_empty_rows(df_b)

    return df_a, df_b


def _split_pengaturan_sistem(df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Pisahkan sheet Pengaturan_Sistem menjadi:
    - Tabel Parameter (parameter, nilai, keterangan)
    - Tabel Alokasi Biaya (keterangan_biaya, cara_bagi, bobot_ayam, bobot_telur, bobot_pakan, bobot_vitamin)
    """
    cols_p = [c for c in ["parameter", "nilai", "keterangan", "_row"] if c in df.columns]
    cols_al = [
        c for c in [
            "keterangan_biaya", "cara_bagi", "bobot_ayam",
            "bobot_telur", "bobot_pakan", "bobot_vitamin", "_row",
        ]
        if c in df.columns
    ]

    df_p = _drop_empty_rows(df[cols_p].copy()) if cols_p else pd.DataFrame()
    df_al = _drop_empty_rows(df[cols_al].copy()) if cols_al else pd.DataFrame()
    return df_p, df_al


def extract(file_bytes: bytes) -> Dict[str, pd.DataFrame]:
    """Ekstrak semua sheet dari file Excel ke dalam dictionary DataFrame dengan normalisasi header & sheet."""
    excel_file = io.BytesIO(file_bytes)
    raw_sheets = pd.read_excel(excel_file, sheet_name=None)

    hasil: Dict[str, pd.DataFrame] = {}
    for name, df in raw_sheets.items():
        clean_name = str(name).strip().lower().replace(" ", "_")
        if clean_name in ("petunjuk", "panduan_singkat", "panduan", "readme", "instructions", "instruksi"):
            continue
        if clean_name == "pengaturan_awal":
            clean_name = "pengaturan_sistem"

        norm_df = _normalize_sheet_df(df)
        if clean_name == "cek_stok_fisik":
            df_a, df_b = _split_cek_stok_fisik(norm_df)
            hasil["cek_stok_fisik"] = df_a
            if not df_b.empty:
                hasil["_cek_laba_pemilik"] = df_b
        elif clean_name == "pengaturan_sistem":
            df_p, df_al = _split_pengaturan_sistem(norm_df)
            hasil["pengaturan_sistem"] = df_p
            if not df_al.empty:
                hasil["_pengaturan_alokasi"] = df_al
        else:
            hasil[clean_name] = norm_df

    return hasil


# ── Konversi Format Sederhana -> Format Standar (10 Sheet) ────────────────────

def _kategori_default_dari_lini(lini: str) -> str:
    """Petakan lini usaha ke kategori master_item standar."""
    peta = {
        "AYAM": "TERNAK",
        "TELUR": "PRODUKSI",
        "PAKAN": "SAPRONAK",
        "VITAMIN": "SAPRONAK",
    }
    return peta.get(lini.upper(), "UMUM")


def konversi_sederhana_ke_standar(sheets: Dict[str, pd.DataFrame]) -> Dict[str, pd.DataFrame]:
    """
    Konversi dictionary DataFrame format Sederhana (4 sheet inti + pengaturan)
    menjadi dictionary 10 sheet standar yang siap masuk ke pipeline transform() & load().
    """
    std: Dict[str, pd.DataFrame] = {}

    # 1. Daftar_Barang -> master_item + konversi_satuan + lookup barang
    df_brg = sheets.get("daftar_barang", pd.DataFrame())
    master_rows: List[dict] = []
    konversi_rows: List[dict] = []
    barang_lookup: Dict[str, dict] = {}

    if not df_brg.empty:
        for idx, r in df_brg.iterrows():
            nama_raw = str(r.get("nama_barang", "")).strip()
            if not nama_raw or nama_raw.lower() == "nan":
                continue

            kode_raw = str(r.get("kode_barang", "")).strip()
            if not kode_raw or kode_raw.lower() == "nan":
                kode_raw = f"BRG{idx + 1:03d}"

            lini = str(r.get("lini_usaha", "")).strip().upper()
            sat_dasar = str(r.get("satuan_dasar", "")).strip().lower()
            sat_besar = str(r.get("satuan_besar", "")).strip().lower() if pd.notna(r.get("satuan_besar")) else ""
            if sat_besar == "nan":
                sat_besar = ""
            isi_besar = pd.to_numeric(r.get("isi_per_satuan_besar"), errors="coerce")
            isi_besar_val = float(isi_besar) if pd.notna(isi_besar) and isi_besar > 0 else 1.0

            h_beli = float(pd.to_numeric(r.get("harga_beli_standar"), errors="coerce") or 0.0)
            h_jual = float(pd.to_numeric(r.get("harga_jual_standar"), errors="coerce") or 0.0)
            orig_row = int(r["_row"]) if "_row" in r and pd.notna(r["_row"]) else idx + 3

            master_rows.append({
                "id_item": kode_raw,
                "nama_item": nama_raw,
                "lini": lini,
                "kategori": _kategori_default_dari_lini(lini),
                "satuan_dasar": sat_dasar,
                "harga_beli": h_beli,
                "_row": orig_row,
            })

            konversi_rows.append({
                "id_item": kode_raw,
                "satuan": sat_dasar,
                "faktor_ke_dasar": 1.0,
                "_row": orig_row,
            })
            if sat_besar and isi_besar_val > 0 and sat_besar != sat_dasar:
                konversi_rows.append({
                    "id_item": kode_raw,
                    "satuan": sat_besar,
                    "faktor_ke_dasar": isi_besar_val,
                    "_row": orig_row,
                })

            barang_lookup[_norm_text_key(nama_raw)] = {
                "id_item": kode_raw,
                "nama_item": nama_raw,
                "lini": lini,
                "satuan_dasar": sat_dasar,
                "satuan_besar": sat_besar,
                "isi_besar": isi_besar_val,
                "harga_beli": h_beli,
                "harga_jual": h_jual,
            }

    std["master_item"] = pd.DataFrame(master_rows)
    std["konversi_satuan"] = pd.DataFrame(konversi_rows)

    # 2. Catat_Harian -> transaksi_stok + penjualan + transfer_antar_lini
    df_harian = sheets.get("catat_harian", pd.DataFrame())
    stok_rows: List[dict] = []
    penjualan_rows: List[dict] = []
    transfer_rows: List[dict] = []

    if not df_harian.empty:
        for idx, r in df_harian.iterrows():
            tgl = r.get("tanggal")
            akt_raw = _norm_text_key(r.get("aktivitas", ""))
            if not akt_raw:
                continue
            jenis_trx = AKTIVITAS_MAP.get(akt_raw, akt_raw.upper())

            nama_raw = str(r.get("nama_barang", "")).strip()
            item_info = barang_lookup.get(_norm_text_key(nama_raw))
            if item_info:
                id_item = item_info["id_item"]
                lini_item = item_info["lini"]
                sat_dasar = item_info["satuan_dasar"]
                sat_besar = item_info["satuan_besar"]
                isi_besar = item_info["isi_besar"]
                h_beli_std = item_info["harga_beli"]
                h_jual_std = item_info["harga_jual"]
            else:
                id_item = nama_raw
                lini_item = ""
                sat_dasar = ""
                sat_besar = ""
                isi_besar = 1.0
                h_beli_std = 0.0
                h_jual_std = 0.0

            qty = float(pd.to_numeric(r.get("jumlah"), errors="coerce") or 0.0)
            sat = str(r.get("satuan", "")).strip().lower()
            faktor = isi_besar if (sat_besar and sat == sat_besar) else 1.0
            qty_dasar = qty * faktor

            harga_total_raw = pd.to_numeric(r.get("harga_total_rp"), errors="coerce")
            has_manual_total = pd.notna(harga_total_raw) and harga_total_raw > 0

            if has_manual_total:
                nilai_total = float(harga_total_raw)
            else:
                if jenis_trx == "BELI":
                    nilai_total = qty_dasar * h_beli_std
                elif jenis_trx == "JUAL":
                    nilai_total = qty_dasar * h_jual_std
                elif jenis_trx == "PAKAI_INTERNAL":
                    nilai_total = qty_dasar * h_beli_std
                else:
                    nilai_total = 0.0

            lini_tujuan = ""
            if "kandang ayam" in akt_raw:
                lini_tujuan = "AYAM"
            elif "kandang telur" in akt_raw:
                lini_tujuan = "TELUR"

            catatan = str(r.get("catatan", "")).strip() if pd.notna(r.get("catatan")) else ""
            if catatan.lower() == "nan":
                catatan = ""
            orig_row = int(r["_row"]) if "_row" in r and pd.notna(r["_row"]) else idx + 3
            no_ref = f"TRF-AUTO-{orig_row:04d}" if jenis_trx == "PAKAI_INTERNAL" else f"HAR-{orig_row:04d}"

            stok_rows.append({
                "tanggal": tgl,
                "id_item": id_item,
                "jenis_transaksi": jenis_trx,
                "qty": qty,
                "satuan": sat,
                "nilai": nilai_total,
                "lini": lini_item,
                "lini_tujuan": lini_tujuan,
                "no_ref": no_ref,
                "keterangan": catatan if catatan else str(r.get("aktivitas", "")).strip(),
                "_row": orig_row,
            })

            # Aturan otomatis 1: Jual ke Pembeli -> fact_penjualan (pembeli_tipe = LUAR)
            if jenis_trx == "JUAL":
                harga_satuan = (nilai_total / qty) if qty > 0 else (h_jual_std * faktor)
                penjualan_rows.append({
                    "tanggal": tgl,
                    "id_item": id_item,
                    "qty": qty,
                    "satuan": sat,
                    "harga_satuan": harga_satuan,
                    "pembeli_tipe": "LUAR",
                    "lini": lini_item,
                    "_row": orig_row,
                })

            # Aturan otomatis 2: Dipakai Kandang -> transfer_antar_lini (KELUAR & MASUK berpasangan)
            if jenis_trx == "PAKAI_INTERNAL" and lini_item and lini_tujuan and lini_item != lini_tujuan:
                for sisi in ("KELUAR", "MASUK"):
                    transfer_rows.append({
                        "tanggal": tgl,
                        "id_item": id_item,
                        "qty": qty,
                        "satuan": sat,
                        "lini_asal": lini_item,
                        "lini_tujuan": lini_tujuan,
                        "sisi": sisi,
                        "no_ref": no_ref,
                        "nilai": nilai_total,
                        "_row": orig_row,
                    })

    std["transaksi_stok"] = pd.DataFrame(stok_rows)
    std["penjualan"] = pd.DataFrame(penjualan_rows)
    std["transfer_antar_lini"] = pd.DataFrame(transfer_rows)

    # 3. Biaya_Operasional -> biaya
    df_biaya_src = sheets.get("biaya_operasional", pd.DataFrame())
    biaya_rows: List[dict] = []
    if not df_biaya_src.empty:
        for idx, r in df_biaya_src.iterrows():
            ul_raw = " ".join(str(r.get("untuk_lini", "")).strip().upper().split())
            lini_penanggung = UNTUK_LINI_MAP.get(ul_raw, ul_raw or "BERSAMA")
            orig_row = int(r["_row"]) if "_row" in r and pd.notna(r["_row"]) else idx + 3
            biaya_rows.append({
                "tanggal": r.get("tanggal"),
                "jenis_biaya": str(r.get("keterangan_biaya", "")).strip(),
                "nilai": float(pd.to_numeric(r.get("nominal_rp"), errors="coerce") or 0.0),
                "lini_penanggung": lini_penanggung,
                "_row": orig_row,
            })
    std["biaya"] = pd.DataFrame(biaya_rows)

    # 4. Cek_Stok_Fisik -> stock_opname (Bagian A) + laba_dilaporkan (Bagian B)
    df_op_src = sheets.get("cek_stok_fisik", pd.DataFrame())
    opname_rows: List[dict] = []
    if not df_op_src.empty:
        for idx, r in df_op_src.iterrows():
            nama_raw = str(r.get("nama_barang", "")).strip()
            item_info = barang_lookup.get(_norm_text_key(nama_raw))
            id_item = item_info["id_item"] if item_info else nama_raw
            orig_row = int(r["_row"]) if "_row" in r and pd.notna(r["_row"]) else idx + 3
            opname_rows.append({
                "tanggal": r.get("tanggal_cek"),
                "id_item": id_item,
                "qty_fisik": float(pd.to_numeric(r.get("stok_fisik_aktual"), errors="coerce") or 0.0),
                "satuan": str(r.get("satuan", "")).strip().lower(),
                "_row": orig_row,
            })
    std["stock_opname"] = pd.DataFrame(opname_rows)

    df_laba_src = sheets.get("_cek_laba_pemilik", pd.DataFrame())
    laba_rows: List[dict] = []
    if not df_laba_src.empty:
        for _, r in df_laba_src.iterrows():
            bulan_raw = str(r.get("bulan", "")).strip()
            lini_u = str(r.get("lini_usaha", "")).strip().upper()
            laba_val = pd.to_numeric(r.get("laba_versi_pemilik_rp"), errors="coerce")
            if bulan_raw and lini_u in JENIS_LINI_VALID and pd.notna(laba_val):
                laba_rows.append({
                    "periode": bulan_raw[:7],
                    "lini": lini_u,
                    "laba": float(laba_val),
                })
    std["laba_dilaporkan"] = pd.DataFrame(laba_rows)

    # 5. Pengaturan_Sistem -> parameter + alokasi_biaya
    df_param_src = sheets.get("pengaturan_sistem", pd.DataFrame())
    param_dict = {k: str(v) for k, v in DEFAULT_PARAMS.items()}
    if not df_param_src.empty:
        for _, r in df_param_src.iterrows():
            p_key_raw = _norm_text_key(r.get("parameter", ""))
            p_key = PARAM_SEDERHANA_ALIAS.get(p_key_raw, p_key_raw)
            p_val = str(r.get("nilai", "")).strip()
            if p_key == "skenario_harga_transfer":
                p_val = SKENARIO_SEDERHANA_MAP.get(p_val.upper(), p_val.upper())
            if p_key:
                param_dict[p_key] = p_val
    std["parameter"] = pd.DataFrame(
        [{"parameter": k, "nilai": v, "keterangan": ""} for k, v in param_dict.items()]
    )

    df_alok_src = sheets.get("_pengaturan_alokasi", pd.DataFrame())
    alok_rows: List[dict] = []
    if not df_alok_src.empty:
        for _, r in df_alok_src.iterrows():
            jb = str(r.get("keterangan_biaya", "")).strip()
            if not jb or jb.lower() == "nan":
                continue
            alok_rows.append({
                "jenis_biaya": jb,
                "kunci": str(r.get("cara_bagi", "SAMA_RATA")).strip().upper(),
                "bobot_ayam": float(pd.to_numeric(r.get("bobot_ayam"), errors="coerce") or 0.0),
                "bobot_telur": float(pd.to_numeric(r.get("bobot_telur"), errors="coerce") or 0.0),
                "bobot_pakan": float(pd.to_numeric(r.get("bobot_pakan"), errors="coerce") or 0.0),
                "bobot_vitamin": float(pd.to_numeric(r.get("bobot_vitamin"), errors="coerce") or 0.0),
            })
    std["alokasi_biaya"] = pd.DataFrame(alok_rows)

    return std


def _deduplikasi_sheets(sheets: Dict[str, pd.DataFrame], keys: Optional[Sequence[str]] = None) -> Tuple[Dict[str, pd.DataFrame], int]:
    """Buang baris duplikat persis (mengabaikan _row) dan kembalikan jumlah baris terbuang."""
    out = dict(sheets)
    total_drop = 0
    target_keys = keys if keys is not None else list(out.keys())
    for key_s in target_keys:
        df_s = out.get(key_s, pd.DataFrame())
        if not isinstance(df_s, pd.DataFrame) or df_s.empty:
            continue
        subset_cols = [c for c in df_s.columns if c != "_row"]
        if not subset_cols:
            continue
        n_before = len(df_s)
        df_clean = df_s.drop_duplicates(subset=subset_cols, keep="first").reset_index(drop=True)
        n_drop = n_before - len(df_clean)
        if n_drop > 0:
            total_drop += n_drop
            logger.info("Membuang %d baris duplikat persis pada sheet %s.", n_drop, key_s)
        out[key_s] = df_clean
    return out, total_drop


def transform(sheets: Dict[str, pd.DataFrame]) -> Dict[str, pd.DataFrame]:
    """
    Transformasi seluruh sheet Excel (otomatis mengonversi Format Sederhana bila terdeteksi):
    - Normalisasi nama kolom dan teks
    - Pertahankan kolom internal _row (atau buat dari index + 2)
    - Konversi qty ke satuan dasar
    - Format tanggal ke string YYYY-MM-DD dan kolom periode YYYY-MM
    """
    total_duplikat = 0
    if deteksi_format_excel(sheets) == "SEDERHANA":
        sheets, n_drop_raw = _deduplikasi_sheets(
            sheets, ["daftar_barang", "catat_harian", "biaya_operasional", "cek_stok_fisik", "_cek_laba_pemilik"]
        )
        total_duplikat += n_drop_raw
        sheets = konversi_sederhana_ke_standar(sheets)

    hasil: Dict[str, pd.DataFrame] = {}

    # 1. Master item
    df_master = sheets.get("master_item", pd.DataFrame())
    if not df_master.empty:
        df_master = transform_master(df_master)
        if "_row" not in df_master.columns:
            df_master["_row"] = df_master.index + 2
        if "harga_beli" not in df_master.columns:
            df_master["harga_beli"] = 0.0
    hasil["master_item"] = df_master

    # 2. Konversi satuan
    df_konv = sheets.get("konversi_satuan", pd.DataFrame())
    if not df_konv.empty:
        df_konv = transform_konversi(df_konv)
        if "_row" not in df_konv.columns:
            df_konv["_row"] = df_konv.index + 2
    hasil["konversi_satuan"] = df_konv

    lookup = _konversi_tabel(hasil["konversi_satuan"], hasil["master_item"])

    item_lini = {}
    for _, r in df_master.iterrows():
        item_lini[str(r["id_item"]).strip()] = str(r.get("lini", "")).strip().upper()

    # 3. Transaksi stok
    df_stok = sheets.get("transaksi_stok", pd.DataFrame())
    if not df_stok.empty:
        df_stok = df_stok.copy()
        if "_row" not in df_stok.columns:
            df_stok["_row"] = df_stok.index + 2
        df_stok["id_item"] = df_stok["id_item"].astype(str).str.strip()
        df_stok["satuan_original"] = df_stok["satuan"].astype(str).str.strip().str.lower()
        df_stok["qty_original"] = pd.to_numeric(df_stok["qty"], errors="coerce").fillna(0.0)

        if "lini" not in df_stok.columns or df_stok["lini"].isna().all():
            df_stok["lini"] = df_stok["id_item"].map(lambda x: item_lini.get(x, ""))
        else:
            df_stok["lini"] = df_stok["lini"].fillna("").astype(str).str.strip().str.upper()
            df_stok["lini"] = df_stok.apply(
                lambda r: r["lini"] if r["lini"] else item_lini.get(r["id_item"], ""), axis=1
            )

        res = df_stok.apply(
            lambda r: _ke_dasar(r["qty_original"], r["id_item"], r["satuan_original"], lookup),
            axis=1,
        )
        df_stok["qty_dasar"] = [x[0] if x[0] is not None else 0.0 for x in res]
        df_stok["_satuan_dikonversi"] = [1 if x[1] else 0 for x in res]

        df_stok["tanggal"] = pd.to_datetime(df_stok["tanggal"], format="mixed", dayfirst=True, errors="coerce")
        df_stok["periode"] = df_stok["tanggal"].dt.strftime("%Y-%m")
        df_stok["tanggal"] = df_stok["tanggal"].dt.strftime("%Y-%m-%d")

        if "kategori" in df_stok.columns:
            df_stok["kategori"] = df_stok["kategori"].fillna("").astype(str).str.strip().str.upper()

        if "nilai" in df_stok.columns:
            df_stok["nilai"] = pd.to_numeric(df_stok["nilai"], errors="coerce")
        else:
            df_stok["nilai"] = None
    hasil["transaksi_stok"] = df_stok

    # 4. Transfer antar lini
    df_trf = sheets.get("transfer_antar_lini", pd.DataFrame())
    if not df_trf.empty:
        df_trf = df_trf.copy()
        if "_row" not in df_trf.columns:
            df_trf["_row"] = df_trf.index + 2
        df_trf["id_item"] = df_trf["id_item"].astype(str).str.strip()
        df_trf["satuan_original"] = df_trf["satuan"].astype(str).str.strip().str.lower()
        df_trf["qty_original"] = pd.to_numeric(df_trf["qty"], errors="coerce").fillna(0.0)
        df_trf["lini_asal"] = df_trf["lini_asal"].astype(str).str.strip().str.upper()
        df_trf["lini_tujuan"] = df_trf["lini_tujuan"].astype(str).str.strip().str.upper()
        df_trf["sisi"] = df_trf["sisi"].astype(str).str.strip().str.upper()

        res = df_trf.apply(
            lambda r: _ke_dasar(r["qty_original"], r["id_item"], r["satuan_original"], lookup),
            axis=1,
        )
        df_trf["qty_dasar"] = [x[0] if x[0] is not None else 0.0 for x in res]
        df_trf["_satuan_dikonversi"] = [1 if x[1] else 0 for x in res]

        df_trf["tanggal"] = pd.to_datetime(df_trf["tanggal"], format="mixed", dayfirst=True, errors="coerce")
        df_trf["periode"] = df_trf["tanggal"].dt.strftime("%Y-%m")
        df_trf["tanggal"] = df_trf["tanggal"].dt.strftime("%Y-%m-%d")
        if "nilai" in df_trf.columns:
            df_trf["nilai"] = pd.to_numeric(df_trf["nilai"], errors="coerce").fillna(0.0)
    hasil["transfer_antar_lini"] = df_trf

    # 5. Penjualan
    df_pj = sheets.get("penjualan", pd.DataFrame())
    if not df_pj.empty:
        df_pj = df_pj.copy()
        if "_row" not in df_pj.columns:
            df_pj["_row"] = df_pj.index + 2
        df_pj["id_item"] = df_pj["id_item"].astype(str).str.strip()
        df_pj["satuan_original"] = df_pj["satuan"].astype(str).str.strip().str.lower()
        df_pj["qty_original"] = pd.to_numeric(df_pj["qty"], errors="coerce").fillna(0.0)
        df_pj["harga_satuan"] = pd.to_numeric(df_pj["harga_satuan"], errors="coerce").fillna(0.0)
        df_pj["pembeli_tipe"] = df_pj["pembeli_tipe"].astype(str).str.strip().str.upper()

        res = df_pj.apply(
            lambda r: _ke_dasar(r["qty_original"], r["id_item"], r["satuan_original"], lookup),
            axis=1,
        )
        df_pj["qty_dasar"] = [x[0] if x[0] is not None else 0.0 for x in res]
        df_pj["_satuan_dikonversi"] = [1 if x[1] else 0 for x in res]
        df_pj["total_nilai"] = df_pj["qty_original"] * df_pj["harga_satuan"]
        df_pj["harga_satuan_dasar"] = np.where(
            df_pj["qty_dasar"] > 0, df_pj["total_nilai"] / df_pj["qty_dasar"], df_pj["harga_satuan"]
        )

        if "lini" not in df_pj.columns or df_pj["lini"].isna().all():
            df_pj["lini"] = df_pj["id_item"].map(lambda x: item_lini.get(x, ""))
        else:
            df_pj["lini"] = df_pj["lini"].astype(str).str.strip().str.upper()

        df_pj["tanggal"] = pd.to_datetime(df_pj["tanggal"], format="mixed", dayfirst=True, errors="coerce")
        df_pj["periode"] = df_pj["tanggal"].dt.strftime("%Y-%m")
        df_pj["tanggal"] = df_pj["tanggal"].dt.strftime("%Y-%m-%d")
    hasil["penjualan"] = df_pj

    # 6. Biaya
    df_biaya = sheets.get("biaya", pd.DataFrame())
    if not df_biaya.empty:
        df_biaya = df_biaya.copy()
        if "_row" not in df_biaya.columns:
            df_biaya["_row"] = df_biaya.index + 2
        df_biaya["jenis_biaya"] = df_biaya["jenis_biaya"].astype(str).str.strip()
        df_biaya["nilai"] = pd.to_numeric(df_biaya["nilai"], errors="coerce").fillna(0.0)
        df_biaya["lini_penanggung"] = (
            df_biaya["lini_penanggung"].astype(str).str.strip().str.upper()
        )
        df_biaya["tanggal"] = pd.to_datetime(df_biaya["tanggal"], format="mixed", dayfirst=True, errors="coerce")
        df_biaya["periode"] = df_biaya["tanggal"].dt.strftime("%Y-%m")
        df_biaya["tanggal"] = df_biaya["tanggal"].dt.strftime("%Y-%m-%d")
    hasil["biaya"] = df_biaya

    # 7. Stock Opname
    df_opname = sheets.get("stock_opname", pd.DataFrame())
    if not df_opname.empty:
        df_opname = df_opname.copy()
        if "_row" not in df_opname.columns:
            df_opname["_row"] = df_opname.index + 2
        df_opname["id_item"] = df_opname["id_item"].astype(str).str.strip()
        df_opname["satuan_original"] = df_opname["satuan"].astype(str).str.strip().str.lower()
        df_opname["qty_fisik_original"] = (
            pd.to_numeric(df_opname["qty_fisik"], errors="coerce").fillna(0.0)
        )
        res = df_opname.apply(
            lambda r: _ke_dasar(r["qty_fisik_original"], r["id_item"], r["satuan_original"], lookup),
            axis=1,
        )
        df_opname["qty_fisik_dasar"] = [x[0] if x[0] is not None else 0.0 for x in res]
        df_opname["_satuan_dikonversi"] = [1 if x[1] else 0 for x in res]

        df_opname["tanggal"] = pd.to_datetime(df_opname["tanggal"], format="mixed", dayfirst=True, errors="coerce")
        df_opname["periode"] = df_opname["tanggal"].dt.strftime("%Y-%m")
        df_opname["tanggal"] = df_opname["tanggal"].dt.strftime("%Y-%m-%d")
    hasil["stock_opname"] = df_opname

    # 8. Alokasi biaya
    df_alokasi = sheets.get("alokasi_biaya", pd.DataFrame())
    if not df_alokasi.empty:
        df_alokasi = df_alokasi.copy()
        df_alokasi["jenis_biaya"] = df_alokasi["jenis_biaya"].astype(str).str.strip()
        df_alokasi["kunci"] = df_alokasi["kunci"].astype(str).str.strip().str.upper()
        for col_b in ["bobot_ayam", "bobot_telur", "bobot_pakan", "bobot_vitamin"]:
            df_alokasi[col_b] = pd.to_numeric(df_alokasi.get(col_b, 0.0), errors="coerce").fillna(0.0)
    hasil["alokasi_biaya"] = df_alokasi

    # 9. Parameter
    df_param = sheets.get("parameter", pd.DataFrame())
    if not df_param.empty:
        df_param = df_param.copy()
        df_param["parameter"] = df_param["parameter"].astype(str).str.strip()
        df_param["nilai"] = df_param["nilai"].astype(str).str.strip()
    hasil["parameter"] = df_param

    # 10. Laba dilaporkan
    df_laba = sheets.get("laba_dilaporkan", pd.DataFrame())
    if not df_laba.empty:
        df_laba = df_laba.copy()
        df_laba["periode"] = df_laba["periode"].astype(str).str.strip()
        df_laba["lini"] = df_laba["lini"].astype(str).str.strip().str.upper()
        df_laba["laba"] = pd.to_numeric(df_laba["laba"], errors="coerce").fillna(0.0)
    hasil["laba_dilaporkan"] = df_laba

    # Buang duplikat baris persis setelah normalisasi (mengabaikan _row)
    hasil, n_drop_std = _deduplikasi_sheets(
        hasil,
        [
            "master_item", "konversi_satuan", "transaksi_stok",
            "transfer_antar_lini", "penjualan", "biaya", "stock_opname",
            "alokasi_biaya", "laba_dilaporkan",
        ],
    )
    total_duplikat += n_drop_std

    if "master_item" in hasil:
        hasil["master_item"].attrs["duplikat_dibuang"] = total_duplikat

    return hasil


def _write_table_append(
    conn: Any,
    table_name: str,
    df: pd.DataFrame,
    cols: List[str],
    pk_cols: Optional[List[str]] = None,
) -> None:
    """Bersihkan isi tabel lalu append agar skema PRIMARY KEY / AUTOINCREMENT tetap utuh."""
    exec_sql(conn, f"DELETE FROM {table_name}")
    if df is None or df.empty:
        return
    cols_avail = [c for c in cols if c in df.columns]
    if not cols_avail:
        return
    df_out = df[cols_avail].copy()
    if pk_cols:
        pk_avail = [c for c in pk_cols if c in df_out.columns]
        if pk_avail:
            df_out = df_out.drop_duplicates(subset=pk_avail, keep="first")

    # Normalisasi kolom integer & bersihkan NaN/pd.NA/inf menjadi None agar aman di PostgreSQL
    int_cols = {"_row", "_satuan_dikonversi"}
    for col in df_out.columns:
        if col in int_cols:
            s_int = pd.to_numeric(df_out[col], errors="coerce").replace([np.inf, -np.inf], np.nan).round().astype("Int64")
            df_out[col] = s_int
        elif pd.api.types.is_float_dtype(df_out[col]) or pd.api.types.is_numeric_dtype(df_out[col]):
            df_out[col] = df_out[col].replace([np.inf, -np.inf], np.nan)

    df_out = df_out.astype(object).where(pd.notna(df_out), None)
    write_df(df_out, table_name, conn, if_exists="append")


def load(sheets_bersih: Dict[str, pd.DataFrame], db_path: Path = DB_PATH) -> None:
    """Muat seluruh data bersih ke dalam database (Supabase PostgreSQL / SQLite)."""
    conn = get_connection(db_path)
    tahap = "persiapan koneksi"
    try:
        # Reset skema tabel agar kolom baru (misal kategori di fact_stok) & PK selalu utuh
        for tbl in [
            "dim_item", "dim_lini", "konversi_satuan", "fact_stok",
            "fact_transfer", "fact_penjualan", "fact_biaya", "fact_opname",
            "alokasi_config", "param", "laba_dilaporkan",
            "hasil_anomali", "hasil_laba", "hasil_alokasi",
        ]:
            tahap = f"hapus tabel lama ({tbl})"
            exec_sql(conn, f"DROP TABLE IF EXISTS {tbl}")
        tahap = "inisialisasi skema tabel"
        _inisialisasi_tabel(conn)

        # 1. dim_item
        tahap = "muat tabel dim_item"
        df_master = sheets_bersih.get("master_item", pd.DataFrame())
        _write_table_append(
            conn, "dim_item", df_master,
            ["id_item", "nama_item", "lini", "kategori", "satuan_dasar", "harga_beli"],
            pk_cols=["id_item"],
        )

        # 2. dim_lini
        tahap = "muat tabel dim_lini"
        _write_table_append(
            conn, "dim_lini",
            pd.DataFrame({"lini": sorted(list(JENIS_LINI_VALID))}),
            ["lini"], pk_cols=["lini"],
        )

        # 3. konversi_satuan
        tahap = "muat tabel konversi_satuan"
        df_konv = sheets_bersih.get("konversi_satuan", pd.DataFrame())
        _write_table_append(
            conn, "konversi_satuan", df_konv,
            ["id_item", "satuan", "faktor_ke_dasar"],
            pk_cols=["id_item", "satuan"],
        )

        # 4. fact_stok
        tahap = "muat tabel fact_stok"
        df_stok = sheets_bersih.get("transaksi_stok", pd.DataFrame())
        _write_table_append(
            conn, "fact_stok", df_stok,
            [
                "_row", "tanggal", "id_item", "jenis_transaksi", "qty_dasar",
                "qty_original", "satuan_original", "nilai", "lini", "lini_tujuan",
                "kategori", "no_ref", "keterangan", "periode", "_satuan_dikonversi",
            ],
        )

        # 5. fact_transfer
        tahap = "muat tabel fact_transfer"
        df_trf = sheets_bersih.get("transfer_antar_lini", pd.DataFrame())
        _write_table_append(
            conn, "fact_transfer", df_trf,
            [
                "_row", "tanggal", "id_item", "qty_dasar", "qty_original",
                "satuan_original", "lini_asal", "lini_tujuan", "sisi", "no_ref",
                "nilai", "periode", "_satuan_dikonversi",
            ],
        )

        # 6. fact_penjualan
        tahap = "muat tabel fact_penjualan"
        df_pj = sheets_bersih.get("penjualan", pd.DataFrame())
        _write_table_append(
            conn, "fact_penjualan", df_pj,
            [
                "_row", "tanggal", "id_item", "qty_dasar", "qty_original",
                "satuan_original", "harga_satuan", "harga_satuan_dasar",
                "total_nilai", "pembeli_tipe", "lini", "periode", "_satuan_dikonversi",
            ],
        )

        # 7. fact_biaya
        tahap = "muat tabel fact_biaya"
        df_biaya = sheets_bersih.get("biaya", pd.DataFrame())
        _write_table_append(
            conn, "fact_biaya", df_biaya,
            ["_row", "tanggal", "jenis_biaya", "nilai", "lini_penanggung", "periode"],
        )

        # 8. fact_opname
        tahap = "muat tabel fact_opname"
        df_opname = sheets_bersih.get("stock_opname", pd.DataFrame())
        _write_table_append(
            conn, "fact_opname", df_opname,
            [
                "_row", "tanggal", "id_item", "qty_fisik_dasar",
                "qty_fisik_original", "satuan_original", "periode", "_satuan_dikonversi",
            ],
        )

        # 9. alokasi_config
        tahap = "muat tabel alokasi_config"
        df_alokasi = sheets_bersih.get("alokasi_biaya", pd.DataFrame())
        _write_table_append(
            conn, "alokasi_config", df_alokasi,
            ["jenis_biaya", "kunci", "bobot_ayam", "bobot_telur", "bobot_pakan", "bobot_vitamin"],
            pk_cols=["jenis_biaya"],
        )

        # 10. parameter
        tahap = "muat tabel param"
        df_param = sheets_bersih.get("parameter", pd.DataFrame())
        param_dict = dict(DEFAULT_PARAMS)
        if not df_param.empty:
            for _, r in df_param.iterrows():
                param_dict[str(r["parameter"]).strip()] = str(r["nilai"]).strip()
        p_rows = [{"parameter": k, "nilai": str(v), "keterangan": ""} for k, v in param_dict.items()]
        _write_table_append(
            conn, "param", pd.DataFrame(p_rows),
            ["parameter", "nilai", "keterangan"],
            pk_cols=["parameter"],
        )

        # 11. laba_dilaporkan
        tahap = "muat tabel laba_dilaporkan"
        df_laba = sheets_bersih.get("laba_dilaporkan", pd.DataFrame())
        _write_table_append(
            conn, "laba_dilaporkan", df_laba,
            ["periode", "lini", "laba"],
            pk_cols=["periode", "lini"],
        )

        tahap = "commit transaksi"
        commit_conn(conn)
    except Exception as exc:
        rollback_conn(conn)
        logger.exception("Gagal memuat data ke database pada tahap '%s': %s", tahap, exc)
        raise RuntimeError(f"Gagal pada tahap {tahap}: {exc}") from exc
    finally:
        close_conn(conn)


def get_params(db_path: Path = DB_PATH) -> dict:
    """Ambil parameter dari database aktif."""
    conn = get_connection(db_path)
    try:
        rows = fetchall_sql(conn, "SELECT parameter, nilai FROM param")
        res = dict(DEFAULT_PARAMS)
        for k, v in rows:
            res[k] = v
        return res
    except Exception as exc:
        rollback_conn(conn)
        logger.warning("Gagal membaca parameter dari database: %s", exc)
        return dict(DEFAULT_PARAMS)
    finally:
        close_conn(conn)


def reset_db(db_path: Path = DB_PATH) -> None:
    """Hapus seluruh tabel dan buat skema baru kosong."""
    conn = get_connection(db_path)
    try:
        tables = [
            "dim_item", "dim_lini", "dim_tanggal", "konversi_satuan",
            "fact_stok", "fact_transfer", "fact_penjualan", "fact_biaya",
            "fact_opname", "alokasi_config", "param", "laba_dilaporkan",
            "hasil_anomali", "hasil_laba", "hasil_alokasi",
        ]
        for t in tables:
            exec_sql(conn, f"DROP TABLE IF EXISTS {t}")
        _inisialisasi_tabel(conn)
        commit_conn(conn)
    except Exception as exc:
        rollback_conn(conn)
        logger.exception("Gagal mereset database: %s", exc)
        raise
    finally:
        close_conn(conn)


def run_etl(file_bytes: bytes, db_path: Path = DB_PATH) -> Tuple[bool, str, int]:
    """Jalankan pipeline ETL lengkap dari byte file Excel ke database."""
    try:
        sheets = extract(file_bytes)
        sheets_bersih = transform(sheets)
        load(sheets_bersih, db_path)

        total_rows = sum(len(df) for df in sheets_bersih.values())
        n_dup = int(sheets_bersih.get("master_item", pd.DataFrame()).attrs.get("duplikat_dibuang", 0))
        extra = f" ({n_dup} baris duplikat persis dibuang)" if n_dup > 0 else ""
        return True, f"Data berhasil diekstrak dan disimpan ke database{extra}.", total_rows
    except Exception as e:
        logger.exception("ETL gagal")
        return False, f"Terjadi kesalahan saat memproses data: {e}", 0


_init_db = _inisialisasi_tabel


def jalankan_etl(file_input: Any, db_path: Path = DB_PATH) -> Tuple[List[Any], bool, str]:
    """Wrapper ETL untuk UI Streamlit (mendukung format Sederhana & Lengkap)."""
    if hasattr(file_input, "read"):
        file_bytes = file_input.read()
    elif isinstance(file_input, (str, Path)):
        file_bytes = Path(file_input).read_bytes()
    else:
        file_bytes = file_input

    sheets = extract(file_bytes)
    hasil_struktur = validasi_struktur(sheets)
    temuan_kualitas = validasi_kualitas(sheets)
    semua_temuan = list(hasil_struktur.temuan) + list(temuan_kualitas)

    if not hasil_struktur.valid:
        return semua_temuan, True, "Ditemukan error pada struktur sheet/kolom wajib."

    err_kualitas = [t for t in temuan_kualitas if t.tingkat == "ERROR"]
    if err_kualitas:
        return semua_temuan, True, (
            f"Ditemukan {len(err_kualitas)} kesalahan nilai wajib (misal Aktivitas atau Lini tidak valid). "
            "Perbaiki baris bermasalah lalu proses ulang."
        )

    sukses, pesan, total_rows = run_etl(file_bytes, db_path)
    if not sukses:
        return semua_temuan, True, pesan
    fmt_label = "Template Sederhana" if hasil_struktur.format_terdeteksi == "SEDERHANA" else "Template Lengkap"
    dup_info = ""
    if "duplikat persis dibuang" in pesan:
        dup_info = " " + pesan[pesan.find("("):pesan.rfind(")") + 1]
    return semua_temuan, False, f"Berhasil memproses {total_rows} baris data ({fmt_label}).{dup_info}"


def ambil_daftar_periode(db_path: Path = DB_PATH) -> List[str]:
    """Ambil daftar periode (YYYY-MM) unik secara terurut dari database aktif (PostgreSQL / SQLite)."""
    db_path = Path(db_path) if isinstance(db_path, str) else db_path
    if not is_postgres_mode(db_path) and (not db_path.exists() or db_path.stat().st_size == 0):
        return []
    conn = get_connection(db_path)
    try:
        tables = list_tables(conn)
        periodes = set()
        for tbl in ("hasil_laba", "fact_stok", "fact_penjualan", "fact_biaya"):
            if tbl in tables:
                try:
                    rows = fetchall_sql(
                        conn,
                        f"SELECT DISTINCT periode FROM {tbl} WHERE periode IS NOT NULL AND TRIM(periode) != ''",
                    )
                    for (p,) in rows:
                        p_str = str(p).strip()
                        if p_str and p_str.lower() not in ("none", "nan", "nat"):
                            periodes.add(p_str)
                except Exception as exc:
                    rollback_conn(conn)
                    logger.warning("Gagal mengambil periode dari tabel %s: %s", tbl, exc)
                    continue
        return sorted(periodes)
    except Exception as exc:
        rollback_conn(conn)
        logger.warning("Gagal mengambil daftar periode: %s", exc)
        return []
    finally:
        close_conn(conn)


def cek_dan_muat_state_sqlite(db_path: Path = DB_PATH) -> Dict[str, Any]:
    """
    Periksa apakah database aktif (Supabase PostgreSQL atau SQLite lokal) sudah berisi data olahan.
    Digunakan saat startup atau browser refresh (F5) agar session_state otomatis terisi kembali.
    """
    hasil: Dict[str, Any] = {
        "data_siap": False,
        "periodes": [],
        "konsistensi_laba": True,
        "pesan_konsistensi": "",
    }
    db_path = Path(db_path) if isinstance(db_path, str) else db_path
    if not is_postgres_mode(db_path) and (not db_path.exists() or db_path.stat().st_size == 0):
        return hasil

    conn = get_connection(db_path)
    try:
        tables = list_tables(conn)

        def _count(tbl: str) -> int:
            if tbl not in tables:
                return 0
            try:
                row = fetchone_sql(conn, f"SELECT COUNT(*) FROM {tbl}")
                return int(row[0]) if row else 0
            except Exception as exc:
                rollback_conn(conn)
                logger.warning("Gagal menghitung baris tabel %s: %s", tbl, exc)
                return 0

        jml_laba = _count("hasil_laba")
        jml_fakta = _count("fact_stok") + _count("fact_penjualan") + _count("fact_biaya")
        if jml_laba == 0 and jml_fakta == 0:
            return hasil

        # Jika tabel fakta sudah ada tapi hasil rekonsiliasi/laba belum terhitung, hitung otomatis
        if jml_laba == 0 and jml_fakta > 0:
            try:
                from app.core.allocation import jalankan_alokasi
                from app.core.profit import jalankan_hitung_laba
                from app.core.reconcile_stock import jalankan_rekonsiliasi_stok
                from app.core.reconcile_transfer import jalankan_rekonsiliasi_transfer

                jalankan_rekonsiliasi_stok(conn)
                jalankan_rekonsiliasi_transfer(conn)
                jalankan_alokasi(conn)
                konsisten, pesan_k = jalankan_hitung_laba(conn)
                hasil["konsistensi_laba"] = bool(konsisten)
                hasil["pesan_konsistensi"] = str(pesan_k or "")
            except Exception as e:
                rollback_conn(conn)
                logger.warning("Gagal menghitung ulang hasil rekonsiliasi saat auto-load: %s", e)
        elif "hasil_laba" in tables:
            try:
                rows = fetchall_sql(
                    conn,
                    "SELECT skenario, COALESCE(SUM(laba_rekonsiliasi), 0) FROM hasil_laba GROUP BY skenario",
                )
                tot = {str(s).upper(): float(v or 0.0) for s, v in rows}
                if "POKOK" in tot and "PASAR" in tot:
                    selisih = abs(tot["POKOK"] - tot["PASAR"])
                    hasil["konsistensi_laba"] = selisih <= 1.0
                    if not hasil["konsistensi_laba"]:
                        hasil["pesan_konsistensi"] = (
                            f"Selisih total laba antar metode perhitungan sebesar Rp {selisih:,.0f}."
                        )
            except Exception as exc:
                rollback_conn(conn)
                logger.warning("Gagal memeriksa konsistensi hasil_laba saat auto-load: %s", exc)

        hasil["data_siap"] = True
    except Exception as e:
        rollback_conn(conn)
        logger.warning("Gagal memeriksa status database: %s", e)
        return hasil
    finally:
        close_conn(conn)

    hasil["periodes"] = ambil_daftar_periode(db_path)
    return hasil
