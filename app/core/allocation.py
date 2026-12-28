"""
allocation.py — Alokasi biaya bersama ke 4 lini bisnis A&S Farm.
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import pandas as pd

from app.core.db import borrow_connection, commit_conn, exec_sql, list_tables, read_sql_df, rollback_conn
from app.core.formatting import safe_float

logger = logging.getLogger(__name__)

LINI_LIST: List[str] = ["AYAM", "TELUR", "PAKAN", "VITAMIN"]


def alokasikan_biaya(db_or_conn: Any) -> List[Dict]:
    """
    Alokasikan biaya bersama (lini_penanggung='BERSAMA') ke 4 lini per periode.
    
    Returns
    -------
    List[Dict]
        Daftar dictionary hasil alokasi: periode, jenis_biaya, lini, nilai_alokasi.
    """
    hasil: List[Dict] = []

    with borrow_connection(db_or_conn) as conn:
        tables = list_tables(conn)
        # Baca fact_biaya
        try:
            df_biaya = read_sql_df("SELECT * FROM fact_biaya", conn) if "fact_biaya" in tables else pd.DataFrame()
        except Exception as exc:
            rollback_conn(conn)
            logger.warning("Gagal membaca fact_biaya pada alokasi biaya: %s", exc)
            df_biaya = pd.DataFrame()

        if df_biaya.empty or "lini_penanggung" not in df_biaya.columns:
            return []

        df_bersama = df_biaya[df_biaya["lini_penanggung"].astype(str).str.upper() == "BERSAMA"].copy()
        if df_bersama.empty:
            return []

        # Baca alokasi_config / alokasi_biaya
        df_cfg = pd.DataFrame()
        for tbl in ["alokasi_config", "alokasi_biaya"]:
            if tbl not in tables:
                continue
            try:
                df_cfg = read_sql_df(f"SELECT * FROM {tbl}", conn)
                if not df_cfg.empty:
                    break
            except Exception as exc:
                rollback_conn(conn)
                logger.warning("Gagal membaca tabel konfigurasi alokasi %s: %s", tbl, exc)

        cfg_dict: Dict[str, dict] = {}
        if not df_cfg.empty and "jenis_biaya" in df_cfg.columns:
            for _, r in df_cfg.iterrows():
                jb = str(r["jenis_biaya"]).strip()
                kunci = str(r.get("kunci", "SAMA_RATA")).strip().upper()
                cfg_dict[jb] = {
                    "kunci": kunci,
                    "bobot_ayam": safe_float(r.get("bobot_ayam"), 25.0),
                    "bobot_telur": safe_float(r.get("bobot_telur"), 25.0),
                    "bobot_pakan": safe_float(r.get("bobot_pakan"), 25.0),
                    "bobot_vitamin": safe_float(r.get("bobot_vitamin"), 25.0),
                }

        # Baca fact_penjualan untuk proporsi pendapatan jika dibutuhkan
        try:
            df_pj = read_sql_df("SELECT * FROM fact_penjualan", conn) if "fact_penjualan" in tables else pd.DataFrame()
        except Exception as exc:
            rollback_conn(conn)
            logger.warning("Gagal membaca fact_penjualan pada alokasi biaya: %s", exc)
            df_pj = pd.DataFrame()

        # Kelompokkan biaya bersama per periode dan jenis_biaya
        df_bersama["nilai"] = pd.to_numeric(df_bersama["nilai"], errors="coerce").fillna(0.0)
        grp = df_bersama.groupby(["periode", "jenis_biaya"])["nilai"].sum().reset_index()

        for _, row in grp.iterrows():
            periode = str(row["periode"]).strip()
            jb = str(row["jenis_biaya"]).strip()
            total_nilai = float(row["nilai"])

            cfg = cfg_dict.get(jb, {"kunci": "SAMA_RATA"})
            kunci = cfg.get("kunci", "SAMA_RATA")

            proporsi: Dict[str, float] = {}

            if kunci == "MANUAL":
                b_ayam = cfg.get("bobot_ayam", 25.0)
                b_telur = cfg.get("bobot_telur", 25.0)
                b_pakan = cfg.get("bobot_pakan", 25.0)
                b_vitamin = cfg.get("bobot_vitamin", 25.0)
                tot_bobot = b_ayam + b_telur + b_pakan + b_vitamin
                if tot_bobot > 0:
                    proporsi["AYAM"] = b_ayam / tot_bobot
                    proporsi["TELUR"] = b_telur / tot_bobot
                    proporsi["PAKAN"] = b_pakan / tot_bobot
                    proporsi["VITAMIN"] = b_vitamin / tot_bobot
                else:
                    for l in LINI_LIST:
                        proporsi[l] = 0.25

            elif kunci == "PENDAPATAN":
                # Cari pendapatan eksternal per lini di periode ini
                pend_lini = {l: 0.0 for l in LINI_LIST}
                if not df_pj.empty and "periode" in df_pj.columns:
                    sub_pj = df_pj[
                        (df_pj["periode"] == periode)
                        & (df_pj.get("pembeli_tipe", pd.Series(dtype=str)).astype(str).str.upper() == "LUAR")
                    ]
                    if not sub_pj.empty:
                        sub_pj = sub_pj.copy()
                        col_val = "total_nilai" if "total_nilai" in sub_pj.columns else "nilai"
                        if col_val not in sub_pj.columns:
                            col_val = "qty_dasar"
                        sub_pj[col_val] = pd.to_numeric(sub_pj[col_val], errors="coerce").fillna(0.0)
                        for l, val in sub_pj.groupby("lini")[col_val].sum().items():
                            l_str = str(l).strip().upper()
                            if l_str in pend_lini:
                                pend_lini[l_str] = float(val)

                tot_pend = sum(pend_lini.values())
                if tot_pend > 0:
                    for l in LINI_LIST:
                        proporsi[l] = pend_lini[l] / tot_pend
                else:
                    for l in LINI_LIST:
                        proporsi[l] = 0.25

            else:  # SAMA_RATA
                for l in LINI_LIST:
                    proporsi[l] = 0.25

            # Hitung nilai alokasi
            allocated: Dict[str, float] = {}
            for l in LINI_LIST:
                allocated[l] = round(total_nilai * proporsi.get(l, 0.25), 2)

            # Koreksi selisih pembulatan ke lini pertama
            diff = total_nilai - sum(allocated.values())
            allocated["AYAM"] = round(allocated["AYAM"] + diff, 2)

            for l in LINI_LIST:
                hasil.append({
                    "periode": periode,
                    "jenis_biaya": jb,
                    "lini": l,
                    "nilai_alokasi": allocated[l],
                })

        # Simpan ke tabel hasil_alokasi
        if hasil and "hasil_alokasi" in tables:
            try:
                exec_sql(conn, "DELETE FROM hasil_alokasi")
                for h in hasil:
                    exec_sql(
                        conn,
                        """
                        INSERT INTO hasil_alokasi (periode, jenis_biaya, lini, nilai_alokasi)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT (periode, jenis_biaya, lini) DO UPDATE SET
                            nilai_alokasi = excluded.nilai_alokasi
                        """,
                        (h["periode"], h["jenis_biaya"], h["lini"], h["nilai_alokasi"]),
                    )
                commit_conn(conn)
            except Exception as exc:
                rollback_conn(conn)
                logger.warning("Gagal menyimpan hasil_alokasi ke database: %s", exc)

    return hasil


# Alias untuk kompatibilitas
alokasi_biaya_bersama = alokasikan_biaya


def hitung_pendapatan_per_lini_per_periode(conn: Any) -> pd.DataFrame:
    """Hitung pendapatan eksternal per lini per periode."""
    query = """
        SELECT periode, lini, SUM(COALESCE(total_nilai, 0)) AS pendapatan_eksternal
        FROM fact_penjualan
        WHERE pembeli_tipe = 'LUAR'
        GROUP BY periode, lini
    """
    try:
        return read_sql_df(query, conn)
    except Exception as exc:
        rollback_conn(conn)
        logger.warning("Gagal menghitung pendapatan per lini per periode: %s", exc)
        return pd.DataFrame(columns=["periode", "lini", "pendapatan_eksternal"])


def validasi_alokasi(total_biaya: float, total_alokasi: float) -> bool:
    """Validasi apakah total alokasi sama dengan total biaya (toleransi Rp1)."""
    return abs(total_biaya - total_alokasi) <= 1.0


def jalankan_alokasi(conn: Any) -> int:
    """Wrapper untuk UI: jalankan alokasi biaya dan kembalikan jumlah baris teralokasi."""
    hasil = alokasikan_biaya(conn)
    return len(hasil)
