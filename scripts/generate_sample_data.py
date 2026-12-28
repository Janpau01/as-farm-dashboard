"""
generate_sample_data.py — Pembuat data contoh realistis A&S Farm dengan anomali terkendali.
Menghasilkan tepat 12 anomali jenis A, 12 jenis B, dan 12 jenis C (total 36 kasus).
"""

from __future__ import annotations

import os
import random
import string
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Seed & Konstanta
# ---------------------------------------------------------------------------
SEED = 42
random.seed(SEED)
np.random.seed(SEED)
rng = np.random.default_rng(SEED)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = PROJECT_ROOT / "data" / "sample"
OUT_DIR.mkdir(parents=True, exist_ok=True)

EXCEL_PATH = OUT_DIR / "data_contoh_as_farm.xlsx"
GT_PATH = OUT_DIR / "ground_truth_anomali.csv"

# 10 Items across 4 business lines
ITEMS = [
    # id_item, nama_item, lini, kategori, satuan_dasar
    ("AYM001", "Ayam Broiler",       "AYAM",    "TERNAK",    "ekor"),
    ("AYM002", "Ayam Petelur",       "AYAM",    "TERNAK",    "ekor"),
    ("AYM003", "DOC Broiler",        "AYAM",    "BIBIT",     "ekor"),
    ("TEL001", "Telur Ayam",         "TELUR",   "PRODUKSI",  "butir"),
    ("TEL002", "Telur Omega",        "TELUR",   "PRODUKSI",  "butir"),
    ("TEL003", "Telur Fertil",       "TELUR",   "PRODUKSI",  "butir"),
    ("PAK001", "Pakan Ayam Broiler", "PAKAN",   "SAPRONAK",  "kg"),
    ("PAK002", "Pakan Layer",        "PAKAN",   "SAPRONAK",  "kg"),
    ("VIT001", "Vitamin Broiler",    "VITAMIN", "SAPRONAK",  "liter"),
    ("VIT002", "Suplemen Layer",     "VITAMIN", "SAPRONAK",  "botol"),
]

ITEM_MAP = {r[0]: r for r in ITEMS}

BASE_PRICE = {
    "AYM001": 35_000,
    "AYM002": 55_000,
    "AYM003": 8_000,
    "TEL001": 1_500,
    "TEL002": 2_500,
    "TEL003": 2_000,
    "PAK001": 9_500,
    "PAK002": 10_000,
    "VIT001": 85_000,
    "VIT002": 45_000,
}

LINI_LIST = ["AYAM", "TELUR", "PAKAN", "VITAMIN"]

# Helper functions
def ref_code(prefix: str = "REF") -> str:
    return f"{prefix}-{''.join(random.choices(string.digits, k=6))}"

def jitter(base: float, pct: float = 0.10) -> float:
    return base * (1 + rng.uniform(-pct, pct))


# ---------------------------------------------------------------------------
# Sheet Builders (Clean)
# ---------------------------------------------------------------------------
def build_master_item() -> pd.DataFrame:
    rows = []
    for item_id, nama, lini, kat, sat in ITEMS:
        rows.append({
            "id_item": item_id,
            "nama_item": nama,
            "lini": lini,
            "kategori": kat,
            "satuan_dasar": sat,
        })
    return pd.DataFrame(rows)


def build_konversi_satuan() -> pd.DataFrame:
    rows = [
        ("PAK001", "karung", 50),
        ("PAK002", "karung", 50),
        ("PAK001", "ton",    1000),
        ("TEL001", "tray",   30),
        ("TEL002", "tray",   30),
        ("TEL001", "krat",   240),
        ("TEL001", "pak",    10),
        ("VIT002", "botol",  1),
        ("VIT001", "liter",  1),
        ("AYM001", "karton", 50),
    ]
    return pd.DataFrame(rows, columns=["id_item", "satuan", "faktor_ke_dasar"])


def build_transaksi_stok_clean() -> tuple[pd.DataFrame, dict]:
    rows = []
    balance = {item[0]: 0.0 for item in ITEMS}

    months = [(2024, 1), (2024, 2), (2024, 3)]

    for yr, mo in months:
        # 1. Pembelian PAKAN & VITAMIN
        for item_id in ["PAK001", "PAK002"]:
            d = date(yr, mo, 2)
            qty = round(jitter(3000), 0)
            val = qty * BASE_PRICE[item_id] * 0.85
            rows.append({
                "tanggal": d, "id_item": item_id, "jenis_transaksi": "BELI",
                "qty": qty, "satuan": "kg", "nilai": round(val, 0),
                "lini_tujuan": "", "no_ref": ref_code("BL"), "keterangan": "Pembelian pakan rutin",
            })
            balance[item_id] += qty

        for item_id in ["VIT001", "VIT002"]:
            d = date(yr, mo, 3)
            qty = round(jitter(150), 0)
            sat = ITEM_MAP[item_id][4]
            val = qty * BASE_PRICE[item_id] * 0.80
            rows.append({
                "tanggal": d, "id_item": item_id, "jenis_transaksi": "BELI",
                "qty": qty, "satuan": sat, "nilai": round(val, 0),
                "lini_tujuan": "", "no_ref": ref_code("BL"), "keterangan": "Pembelian vitamin",
            })
            balance[item_id] += qty

        # 2. Produksi AYAM & TELUR
        d = date(yr, mo, 5)
        qty_doc = round(jitter(2000), 0)
        rows.append({
            "tanggal": d, "id_item": "AYM003", "jenis_transaksi": "BELI",
            "qty": qty_doc, "satuan": "ekor", "nilai": round(qty_doc * BASE_PRICE["AYM003"], 0),
            "lini_tujuan": "", "no_ref": ref_code("DOC"), "keterangan": "Masuk DOC",
        })
        balance["AYM003"] += qty_doc

        for day in [10, 20]:
            d = date(yr, mo, day)
            for item_id, b_qty in [("TEL001", 5000), ("TEL002", 2000), ("TEL003", 800)]:
                q = round(jitter(b_qty), 0)
                rows.append({
                    "tanggal": d, "id_item": item_id, "jenis_transaksi": "PRODUKSI",
                    "qty": q, "satuan": "butir", "nilai": 0,
                    "lini_tujuan": "", "no_ref": ref_code("PRD"), "keterangan": "Produksi harian kandang",
                })
                balance[item_id] += q

        # 3. Penjualan
        for day in [12, 22]:
            d = date(yr, mo, day)
            for item_id, b_qty, sat in [
                ("AYM001", 300, "ekor"), ("TEL001", 4000, "butir"),
                ("PAK001", 500, "kg"),   ("VIT001", 20, "liter"),
            ]:
                q = round(jitter(b_qty), 0)
                q = min(q, max(balance[item_id] * 0.6, 0))
                rows.append({
                    "tanggal": d, "id_item": item_id, "jenis_transaksi": "JUAL",
                    "qty": q, "satuan": sat, "nilai": round(q * BASE_PRICE[item_id], 0),
                    "lini_tujuan": "", "no_ref": ref_code("JL"), "keterangan": "Penjualan pelanggan",
                })
                balance[item_id] -= q

        # 4. Susut wajar
        d = date(yr, mo, 28)
        for item_id, reason, sat in [
            ("AYM001", "mati", "ekor"),
            ("TEL001", "pecah", "butir"),
        ]:
            sqty = 15 if sat == "ekor" else 40
            rows.append({
                "tanggal": d, "id_item": item_id, "jenis_transaksi": "SUSUT",
                "qty": sqty, "satuan": sat, "nilai": 0,
                "lini_tujuan": "", "no_ref": ref_code("SST"), "keterangan": reason,
            })
            balance[item_id] -= sqty

    df = pd.DataFrame(rows)
    df.sort_values("tanggal", inplace=True)
    df.reset_index(drop=True, inplace=True)
    return df, balance


def build_transfer_clean() -> pd.DataFrame:
    rows = []
    months = [(2024, 1), (2024, 2), (2024, 3)]
    for yr, mo in months:
        for day in [8, 18, 25]:
            d = date(yr, mo, day)
            flows = [
                ("PAK001", "PAKAN",   "AYAM",  400, "kg"),
                ("PAK002", "PAKAN",   "TELUR", 350, "kg"),
                ("VIT001", "VITAMIN", "AYAM",  15,  "liter"),
                ("VIT002", "VITAMIN", "TELUR", 10,  "botol"),
            ]
            for item_id, asal, tujuan, b_qty, sat in flows:
                q = round(jitter(b_qty), 0)
                ref = ref_code("TRF")
                val = round(BASE_PRICE[item_id] * q, 0)
                rows.append({
                    "tanggal": d, "id_item": item_id, "qty": q, "satuan": sat,
                    "lini_asal": asal, "lini_tujuan": tujuan, "sisi": "KELUAR",
                    "no_ref": ref, "nilai": val,
                })
                rows.append({
                    "tanggal": d, "id_item": item_id, "qty": q, "satuan": sat,
                    "lini_asal": asal, "lini_tujuan": tujuan, "sisi": "MASUK",
                    "no_ref": ref, "nilai": val,
                })
    df = pd.DataFrame(rows)
    df.sort_values(["tanggal", "no_ref"], inplace=True)
    df.reset_index(drop=True, inplace=True)
    return df


def build_penjualan() -> pd.DataFrame:
    rows = []
    months = [(2024, 1), (2024, 2), (2024, 3)]
    for yr, mo in months:
        for day in [12, 22]:
            d = date(yr, mo, day)
            for item_id, qty, sat in [
                ("AYM001", 300, "ekor"), ("TEL001", 4000, "butir"),
                ("PAK001", 500, "kg"),   ("VIT001", 20, "liter"),
            ]:
                q = round(jitter(qty), 0)
                price = BASE_PRICE[item_id]
                rows.append({
                    "tanggal": d, "id_item": item_id, "qty": q, "satuan": sat,
                    "harga_satuan": price, "pembeli_tipe": "LUAR",
                })
    return pd.DataFrame(rows)


def build_biaya() -> pd.DataFrame:
    rows = []
    months = [(2024, 1), (2024, 2), (2024, 3)]
    biaya_spec = [
        ("Upah Tenaga Kerja", 15_000_000, "BERSAMA"),
        ("Listrik Kandang",   4_500_000,  "BERSAMA"),
        ("BBM Operasional",   2_000_000,  "BERSAMA"),
        ("Pemeliharaan",      1_500_000,  "BERSAMA"),
        ("Vaksin Broiler",    3_000_000,  "AYAM"),
        ("Karton Telur",      1_200_000,  "TELUR"),
    ]
    for yr, mo in months:
        d = date(yr, mo, 28)
        for nama_b, val, lini_p in biaya_spec:
            rows.append({
                "tanggal": d, "jenis_biaya": nama_b,
                "nilai": val, "lini_penanggung": lini_p,
            })
    return pd.DataFrame(rows)


def build_stock_opname_clean(balance: dict) -> pd.DataFrame:
    rows = []
    months = [(2024, 1, 31), (2024, 2, 28), (2024, 3, 31)]
    for yr, mo, dy in months:
        d = date(yr, mo, dy)
        for item_id, nama, lini, kat, sat in ITEMS:
            stk = max(balance.get(item_id, 100.0), 50.0)
            rows.append({
                "tanggal": d, "id_item": item_id,
                "qty_fisik": round(stk, 0), "satuan": sat,
            })
    return pd.DataFrame(rows)


def build_alokasi_biaya() -> pd.DataFrame:
    rows = [
        ("Upah Tenaga Kerja", "MANUAL", 40, 30, 20, 10),
        ("Listrik Kandang",   "SAMA_RATA", 25, 25, 25, 25),
        ("BBM Operasional",   "PENDAPATAN", 0, 0, 0, 0),
        ("Pemeliharaan",      "SAMA_RATA", 25, 25, 25, 25),
    ]
    return pd.DataFrame(rows, columns=[
        "jenis_biaya", "kunci", "bobot_ayam", "bobot_telur", "bobot_pakan", "bobot_vitamin"
    ])


def build_parameter() -> pd.DataFrame:
    rows = [
        ("toleransi_stok_persen", "2", "Toleransi stok dalam persen"),
        ("toleransi_stok_abs_default", "0", "Toleransi stok absolut default"),
        ("toleransi_tanggal_transfer_hari", "1", "Toleransi beda tanggal transfer"),
        ("toleransi_qty_transfer_persen", "0", "Toleransi beda qty transfer"),
        ("skenario_harga_transfer", "POKOK", "Skenario harga transfer POKOK/PASAR"),
        ("hitung_kerugian_selisih_stok", "ya", "Hitung selisih stok ke HPP"),
    ]
    return pd.DataFrame(rows, columns=["parameter", "nilai", "keterangan"])


def build_laba_dilaporkan() -> pd.DataFrame:
    rows = [
        ("2024-01", "AYAM", 8_500_000),
        ("2024-01", "TELUR", 14_000_000),
        ("2024-01", "PAKAN", 3_200_000),
        ("2024-01", "VITAMIN", 1_100_000),
        ("2024-02", "AYAM", 9_000_000),
        ("2024-02", "TELUR", 13_500_000),
        ("2024-02", "PAKAN", 3_400_000),
        ("2024-02", "VITAMIN", 1_200_000),
        ("2024-03", "AYAM", 9_800_000),
        ("2024-03", "TELUR", 15_200_000),
        ("2024-03", "PAKAN", 3_600_000),
        ("2024-03", "VITAMIN", 1_300_000),
    ]
    return pd.DataFrame(rows, columns=["periode", "lini", "laba"])


# ---------------------------------------------------------------------------
# ANOMALY INJECTION: EXACTLY 12 per TYPE (Total 36)
# ---------------------------------------------------------------------------

def inject_anomalies(
    df_trx: pd.DataFrame,
    df_opname: pd.DataFrame,
    df_transfer: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, list[dict]]:
    gt_list: list[dict] = []

    # ── TYPE A: SELISIH_STOK (Tepat 12 kasus) ──
    # Sisipkan 12 perubahan opname di stock_opname sehingga fisik != teoretis > ambang
    target_items_a = [
        "AYM001", "AYM002", "TEL001", "TEL002",
        "PAK001", "PAK002", "VIT001", "VIT002",
        "AYM001", "TEL001", "PAK001", "VIT001",
    ]
    # Ambil index stock_opname untuk bulan Februari dan Maret
    op_indices = df_opname.index[df_opname["tanggal"] >= date(2024, 2, 1)].tolist()

    for i in range(12):
        item_id = target_items_a[i]
        # Cari baris opname untuk item_id di bulan 2 atau 3
        cands = [idx for idx in op_indices if df_opname.at[idx, "id_item"] == item_id]
        if not cands:
            cands = df_opname[df_opname["id_item"] == item_id].index.tolist()
        tgt_idx = cands[i % len(cands)]

        orig_qty = df_opname.at[tgt_idx, "qty_fisik"]
        # Ubah qty fisik sebesar 15% s/d 30% sehingga melewati toleransi 2%
        factor = 1.25 if i % 2 == 0 else 0.75
        bumped = round(orig_qty * factor, 0)
        df_opname.at[tgt_idx, "qty_fisik"] = bumped

        gt_list.append({
            "jenis": "A",
            "tipe_anomali": "SELISIH_STOK",
            "sheet": "stock_opname",
            "_row": int(tgt_idx) + 2,
            "id_item": item_id,
            "keterangan": f"Selisih stok fisik ({bumped}) vs teoretis ({orig_qty}) melebihi toleransi",
        })

    # ── TYPE B: TRANSFER_TIDAK_COCOK (Tepat 12 kasus) ──
    # 6 kasus KELUAR tanpa pasangan MASUK
    pairs_unmatched = [
        ("PAK001", "PAKAN", "AYAM", 150, "kg"),
        ("PAK002", "PAKAN", "TELUR", 200, "kg"),
        ("VIT001", "VITAMIN", "AYAM", 12, "liter"),
        ("VIT002", "VITAMIN", "TELUR", 8, "botol"),
        ("PAK001", "PAKAN", "TELUR", 180, "kg"),
        ("VIT002", "VITAMIN", "AYAM", 15, "botol"),
    ]
    new_trf_rows = []
    for i, (item_id, asal, tujuan, q, sat) in enumerate(pairs_unmatched):
        d = date(2024, (i % 3) + 1, 14)
        ref = ref_code("TRFB1")
        row = {
            "tanggal": d, "id_item": item_id, "qty": q, "satuan": sat,
            "lini_asal": asal, "lini_tujuan": tujuan, "sisi": "KELUAR",
            "no_ref": ref, "nilai": q * BASE_PRICE[item_id],
        }
        new_trf_rows.append(row)
        idx = len(df_transfer) + len(new_trf_rows) - 1
        gt_list.append({
            "jenis": "B",
            "tipe_anomali": "TRANSFER_TIDAK_COCOK",
            "sheet": "transfer_antar_lini",
            "_row": idx + 2,
            "id_item": item_id,
            "keterangan": f"[B1] KELUAR qty={q} tanpa pasangan MASUK (ref={ref})",
        })

    # 6 kasus KELUAR dan MASUK dengan QTY BEDA
    pairs_mismatch = [
        ("PAK001", "PAKAN", "AYAM", 220, "kg", 180),
        ("PAK002", "PAKAN", "TELUR", 250, "kg", 200),
        ("VIT001", "VITAMIN", "TELUR", 15, "liter", 10),
        ("VIT002", "VITAMIN", "AYAM", 20, "botol", 14),
        ("PAK002", "PAKAN", "AYAM", 300, "kg", 240),
        ("VIT001", "VITAMIN", "TELUR", 18, "liter", 12),
    ]
    for i, (item_id, asal, tujuan, q_k, sat, q_m) in enumerate(pairs_mismatch):
        d = date(2024, (i % 3) + 1, 16)
        ref = ref_code("TRFB2")
        row_k = {
            "tanggal": d, "id_item": item_id, "qty": q_k, "satuan": sat,
            "lini_asal": asal, "lini_tujuan": tujuan, "sisi": "KELUAR",
            "no_ref": ref, "nilai": q_k * BASE_PRICE[item_id],
        }
        row_m = {
            "tanggal": d, "id_item": item_id, "qty": q_m, "satuan": sat,
            "lini_asal": asal, "lini_tujuan": tujuan, "sisi": "MASUK",
            "no_ref": ref, "nilai": q_m * BASE_PRICE[item_id],
        }
        new_trf_rows.extend([row_k, row_m])
        idx_k = len(df_transfer) + len(new_trf_rows) - 2
        gt_list.append({
            "jenis": "B",
            "tipe_anomali": "TRANSFER_TIDAK_COCOK",
            "sheet": "transfer_antar_lini",
            "_row": idx_k + 2,
            "id_item": item_id,
            "keterangan": f"[B2] Transfer KELUAR={q_k} vs MASUK={q_m} qty beda (ref={ref})",
        })

    df_transfer = pd.concat([df_transfer, pd.DataFrame(new_trf_rows)], ignore_index=True)

    # ── TYPE C: MIXED_INVENTORY (Tepat 12 kasus) ──
    # 4 kasus: lini_tujuan salah / lini berbeda
    new_trx_rows = []
    wrong_lini = [
        ("PAK001", "AYAM", 150),
        ("VIT002", "TELUR", 20),
        ("TEL001", "AYAM", 500),
        ("AYM001", "PAKAN", 80),
    ]
    for item_id, w_lini, q in wrong_lini:
        d = date(2024, 2, 11)
        row = {
            "tanggal": d, "id_item": item_id, "jenis_transaksi": "BELI",
            "qty": q, "satuan": ITEM_MAP[item_id][4], "nilai": q * BASE_PRICE[item_id],
            "lini_tujuan": w_lini, "no_ref": ref_code("CLINI"),
            "keterangan": f"[ANOMALY-C] Item {item_id} dicatat di lini {w_lini}",
        }
        new_trx_rows.append(row)
        idx = len(df_trx) + len(new_trx_rows) - 1
        gt_list.append({
            "jenis": "C",
            "tipe_anomali": "MIXED_INVENTORY",
            "sheet": "transaksi_stok",
            "_row": idx + 2,
            "id_item": item_id,
            "keterangan": f"Item {item_id} dicatat di lini {w_lini}",
        })

    # 4 kasus: running balance negatif (overselling ekstrem)
    neg_cases = [
        ("AYM003", 99999),
        ("TEL003", 99999),
        ("VIT001", 99999),
        ("PAK002", 99999),
    ]
    for item_id, q in neg_cases:
        d = date(2024, 3, 24)
        row = {
            "tanggal": d, "id_item": item_id, "jenis_transaksi": "JUAL",
            "qty": q, "satuan": ITEM_MAP[item_id][4], "nilai": q * BASE_PRICE[item_id],
            "lini_tujuan": "", "no_ref": ref_code("CNEG"),
            "keterangan": "[ANOMALY-C] Penjualan melebihi stok -> saldo negatif",
        }
        new_trx_rows.append(row)
        idx = len(df_trx) + len(new_trx_rows) - 1
        gt_list.append({
            "jenis": "C",
            "tipe_anomali": "MIXED_INVENTORY",
            "sheet": "transaksi_stok",
            "_row": idx + 2,
            "id_item": item_id,
            "keterangan": f"JUAL {q} melebihi stok -> saldo berjalan negatif",
        })

    # 4 kasus: kategori berbeda
    dup_kat = [
        ("AYM001", "PRODUKSI", 100),
        ("TEL002", "SAPRONAK", 50),
        ("PAK001", "TERNAK", 200),
        ("VIT002", "PRODUKSI", 30),
    ]
    for item_id, f_kat, q in dup_kat:
        d = date(2024, 1, 17)
        row = {
            "tanggal": d, "id_item": item_id, "jenis_transaksi": "BELI",
            "qty": q, "satuan": ITEM_MAP[item_id][4], "nilai": q * BASE_PRICE[item_id],
            "lini_tujuan": "", "no_ref": ref_code("CCAT"),
            "keterangan": f"[ANOMALY-C] Kategori berbeda: dicatat sebagai {f_kat}",
        }
        new_trx_rows.append(row)
        idx = len(df_trx) + len(new_trx_rows) - 1
        gt_list.append({
            "jenis": "C",
            "tipe_anomali": "MIXED_INVENTORY",
            "sheet": "transaksi_stok",
            "_row": idx + 2,
            "id_item": item_id,
            "keterangan": f"Kategori berbeda: {f_kat}",
        })

    df_trx = pd.concat([df_trx, pd.DataFrame(new_trx_rows)], ignore_index=True)

    return df_trx, df_opname, df_transfer, gt_list


def main():
    print("=" * 60)
    print("A&S Farm BI Dashboard - Sample Data Generator")
    print("=" * 60)

    print("\n[1/5] Building clean sheets...")
    df_master = build_master_item()
    df_konversi = build_konversi_satuan()
    df_penjualan = build_penjualan()
    df_biaya = build_biaya()
    df_alokasi = build_alokasi_biaya()
    df_param = build_parameter()
    df_laba = build_laba_dilaporkan()

    df_trx, balance = build_transaksi_stok_clean()
    df_transfer = build_transfer_clean()
    df_opname = build_stock_opname_clean(balance)

    print("[2/5] Injecting controlled anomalies (exactly 12 A, 12 B, 12 C)...")
    df_trx, df_opname, df_transfer, gt_list = inject_anomalies(df_trx, df_opname, df_transfer)

    print("[3/5] Saving ground truth CSV...")
    df_gt = pd.DataFrame(gt_list)
    df_gt.to_csv(GT_PATH, index=False, encoding="utf-8")
    print(f"  Ground truth saved -> {GT_PATH}")

    print("[4/5] Writing multi-sheet Excel file...")
    sheets = {
        "master_item": df_master,
        "konversi_satuan": df_konversi,
        "transaksi_stok": df_trx,
        "transfer_antar_lini": df_transfer,
        "penjualan": df_penjualan,
        "biaya": df_biaya,
        "stock_opname": df_opname,
        "alokasi_biaya": df_alokasi,
        "parameter": df_param,
        "laba_dilaporkan": df_laba,
    }

    with pd.ExcelWriter(EXCEL_PATH, engine="openpyxl") as writer:
        for name, df_sheet in sheets.items():
            df_sheet.to_excel(writer, sheet_name=name, index=False)
    print(f"  Excel file saved   -> {EXCEL_PATH}")

    print("\n[5/5] Summary of Anomalies:")
    print("-" * 40)
    for j, count in df_gt["jenis"].value_counts().sort_index().items():
        tipe = df_gt[df_gt["jenis"] == j]["tipe_anomali"].iloc[0]
        print(f"  Jenis {j} ({tipe:<22}): {count} kasus")
    print(f"  TOTAL                          : {len(df_gt)} kasus")
    print("=" * 60)


if __name__ == "__main__":
    main()
