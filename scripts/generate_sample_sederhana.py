"""
generate_sample_sederhana.py — Generator data ilustrasi 3 bulan (2024-01 s/d 2024-03)
dalam format Template Sederhana A&S Farm (`data_ilustrasi_sederhana.xlsx`).
"""

from __future__ import annotations

import random
import sys
from datetime import date
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.templates.make_template_sederhana import buat_template_sederhana_excel

SEED = 2024
random.seed(SEED)
rng = np.random.default_rng(SEED)

OUT_PATH = PROJECT_ROOT / "data" / "sample" / "data_ilustrasi_sederhana.xlsx"


def main() -> None:
    daftar_barang = [
        ["AYM001", "Ayam Broiler", "AYAM", "ekor", "", "", 22000, 36000],
        ["AYM002", "Ayam Petelur Afkir", "AYAM", "ekor", "", "", 35000, 52000],
        ["AYM003", "DOC Broiler", "AYAM", "ekor", "box", 100, 8000, 9500],
        ["TEL001", "Telur Ayam Negeri", "TELUR", "butir", "tray", 30, 1300, 1800],
        ["TEL002", "Telur Omega", "TELUR", "butir", "tray", 30, 1900, 2600],
        ["PAK001", "Pakan Ayam Broiler", "PAKAN", "kg", "karung", 50, 8500, 10200],
        ["PAK002", "Pakan Layer Petelur", "PAKAN", "kg", "karung", 50, 9000, 10800],
        ["VIT001", "Vitamin Broiler Cair", "VITAMIN", "botol", "dus", 12, 42000, 58000],
        ["VIT002", "Suplemen Layer Sachet", "VITAMIN", "sachet", "box", 20, 12000, 16500],
    ]

    # Lookup faktor & harga standar untuk tracking saldo ilustratif
    info = {}
    for row in daftar_barang:
        kode, nama, lini, sat_d, sat_b, isi, h_beli, h_jual = row
        info[nama] = {
            "lini": lini,
            "sat_d": sat_d,
            "sat_b": sat_b,
            "isi": float(isi) if isi else 1.0,
            "h_beli": float(h_beli),
            "h_jual": float(h_jual),
        }

    def to_dasar(nama: str, qty: float, sat: str) -> float:
        it = info[nama]
        if sat == it["sat_b"] and it["sat_b"]:
            return qty * it["isi"]
        return qty

    saldo = {row[1]: 0.0 for row in daftar_barang}
    catat_harian = []
    opname_rows = []
    biaya_rows = []

    def add_trx(tgl: date, akt: str, nama: str, jml: float, sat: str, harga: float | str = "", cat: str = ""):
        catat_harian.append([tgl, akt, nama, jml, sat, harga, cat])
        q_d = to_dasar(nama, jml, sat)
        if akt in ("Beli Stok Masuk", "Panen Produksi"):
            saldo[nama] += q_d
        else:
            saldo[nama] -= q_d

    # Saldo awal opname 2024-01-01 (anggap mulai dari stok awal masuk)
    stok_awal = [
        ("Ayam Broiler", 400, "ekor"),
        ("Ayam Petelur Afkir", 150, "ekor"),
        ("DOC Broiler", 500, "ekor"),
        ("Telur Ayam Negeri", 600, "butir"),
        ("Telur Omega", 300, "butir"),
        ("Pakan Ayam Broiler", 500, "kg"),
        ("Pakan Layer Petelur", 400, "kg"),
        ("Vitamin Broiler Cair", 10, "botol"),
        ("Suplemen Layer Sachet", 40, "sachet"),
    ]
    for nama, q, sat in stok_awal:
        saldo[nama] = q
        opname_rows.append([date(2024, 1, 1), nama, q, sat])

    months = [
        (2024, 1, 31),
        (2024, 2, 29),
        (2024, 3, 31),
    ]

    for yr, mo, last_day in months:
        # 1. Beli Stok Masuk (Pakan, Vitamin, DOC)
        add_trx(date(yr, mo, 2), "Beli Stok Masuk", "Pakan Ayam Broiler", 50, "karung", 50 * 50 * 8500, "Pembelian pakan awal bulan")
        add_trx(date(yr, mo, 2), "Beli Stok Masuk", "Pakan Layer Petelur", 45, "karung", "", "Harga beli standar otomatis")
        add_trx(date(yr, mo, 3), "Beli Stok Masuk", "Vitamin Broiler Cair", 4, "dus", 4 * 12 * 42000, "Pembelian vitamin dus")
        add_trx(date(yr, mo, 3), "Beli Stok Masuk", "Suplemen Layer Sachet", 5, "box", "", "Pembelian sachet box")
        add_trx(date(yr, mo, 4), "Beli Stok Masuk", "DOC Broiler", 8, "box", 8 * 100 * 8000, "DOC masuk kandang")

        # 2. Panen Produksi (Ayam siap panen & Telur)
        add_trx(date(yr, mo, 8), "Panen Produksi", "Ayam Broiler", 650, "ekor", "", "Panen ayam kandang 1")
        add_trx(date(yr, mo, 10), "Panen Produksi", "Telur Ayam Negeri", 220, "tray", "", "Panen telur minggu 1-2")
        add_trx(date(yr, mo, 12), "Panen Produksi", "Telur Omega", 80, "tray", "", "Panen telur omega")
        add_trx(date(yr, mo, 22), "Panen Produksi", "Telur Ayam Negeri", 240, "tray", "", "Panen telur minggu 3-4")
        add_trx(date(yr, mo, 23), "Panen Produksi", "Telur Omega", 75, "tray", "", "Panen telur omega akhir bulan")

        # 3. Pemakaian Internal (PAKAN & VITAMIN -> AYAM & TELUR)
        add_trx(date(yr, mo, 9), "Dipakai Kandang Ayam", "Pakan Ayam Broiler", 22, "karung", "", "Pakan kandang broiler")
        add_trx(date(yr, mo, 11), "Dipakai Kandang Telur", "Pakan Layer Petelur", 20, "karung", "", "Pakan kandang petelur")
        add_trx(date(yr, mo, 15), "Dipakai Kandang Ayam", "Vitamin Broiler Cair", 14, "botol", "", "Vitamin air minum broiler")
        add_trx(date(yr, mo, 16), "Dipakai Kandang Telur", "Suplemen Layer Sachet", 35, "sachet", "", "Suplemen ayam petelur")
        add_trx(date(yr, mo, 20), "Dipakai Kandang Ayam", "Pakan Ayam Broiler", 16, "karung", "", "Pakan lanjutan kandang ayam")
        add_trx(date(yr, mo, 21), "Dipakai Kandang Telur", "Pakan Layer Petelur", 15, "karung", "", "Pakan lanjutan kandang telur")

        # 4. Penjualan ke Pembeli Luar
        add_trx(date(yr, mo, 14), "Jual ke Pembeli", "Ayam Broiler", 520, "ekor", 520 * 36000, "Jual ke pengepul utama")
        add_trx(date(yr, mo, 15), "Jual ke Pembeli", "Ayam Petelur Afkir", 30, "ekor", "", "Jual afkir harga standar")
        add_trx(date(yr, mo, 17), "Jual ke Pembeli", "Telur Ayam Negeri", 380, "tray", 380 * 30 * 1800, "Penjualan agen pasar")
        add_trx(date(yr, mo, 18), "Jual ke Pembeli", "Telur Omega", 130, "tray", "", "Jual telur omega standar")
        add_trx(date(yr, mo, 24), "Jual ke Pembeli", "Pakan Ayam Broiler", 8, "karung", 8 * 50 * 10200, "Jual pakan ke mitra")
        add_trx(date(yr, mo, 25), "Jual ke Pembeli", "Pakan Layer Petelur", 6, "karung", "", "Jual pakan layer standar")
        add_trx(date(yr, mo, 26), "Jual ke Pembeli", "Vitamin Broiler Cair", 15, "botol", 15 * 58000, "Jual vitamin ke toko ternak")
        add_trx(date(yr, mo, 26), "Jual ke Pembeli", "Suplemen Layer Sachet", 25, "sachet", "", "Jual suplemen eceran")

        # 5. Susut (Mati / Pecah / Rusak)
        add_trx(date(yr, mo, 27), "Mati / Pecah / Rusak", "Ayam Broiler", 12, "ekor", "", "mati karena perubahan cuaca")
        add_trx(date(yr, mo, 27), "Mati / Pecah / Rusak", "Telur Ayam Negeri", 45, "butir", "", "pecah saat pengemasan")

        # 6. Biaya Operasional bulanan
        biaya_rows.extend([
            [date(yr, mo, 28), "Gaji Karyawan", 14_500_000, "SEMUA LINI (BERSAMA)"],
            [date(yr, mo, 28), "Listrik & Air", 4_200_000, "SEMUA LINI (BERSAMA)"],
            [date(yr, mo, 28), "BBM & Transport", 2_100_000, "SEMUA LINI (BERSAMA)"],
            [date(yr, mo, 28), "Sekam & Obat Kandang", 1_800_000, "AYAM"],
            [date(yr, mo, 28), "Kemasan Tray Telur", 1_100_000, "TELUR"],
            [date(yr, mo, 28), "Bongkar Muat Pakan", 650_000, "PAKAN"],
        ])

        # 7. Stock Opname akhir bulan (sisipkan selisih realistis pada beberapa item di bln 2 & 3)
        for row in daftar_barang:
            nama = row[1]
            sat_d = row[3]
            teoritis = max(saldo[nama], 0.0)
            fisik = round(teoritis, 0)
            if mo == 2 and nama == "Pakan Ayam Broiler":
                fisik = max(round(teoritis - 120, 0), 0)  # selisih 120 kg
            elif mo == 2 and nama == "Telur Ayam Negeri":
                fisik = max(round(teoritis - 350, 0), 0)  # selisih 350 butir
            elif mo == 3 and nama == "Ayam Broiler":
                fisik = max(round(teoritis - 25, 0), 0)   # selisih 25 ekor
            elif mo == 3 and nama == "Vitamin Broiler Cair":
                fisik = max(round(teoritis - 5, 0), 0)    # selisih 5 botol
            saldo[nama] = fisik  # opname menjadi stok awal periode berikutnya
            opname_rows.append([date(yr, mo, last_day), nama, fisik, sat_d])

    # Sisipkan 1 transaksi pemakaian berlebih untuk uji deteksi anomali saldo negatif
    catat_harian.append([
        date(2024, 3, 29),
        "Dipakai Kandang Telur",
        "Suplemen Layer Sachet",
        10,
        "box",
        "",
        "Contoh pemakaian berlebih melebihi stok tersisa",
    ])

    laba_pemilik = [
        ["2024-01", "AYAM", 14_500_000],
        ["2024-01", "TELUR", 17_800_000],
        ["2024-01", "PAKAN", 3_100_000],
        ["2024-01", "VITAMIN", 1_050_000],
        ["2024-02", "AYAM", 15_200_000],
        ["2024-02", "TELUR", 18_400_000],
        ["2024-02", "PAKAN", 3_400_000],
        ["2024-02", "VITAMIN", 1_150_000],
        ["2024-03", "AYAM", 16_000_000],
        ["2024-03", "TELUR", 18_900_000],
        ["2024-03", "PAKAN", 3_600_000],
        ["2024-03", "VITAMIN", 1_200_000],
    ]

    alokasi_rows = [
        ["Gaji Karyawan", "MANUAL", 40, 30, 20, 10],
        ["Listrik & Air", "SAMA_RATA", 25, 25, 25, 25],
        ["BBM & Transport", "PENDAPATAN", 0, 0, 0, 0],
    ]

    excel_bytes = buat_template_sederhana_excel(
        daftar_barang_rows=daftar_barang,
        catat_harian_rows=catat_harian,
        biaya_rows=biaya_rows,
        opname_rows=opname_rows,
        laba_pemilik_rows=laba_pemilik,
        alokasi_rows=alokasi_rows,
    )

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_bytes(excel_bytes)
    print(f"Data ilustrasi 3 bulan berhasil dibuat: {OUT_PATH}")
    print(f"  Daftar_Barang     : {len(daftar_barang)} baris")
    print(f"  Catat_Harian      : {len(catat_harian)} baris")
    print(f"  Biaya_Operasional : {len(biaya_rows)} baris")
    print(f"  Cek_Stok_Fisik A  : {len(opname_rows)} baris")
    print(f"  Cek_Stok_Fisik B  : {len(laba_pemilik)} baris")


if __name__ == "__main__":
    main()
