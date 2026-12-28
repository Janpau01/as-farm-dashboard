"""
report.py — Ekspor laporan Excel dan PDF untuk A&S Farm Dashboard.
Fungsi di modul ini tidak boleh memanggil Streamlit.
"""

from __future__ import annotations

import io
import logging
import sqlite3
from pathlib import Path
from typing import Any, Optional, Set, Union

import pandas as pd

# ReportLab imports
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
)
from reportlab.lib.enums import TA_CENTER, TA_LEFT

from app.core.db import borrow_connection, list_tables, read_sql_df, rollback_conn

logger = logging.getLogger(__name__)
from app.core.formatting import (
    format_persen,
    format_rupiah,
    format_tanggal,
    label_jenis_anomali,
    label_tingkat,
)

# ── konstanta ────────────────────────────────────────────────────────────────

LINI_LIST = ["AYAM", "TELUR", "PAKAN", "VITAMIN"]
_WARNA_LINI = {
    "AYAM": "F97316",
    "TELUR": "EAB308",
    "PAKAN": "22C55E",
    "VITAMIN": "3B82F6",
}


# ── helper database ───────────────────────────────────────────────────────────

def _query(db_or_conn: Union[sqlite3.Connection, Path, str], sql: str, params: tuple = ()) -> pd.DataFrame:
    """Eksekusi query SQL dan kembalikan DataFrame (kompatibel SQLite & PostgreSQL)."""
    return read_sql_df(sql, db_or_conn, params=params if params else None)


def _safe_query(
    conn: Any,
    tables: Set[str],
    required_table: str,
    sql: str,
    params: tuple = (),
) -> pd.DataFrame:
    """Jalankan SELECT aman pada koneksi aktif dengan cek tabel & rollback saat error."""
    if required_table not in tables:
        return pd.DataFrame()
    try:
        return read_sql_df(sql, conn, params=params if params else None)
    except Exception as exc:
        rollback_conn(conn)
        logger.warning("Gagal membaca tabel %s pada laporan: %s", required_table, exc)
        return pd.DataFrame()


# ── ekspor Excel ──────────────────────────────────────────────────────────────

def buat_laporan_excel(db_path: Union[sqlite3.Connection, Path, str]) -> bytes:
    """
    Buat laporan Excel multi-sheet.

    Sheet yang dihasilkan:
    - Ringkasan   : KPI utama
    - Anomali     : semua anomali (A, B, C)
    - Laba_Lini   : laba per lini per periode (skenario POKOK)
    - Selisih_Stok: detail selisih stok per item
    - Transfer    : pencocokan transfer antar lini

    Returns
    -------
    bytes
        Konten berkas .xlsx.
    """
    output = io.BytesIO()

    with borrow_connection(db_path) as conn:
        tables = list_tables(conn)
        df_laba = _safe_query(
            conn, tables, "hasil_laba",
            "SELECT * FROM hasil_laba WHERE skenario='POKOK' ORDER BY periode, lini",
        )
        df_anomali = _safe_query(
            conn, tables, "hasil_anomali",
            "SELECT jenis, COUNT(*) as jumlah FROM hasil_anomali GROUP BY jenis",
        )
        df_all_anomali = _safe_query(
            conn, tables, "hasil_anomali",
            "SELECT * FROM hasil_anomali ORDER BY jenis, tingkat DESC",
        )
        df_stok = _safe_query(
            conn, tables, "hasil_anomali",
            "SELECT * FROM hasil_anomali WHERE jenis='SELISIH_STOK' ORDER BY tingkat DESC, nilai_selisih_rp DESC",
        )
        df_transfer = _safe_query(
            conn, tables, "fact_transfer",
            "SELECT * FROM fact_transfer ORDER BY tanggal, _row",
        )

    with pd.ExcelWriter(output, engine="openpyxl") as writer:  # type: ignore[attr-defined]
        # --- Sheet Ringkasan ---
        ringkasan_rows = []
        if not df_laba.empty:
            total_pendapatan = float(df_laba["pendapatan_eksternal"].fillna(0).sum()) if "pendapatan_eksternal" in df_laba.columns else 0.0
            col_laba = "laba_rekonsiliasi" if "laba_rekonsiliasi" in df_laba.columns else "laba_bersih"
            total_laba = float(df_laba[col_laba].fillna(0).sum()) if col_laba in df_laba.columns else 0.0
            margin = (total_laba / total_pendapatan * 100) if total_pendapatan else 0.0
            ringkasan_rows = [
                {"Metrik": "Total Penjualan ke Pembeli Luar", "Nilai": format_rupiah(total_pendapatan)},
                {"Metrik": "Total Keuntungan Bersih (Hitungan Sistem)", "Nilai": format_rupiah(total_laba)},
                {"Metrik": "Margin Keuntungan (%)", "Nilai": format_persen(margin)},
            ]

        if not df_anomali.empty:
            for _, row in df_anomali.iterrows():
                ringkasan_rows.append({
                    "Metrik": f"Catatan {label_jenis_anomali(str(row['jenis']))}",
                    "Nilai": str(int(row["jumlah"])),
                })

        pd.DataFrame(ringkasan_rows).to_excel(writer, sheet_name="Ringkasan", index=False)

        # --- Sheet Anomali ---
        if not df_all_anomali.empty:
            df_all_anomali = df_all_anomali.copy()
            if "jenis" in df_all_anomali.columns:
                df_all_anomali["jenis"] = df_all_anomali["jenis"].apply(lambda x: label_jenis_anomali(str(x)))
            if "tingkat" in df_all_anomali.columns:
                df_all_anomali["tingkat"] = df_all_anomali["tingkat"].apply(lambda x: label_tingkat(str(x)))
        df_all_anomali.to_excel(writer, sheet_name="Anomali", index=False)

        # --- Sheet Laba_Lini ---
        df_laba.to_excel(writer, sheet_name="Laba_Lini", index=False)

        # --- Sheet Selisih_Stok ---
        if not df_stok.empty and "tingkat" in df_stok.columns:
            df_stok = df_stok.copy()
            df_stok["tingkat"] = df_stok["tingkat"].apply(lambda x: label_tingkat(str(x)))
        df_stok.to_excel(writer, sheet_name="Selisih_Stok", index=False)

        # --- Sheet Transfer ---
        df_transfer.to_excel(writer, sheet_name="Transfer", index=False)

        # Apply basic styling via openpyxl
        try:
            from openpyxl.styles import Font, PatternFill, Alignment
            wb = writer.book
            for ws in wb.worksheets:
                # Bold header
                for cell in ws[1]:
                    cell.font = Font(bold=True)
                    cell.alignment = Alignment(horizontal="center")
                    cell.fill = PatternFill("solid", fgColor="DBEAFE")
                # Auto-width columns
                for col in ws.columns:
                    max_len = max((len(str(c.value or "")) for c in col), default=8)
                    ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 50)
        except Exception:
            pass  # styling gagal tidak fatal

    return output.getvalue()


# ── ekspor PDF ────────────────────────────────────────────────────────────────

def buat_laporan_pdf(db_path: Union[sqlite3.Connection, Path, str]) -> bytes:
    """
    Buat laporan PDF 1-2 halaman berisi KPI, tabel laba per lini, dan 10 anomali teratas.

    Returns
    -------
    bytes
        Konten berkas .pdf.
    """
    output = io.BytesIO()
    doc = SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=2 * cm,
        leftMargin=2 * cm,
        topMargin=2 * cm,
        bottomMargin=2 * cm,
    )

    styles = getSampleStyleSheet()
    style_judul = ParagraphStyle(
        "Judul",
        parent=styles["Heading1"],
        fontSize=16,
        alignment=TA_CENTER,
        spaceAfter=6,
    )
    style_subjudul = ParagraphStyle(
        "SubJudul",
        parent=styles["Heading2"],
        fontSize=12,
        spaceAfter=4,
    )
    style_normal = styles["Normal"]

    story = []

    # -- Judul --
    story.append(Paragraph("Laporan Bisnis A&S Farm", style_judul))
    story.append(Paragraph("Dashboard Business Intelligence — Rekonsiliasi Stok & Laba", style_normal))
    story.append(Spacer(1, 0.4 * cm))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.grey))
    story.append(Spacer(1, 0.3 * cm))

    with borrow_connection(db_path) as conn:
        tables = list_tables(conn)
        df_laba = _safe_query(conn, tables, "hasil_laba", "SELECT * FROM hasil_laba WHERE skenario='POKOK'")
        df_anomali_cnt = _safe_query(conn, tables, "hasil_anomali", "SELECT jenis, COUNT(*) as n FROM hasil_anomali GROUP BY jenis")
        df_laba_lini = _safe_query(
            conn, tables, "hasil_laba",
            """
            SELECT lini, periode,
                   SUM(COALESCE(pendapatan_eksternal, 0)) as pendapatan_eksternal,
                   SUM(COALESCE(laba_rekonsiliasi, 0)) as laba_rekonsiliasi,
                   SUM(COALESCE(selisih_laba, 0)) as selisih_laba
            FROM hasil_laba
            WHERE skenario='POKOK'
            GROUP BY lini, periode
            ORDER BY periode, lini
            """,
        )
        df_top_anomali = _safe_query(
            conn, tables, "hasil_anomali",
            """
            SELECT jenis, id_item, keterangan, tingkat, COALESCE(nilai_selisih_rp, nilai_rp, 0) AS nilai_selisih_rp
            FROM hasil_anomali
            ORDER BY
                CASE tingkat WHEN 'TINGGI' THEN 1 WHEN 'SEDANG' THEN 2 ELSE 3 END,
                COALESCE(nilai_selisih_rp, nilai_rp, 0) DESC
            LIMIT 10
            """,
        )

    # -- KPI --
    story.append(Paragraph("Ringkasan KPI", style_subjudul))

    if not df_laba.empty:
        total_pendapatan = float(df_laba["pendapatan_eksternal"].fillna(0).sum()) if "pendapatan_eksternal" in df_laba.columns else 0.0
        col_laba = "laba_rekonsiliasi" if "laba_rekonsiliasi" in df_laba.columns else "laba_bersih"
        total_laba = float(df_laba[col_laba].fillna(0).sum()) if col_laba in df_laba.columns else 0.0
        margin = (total_laba / total_pendapatan * 100) if total_pendapatan else 0.0
    else:
        total_pendapatan = total_laba = margin = 0.0

    anomali_dict = (
        dict(zip(df_anomali_cnt["jenis"], df_anomali_cnt["n"]))
        if not df_anomali_cnt.empty
        else {}
    )

    kpi_data = [
        ["Metrik", "Nilai"],
        ["Total Penjualan ke Pembeli Luar", format_rupiah(total_pendapatan)],
        ["Total Keuntungan Bersih (Sistem)", format_rupiah(total_laba)],
        ["Margin Keuntungan", format_persen(margin)],
        ["Selisih Stok Fisik vs Catatan", str(int(anomali_dict.get("SELISIH_STOK", 0)))],
        ["Pemakaian Antar Lini Tidak Cocok", str(int(anomali_dict.get("TRANSFER_TIDAK_COCOK", 0)))],
        ["Catatan Satuan / Stok Minus", str(int(anomali_dict.get("MIXED_INVENTORY", 0)))],
    ]

    kpi_table = Table(kpi_data, colWidths=[10 * cm, 6 * cm])
    kpi_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DBEAFE")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F9FAFB")]),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
    ]))
    story.append(kpi_table)
    story.append(Spacer(1, 0.5 * cm))

    # -- Laba Per Lini --
    story.append(Paragraph("Laba Per Lini (Skenario POKOK)", style_subjudul))

    if not df_laba_lini.empty:
        laba_header = ["Lini", "Bulan", "Penjualan Luar", "Keuntungan Bersih", "Selisih Pemilik"]
        laba_data = [laba_header]
        for _, row in df_laba_lini.iterrows():
            laba_data.append([
                str(row.get("lini", "")),
                str(row.get("periode", "")),
                format_rupiah(float(row.get("pendapatan_eksternal", 0) or 0)),
                format_rupiah(float(row.get("laba_rekonsiliasi", 0) or 0)),
                format_rupiah(float(row.get("selisih_laba", 0) or 0)),
            ])

        laba_table = Table(laba_data, colWidths=[2.5 * cm, 2.5 * cm, 4 * cm, 4 * cm, 3.5 * cm])
        laba_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DBEAFE")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F9FAFB")]),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
        ]))
        story.append(laba_table)
    else:
        story.append(Paragraph("Data laba belum tersedia.", style_normal))

    story.append(Spacer(1, 0.5 * cm))

    # -- 10 Anomali Teratas --
    story.append(Paragraph("10 Anomali Teratas", style_subjudul))

    if not df_top_anomali.empty:
        anom_header = ["Jenis Catatan", "Barang", "Keterangan", "Status", "Nilai Selisih"]
        anom_data = [anom_header]
        for _, row in df_top_anomali.iterrows():
            anom_data.append([
                label_jenis_anomali(str(row.get("jenis", "")))[:26],
                str(row.get("id_item", "")),
                str(row.get("keterangan", ""))[:40],
                label_tingkat(str(row.get("tingkat", ""))),
                format_rupiah(float(row.get("nilai_selisih_rp", 0) or 0)),
            ])

        anom_table = Table(
            anom_data,
            colWidths=[3.5 * cm, 2.0 * cm, 6.2 * cm, 2.5 * cm, 2.8 * cm],
        )
        anom_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#FEE2E2")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("ALIGN", (4, 0), (4, -1), "RIGHT"),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FFF7ED")]),
            ("FONTSIZE", (0, 0), (-1, -1), 7),
        ]))
        story.append(anom_table)
    else:
        story.append(Paragraph("Tidak ada anomali terdeteksi.", style_normal))

    story.append(Spacer(1, 0.3 * cm))
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.lightgrey))
    story.append(Spacer(1, 0.2 * cm))
    from datetime import datetime
    story.append(Paragraph(
        f"Dicetak oleh A&S Farm BI Dashboard — {datetime.now().strftime('%d-%m-%Y %H:%M')}",
        ParagraphStyle("Footer", parent=style_normal, fontSize=7, textColor=colors.grey, alignment=TA_CENTER),
    ))

    doc.build(story)
    return output.getvalue()


# Alias untuk kemudahan import
ekspor_excel = buat_laporan_excel
ekspor_pdf = buat_laporan_pdf
