"""
make_template.py — Membuat berkas template Excel kosong yang dapat diunduh pengguna.
Template berisi semua sheet wajib dengan baris header dan satu baris contoh per sheet.
"""

from __future__ import annotations

import io
from pathlib import Path

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter


# ── konstanta warna ───────────────────────────────────────────────────────────

_HEADER_FILL   = PatternFill("solid", fgColor="DBEAFE")   # biru muda
_OPTIONAL_FILL = PatternFill("solid", fgColor="F3F4F6")   # abu-abu (sheet opsional)
_SAMPLE_FILL   = PatternFill("solid", fgColor="ECFDF5")   # hijau muda (baris contoh)
_BORDER = Border(
    left=Side(style="thin"),
    right=Side(style="thin"),
    top=Side(style="thin"),
    bottom=Side(style="thin"),
)

# ── definisi sheet ────────────────────────────────────────────────────────────

_SHEETS: dict[str, dict] = {
    "master_item": {
        "header": ["id_item", "nama_item", "lini", "kategori", "satuan_dasar"],
        "sample": ["AYM001", "Ayam Broiler", "AYAM", "Ternak", "ekor"],
        "wajib": True,
        "keterangan": "Daftar master item. Kolom lini: AYAM|TELUR|PAKAN|VITAMIN",
    },
    "konversi_satuan": {
        "header": ["id_item", "satuan", "faktor_ke_dasar"],
        "sample": ["PAK001", "karung", 50],
        "wajib": True,
        "keterangan": "Konversi satuan ke satuan_dasar. Contoh: 1 karung = 50 kg",
    },
    "transaksi_stok": {
        "header": [
            "tanggal", "id_item", "jenis_transaksi", "qty", "satuan",
            "nilai", "lini_tujuan", "no_ref", "keterangan",
        ],
        "sample": [
            "2024-01-05", "PAK001", "BELI", 10, "karung",
            5000000, "", "INV-001", "Pembelian pakan bulan Januari",
        ],
        "wajib": True,
        "keterangan": (
            "jenis_transaksi: BELI|PRODUKSI|JUAL|PAKAI_INTERNAL|"
            "TRANSFER_MASUK|TRANSFER_KELUAR|SUSUT. "
            "lini_tujuan wajib diisi untuk PAKAI_INTERNAL."
        ),
    },
    "transfer_antar_lini": {
        "header": [
            "tanggal", "id_item", "qty", "satuan",
            "lini_asal", "lini_tujuan", "sisi", "no_ref", "nilai",
        ],
        "sample": [
            "2024-01-10", "PAK001", 200, "kg",
            "PAKAN", "AYAM", "KELUAR", "TRF-001", 1000000,
        ],
        "wajib": False,
        "keterangan": "sisi: KELUAR|MASUK. Setiap KELUAR harus berpasangan dengan MASUK.",
    },
    "penjualan": {
        "header": ["tanggal", "id_item", "qty", "satuan", "harga_satuan", "pembeli_tipe"],
        "sample": ["2024-01-15", "AYM001", 50, "ekor", 35000, "LUAR"],
        "wajib": True,
        "keterangan": "pembeli_tipe: LUAR|INTERNAL",
    },
    "biaya": {
        "header": ["tanggal", "jenis_biaya", "nilai", "lini_penanggung"],
        "sample": ["2024-01-31", "Upah Tenaga Kerja", 15000000, "BERSAMA"],
        "wajib": True,
        "keterangan": "lini_penanggung: AYAM|TELUR|PAKAN|VITAMIN|BERSAMA",
    },
    "stock_opname": {
        "header": ["tanggal", "id_item", "qty_fisik", "satuan"],
        "sample": ["2024-01-31", "PAK001", 480, "kg"],
        "wajib": True,
        "keterangan": "Hasil perhitungan fisik stok. Harus ada minimal 2 opname per item untuk rekonsiliasi.",
    },
    "alokasi_biaya": {
        "header": [
            "jenis_biaya", "kunci",
            "bobot_ayam", "bobot_telur", "bobot_pakan", "bobot_vitamin",
        ],
        "sample": ["Upah Tenaga Kerja", "MANUAL", 40, 30, 20, 10],
        "wajib": False,
        "keterangan": (
            "kunci: MANUAL|PENDAPATAN|SAMA_RATA. "
            "Untuk MANUAL, bobot_ayam+telur+pakan+vitamin harus = 100."
        ),
    },
    "parameter": {
        "header": ["parameter", "nilai", "keterangan"],
        "sample": ["toleransi_stok_persen", 2, "Toleransi selisih stok dalam persen"],
        "wajib": True,
        "keterangan": (
            "Parameter wajib: toleransi_stok_persen, toleransi_stok_abs_default, "
            "toleransi_tanggal_transfer_hari, toleransi_qty_transfer_persen, "
            "skenario_harga_transfer, hitung_kerugian_selisih_stok"
        ),
    },
    "laba_dilaporkan": {
        "header": ["periode", "lini", "laba"],
        "sample": ["2024-01", "AYAM", 12000000],
        "wajib": True,
        "keterangan": "periode: YYYY-MM. Laba yang dilaporkan pemilik sebelum rekonsiliasi.",
    },
}


# ── fungsi utama ──────────────────────────────────────────────────────────────

def buat_template_excel() -> bytes:
    """
    Buat template Excel dengan semua sheet, header berformat, dan satu baris contoh.

    Returns
    -------
    bytes
        Konten berkas .xlsx yang siap diunduh.
    """
    wb = openpyxl.Workbook()
    wb.remove(wb.active)  # hapus sheet default

    for sheet_name, cfg in _SHEETS.items():
        ws = wb.create_sheet(title=sheet_name)

        # Tambahkan baris keterangan
        ws.append([f"# {cfg['keterangan']}"])
        ws.merge_cells(
            start_row=1, start_column=1,
            end_row=1, end_column=len(cfg["header"]),
        )
        keterangan_cell = ws.cell(row=1, column=1)
        keterangan_cell.font = Font(italic=True, color="6B7280")
        keterangan_cell.fill = PatternFill("solid", fgColor="F9FAFB")

        # Header
        ws.append(cfg["header"])
        header_fill = _HEADER_FILL if cfg["wajib"] else _OPTIONAL_FILL
        for col_idx, _ in enumerate(cfg["header"], start=1):
            cell = ws.cell(row=2, column=col_idx)
            cell.font = Font(bold=True)
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", wrap_text=True)
            cell.border = _BORDER

        # Baris contoh
        ws.append(cfg["sample"])
        for col_idx, _ in enumerate(cfg["sample"], start=1):
            cell = ws.cell(row=3, column=col_idx)
            cell.fill = _SAMPLE_FILL
            cell.border = _BORDER

        # Lebar kolom otomatis
        for col_idx, col_name in enumerate(cfg["header"], start=1):
            max_len = max(
                len(col_name),
                len(str(cfg["sample"][col_idx - 1])) if col_idx - 1 < len(cfg["sample"]) else 0,
            )
            ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 4, 40)

        # Freeze baris header
        ws.freeze_panes = "A3"

        # Tab warna
        ws.sheet_properties.tabColor = "3B82F6" if cfg["wajib"] else "9CA3AF"

    # Sheet instruksi
    ws_info = wb.create_sheet(title="PETUNJUK", index=0)
    instruksi = [
        ["A&S Farm — Template Berkas Data"],
        [""],
        ["PETUNJUK PENGISIAN:"],
        ["1. Sheet berwarna biru (tab biru) = WAJIB diisi"],
        ["2. Sheet berwarna abu-abu = OPSIONAL (jika tidak ada, aplikasi pakai nilai default)"],
        ["3. Baris pertama per sheet = keterangan kolom (jangan dihapus)"],
        ["4. Baris kedua = header kolom (JANGAN diubah nama kolomnya)"],
        ["5. Baris ketiga = contoh data (boleh dihapus atau diubah)"],
        ["6. Tanggal gunakan format: YYYY-MM-DD (contoh: 2024-01-15)"],
        ["7. Nilai Rupiah isi angka saja tanpa pemisah ribuan (contoh: 5000000)"],
        ["8. Kolom _row akan ditambahkan otomatis oleh aplikasi, jangan isi sendiri"],
        [""],
        ["LINI USAHA:"],
        ["  AYAM   = Lini peternakan ayam (satuan: ekor)"],
        ["  TELUR  = Lini produksi telur (satuan: butir)"],
        ["  PAKAN  = Lini pakan (dual-use: internal dan dijual luar)"],
        ["  VITAMIN = Lini vitamin/suplemen (dual-use: internal dan dijual luar)"],
        [""],
        ["JENIS TRANSAKSI (sheet transaksi_stok):"],
        ["  BELI          = Pembelian stok dari luar"],
        ["  PRODUKSI      = Produksi internal (telur, ayam)"],
        ["  JUAL          = Penjualan ke pihak luar"],
        ["  PAKAI_INTERNAL = Pemakaian internal lintas lini"],
        ["  TRANSFER_MASUK = Stok masuk dari lini lain"],
        ["  TRANSFER_KELUAR = Stok keluar ke lini lain"],
        ["  SUSUT         = Penyusutan (mati, afkir, pecah, kedaluwarsa, hilang)"],
    ]
    for row in instruksi:
        ws_info.append(row)

    ws_info.column_dimensions["A"].width = 70
    ws_info.cell(1, 1).font = Font(bold=True, size=14)
    ws_info.cell(3, 1).font = Font(bold=True)
    ws_info.cell(14, 1).font = Font(bold=True)
    ws_info.cell(20, 1).font = Font(bold=True)
    ws_info.sheet_properties.tabColor = "10B981"  # hijau

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ── entry point ───────────────────────────────────────────────────────────────

from app.templates.make_template_sederhana import buat_template_sederhana_excel  # noqa: E402,F401

if __name__ == "__main__":
    out_path = Path(__file__).parent.parent.parent / "data" / "sample" / "template_as_farm.xlsx"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(buat_template_excel())
    print(f"Template berhasil dibuat: {out_path}")
