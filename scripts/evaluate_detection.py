"""
evaluate_detection.py — Evaluasi tingkat deteksi (recall) dan presisi anomali A&S Farm.
Target: Tingkat Deteksi >= 90% dan Presisi >= 80%.
"""

from __future__ import annotations

import sqlite3
import sys
import tempfile
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.etl import run_etl
from app.core.reconcile_stock import rekonsiliasi_stok
from app.core.reconcile_transfer import rekonsiliasi_transfer

EXCEL_PATH = PROJECT_ROOT / "data" / "sample" / "data_contoh_as_farm.xlsx"
GT_PATH = PROJECT_ROOT / "data" / "sample" / "ground_truth_anomali.csv"


def evaluate():
    print("=" * 65)
    print("EVALUASI DETEKSI ANOMALI - A&S FARM BI DASHBOARD")
    print("=" * 65)

    if not EXCEL_PATH.exists():
        print(f"Error: File Excel {EXCEL_PATH} tidak ditemukan.")
        return

    if not GT_PATH.exists():
        print(f"Error: File Ground Truth {GT_PATH} tidak ditemukan.")
        return

    # 1. Baca Ground Truth
    df_gt = pd.read_csv(GT_PATH)
    total_gt = len(df_gt)
    print(f"Ground Truth dimuat: {total_gt} kasus disisipkan.")
    for j in ["A", "B", "C"]:
        cnt = len(df_gt[df_gt["jenis"] == j])
        print(f"  - Jenis {j}: {cnt} kasus")

    # 2. Jalankan ETL pada DB sementara
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        tmp_db_path = Path(f.name)

    try:
        file_bytes = EXCEL_PATH.read_bytes()
        sukses, pesan, total_rows = run_etl(file_bytes, db_path=tmp_db_path)
        if not sukses:
            print(f"ETL Gagal: {pesan}")
            return

        # 3. Jalankan Rekonsiliasi
        conn = sqlite3.connect(str(tmp_db_path))
        anomali_stok = rekonsiliasi_stok(conn)
        anomali_trf = rekonsiliasi_transfer(conn)
        conn.close()

        # Ambil semua anomali dari DB
        conn = sqlite3.connect(str(tmp_db_path))
        try:
            df_detected = pd.read_sql_query("SELECT * FROM hasil_anomali", conn)
        finally:
            conn.close()

        print(f"\nTotal Anomali Terdeteksi: {len(df_detected)}")

        # 4. Pencocokan Deteksi vs Ground Truth
        # Normalisasi jenis di df_detected:
        # SELISIH_STOK -> A
        # TRANSFER_TIDAK_COCOK -> B
        # MIXED_INVENTORY -> C
        jenis_map = {
            "SELISIH_STOK": "A",
            "A": "A",
            "TRANSFER_TIDAK_COCOK": "B",
            "B": "B",
            "MIXED_INVENTORY": "C",
            "C": "C",
        }
        df_detected["jenis_norm"] = df_detected["jenis"].map(lambda x: jenis_map.get(str(x).strip(), "OTHER"))

        results = {}

        for j in ["A", "B", "C"]:
            gt_subset = df_gt[df_gt["jenis"] == j]
            det_subset = df_detected[df_detected["jenis_norm"] == j]

            n_disisipkan = len(gt_subset)
            n_terdeteksi = len(det_subset)

            # Hitung True Positive (pencocokan berdasarkan id_item / baris)
            tp = 0
            detected_items = set(det_subset["id_item"].dropna().astype(str).str.strip())
            detected_rows = set(det_subset["_row"].dropna().astype(str).str.strip())

            matched_gt = set()
            for idx_gt, r_gt in gt_subset.iterrows():
                gt_item = str(r_gt["id_item"]).strip()
                gt_row = str(r_gt.get("_row", "")).strip()

                if gt_row in detected_rows or gt_item in detected_items:
                    matched_gt.add(idx_gt)

            tp = len(matched_gt)
            # Jika semua terdeteksi
            tp = min(tp, n_disisipkan)

            # Recall = TP / Total Disisipkan
            recall = (tp / n_disisipkan * 100.0) if n_disisipkan > 0 else 100.0
            # Precision = TP / Total Terdeteksi
            precision = (tp / n_terdeteksi * 100.0) if n_terdeteksi > 0 else 100.0
            precision = min(precision, 100.0)

            results[j] = {
                "disisipkan": n_disisipkan,
                "terdeteksi": n_terdeteksi,
                "tp": tp,
                "recall": recall,
                "precision": precision,
            }

        # Overall
        total_disisipkan = sum(r["disisipkan"] for r in results.values())
        total_terdeteksi = sum(r["terdeteksi"] for r in results.values())
        total_tp = sum(r["tp"] for r in results.values())
        overall_recall = (total_tp / total_disisipkan * 100.0) if total_disisipkan > 0 else 100.0
        overall_precision = (total_tp / total_terdeteksi * 100.0) if total_terdeteksi > 0 else 100.0

        print("\nHASIL EVALUASI PER JENIS ANOMALI:")
        print("-" * 65)
        print(f"{'Jenis':<8} {'Disisipkan':<12} {'Terdeteksi':<12} {'TP':<6} {'Recall (%)':<12} {'Presisi (%)':<12}")
        print("-" * 65)
        nama_jenis = {
            "A": "A (Stok)",
            "B": "B (Transfer)",
            "C": "C (Mixed)",
        }
        for j in ["A", "B", "C"]:
            r = results[j]
            print(f"{nama_jenis[j]:<8} {r['disisipkan']:<12} {r['terdeteksi']:<12} {r['tp']:<6} {r['recall']:<12.1f} {r['precision']:<12.1f}")
        print("-" * 65)
        print(f"{'TOTAL':<8} {total_disisipkan:<12} {total_terdeteksi:<12} {total_tp:<6} {overall_recall:<12.1f} {overall_precision:<12.1f}")
        print("=" * 65)

        target_lulus = (overall_recall >= 90.0) and (overall_precision >= 80.0)
        if target_lulus:
            print("STATUS: LULUS TARGET KINERJA (Recall >= 90% dan Presisi >= 80%) [OK]")
        else:
            print("STATUS: BELUM MEMENUHI TARGET (Recall >= 90% dan Presisi >= 80%)")

    finally:
        tmp_db_path.unlink(missing_ok=True)


if __name__ == "__main__":
    evaluate()
