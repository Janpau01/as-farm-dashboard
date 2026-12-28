"""
make_template_sederhana.py — Generator template Excel sederhana untuk pemilik & petugas A&S Farm.
Menggunakan 4 sheet inti (+ Panduan_Singkat & Pengaturan_Sistem) lengkap dengan
Excel Data Validation (dropdown), pembedaan warna header wajib/opsional,
freeze panes, serta 1 minggu data contoh siap pakai.
"""

from __future__ import annotations

import io
from datetime import date
from pathlib import Path
from typing import Any, List, Sequence

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

# ── Gaya & Palet Warna Lembut ─────────────────────────────────────────────────
_FILL_WAJIB = PatternFill("solid", fgColor="DBEAFE")       # Biru lembut (kolom wajib)
_FILL_OPSIONAL = PatternFill("solid", fgColor="F1F5F9")    # Abu-abu lembut (kolom opsional)
_FILL_BANNER = PatternFill("solid", fgColor="EFF6FF")      # Latar keterangan atas
_FILL_CONTOH = PatternFill("solid", fgColor="F8FAFC")      # Baris data contoh
_FILL_PANDUAN_HDR = PatternFill("solid", fgColor="0F766E") # Hijau tua header panduan

_FONT_TITLE = Font(name="Calibri", size=14, bold=True, color="0F766E")
_FONT_SUBTITLE = Font(name="Calibri", size=10, italic=True, color="475569")
_FONT_HEADER = Font(name="Calibri", size=10, bold=True, color="1E293B")
_FONT_DATA = Font(name="Calibri", size=10, color="0F172A")

_THIN = Side(style="thin", color="CBD5E1")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def _add_dropdown(
    ws: openpyxl.worksheet.worksheet.Worksheet,
    formula1: str,
    cell_range: str,
    prompt_title: str = "Pilih dari daftar",
    prompt_msg: str = "Silakan pilih nilai yang tersedia pada dropdown.",
) -> None:
    """Tambahkan Data Validation dropdown pada rentang sel."""
    dv = DataValidation(
        type="list",
        formula1=formula1,
        allow_blank=True,
        showDropDown=False,
    )
    dv.error = "Nilai tidak sesuai pilihan. Silakan pilih dari dropdown."
    dv.errorTitle = "Input Tidak Sesuai"
    dv.promptTitle = prompt_title
    dv.prompt = prompt_msg
    dv.showInputMessage = False
    dv.showErrorMessage = True
    ws.add_data_validation(dv)
    dv.add(cell_range)


def _style_table_sheet(
    ws: openpyxl.worksheet.worksheet.Worksheet,
    banner_text: str,
    headers: Sequence[str],
    optional_cols: set[str],
    rows: Sequence[Sequence[Any]],
    date_cols: set[int] = frozenset(),
    rupiah_cols: set[int] = frozenset(),
    qty_cols: set[int] = frozenset(),
    col_min_widths: dict[int, int] | None = None,
) -> None:
    """Terapkan banner, header biru/abu-abu, data contoh, format angka, dan freeze panes."""
    n_cols = len(headers)

    # Baris 1: Banner keterangan
    ws.append([banner_text])
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=n_cols)
    c_banner = ws.cell(row=1, column=1)
    c_banner.font = _FONT_SUBTITLE
    c_banner.fill = _FILL_BANNER
    c_banner.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 24

    # Baris 2: Header tabel
    ws.append(list(headers))
    ws.row_dimensions[2].height = 26
    for idx, col_name in enumerate(headers, start=1):
        cell = ws.cell(row=2, column=idx)
        cell.font = _FONT_HEADER
        cell.fill = _FILL_OPSIONAL if col_name in optional_cols else _FILL_WAJIB
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = _BORDER

    # Baris 3+: Data contoh
    for r_offset, row_vals in enumerate(rows, start=3):
        ws.append(list(row_vals))
        for c_idx in range(1, n_cols + 1):
            cell = ws.cell(row=r_offset, column=c_idx)
            cell.font = _FONT_DATA
            cell.border = _BORDER
            if r_offset % 2 == 1:
                cell.fill = _FILL_CONTOH
            if c_idx in date_cols:
                cell.number_format = "yyyy-mm-dd"
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif c_idx in rupiah_cols:
                cell.number_format = "#,##0"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            elif c_idx in qty_cols:
                cell.number_format = "#,##0.##"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")

    # Auto width
    col_min_widths = col_min_widths or {}
    for idx, col_name in enumerate(headers, start=1):
        max_len = len(str(col_name))
        for row_vals in rows:
            if idx - 1 < len(row_vals) and row_vals[idx - 1] is not None:
                max_len = max(max_len, len(str(row_vals[idx - 1])))
        width = max(max_len + 5, col_min_widths.get(idx, 14))
        ws.column_dimensions[get_column_letter(idx)].width = min(width, 42)

    ws.freeze_panes = "A3"


def _build_panduan_sheet(wb: openpyxl.Workbook) -> None:
    """Buat sheet Panduan_Singkat yang ramah pemilik & petugas kandang."""
    ws = wb.create_sheet(title="Panduan_Singkat")
    ws.sheet_properties.tabColor = "10B981"

    isi = [
        ["PANDUAN SINGKAT PENCATATAN HARIAN — PETERNAKAN A&S FARM", ""],
        ["Berkas ini dirancang sederhana agar mudah diisi setiap hari tanpa perlu menghafal kode ID rumit.", ""],
        ["", ""],
        ["LANGKAH PENGISIAN", "PENJELASAN SINGKAT"],
        ["1. Daftar_Barang", "Daftarkan semua jenis ayam, telur, pakan, dan vitamin yang ada di peternakan. Isi Satuan Besar jika biasa beli/jual per karung, tray, atau box."],
        ["2. Catat_Harian", "Catat semua keluar-masuk barang dalam 1 lembar: beli stok, panen telur/ayam, jual ke pembeli, pemakaian pakan/vitamin di kandang, maupun mati/pecah."],
        ["3. Biaya_Operasional", "Catat pengeluaran kas seperti gaji karyawan, listrik & air, sekam, kemasan, atau biaya khusus satu lini usaha."],
        ["4. Cek_Stok_Fisik", "Catat hasil hitung fisik stok berkala (Stock Opname) di Bagian A. Bagian B (Laba Versi Pemilik) boleh diisi per bulan untuk pembanding."],
        ["5. Pengaturan_Sistem", "Opsional. Sudah terisi nilai standar aman (toleransi stok 2%, bagi biaya bersama). Ubah hanya jika diperlukan."],
        ["", ""],
        ["TIPS PRAKTIS UNTUK PETUGAS", ""],
        ["• Kolom Header Biru", "Kolom wajib diisi agar sistem dapat menghitung stok dan laba secara akurat."],
        ["• Kolom Header Abu-abu", "Kolom opsional (boleh dikosongkan). Pada Catat_Harian, jika Harga_Total_Rp kosong, sistem memakai Harga Standar dari Daftar_Barang."],
        ["• Gunakan Dropdown", "Klik tanda panah di sel Aktivitas, Nama_Barang, Satuan, dan Lini_Usaha untuk mencegah salah ketik."],
        ["• Jangan Ubah Nama Sheet & Header", "Nama sheet dan baris judul kolom (baris ke-2) jangan diubah agar dashboard langsung membacanya."],
        ["• Format Tanggal", "Gunakan format tanggal YYYY-MM-DD (contoh: 2024-01-05)."],
    ]

    for row in isi:
        ws.append(row)

    ws.merge_cells("A1:B1")
    ws.merge_cells("A2:B2")
    ws.merge_cells("A11:B11")

    ws["A1"].font = _FONT_TITLE
    ws["A2"].font = _FONT_SUBTITLE
    ws["A11"].font = Font(name="Calibri", size=11, bold=True, color="0F766E")

    for col_idx in (1, 2):
        c = ws.cell(row=4, column=col_idx)
        c.font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        c.fill = _FILL_PANDUAN_HDR
        c.alignment = Alignment(horizontal="left", vertical="center")
        c.border = _BORDER

    for r_idx in list(range(5, 10)) + list(range(12, 17)):
        for col_idx in (1, 2):
            c = ws.cell(row=r_idx, column=col_idx)
            c.font = Font(name="Calibri", size=10, bold=(col_idx == 1), color="1E293B")
            c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            c.border = _BORDER
        ws.row_dimensions[r_idx].height = 28

    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 88


def buat_template_sederhana_excel(
    daftar_barang_rows: Sequence[Sequence[Any]] | None = None,
    catat_harian_rows: Sequence[Sequence[Any]] | None = None,
    biaya_rows: Sequence[Sequence[Any]] | None = None,
    opname_rows: Sequence[Sequence[Any]] | None = None,
    laba_pemilik_rows: Sequence[Sequence[Any]] | None = None,
    pengaturan_rows: Sequence[Sequence[Any]] | None = None,
    alokasi_rows: Sequence[Sequence[Any]] | None = None,
) -> bytes:
    """
    Buat template Excel sederhana (4 sheet inti + Panduan_Singkat + Pengaturan_Sistem).
    Jika parameter rows tidak diberikan, diisikan 1 minggu contoh data ilustrasi siap pakai.

    Returns
    -------
    bytes
        Konten berkas .xlsx siap diunduh atau disimpan.
    """
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    # ── Data contoh default (1 minggu siap pakai) ──
    if daftar_barang_rows is None:
        daftar_barang_rows = [
            ["AYM001", "Ayam Broiler", "AYAM", "ekor", "", "", 22000, 35000],
            ["AYM002", "DOC Broiler", "AYAM", "ekor", "box", 100, 8000, 10000],
            ["TEL001", "Telur Ayam Negeri", "TELUR", "butir", "tray", 30, 1200, 1800],
            ["TEL002", "Telur Omega", "TELUR", "butir", "tray", 30, 1800, 2500],
            ["PAK001", "Pakan Ayam Broiler", "PAKAN", "kg", "karung", 50, 8500, 10000],
            ["PAK002", "Pakan Layer Petelur", "PAKAN", "kg", "karung", 50, 9000, 10500],
            ["VIT001", "Vitamin Broiler Cair", "VITAMIN", "botol", "dus", 12, 42000, 55000],
            ["VIT002", "Suplemen Layer Sachet", "VITAMIN", "sachet", "box", 20, 12000, 16000],
        ]

    if catat_harian_rows is None:
        catat_harian_rows = [
            [date(2024, 1, 1), "Beli Stok Masuk", "DOC Broiler", 5, "box", 4000000, "Masuk bibit awal minggu"],
            [date(2024, 1, 1), "Beli Stok Masuk", "Ayam Broiler", 300, "ekor", 6600000, "Stok ayam siap panen"],
            [date(2024, 1, 1), "Beli Stok Masuk", "Pakan Ayam Broiler", 20, "karung", 8500000, "Nota pakan supplier"],
            [date(2024, 1, 1), "Beli Stok Masuk", "Pakan Layer Petelur", 15, "karung", 6750000, "Nota pakan layer"],
            [date(2024, 1, 1), "Beli Stok Masuk", "Vitamin Broiler Cair", 24, "botol", "", "Pakai harga beli standar"],
            [date(2024, 1, 2), "Panen Produksi", "Telur Ayam Negeri", 40, "tray", "", "Panen kandang petelur"],
            [date(2024, 1, 2), "Dipakai Kandang Ayam", "Pakan Ayam Broiler", 4, "karung", "", "Pakan harian kandang ayam"],
            [date(2024, 1, 3), "Dipakai Kandang Telur", "Pakan Layer Petelur", 3, "karung", "", "Pakan harian kandang telur"],
            [date(2024, 1, 3), "Dipakai Kandang Ayam", "Vitamin Broiler Cair", 4, "botol", "", "Campuran air minum"],
            [date(2024, 1, 4), "Jual ke Pembeli", "Telur Ayam Negeri", 30, "tray", 1620000, "Penjualan ke agen pasar"],
            [date(2024, 1, 5), "Jual ke Pembeli", "Ayam Broiler", 120, "ekor", "", "Pakai harga jual standar"],
            [date(2024, 1, 5), "Jual ke Pembeli", "Pakan Ayam Broiler", 5, "karung", 2500000, "Jual pakan ke peternak tetangga"],
            [date(2024, 1, 6), "Jual ke Pembeli", "Vitamin Broiler Cair", 5, "botol", 275000, "Penjualan vitamin luar"],
            [date(2024, 1, 6), "Mati / Pecah / Rusak", "Ayam Broiler", 3, "ekor", "", "mati karena cuaca panas"],
            [date(2024, 1, 7), "Mati / Pecah / Rusak", "Telur Ayam Negeri", 15, "butir", "", "pecah saat sortir"],
        ]

    if biaya_rows is None:
        biaya_rows = [
            [date(2024, 1, 7), "Gaji Karyawan", 3500000, "SEMUA LINI (BERSAMA)"],
            [date(2024, 1, 7), "Listrik & Air", 1200000, "SEMUA LINI (BERSAMA)"],
            [date(2024, 1, 7), "Sekam Kandang", 450000, "AYAM"],
            [date(2024, 1, 7), "Kemasan Tray Telur", 300000, "TELUR"],
        ]

    if opname_rows is None:
        opname_rows = [
            [date(2024, 1, 1), "Ayam Broiler", 300, "ekor"],
            [date(2024, 1, 1), "Pakan Ayam Broiler", 1000, "kg"],
            [date(2024, 1, 1), "Vitamin Broiler Cair", 24, "botol"],
            [date(2024, 1, 7), "Ayam Broiler", 177, "ekor"],
            [date(2024, 1, 7), "Telur Ayam Negeri", 285, "butir"],
            [date(2024, 1, 7), "Pakan Ayam Broiler", 540, "kg"],
            [date(2024, 1, 7), "Pakan Layer Petelur", 600, "kg"],
            [date(2024, 1, 7), "Vitamin Broiler Cair", 15, "botol"],
        ]

    if laba_pemilik_rows is None:
        laba_pemilik_rows = [
            ["2024-01", "AYAM", 2500000],
            ["2024-01", "TELUR", 1400000],
            ["2024-01", "PAKAN", 900000],
            ["2024-01", "VITAMIN", 350000],
        ]

    if pengaturan_rows is None:
        pengaturan_rows = [
            ["Toleransi Selisih Stok (%)", 2, "Batas selisih stok wajar sebelum dianggap anomali (default 2%)"],
            ["Toleransi Selisih Stok (Unit)", 0, "Batas minimum selisih dalam unit satuan dasar"],
            ["Toleransi Beda Hari Transfer", 1, "Batas beda hari pencatatan transfer internal"],
            ["Toleransi Beda Qty Transfer (%)", 0, "Batas beda jumlah transfer internal (%)"],
            ["Skenario Harga Transfer", "HARGA_POKOK", "Pilih HARGA_POKOK atau HARGA_PASAR"],
            ["Hitung Kerugian Selisih Stok", "ya", "Pilih ya atau tidak untuk memasukkan selisih stok ke beban"],
        ]

    if alokasi_rows is None:
        alokasi_rows = [
            ["Gaji Karyawan", "MANUAL", 40, 30, 20, 10],
            ["Listrik & Air", "SAMA_RATA", 25, 25, 25, 25],
        ]

    # ── 0. Sheet Panduan_Singkat ──
    _build_panduan_sheet(wb)

    # ── 1. Sheet Daftar_Barang ──
    ws_barang = wb.create_sheet(title="Daftar_Barang")
    ws_barang.sheet_properties.tabColor = "2563EB"
    headers_barang = [
        "Kode_Barang",
        "Nama_Barang",
        "Lini_Usaha",
        "Satuan_Dasar",
        "Satuan_Besar",
        "Isi_Per_Satuan_Besar",
        "Harga_Beli_Standar",
        "Harga_Jual_Standar",
    ]
    _style_table_sheet(
        ws_barang,
        banner_text="DAFTAR BARANG — Isi daftar barang, satuan dasar, satuan besar (opsional), dan harga standar.",
        headers=headers_barang,
        optional_cols={"Satuan_Besar", "Isi_Per_Satuan_Besar", "Harga_Beli_Standar", "Harga_Jual_Standar"},
        rows=daftar_barang_rows,
        rupiah_cols={7, 8},
        qty_cols={6},
        col_min_widths={1: 14, 2: 24, 3: 14, 4: 15, 5: 15, 6: 22, 7: 20, 8: 20},
    )
    _add_dropdown(ws_barang, '"AYAM,TELUR,PAKAN,VITAMIN"', "C3:C200", "Lini Usaha")
    _add_dropdown(ws_barang, '"ekor,butir,kg,sachet,botol,liter"', "D3:D200", "Satuan Dasar")
    _add_dropdown(ws_barang, '"karung,tray,box,dus,krat,karton"', "E3:E200", "Satuan Besar")

    # ── 2. Sheet Catat_Harian ──
    ws_harian = wb.create_sheet(title="Catat_Harian")
    ws_harian.sheet_properties.tabColor = "2563EB"
    headers_harian = [
        "Tanggal",
        "Aktivitas",
        "Nama_Barang",
        "Jumlah",
        "Satuan",
        "Harga_Total_Rp",
        "Catatan",
    ]
    _style_table_sheet(
        ws_harian,
        banner_text="CATAT HARIAN — Satu lembar untuk semua keluar-masuk barang (beli, panen, jual, pakai kandang, susut).",
        headers=headers_harian,
        optional_cols={"Harga_Total_Rp", "Catatan"},
        rows=catat_harian_rows,
        date_cols={1},
        qty_cols={4},
        rupiah_cols={6},
        col_min_widths={1: 14, 2: 24, 3: 24, 4: 12, 5: 13, 6: 18, 7: 30},
    )
    _add_dropdown(
        ws_harian,
        '"Beli Stok Masuk,Panen Produksi,Jual ke Pembeli,Dipakai Kandang Ayam,Dipakai Kandang Telur,Mati / Pecah / Rusak"',
        "B3:B1000",
        "Pilih Aktivitas",
    )
    _add_dropdown(ws_harian, "=Daftar_Barang!$B$3:$B$200", "C3:C1000", "Pilih Nama Barang")
    _add_dropdown(ws_harian, '"ekor,butir,tray,kg,karung,sachet,box,botol,dus"', "E3:E1000", "Pilih Satuan")

    # ── 3. Sheet Biaya_Operasional ──
    ws_biaya = wb.create_sheet(title="Biaya_Operasional")
    ws_biaya.sheet_properties.tabColor = "2563EB"
    headers_biaya = ["Tanggal", "Keterangan_Biaya", "Nominal_Rp", "Untuk_Lini"]
    _style_table_sheet(
        ws_biaya,
        banner_text="BIAYA OPERASIONAL — Catat pengeluaran kas harian/bulanan (gaji, listrik, sekam, kemasan, dll).",
        headers=headers_biaya,
        optional_cols=set(),
        rows=biaya_rows,
        date_cols={1},
        rupiah_cols={3},
        col_min_widths={1: 14, 2: 28, 3: 18, 4: 24},
    )
    _add_dropdown(
        ws_biaya,
        '"SEMUA LINI (BERSAMA),AYAM,TELUR,PAKAN,VITAMIN"',
        "D3:D500",
        "Pilih Lini Penanggung",
    )

    # ── 4. Sheet Cek_Stok_Fisik (Bagian A & Bagian B berdampingan) ──
    ws_opname = wb.create_sheet(title="Cek_Stok_Fisik")
    ws_opname.sheet_properties.tabColor = "2563EB"

    # Banner Bagian A (A1:D1) & Bagian B (F1:H1)
    ws_opname.cell(row=1, column=1, value="BAGIAN A: CEK STOK FISIK (WAJIB UNTUK AUDIT STOK)")
    ws_opname.merge_cells("A1:D1")
    ws_opname.cell(row=1, column=1).font = _FONT_SUBTITLE
    ws_opname.cell(row=1, column=1).fill = _FILL_BANNER

    ws_opname.cell(row=1, column=6, value="BAGIAN B: CATATAN LABA VERSI PEMILIK (OPSIONAL)")
    ws_opname.merge_cells("F1:H1")
    ws_opname.cell(row=1, column=6).font = _FONT_SUBTITLE
    ws_opname.cell(row=1, column=6).fill = _FILL_OPSIONAL
    ws_opname.row_dimensions[1].height = 24
    ws_opname.row_dimensions[2].height = 26

    headers_a = ["Tanggal_Cek", "Nama_Barang", "Stok_Fisik_Aktual", "Satuan"]
    headers_b = ["Bulan", "Lini_Usaha", "Laba_Versi_Pemilik_Rp"]

    for c_idx, h in enumerate(headers_a, start=1):
        c = ws_opname.cell(row=2, column=c_idx, value=h)
        c.font = _FONT_HEADER
        c.fill = _FILL_WAJIB
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = _BORDER

    for offset, h in enumerate(headers_b):
        c_idx = 6 + offset
        c = ws_opname.cell(row=2, column=c_idx, value=h)
        c.font = _FONT_HEADER
        c.fill = _FILL_OPSIONAL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = _BORDER

    for r_idx, row_vals in enumerate(opname_rows, start=3):
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws_opname.cell(row=r_idx, column=c_idx, value=val)
            cell.font = _FONT_DATA
            cell.border = _BORDER
            if c_idx == 1:
                cell.number_format = "yyyy-mm-dd"
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif c_idx == 3:
                cell.number_format = "#,##0.##"
                cell.alignment = Alignment(horizontal="right", vertical="center")

    for r_idx, row_vals in enumerate(laba_pemilik_rows, start=3):
        for offset, val in enumerate(row_vals):
            c_idx = 6 + offset
            cell = ws_opname.cell(row=r_idx, column=c_idx, value=val)
            cell.font = _FONT_DATA
            cell.border = _BORDER
            if offset == 2:
                cell.number_format = "#,##0"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            elif offset == 0:
                cell.alignment = Alignment(horizontal="center", vertical="center")

    widths_op = {1: 14, 2: 24, 3: 18, 4: 13, 5: 4, 6: 12, 7: 14, 8: 22}
    for c_idx, w in widths_op.items():
        ws_opname.column_dimensions[get_column_letter(c_idx)].width = w

    _add_dropdown(ws_opname, "=Daftar_Barang!$B$3:$B$200", "B3:B300", "Pilih Nama Barang")
    _add_dropdown(ws_opname, '"ekor,butir,tray,kg,karung,sachet,box,botol,dus"', "D3:D300", "Pilih Satuan")
    _add_dropdown(ws_opname, '"AYAM,TELUR,PAKAN,VITAMIN"', "G3:G200", "Pilih Lini Usaha")
    ws_opname.freeze_panes = "A3"

    # ── 5. Sheet Pengaturan_Sistem (Opsional, terisi default) ──
    ws_cfg = wb.create_sheet(title="Pengaturan_Sistem")
    ws_cfg.sheet_properties.tabColor = "94A3B8"

    ws_cfg.cell(row=1, column=1, value="PENGATURAN PARAMETER REKONSILIASI (OPSIONAL — SUDAH TERISI DEFAULT)")
    ws_cfg.merge_cells("A1:C1")
    ws_cfg.cell(row=1, column=1).font = _FONT_SUBTITLE
    ws_cfg.cell(row=1, column=1).fill = _FILL_OPSIONAL

    ws_cfg.cell(row=1, column=5, value="PEMBAGIAN BIAYA BERSAMA (OPSIONAL)")
    ws_cfg.merge_cells("E1:J1")
    ws_cfg.cell(row=1, column=5).font = _FONT_SUBTITLE
    ws_cfg.cell(row=1, column=5).fill = _FILL_OPSIONAL
    ws_cfg.row_dimensions[1].height = 24
    ws_cfg.row_dimensions[2].height = 26

    headers_p = ["Parameter", "Nilai", "Keterangan"]
    for c_idx, h in enumerate(headers_p, start=1):
        c = ws_cfg.cell(row=2, column=c_idx, value=h)
        c.font = _FONT_HEADER
        c.fill = _FILL_OPSIONAL
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = _BORDER

    headers_alok = [
        "Keterangan_Biaya", "Cara_Bagi", "Bobot_Ayam", "Bobot_Telur", "Bobot_Pakan", "Bobot_Vitamin"
    ]
    for offset, h in enumerate(headers_alok):
        c = ws_cfg.cell(row=2, column=5 + offset, value=h)
        c.font = _FONT_HEADER
        c.fill = _FILL_OPSIONAL
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = _BORDER

    for r_idx, row_vals in enumerate(pengaturan_rows, start=3):
        for c_idx, val in enumerate(row_vals, start=1):
            c = ws_cfg.cell(row=r_idx, column=c_idx, value=val)
            c.font = _FONT_DATA
            c.border = _BORDER

    for r_idx, row_vals in enumerate(alokasi_rows, start=3):
        for offset, val in enumerate(row_vals):
            c = ws_cfg.cell(row=r_idx, column=5 + offset, value=val)
            c.font = _FONT_DATA
            c.border = _BORDER

    widths_cfg = {1: 30, 2: 18, 3: 52, 4: 4, 5: 22, 6: 16, 7: 13, 8: 13, 9: 13, 10: 14}
    for c_idx, w in widths_cfg.items():
        ws_cfg.column_dimensions[get_column_letter(c_idx)].width = w

    _add_dropdown(ws_cfg, '"HARGA_POKOK,HARGA_PASAR"', "B7:B7", "Skenario Harga Transfer")
    _add_dropdown(ws_cfg, '"ya,tidak"', "B8:B8", "Hitung Kerugian Selisih")
    _add_dropdown(ws_cfg, '"MANUAL,PENDAPATAN,SAMA_RATA"', "F3:F100", "Metode Bagi Biaya")
    ws_cfg.freeze_panes = "A3"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


if __name__ == "__main__":
    out_path = Path(__file__).resolve().parent.parent.parent / "data" / "sample" / "template_as_farm_sederhana.xlsx"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(buat_template_sederhana_excel())
    print(f"Template sederhana berhasil dibuat: {out_path}")
