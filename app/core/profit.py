"""
profit.py — Perhitungan laba per lini usaha dan uji konsistensi laba konsolidasi.
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import pandas as pd

from app.core.allocation import alokasikan_biaya
from app.core.db import borrow_connection, commit_conn, exec_sql, fetchall_sql, fetchone_sql, list_tables, read_sql_df, rollback_conn
from app.core.formatting import safe_float
from app.core.reconcile_stock import hitung_biaya_rata_tertimbang

logger = logging.getLogger(__name__)

LINI_LIST: List[str] = ["AYAM", "TELUR", "PAKAN", "VITAMIN"]
LINI_PRODUKSI_SENDIRI = {"AYAM", "TELUR"}


def _get_harga_pasar(conn: Any, id_item: str, periode: str, default_pasar: float = 0.0) -> float:
    """Ambil rata-rata harga jual eksternal item pada periode itu."""
    query = """
        SELECT SUM(total_nilai) / SUM(qty_dasar)
        FROM fact_penjualan
        WHERE id_item = ? AND periode = ? AND pembeli_tipe = 'LUAR' AND qty_dasar > 0
    """
    try:
        row = fetchone_sql(conn, query, (id_item, periode))
        if row and row[0] is not None:
            return float(row[0])
    except Exception as exc:
        rollback_conn(conn)
        logger.warning("Gagal mengambil harga pasar item %s (%s): %s", id_item, periode, exc)
    return default_pasar


def hitung_laba_per_lini(
    db_or_conn: Any,
    skenario: str = "POKOK",
) -> List[Dict]:
    """
    Hitung laba bersih per lini per periode untuk skenario POKOK atau PASAR.

    Returns
    -------
    List[Dict]
        Daftar dictionary hasil perhitungan laba per lini per periode.
    """
    hasil: List[Dict] = []

    with borrow_connection(db_or_conn) as conn:
        tables = list_tables(conn)

        def _safe_df(table_name: str, sql: str) -> pd.DataFrame:
            if table_name not in tables:
                return pd.DataFrame()
            try:
                return read_sql_df(sql, conn)
            except Exception as exc:
                rollback_conn(conn)
                logger.warning("Gagal membaca tabel %s di profit.py: %s", table_name, exc)
                return pd.DataFrame()

        # Baca parameter
        params = {}
        if "param" in tables:
            try:
                params = dict(fetchall_sql(conn, "SELECT parameter, nilai FROM param"))
            except Exception as exc:
                rollback_conn(conn)
                logger.warning("Gagal membaca tabel param: %s", exc)

        hitung_kerugian = str(params.get("hitung_kerugian_selisih_stok", "ya")).strip().lower() == "ya"
        default_pasar = safe_float(params.get("harga_transfer_pasar_default"), 0.0)

        # Pastikan alokasi biaya sudah ada
        alokasikan_biaya(conn)
        tables = list_tables(conn)

        # Ambil semua periode yang ada
        periodes: List[str] = []
        for tbl in ["fact_stok", "fact_penjualan", "fact_biaya", "fact_transfer"]:
            if tbl not in tables:
                continue
            try:
                rows = fetchall_sql(conn, f"SELECT DISTINCT periode FROM {tbl} WHERE periode IS NOT NULL")
                periodes.extend([r[0] for r in rows if r[0]])
            except Exception as exc:
                rollback_conn(conn)
                logger.warning("Gagal mengambil periode dari %s: %s", tbl, exc)
        unique_periodes = sorted(list(set(periodes)))
        if not unique_periodes:
            unique_periodes = ["2024-01"]

        df_pj = _safe_df("fact_penjualan", "SELECT * FROM fact_penjualan")
        df_trf = _safe_df("fact_transfer", "SELECT * FROM fact_transfer")
        df_biaya = _safe_df("fact_biaya", "SELECT * FROM fact_biaya")
        df_alokasi = _safe_df("hasil_alokasi", "SELECT * FROM hasil_alokasi")
        df_stok = _safe_df("fact_stok", "SELECT * FROM fact_stok")
        df_dilaporkan = _safe_df("laba_dilaporkan", "SELECT * FROM laba_dilaporkan")
        df_selisih = _safe_df("hasil_anomali", "SELECT * FROM hasil_anomali WHERE jenis = 'SELISIH_STOK'")

        # Hitung transfer internal per periode dan item
        # Transfer yang keluar dari lini asal bernilai sama persis dengan transfer yang masuk ke lini tujuan
        transfer_internal: Dict[Tuple[str, str], Dict[str, float]] = {}  # (periode, lini) -> {'keluar': val, 'masuk': val}

        for p in unique_periodes:
            for l in LINI_LIST:
                transfer_internal[(p, l)] = {"keluar": 0.0, "masuk": 0.0}

            if not df_trf.empty and "sisi" in df_trf.columns:
                sub_trf = df_trf[df_trf["periode"] == p]
                # Gunakan sisi KELUAR untuk menentukan transfer
                sub_k = sub_trf[sub_trf["sisi"] == "KELUAR"]
                for _, r in sub_k.iterrows():
                    asal = str(r.get("lini_asal", "")).strip().upper()
                    tujuan = str(r.get("lini_tujuan", "")).strip().upper()
                    i_id = str(r["id_item"]).strip()
                    q = float(r.get("qty_dasar", 0.0))

                    if skenario.upper() == "POKOK":
                        tarif = hitung_biaya_rata_tertimbang(conn, i_id)
                    else:  # PASAR
                        tarif = _get_harga_pasar(conn, i_id, p, default_pasar)
                        if tarif <= 0:
                            tarif = hitung_biaya_rata_tertimbang(conn, i_id)

                    nilai_trf = q * tarif
                    if (p, asal) in transfer_internal and (p, tujuan) in transfer_internal:
                        transfer_internal[(p, asal)]["keluar"] += nilai_trf
                        transfer_internal[(p, tujuan)]["masuk"] += nilai_trf

        # Hitung komponen laba per lini per periode
        for p in unique_periodes:
            for lini in LINI_LIST:
                # 1. Pendapatan eksternal (penjualan LUAR)
                pend_eks = 0.0
                if not df_pj.empty and "periode" in df_pj.columns:
                    mask = (
                        (df_pj["periode"] == p)
                        & (df_pj["lini"].astype(str).str.upper() == lini)
                        & (df_pj.get("pembeli_tipe", pd.Series(dtype=str)).astype(str).str.upper() == "LUAR")
                    )
                    sub = df_pj[mask]
                    if not sub.empty:
                        col = "total_nilai" if "total_nilai" in sub.columns else "nilai"
                        if col in sub.columns:
                            pend_eks = float(pd.to_numeric(sub[col], errors="coerce").fillna(0.0).sum())

                # 2. Pendapatan internal (nilai transfer KELUAR)
                pend_int = transfer_internal.get((p, lini), {}).get("keluar", 0.0)

                # 3. HPP barang dibeli yang dijual ke luar maupun ditransfer internal
                # Lini AYAM dan TELUR memproduksi sendiri, HPP hasil produksi = 0
                hpp = 0.0
                if lini not in LINI_PRODUKSI_SENDIRI:
                    if not df_pj.empty and "periode" in df_pj.columns:
                        mask = (
                            (df_pj["periode"] == p)
                            & (df_pj["lini"].astype(str).str.upper() == lini)
                            & (df_pj.get("pembeli_tipe", pd.Series(dtype=str)).astype(str).str.upper() == "LUAR")
                        )
                        sub = df_pj[mask]
                        for _, r in sub.iterrows():
                            i_id = str(r["id_item"]).strip()
                            q = float(r.get("qty_dasar", 0.0) or 0.0)
                            wac = hitung_biaya_rata_tertimbang(conn, i_id)
                            hpp += q * wac
                    if not df_trf.empty and "sisi" in df_trf.columns:
                        mask_trf_hpp = (
                            (df_trf["periode"] == p)
                            & (df_trf["lini_asal"].astype(str).str.strip().str.upper() == lini)
                            & (df_trf["lini_tujuan"].astype(str).str.strip().str.upper().isin(LINI_LIST))
                            & (df_trf["sisi"].astype(str).str.strip().str.upper() == "KELUAR")
                        )
                        for _, r in df_trf[mask_trf_hpp].iterrows():
                            i_id = str(r["id_item"]).strip()
                            q = float(r.get("qty_dasar", 0.0) or 0.0)
                            wac = hitung_biaya_rata_tertimbang(conn, i_id)
                            hpp += q * wac

                # 4. Biaya transfer masuk (nilai barang diterima dari lini lain)
                biaya_trf_masuk = transfer_internal.get((p, lini), {}).get("masuk", 0.0)

                # 5. Beban langsung (biaya dengan lini_penanggung = lini ini)
                beban_langsung = 0.0
                if not df_biaya.empty and "periode" in df_biaya.columns:
                    mask = (
                        (df_biaya["periode"] == p)
                        & (df_biaya["lini_penanggung"].astype(str).str.upper() == lini)
                    )
                    sub = df_biaya[mask]
                    if not sub.empty:
                        beban_langsung = float(pd.to_numeric(sub["nilai"], errors="coerce").fillna(0.0).sum())

                # 6. Beban bersama teralokasi
                beban_bersama = 0.0
                if not df_alokasi.empty and "periode" in df_alokasi.columns:
                    mask = (
                        (df_alokasi["periode"] == p)
                        & (df_alokasi["lini"].astype(str).str.upper() == lini)
                    )
                    sub = df_alokasi[mask]
                    if not sub.empty:
                        beban_bersama = float(pd.to_numeric(sub["nilai_alokasi"], errors="coerce").fillna(0.0).sum())

                # 7. Nilai susut tercatat
                nilai_susut = 0.0
                if not df_stok.empty and "periode" in df_stok.columns:
                    mask = (
                        (df_stok["periode"] == p)
                        & (df_stok["lini"].astype(str).str.upper() == lini)
                        & (df_stok["jenis_transaksi"].astype(str).str.upper() == "SUSUT")
                    )
                    sub = df_stok[mask]
                    for _, r in sub.iterrows():
                        i_id = str(r["id_item"]).strip()
                        q = float(r.get("qty_dasar", 0.0))
                        wac = hitung_biaya_rata_tertimbang(conn, i_id)
                        nilai_susut += q * wac

                # 8. Kerugian selisih stok (jika diaktifkan)
                kerugian_selisih = 0.0
                if hitung_kerugian and not df_selisih.empty and "periode" in df_selisih.columns:
                    mask = (
                        (df_selisih["periode"] == p)
                        & (df_selisih["lini"].astype(str).str.upper() == lini)
                    )
                    sub = df_selisih[mask]
                    if not sub.empty:
                        col_nr = "nilai_selisih_rp" if "nilai_selisih_rp" in sub.columns else "nilai_rp"
                        kerugian_selisih = float(pd.to_numeric(sub[col_nr], errors="coerce").fillna(0.0).sum())

                # Laba rekonsiliasi
                laba_rekon = (
                    (pend_eks + pend_int)
                    - (hpp + biaya_trf_masuk + beban_langsung + beban_bersama + nilai_susut + kerugian_selisih)
                )

                # Laba dilaporkan
                laba_dilaporkan = None
                if not df_dilaporkan.empty and "periode" in df_dilaporkan.columns:
                    mask = (
                        (df_dilaporkan["periode"] == p)
                        & (df_dilaporkan["lini"].astype(str).str.upper() == lini)
                    )
                    sub = df_dilaporkan[mask]
                    if not sub.empty:
                        laba_dilaporkan = float(sub["laba"].iloc[0])

                selisih_laba = (laba_dilaporkan - laba_rekon) if laba_dilaporkan is not None else None

                hasil.append({
                    "lini": lini,
                    "periode": p,
                    "skenario": skenario.upper(),
                    "pendapatan_eksternal": round(pend_eks, 2),
                    "pendapatan_internal": round(pend_int, 2),
                    "hpp": round(hpp, 2),
                    "biaya_transfer_masuk": round(biaya_trf_masuk, 2),
                    "beban_langsung": round(beban_langsung, 2),
                    "beban_bersama": round(beban_bersama, 2),
                    "nilai_susut": round(nilai_susut, 2),
                    "kerugian_selisih": round(kerugian_selisih, 2),
                    "laba_rekonsiliasi": round(laba_rekon, 2),
                    "laba_bersih": round(laba_rekon, 2),
                    "laba_dilaporkan": round(laba_dilaporkan, 2) if laba_dilaporkan is not None else None,
                    "selisih_laba": round(selisih_laba, 2) if selisih_laba is not None else None,
                })

        # Simpan ke tabel hasil_laba
        if hasil and "hasil_laba" in tables:
            try:
                for h in hasil:
                    exec_sql(
                        conn,
                        """
                        INSERT INTO hasil_laba (
                            lini, periode, skenario, pendapatan_eksternal, pendapatan_internal,
                            hpp, biaya_transfer_masuk, beban_langsung, beban_bersama,
                            nilai_susut, kerugian_selisih, laba_rekonsiliasi, laba_dilaporkan, selisih_laba
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT (lini, periode, skenario) DO UPDATE SET
                            pendapatan_eksternal = excluded.pendapatan_eksternal,
                            pendapatan_internal = excluded.pendapatan_internal,
                            hpp = excluded.hpp,
                            biaya_transfer_masuk = excluded.biaya_transfer_masuk,
                            beban_langsung = excluded.beban_langsung,
                            beban_bersama = excluded.beban_bersama,
                            nilai_susut = excluded.nilai_susut,
                            kerugian_selisih = excluded.kerugian_selisih,
                            laba_rekonsiliasi = excluded.laba_rekonsiliasi,
                            laba_dilaporkan = excluded.laba_dilaporkan,
                            selisih_laba = excluded.selisih_laba
                        """,
                        (
                            h["lini"], h["periode"], h["skenario"],
                            h["pendapatan_eksternal"], h["pendapatan_internal"],
                            h["hpp"], h["biaya_transfer_masuk"], h["beban_langsung"],
                            h["beban_bersama"], h["nilai_susut"], h["kerugian_selisih"],
                            h["laba_rekonsiliasi"], h["laba_dilaporkan"], h["selisih_laba"],
                        ),
                    )
                commit_conn(conn)
            except Exception as exc:
                rollback_conn(conn)
                logger.warning("Gagal menyimpan hasil_laba ke database: %s", exc)

    return hasil


def uji_konsistensi_laba(
    data: Any
) -> Tuple[bool, str]:
    """
    Uji konsistensi laba konsolidasi: POKOK == PASAR (toleransi Rp1).
    """
    if isinstance(data, (sqlite3.Connection, Path, str)) or hasattr(data, "execute"):
        rows_pokok = hitung_laba_per_lini(data, skenario="POKOK")
        rows_pasar = hitung_laba_per_lini(data, skenario="PASAR")
        tot_pokok = sum(float(r.get("laba_rekonsiliasi", 0.0)) for r in rows_pokok)
        tot_pasar = sum(float(r.get("laba_rekonsiliasi", 0.0)) for r in rows_pasar)
    else:
        # data adalah list of dicts
        if not data:
            return True, "Data kosong, konsisten secara default."
        tot_pokok = sum(
            float(r.get("laba_rekonsiliasi", 0.0))
            for r in data if str(r.get("skenario", "")).upper() == "POKOK"
        )
        tot_pasar = sum(
            float(r.get("laba_rekonsiliasi", 0.0))
            for r in data if str(r.get("skenario", "")).upper() == "PASAR"
        )

    diff = abs(tot_pokok - tot_pasar)
    if diff <= 1.0:
        return True, f"Laba konsolidasi konsisten: POKOK (Rp{tot_pokok:,.0f}) == PASAR (Rp{tot_pasar:,.0f})"
    else:
        return False, f"Laba konsolidasi TIDAK konsisten: POKOK (Rp{tot_pokok:,.0f}) vs PASAR (Rp{tot_pasar:,.0f}), selisih Rp{diff:,.0f}"


uji_konsistensi_laba_konsolidasi = uji_konsistensi_laba


def hitung_selisih_laba(conn: Any) -> pd.DataFrame:
    """Hitung selisih laba dilaporkan vs rekonsiliasi."""
    try:
        return read_sql_df(
            "SELECT lini, periode, skenario, laba_dilaporkan, laba_rekonsiliasi, selisih_laba FROM hasil_laba",
            conn,
        )
    except Exception as exc:
        rollback_conn(conn)
        logger.warning("Gagal membaca selisih laba: %s", exc)
        return pd.DataFrame()


def hitung_sensitivitas_alokasi(conn: Any) -> pd.DataFrame:
    """Hitung sensitivitas perubahan laba jika kunci alokasi diganti."""
    rows = []
    for kunci in ["SAMA_RATA", "PENDAPATAN", "MANUAL"]:
        try:
            exec_sql(conn, "UPDATE alokasi_config SET kunci = ?", (kunci,))
            laba_rows = hitung_laba_per_lini(conn, skenario="POKOK")
            for r in laba_rows:
                rows.append({
                    "kunci_alokasi": kunci,
                    "lini": r["lini"],
                    "periode": r["periode"],
                    "laba_rekonsiliasi": r["laba_rekonsiliasi"],
                })
        except Exception as exc:
            rollback_conn(conn)
            logger.warning("Gagal menghitung sensitivitas alokasi (%s): %s", kunci, exc)
    return pd.DataFrame(rows)


def get_waterfall_data(
    db_or_conn: Any,
    lini: str,
    periode: str,
    skenario: str = "POKOK",
) -> List[Dict]:
    """Data untuk grafik waterfall laba per lini."""
    with borrow_connection(db_or_conn) as conn:
        row = fetchone_sql(
            conn,
            """
            SELECT pendapatan_eksternal, pendapatan_internal, hpp,
                   biaya_transfer_masuk, beban_langsung, beban_bersama,
                   nilai_susut, kerugian_selisih, laba_rekonsiliasi
            FROM hasil_laba
            WHERE lini = ? AND periode = ? AND skenario = ?
            """,
            (lini, periode, skenario.upper()),
        )
        if not row:
            return []

        pe, pi, hpp, btm, bl, bb, ns, ks, lr = [float(x or 0.0) for x in row]

        items = [
            {"label": "Pendapatan Eksternal", "nilai": pe, "tipe": "relative"},
            {"label": "Pendapatan Internal", "nilai": pi, "tipe": "relative"},
            {"label": "HPP", "nilai": -hpp, "tipe": "relative"},
            {"label": "Biaya Transfer Masuk", "nilai": -btm, "tipe": "relative"},
            {"label": "Beban Langsung", "nilai": -bl, "tipe": "relative"},
            {"label": "Beban Bersama", "nilai": -bb, "tipe": "relative"},
            {"label": "Susut & Selisih Stok", "nilai": -(ns + ks), "tipe": "relative"},
            {"label": "Laba Bersih Rekonsiliasi", "nilai": lr, "tipe": "total"},
        ]
        return items


def jalankan_hitung_laba(conn: Any) -> Tuple[bool, str]:
    """Wrapper untuk UI: hitung laba kedua skenario dan uji konsistensi."""
    hitung_laba_per_lini(conn, skenario="POKOK")
    hitung_laba_per_lini(conn, skenario="PASAR")
    return uji_konsistensi_laba(conn)
