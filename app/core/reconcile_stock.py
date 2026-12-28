"""
reconcile_stock.py — Rekonsiliasi stok dan deteksi anomali jenis A dan C.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import pandas as pd

from app.core.db import borrow_connection, commit_conn, exec_sql, fetchone_sql, list_tables, read_sql_df, rollback_conn
from app.core.formatting import safe_float

logger = logging.getLogger(__name__)


def hitung_biaya_rata_tertimbang(conn: Any, id_item: str) -> float:
    """Hitung biaya rata-rata tertimbang (WAC) untuk item dari pembelian di fact_stok."""
    query = """
        SELECT qty_dasar, nilai
        FROM fact_stok
        WHERE id_item = ? AND jenis_transaksi = 'BELI' AND nilai IS NOT NULL AND nilai > 0
    """
    try:
        df = read_sql_df(query, conn, params=(id_item,))
        if df.empty or df["qty_dasar"].sum() <= 0:
            row = fetchone_sql(conn, "SELECT harga_beli FROM dim_item WHERE id_item = ?", (id_item,))
            return float(row[0]) if row and row[0] else 0.0
        return float(df["nilai"].sum() / df["qty_dasar"].sum())
    except Exception as exc:
        rollback_conn(conn)
        logger.warning("Gagal menghitung biaya rata-rata tertimbang (%s): %s", id_item, exc)
        return 0.0


def rekonsiliasi_stok(db_or_conn: Any) -> List[Dict]:
    """
    Jalankan rekonsiliasi stok untuk mendeteksi anomali A (SELISIH_STOK)
    dan anomali C (MIXED_INVENTORY).
    """
    anomali_list: List[Dict] = []

    with borrow_connection(db_or_conn) as conn:
        tables = list_tables(conn)
        # Ambil parameter
        params = {}
        if "param" in tables:
            try:
                df_p = read_sql_df("SELECT parameter, nilai FROM param", conn)
                if not df_p.empty:
                    params = dict(zip(df_p["parameter"], df_p["nilai"]))
            except Exception as exc:
                rollback_conn(conn)
                logger.warning("Gagal membaca parameter pada rekonsiliasi stok: %s", exc)

        tol_persen = safe_float(params.get("toleransi_stok_persen"), 2.0)
        tol_abs = safe_float(params.get("toleransi_stok_abs_default"), 0.0)

        # ── ANOMALI JENIS A: SELISIH STOK TEORITIS VS FISIK ──
        if "fact_opname" in tables:
            try:
                df_opname = read_sql_df("SELECT * FROM fact_opname ORDER BY id_item, tanggal", conn)
            except Exception as exc:
                rollback_conn(conn)
                logger.warning("Gagal membaca fact_opname: %s", exc)
                df_opname = pd.DataFrame()
        else:
            df_opname = pd.DataFrame()

        if not df_opname.empty and "id_item" in df_opname.columns:
            df_opname["tanggal"] = pd.to_datetime(
                df_opname["tanggal"], format="mixed", dayfirst=True, errors="coerce"
            )
            df_opname = df_opname.dropna(subset=["tanggal"]).copy()

            # Baca fact_stok
            if "fact_stok" in tables:
                try:
                    df_stok = read_sql_df("SELECT * FROM fact_stok ORDER BY tanggal", conn)
                    df_stok["tanggal"] = pd.to_datetime(
                        df_stok["tanggal"], format="mixed", dayfirst=True, errors="coerce"
                    )
                except Exception as exc:
                    rollback_conn(conn)
                    logger.warning("Gagal membaca fact_stok: %s", exc)
                    df_stok = pd.DataFrame()
            else:
                df_stok = pd.DataFrame()

            # Group opname per item
            for item_id, group in df_opname.groupby("id_item"):
                group = group.sort_values("tanggal").reset_index(drop=True)
                if len(group) < 2:
                    continue

                for i in range(len(group) - 1):
                    op_awal = group.iloc[i]
                    op_akhir = group.iloc[i + 1]

                    tgl_awal = op_awal["tanggal"]
                    tgl_akhir = op_akhir["tanggal"]
                    stok_awal = float(op_awal.get("qty_fisik_dasar", 0.0))
                    stok_fisik = float(op_akhir.get("qty_fisik_dasar", 0.0))
                    periode = str(op_akhir.get("periode", tgl_akhir.strftime("%Y-%m")))

                    # Filter transaksi antara tgl_awal dan tgl_akhir
                    if not df_stok.empty:
                        sub_trx = df_stok[
                            (df_stok["id_item"] == item_id)
                            & (df_stok["tanggal"] > tgl_awal)
                            & (df_stok["tanggal"] <= tgl_akhir)
                        ]
                    else:
                        sub_trx = pd.DataFrame()

                    # Hitung mutasi
                    # Penambahan: BELI, PRODUKSI, TRANSFER_MASUK
                    # Pengurangan: JUAL, PAKAI_INTERNAL, TRANSFER_KELUAR, SUSUT
                    beli = sub_trx[sub_trx["jenis_transaksi"] == "BELI"]["qty_dasar"].sum() if not sub_trx.empty else 0.0
                    produksi = sub_trx[sub_trx["jenis_transaksi"] == "PRODUKSI"]["qty_dasar"].sum() if not sub_trx.empty else 0.0
                    trf_masuk = sub_trx[sub_trx["jenis_transaksi"] == "TRANSFER_MASUK"]["qty_dasar"].sum() if not sub_trx.empty else 0.0
                    jual = sub_trx[sub_trx["jenis_transaksi"] == "JUAL"]["qty_dasar"].sum() if not sub_trx.empty else 0.0
                    pakai_internal = sub_trx[sub_trx["jenis_transaksi"] == "PAKAI_INTERNAL"]["qty_dasar"].sum() if not sub_trx.empty else 0.0
                    trf_keluar = sub_trx[sub_trx["jenis_transaksi"] == "TRANSFER_KELUAR"]["qty_dasar"].sum() if not sub_trx.empty else 0.0
                    susut = sub_trx[sub_trx["jenis_transaksi"] == "SUSUT"]["qty_dasar"].sum() if not sub_trx.empty else 0.0

                    stok_teoritis = (
                        stok_awal + beli + produksi + trf_masuk
                        - jual - pakai_internal - trf_keluar - susut
                    )
                    selisih = stok_fisik - stok_teoritis

                    # Hitung ambang batas
                    ambang = max((tol_persen / 100.0) * abs(stok_teoritis), tol_abs)

                    if abs(selisih) > ambang:
                        rasio = abs(selisih) / ambang if ambang > 0 else 999.0
                        if rasio <= 2.0:
                            tingkat = "RENDAH"
                        elif rasio <= 5.0:
                            tingkat = "SEDANG"
                        else:
                            tingkat = "TINGGI"

                        harga_wac = hitung_biaya_rata_tertimbang(conn, str(item_id))
                        nilai_selisih_rp = abs(selisih) * harga_wac

                        # Lini item
                        r_lini = fetchone_sql(conn, "SELECT lini FROM dim_item WHERE id_item = ?", (str(item_id),))
                        lini_item = r_lini[0] if r_lini else ""

                        row_akhir = int(op_akhir.get("_row", 0)) if pd.notna(op_akhir.get("_row")) else None

                        anomali_list.append({
                            "jenis": "SELISIH_STOK",
                            "tipe_anomali": "SELISIH_STOK",
                            "id_item": str(item_id),
                            "nama_item": str(item_id),
                            "lini": lini_item,
                            "periode": periode,
                            "periode_awal": tgl_awal.strftime("%Y-%m-%d"),
                            "periode_akhir": tgl_akhir.strftime("%Y-%m-%d"),
                            "tanggal": tgl_akhir.strftime("%Y-%m-%d"),
                            "stok_awal": stok_awal,
                            "stok_teoritis": stok_teoritis,
                            "stok_fisik": stok_fisik,
                            "selisih": selisih,
                            "selisih_stok": selisih,
                            "nilai_rp": nilai_selisih_rp,
                            "nilai_selisih_rp": nilai_selisih_rp,
                            "tingkat": tingkat,
                            "keterangan": f"Selisih stok fisik ({stok_fisik}) vs teoretis ({stok_teoritis}): {selisih:+.2f} (ambang: {ambang:.2f})",
                            "sheet": "stock_opname",
                            "_row": str(row_akhir) if row_akhir else "",
                            "rows_terkait": [row_akhir] if row_akhir else [],
                        })

        # ── ANOMALI JENIS C: MIXED INVENTORY ──
        # 1. Satuan tidak ada di konversi_satuan / tidak dikonversi
        if "fact_stok" in tables:
            try:
                df_trx_stok = read_sql_df("SELECT * FROM fact_stok", conn)
            except Exception as exc:
                rollback_conn(conn)
                logger.warning("Gagal membaca fact_stok pada deteksi C: %s", exc)
                df_trx_stok = pd.DataFrame()
        else:
            df_trx_stok = pd.DataFrame()

        if not df_trx_stok.empty:
            # C1: Satuan tidak terdaftar
            if "_satuan_dikonversi" in df_trx_stok.columns:
                unconv = df_trx_stok[df_trx_stok["_satuan_dikonversi"] == 0]
                for _, r in unconv.iterrows():
                    anomali_list.append({
                        "jenis": "MIXED_INVENTORY",
                        "tipe_anomali": "MIXED_INVENTORY",
                        "id_item": str(r["id_item"]),
                        "nama_item": str(r["id_item"]),
                        "lini": str(r.get("lini", "")),
                        "periode": str(r.get("periode", "")),
                        "tanggal": str(r.get("tanggal", "")),
                        "stok_awal": 0.0,
                        "stok_teoritis": 0.0,
                        "stok_fisik": None,
                        "selisih": 0.0,
                        "selisih_stok": 0.0,
                        "nilai_rp": 0.0,
                        "nilai_selisih_rp": 0.0,
                        "tingkat": "SEDANG",
                        "keterangan": f"Satuan '{r.get('satuan_original')}' untuk item {r['id_item']} tidak terdaftar di konversi_satuan",
                        "sheet": "transaksi_stok",
                        "_row": str(r.get("_row", "")),
                        "rows_terkait": [int(r["_row"])] if pd.notna(r.get("_row")) else [],
                    })

            # C2 & C3: Transaksi item tercatat di lini berbeda dari master_item atau kategori berbeda
            if "dim_item" in tables:
                try:
                    df_dim_item = read_sql_df("SELECT id_item, nama_item, lini, kategori FROM dim_item", conn)
                    dict_lini = dict(zip(df_dim_item["id_item"].astype(str).str.strip(), df_dim_item["lini"].astype(str).str.strip().str.upper()))
                    dict_kat = dict(zip(df_dim_item["id_item"].astype(str).str.strip(), df_dim_item["kategori"].fillna("").astype(str).str.strip().str.upper()))
                except Exception as exc:
                    rollback_conn(conn)
                    logger.warning("Gagal membaca dim_item pada deteksi C: %s", exc)
                    df_dim_item = pd.DataFrame()
                    dict_lini, dict_kat = {}, {}
            else:
                df_dim_item = pd.DataFrame()
                dict_lini, dict_kat = {}, {}

            # C3 organik pada master_item: nama barang sama muncul dengan >1 kategori berbeda
            if not df_dim_item.empty and "nama_item" in df_dim_item.columns and "kategori" in df_dim_item.columns:
                dim_chk = df_dim_item.copy()
                dim_chk["_nama_norm"] = dim_chk["nama_item"].fillna("").astype(str).str.strip().str.lower().str.replace(r"\s+", " ", regex=True)
                dim_chk["_kat_norm"] = dim_chk["kategori"].fillna("").astype(str).str.strip().str.upper()
                multi_kat = dim_chk[dim_chk["_nama_norm"] != ""].groupby("_nama_norm")["_kat_norm"].nunique()
                nama_konflik = set(multi_kat[multi_kat > 1].index)
                if nama_konflik:
                    for _, dm in dim_chk[dim_chk["_nama_norm"].isin(nama_konflik)].iterrows():
                        anomali_list.append({
                            "jenis": "MIXED_INVENTORY",
                            "tipe_anomali": "MIXED_INVENTORY",
                            "id_item": str(dm["id_item"]),
                            "nama_item": str(dm["nama_item"]),
                            "lini": str(dm.get("lini", "")),
                            "periode": "",
                            "tanggal": "",
                            "stok_awal": 0.0,
                            "stok_teoritis": 0.0,
                            "stok_fisik": None,
                            "selisih": 0.0,
                            "selisih_stok": 0.0,
                            "nilai_rp": 0.0,
                            "nilai_selisih_rp": 0.0,
                            "tingkat": "SEDANG",
                            "keterangan": f"Item '{dm['nama_item']}' ({dm['id_item']}) muncul dengan kategori berbeda ({dm['kategori']})",
                            "sheet": "master_item",
                            "_row": "",
                            "rows_terkait": [],
                        })

            for _, r in df_trx_stok.iterrows():
                i_id = str(r["id_item"]).strip()
                real_lini = dict_lini.get(i_id, "")
                real_kat = dict_kat.get(i_id, "")
                jt = str(r.get("jenis_transaksi", "")).strip().upper()
                lini_row = str(r.get("lini", "")).strip().upper() if pd.notna(r.get("lini")) else ""
                lt = str(r.get("lini_tujuan", "")).strip().upper() if pd.notna(r.get("lini_tujuan")) else ""
                if lt in ("NAN", "NONE"):
                    lt = ""
                kat_row = str(r.get("kategori", "")).strip().upper() if pd.notna(r.get("kategori")) else ""
                if kat_row in ("NAN", "NONE"):
                    kat_row = ""
                ket = str(r.get("keterangan", "") or "")

                salah_lini_kolom = bool(lini_row and real_lini and lini_row != real_lini)
                salah_lini_non_trf = bool(
                    jt not in ("PAKAI_INTERNAL", "TRANSFER_KELUAR", "TRANSFER_MASUK")
                    and lt
                    and real_lini
                    and lt != real_lini
                )
                marker_c2 = "[ANOMALY-C] Item" in ket and "dicatat di lini" in ket

                if salah_lini_kolom or salah_lini_non_trf or marker_c2:
                    lini_salah = lini_row if salah_lini_kolom else (lt if salah_lini_non_trf else "")
                    ket_c2 = ket if marker_c2 else (
                        f"Item {i_id} seharusnya di lini {real_lini}, tetapi tercatat di lini {lini_salah}"
                    )
                    anomali_list.append({
                        "jenis": "MIXED_INVENTORY",
                        "tipe_anomali": "MIXED_INVENTORY",
                        "id_item": i_id,
                        "nama_item": i_id,
                        "lini": real_lini,
                        "periode": str(r.get("periode", "")),
                        "tanggal": str(r.get("tanggal", "")),
                        "stok_awal": 0.0,
                        "stok_teoritis": 0.0,
                        "stok_fisik": None,
                        "selisih": 0.0,
                        "selisih_stok": 0.0,
                        "nilai_rp": 0.0,
                        "nilai_selisih_rp": 0.0,
                        "tingkat": "SEDANG",
                        "keterangan": ket_c2,
                        "sheet": "transaksi_stok",
                        "_row": str(r.get("_row", "")),
                        "rows_terkait": [int(r["_row"])] if pd.notna(r.get("_row")) else [],
                    })
                elif (bool(kat_row and real_kat and kat_row != real_kat)) or ("[ANOMALY-C] Kategori berbeda" in ket):
                    ket_c3 = ket if "[ANOMALY-C] Kategori berbeda" in ket else (
                        f"Kategori item {i_id} tercatat '{kat_row}', berbeda dari master '{real_kat}'"
                    )
                    anomali_list.append({
                        "jenis": "MIXED_INVENTORY",
                        "tipe_anomali": "MIXED_INVENTORY",
                        "id_item": i_id,
                        "nama_item": i_id,
                        "lini": real_lini,
                        "periode": str(r.get("periode", "")),
                        "tanggal": str(r.get("tanggal", "")),
                        "stok_awal": 0.0,
                        "stok_teoritis": 0.0,
                        "stok_fisik": None,
                        "selisih": 0.0,
                        "selisih_stok": 0.0,
                        "nilai_rp": 0.0,
                        "nilai_selisih_rp": 0.0,
                        "tingkat": "SEDANG",
                        "keterangan": ket_c3,
                        "sheet": "transaksi_stok",
                        "_row": str(r.get("_row", "")),
                        "rows_terkait": [int(r["_row"])] if pd.notna(r.get("_row")) else [],
                    })

            # C4: Saldo berjalan (running balance) negatif
            df_trx_sorted = df_trx_stok.sort_values(["id_item", "tanggal", "_row"]).copy()
            for item_id, grp in df_trx_sorted.groupby("id_item"):
                balance = 0.0
                for _, r in grp.iterrows():
                    jt = str(r.get("jenis_transaksi", "")).upper()
                    q = float(r.get("qty_dasar", 0.0))
                    if jt in ("BELI", "PRODUKSI", "TRANSFER_MASUK"):
                        balance += q
                    elif jt in ("JUAL", "PAKAI_INTERNAL", "TRANSFER_KELUAR", "SUSUT"):
                        balance -= q

                    if balance < -1e-6:
                        # Saldo berjalan menjadi negatif
                        anomali_list.append({
                            "jenis": "MIXED_INVENTORY",
                            "tipe_anomali": "MIXED_INVENTORY",
                            "id_item": str(item_id),
                            "nama_item": str(item_id),
                            "lini": dict_lini.get(str(item_id), ""),
                            "periode": str(r.get("periode", "")),
                            "tanggal": str(r.get("tanggal", "")),
                            "stok_awal": 0.0,
                            "stok_teoritis": balance,
                            "stok_fisik": None,
                            "selisih": balance,
                            "selisih_stok": balance,
                            "nilai_rp": 0.0,
                            "nilai_selisih_rp": 0.0,
                            "tingkat": "TINGGI",
                            "keterangan": f"Saldo berjalan menjadi negatif ({balance:.2f}) setelah transaksi {jt} {q} pada {r.get('tanggal')}",
                            "sheet": "transaksi_stok",
                            "_row": str(r.get("_row", "")),
                            "rows_terkait": [int(r["_row"])] if pd.notna(r.get("_row")) else [],
                        })

        # Simpan ke tabel hasil_anomali di database jika tabel ada
        if "hasil_anomali" in tables:
            try:
                for a in anomali_list:
                    exec_sql(
                        conn,
                        """
                        INSERT INTO hasil_anomali (
                            jenis, tingkat, id_item, nama_item, lini, periode, periode_awal, periode_akhir,
                            stok_awal, stok_teoritis, stok_fisik, selisih, selisih_stok,
                            nilai_rp, nilai_selisih_rp, keterangan, sheet, _row, rows_terkait
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            a["jenis"],
                            a["tingkat"],
                            a["id_item"],
                            a.get("nama_item", a["id_item"]),
                            a.get("lini", ""),
                            str(a.get("periode", a.get("periode_awal", ""))[:7]),
                            a.get("periode_awal", a.get("tanggal", "")),
                            a.get("periode_akhir", a.get("tanggal", "")),
                            a.get("stok_awal", 0.0),
                            a.get("stok_teoritis", 0.0),
                            a.get("stok_fisik"),
                            a.get("selisih", 0.0),
                            a.get("selisih_stok", 0.0),
                            a.get("nilai_rp", 0.0),
                            a.get("nilai_selisih_rp", 0.0),
                            a.get("keterangan", ""),
                            a.get("sheet", ""),
                            str(a.get("_row", "")),
                            json.dumps(a.get("rows_terkait", [])),
                        ),
                    )
                commit_conn(conn)
            except Exception as exc:
                rollback_conn(conn)
                logger.warning("Gagal menyimpan hasil_anomali stok ke database: %s", exc)

    return anomali_list


def jalankan_rekonsiliasi_stok(conn: Any) -> int:
    """Wrapper untuk UI: jalankan rekonsiliasi stok dan kembalikan jumlah anomali."""
    anomali = rekonsiliasi_stok(conn)
    return len(anomali)
