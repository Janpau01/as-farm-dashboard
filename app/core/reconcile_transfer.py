"""
reconcile_transfer.py — Rekonsiliasi transfer antar lini dan deteksi anomali B.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import pandas as pd

from app.core.db import borrow_connection, commit_conn, exec_sql, fetchall_sql, fetchone_sql, list_tables, read_sql_df, rollback_conn
from app.core.formatting import safe_float, safe_int
from app.core.reconcile_stock import hitung_biaya_rata_tertimbang

logger = logging.getLogger(__name__)


def rekonsiliasi_transfer(db_or_conn: Any) -> List[Dict]:
    """
    Jalankan rekonsiliasi transfer antar lini untuk mendeteksi anomali B (TRANSFER_TIDAK_COCOK).
    """
    anomali_list: List[Dict] = []

    with borrow_connection(db_or_conn) as conn:
        tables = list_tables(conn)
        # Baca parameter
        params = {}
        if "param" in tables:
            try:
                params = dict(fetchall_sql(conn, "SELECT parameter, nilai FROM param"))
            except Exception as exc:
                rollback_conn(conn)
                logger.warning("Gagal membaca parameter pada rekonsiliasi transfer: %s", exc)

        tol_hari = safe_int(params.get("toleransi_tanggal_transfer_hari"), 1)
        tol_qty_persen = safe_float(params.get("toleransi_qty_transfer_persen"), 0.0)

        # Baca fact_transfer
        if "fact_transfer" in tables:
            try:
                df_trf = read_sql_df("SELECT * FROM fact_transfer ORDER BY tanggal, _row", conn)
            except Exception as exc:
                rollback_conn(conn)
                logger.warning("Gagal membaca fact_transfer: %s", exc)
                df_trf = pd.DataFrame()
        else:
            df_trf = pd.DataFrame()

        if not df_trf.empty and "sisi" in df_trf.columns:
            df_trf["tanggal"] = pd.to_datetime(df_trf["tanggal"], format="mixed", dayfirst=True, errors="coerce")
            df_trf = df_trf.dropna(subset=["tanggal"]).copy()
            df_trf["qty_dasar"] = pd.to_numeric(df_trf["qty_dasar"], errors="coerce").fillna(0.0)

            keluar_df = df_trf[df_trf["sisi"] == "KELUAR"].copy().sort_values("tanggal").reset_index(drop=True)
            masuk_df = df_trf[df_trf["sisi"] == "MASUK"].copy().sort_values("tanggal").reset_index(drop=True)

            matched_masuk_indices = set()

            for idx_k, r_keluar in keluar_df.iterrows():
                i_id = str(r_keluar["id_item"]).strip()
                asal = str(r_keluar.get("lini_asal", "")).strip().upper()
                tujuan = str(r_keluar.get("lini_tujuan", "")).strip().upper()
                tgl_k = r_keluar["tanggal"]
                qty_k = float(r_keluar["qty_dasar"])
                row_k = int(r_keluar["_row"]) if pd.notna(r_keluar.get("_row")) else None

                # Cari kandidat di masuk_df
                kandidat = masuk_df[
                    (~masuk_df.index.isin(matched_masuk_indices))
                    & (masuk_df["id_item"].astype(str).str.strip() == i_id)
                    & (masuk_df["lini_asal"].astype(str).str.strip().str.upper() == asal)
                    & (masuk_df["lini_tujuan"].astype(str).str.strip().str.upper() == tujuan)
                ].copy()

                if not kandidat.empty:
                    kandidat["diff_hari"] = (kandidat["tanggal"] - tgl_k).dt.total_seconds().abs() / 86400.0
                    kandidat_dalam_tol = kandidat[kandidat["diff_hari"] <= tol_hari]

                    if not kandidat_dalam_tol.empty:
                        # Pilih yang selisih hari paling kecil
                        best_idx = kandidat_dalam_tol["diff_hari"].idxmin()
                        r_masuk = masuk_df.loc[best_idx]
                        matched_masuk_indices.add(best_idx)

                        qty_m = float(r_masuk["qty_dasar"])
                        row_m = int(r_masuk["_row"]) if pd.notna(r_masuk.get("_row")) else None
                        selisih_qty = abs(qty_k - qty_m)
                        ambang_qty = (tol_qty_persen / 100.0) * qty_k

                        if selisih_qty > ambang_qty + 1e-6:
                            # Anomali B2: qty beda
                            harga_wac = hitung_biaya_rata_tertimbang(conn, i_id)
                            nilai_selisih = selisih_qty * harga_wac
                            tingkat = "SEDANG" if nilai_selisih < 5_000_000 else "TINGGI"

                            anomali_list.append({
                                "jenis": "TRANSFER_TIDAK_COCOK",
                                "tipe_anomali": "TRANSFER_TIDAK_COCOK",
                                "id_item": i_id,
                                "nama_item": i_id,
                                "lini": asal,
                                "periode": str(r_keluar.get("periode", tgl_k.strftime("%Y-%m"))),
                                "tanggal": tgl_k.strftime("%Y-%m-%d"),
                                "stok_awal": qty_k,
                                "stok_teoritis": qty_k,
                                "stok_fisik": qty_m,
                                "selisih": qty_m - qty_k,
                                "selisih_stok": qty_m - qty_k,
                                "nilai_rp": nilai_selisih,
                                "nilai_selisih_rp": nilai_selisih,
                                "tingkat": tingkat,
                                "keterangan": f"[B2] Transfer berpasangan tetapi qty beda: KELUAR={qty_k} vs MASUK={qty_m} (selisih={qty_m - qty_k:+.2f})",
                                "sheet": "transfer_antar_lini",
                                "_row": str(row_k) if row_k else "",
                                "rows_terkait": [r for r in [row_k, row_m] if r is not None],
                            })
                        continue

                # Jika tidak ada pasangan masuk
                harga_wac = hitung_biaya_rata_tertimbang(conn, i_id)
                nilai_selisih = qty_k * harga_wac
                tingkat = "SEDANG" if nilai_selisih < 5_000_000 else "TINGGI"

                anomali_list.append({
                    "jenis": "TRANSFER_TIDAK_COCOK",
                    "tipe_anomali": "TRANSFER_TIDAK_COCOK",
                    "id_item": i_id,
                    "nama_item": i_id,
                    "lini": asal,
                    "periode": str(r_keluar.get("periode", tgl_k.strftime("%Y-%m"))),
                    "tanggal": tgl_k.strftime("%Y-%m-%d"),
                    "stok_awal": qty_k,
                    "stok_teoritis": qty_k,
                    "stok_fisik": None,
                    "selisih": -qty_k,
                    "selisih_stok": -qty_k,
                    "nilai_rp": nilai_selisih,
                    "nilai_selisih_rp": nilai_selisih,
                    "tingkat": tingkat,
                    "keterangan": f"[B1] Transaksi TRANSFER_KELUAR ({qty_k}) tidak ada pasangan MASUK",
                    "sheet": "transfer_antar_lini",
                    "_row": str(row_k) if row_k else "",
                    "rows_terkait": [row_k] if row_k is not None else [],
                })

            # Periksa sisa MASUK yang tidak berpasangan
            for idx_m, r_masuk in masuk_df.iterrows():
                if idx_m not in matched_masuk_indices:
                    i_id = str(r_masuk["id_item"]).strip()
                    tgl_m = r_masuk["tanggal"]
                    qty_m = float(r_masuk["qty_dasar"])
                    row_m = int(r_masuk["_row"]) if pd.notna(r_masuk.get("_row")) else None
                    harga_wac = hitung_biaya_rata_tertimbang(conn, i_id)
                    nilai_selisih = qty_m * harga_wac

                    anomali_list.append({
                        "jenis": "TRANSFER_TIDAK_COCOK",
                        "tipe_anomali": "TRANSFER_TIDAK_COCOK",
                        "id_item": i_id,
                        "nama_item": i_id,
                        "lini": str(r_masuk.get("lini_tujuan", "")),
                        "periode": str(r_masuk.get("periode", tgl_m.strftime("%Y-%m"))),
                        "tanggal": tgl_m.strftime("%Y-%m-%d"),
                        "stok_awal": 0.0,
                        "stok_teoritis": 0.0,
                        "stok_fisik": qty_m,
                        "selisih": qty_m,
                        "selisih_stok": qty_m,
                        "nilai_rp": nilai_selisih,
                        "nilai_selisih_rp": nilai_selisih,
                        "tingkat": "SEDANG",
                        "keterangan": f"[B1] Transaksi TRANSFER_MASUK ({qty_m}) tidak ada pasangan KELUAR",
                        "sheet": "transfer_antar_lini",
                        "_row": str(row_m) if row_m else "",
                        "rows_terkait": [row_m] if row_m is not None else [],
                    })

        # Pemeriksaan silang: total PAKAI_INTERNAL lintas lini (fact_stok) == total transfer KELUAR (fact_transfer)
        if "fact_stok" in tables:
            try:
                df_pi = read_sql_df(
                    """
                    SELECT periode, id_item, SUM(COALESCE(qty_dasar, 0)) AS qty_pi,
                           GROUP_CONCAT(_row, '|') AS rows_pi
                    FROM fact_stok
                    WHERE UPPER(jenis_transaksi) = 'PAKAI_INTERNAL'
                      AND TRIM(COALESCE(lini_tujuan, '')) != ''
                      AND UPPER(TRIM(lini_tujuan)) != UPPER(TRIM(COALESCE(lini, '')))
                    GROUP BY periode, id_item
                    """,
                    conn,
                )
            except Exception as exc:
                rollback_conn(conn)
                logger.warning("Gagal memeriksa silang PAKAI_INTERNAL di fact_stok: %s", exc)
                df_pi = pd.DataFrame()
        else:
            df_pi = pd.DataFrame()

        if not df_pi.empty:
            if not df_trf.empty and "sisi" in df_trf.columns:
                df_tk = (
                    df_trf[df_trf["sisi"].astype(str).str.upper() == "KELUAR"]
                    .groupby(["periode", "id_item"], as_index=False)["qty_dasar"]
                    .sum()
                    .rename(columns={"qty_dasar": "qty_tk"})
                )
            else:
                df_tk = pd.DataFrame(columns=["periode", "id_item", "qty_tk"])

            silang = df_pi.merge(df_tk, on=["periode", "id_item"], how="outer")
            silang["qty_pi"] = pd.to_numeric(silang["qty_pi"], errors="coerce").fillna(0.0)
            silang["qty_tk"] = pd.to_numeric(silang["qty_tk"], errors="coerce").fillna(0.0)

            for _, sr in silang.iterrows():
                q_pi = float(sr["qty_pi"])
                q_tk = float(sr["qty_tk"])
                diff_q = abs(q_pi - q_tk)
                ambang_s = (tol_qty_persen / 100.0) * max(q_pi, q_tk)
                if diff_q > ambang_s + 1e-6:
                    i_id = str(sr["id_item"]).strip()
                    per = str(sr.get("periode", "") or "")
                    harga_wac = hitung_biaya_rata_tertimbang(conn, i_id)
                    nilai_sel = diff_q * harga_wac
                    cur_l = fetchone_sql(conn, "SELECT lini FROM dim_item WHERE id_item = ?", (i_id,))
                    lini_it = cur_l[0] if cur_l else ""
                    rows_pi = str(sr.get("rows_pi") or "")
                    anomali_list.append({
                        "jenis": "TRANSFER_TIDAK_COCOK",
                        "tipe_anomali": "TRANSFER_TIDAK_COCOK",
                        "id_item": i_id,
                        "nama_item": i_id,
                        "lini": lini_it,
                        "periode": per,
                        "tanggal": f"{per}-01" if per else "",
                        "stok_awal": q_pi,
                        "stok_teoritis": q_pi,
                        "stok_fisik": q_tk,
                        "selisih": q_tk - q_pi,
                        "selisih_stok": q_tk - q_pi,
                        "nilai_rp": nilai_sel,
                        "nilai_selisih_rp": nilai_sel,
                        "tingkat": "SEDANG" if nilai_sel < 5_000_000 else "TINGGI",
                        "keterangan": (
                            f"[B-SILANG] Total PAKAI_INTERNAL ({q_pi:g}) berbeda dengan "
                            f"total transfer KELUAR ({q_tk:g}) untuk {i_id} pada {per}"
                        ),
                        "sheet": "transaksi_stok",
                        "_row": rows_pi,
                        "rows_terkait": [int(x) for x in rows_pi.split("|") if x.strip().isdigit()],
                    })

        # Simpan ke hasil_anomali di database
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
                            str(a.get("periode", a.get("tanggal", ""))[:7]),
                            a.get("tanggal", ""),
                            a.get("tanggal", ""),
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
                logger.warning("Gagal menyimpan hasil_anomali transfer ke database: %s", exc)

    return anomali_list


def jalankan_rekonsiliasi_transfer(conn: Any) -> int:
    """Wrapper untuk UI: jalankan rekonsiliasi transfer dan kembalikan jumlah anomali."""
    anomali = rekonsiliasi_transfer(conn)
    return len(anomali)
