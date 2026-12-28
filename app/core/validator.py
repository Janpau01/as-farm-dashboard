"""
validator.py — Validasi struktur dan kualitas data workbook Excel A&S Farm.
Mendukung dua format secara otomatis:
1. Format Lengkap (10 sheet standar)
2. Format Sederhana (4 sheet inti + Panduan_Singkat + Pengaturan_Sistem)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set

import pandas as pd

from app.core.schema import (
    AKTIVITAS_MAP,
    JENIS_LINI_VALID,
    JENIS_TRANSAKSI_VALID,
    KUNCI_ALOKASI_VALID,
    OPTIONAL_SHEETS,
    PEMBELI_TIPE_VALID,
    REQUIRED_SHEETS,
    SATUAN_SEDERHANA_VALID,
    SHEET_COLUMNS,
    SIMPLE_OPTIONAL_SHEETS,
    SIMPLE_REQUIRED_SHEETS,
    SIMPLE_SHEET_COLUMNS,
    SISI_VALID,
    UNTUK_LINI_MAP,
)

_TINGKAT_ERROR = "ERROR"
_TINGKAT_PERINGATAN = "PERINGATAN"
_TINGKAT_INFO = "INFO"


@dataclass
class TemuanValidasi:
    """Temuan validasi struktur atau kualitas data."""

    sheet: str
    row: Optional[int]
    kolom: Optional[str]
    pesan: str
    tingkat: str  # "ERROR" | "PERINGATAN" | "INFO"

    @property
    def level(self) -> str:
        return self.tingkat

    @property
    def _row(self) -> Optional[int]:
        return self.row

    def to_dict(self) -> dict:
        return {
            "sheet": self.sheet,
            "row": self.row,
            "_row": self.row,
            "kolom": self.kolom,
            "pesan": self.pesan,
            "tingkat": self.tingkat,
            "level": self.tingkat,
        }

    def __getitem__(self, key: str):
        if key in ("level", "tingkat"):
            return self.tingkat
        if key == "sheet":
            return self.sheet
        if key in ("row", "_row"):
            return self.row
        if key == "kolom":
            return self.kolom
        if key == "pesan":
            return self.pesan
        raise KeyError(key)

    def get(self, key: str, default=None):
        try:
            return self[key]
        except KeyError:
            return default

    def __str__(self) -> str:
        lokasi = f"baris {self.row}" if self.row is not None else "level sheet"
        kolom_str = f", kolom '{self.kolom}'" if self.kolom else ""
        return f"[{self.tingkat}] {self.sheet} ({lokasi}{kolom_str}): {self.pesan}"


@dataclass
class HasilValidasi:
    """Ringkasan hasil validasi struktur workbook."""

    valid: bool
    temuan: List[TemuanValidasi] = field(default_factory=list)
    sheets_ditemukan: List[str] = field(default_factory=list)
    sheets_hilang: List[str] = field(default_factory=list)
    format_terdeteksi: str = "LENGKAP"

    def __iter__(self):
        """Memungkinkan unpacking: temuan, ada_error = validasi_struktur(sheets)"""
        return iter((self.temuan, not self.valid))

    @property
    def errors(self) -> List[TemuanValidasi]:
        return [t for t in self.temuan if t.tingkat == _TINGKAT_ERROR]

    @property
    def peringatan(self) -> List[TemuanValidasi]:
        return [t for t in self.temuan if t.tingkat == _TINGKAT_PERINGATAN]

    @property
    def info(self) -> List[TemuanValidasi]:
        return [t for t in self.temuan if t.tingkat == _TINGKAT_INFO]


def deteksi_format_excel(sheets: Dict[str, pd.DataFrame]) -> str:
    """Deteksi otomatis format workbook: 'SEDERHANA' atau 'LENGKAP'."""
    keys = {str(k).strip().lower().replace(" ", "_") for k in sheets.keys()}
    indikator_sederhana = set(SIMPLE_REQUIRED_SHEETS) | {"pengaturan_sistem", "pengaturan_awal"}
    if keys & indikator_sederhana:
        return "SEDERHANA"
    return "LENGKAP"


def _row_num(df: pd.DataFrame, idx: int) -> int:
    """Ambil nomor baris Excel asli dari kolom _row jika tersedia."""
    if "_row" in df.columns:
        val = df.loc[idx, "_row"]
        if pd.notna(val):
            return int(val)
    return int(idx) + 2


def validasi_struktur(sheets: Dict[str, pd.DataFrame]) -> HasilValidasi:
    """Validasi keberadaan sheet wajib dan kolom wajib (mendukung format Lengkap & Sederhana)."""
    temuan: List[TemuanValidasi] = []
    sheets_ditemukan: List[str] = []
    sheets_hilang: List[str] = []

    fmt = deteksi_format_excel(sheets)
    nama_sheets_workbook: Set[str] = set(sheets.keys())

    if fmt == "SEDERHANA":
        req_sheets = SIMPLE_REQUIRED_SHEETS
        opt_sheets = SIMPLE_OPTIONAL_SHEETS
        col_spec = SIMPLE_SHEET_COLUMNS
    else:
        req_sheets = REQUIRED_SHEETS
        opt_sheets = OPTIONAL_SHEETS
        col_spec = SHEET_COLUMNS

    # 1. Periksa sheet wajib
    for nama_sheet in req_sheets:
        if nama_sheet in nama_sheets_workbook:
            sheets_ditemukan.append(nama_sheet)
        else:
            sheets_hilang.append(nama_sheet)
            temuan.append(
                TemuanValidasi(
                    sheet=nama_sheet,
                    row=None,
                    kolom=None,
                    tingkat=_TINGKAT_ERROR,
                    pesan=(
                        f"Sheet wajib '{nama_sheet}' tidak ditemukan di workbook. "
                        "Pastikan nama sheet sudah benar dan berkas tidak rusak."
                    ),
                )
            )

    # 2. Periksa sheet opsional
    for nama_sheet in opt_sheets:
        if nama_sheet in nama_sheets_workbook:
            sheets_ditemukan.append(nama_sheet)
        else:
            temuan.append(
                TemuanValidasi(
                    sheet=nama_sheet,
                    row=None,
                    kolom=None,
                    tingkat=_TINGKAT_INFO,
                    pesan=f"Sheet opsional '{nama_sheet}' tidak ditemukan. Menggunakan nilai default.",
                )
            )

    # 3. Periksa kolom wajib untuk sheet yang ditemukan
    for nama_sheet in sheets_ditemukan:
        kolom_wajib = col_spec.get(nama_sheet, [])
        df = sheets[nama_sheet]
        kolom_df = {str(c).strip().lower() for c in df.columns}

        for kolom in kolom_wajib:
            if kolom not in kolom_df:
                temuan.append(
                    TemuanValidasi(
                        sheet=nama_sheet,
                        row=2 if fmt == "SEDERHANA" else 1,
                        kolom=kolom,
                        tingkat=_TINGKAT_ERROR,
                        pesan=f"Kolom wajib '{kolom}' tidak ditemukan pada sheet '{nama_sheet}'.",
                    )
                )

    ada_error = any(t.tingkat == _TINGKAT_ERROR for t in temuan)
    return HasilValidasi(
        valid=not ada_error,
        temuan=temuan,
        sheets_ditemukan=sorted(sheets_ditemukan),
        sheets_hilang=sorted(sheets_hilang),
        format_terdeteksi=fmt,
    )


def _validasi_kualitas_sederhana(sheets: Dict[str, pd.DataFrame]) -> List[TemuanValidasi]:
    """Validasi kualitas data untuk format Template Sederhana."""
    temuan: List[TemuanValidasi] = []

    nama_barang_valid: Set[str] = set()
    satuan_terdaftar_per_item: Dict[str, Set[str]] = {}

    # 1. Validasi Daftar_Barang
    if "daftar_barang" in sheets:
        df_brg = sheets["daftar_barang"]

        if "nama_barang" in df_brg.columns:
            norm_names = df_brg["nama_barang"].fillna("").astype(str).str.strip().str.lower()
            dup_mask = (norm_names != "") & norm_names.duplicated(keep=False)
            for idx in df_brg.index[dup_mask]:
                temuan.append(
                    TemuanValidasi(
                        sheet="daftar_barang",
                        row=_row_num(df_brg, idx),
                        kolom="nama_barang",
                        tingkat=_TINGKAT_PERINGATAN,
                        pesan=f"Nama barang '{df_brg.loc[idx, 'nama_barang']}' tercatat ganda di Daftar_Barang.",
                    )
                )

            for idx, r in df_brg.iterrows():
                nb = str(r.get("nama_barang", "")).strip()
                if not nb or nb.lower() == "nan":
                    continue
                nb_key = " ".join(nb.lower().split())
                nama_barang_valid.add(nb_key)
                sats: Set[str] = set()
                sd = str(r.get("satuan_dasar", "")).strip().lower()
                sb = str(r.get("satuan_besar", "")).strip().lower()
                if sd and sd != "nan":
                    sats.add(sd)
                if sb and sb != "nan":
                    sats.add(sb)
                satuan_terdaftar_per_item[nb_key] = sats

        if "lini_usaha" in df_brg.columns:
            for idx, val in df_brg["lini_usaha"].items():
                if pd.notna(val) and str(val).strip().upper() not in JENIS_LINI_VALID:
                    temuan.append(
                        TemuanValidasi(
                            sheet="daftar_barang",
                            row=_row_num(df_brg, idx),
                            kolom="lini_usaha",
                            tingkat=_TINGKAT_ERROR,
                            pesan=f"Lini_Usaha '{val}' tidak valid. Pilih salah satu dari: {sorted(JENIS_LINI_VALID)}.",
                        )
                    )

        if "satuan_besar" in df_brg.columns and "isi_per_satuan_besar" in df_brg.columns:
            for idx, r in df_brg.iterrows():
                sb = str(r.get("satuan_besar", "")).strip() if pd.notna(r.get("satuan_besar")) else ""
                isi = pd.to_numeric(r.get("isi_per_satuan_besar"), errors="coerce")
                if sb and (pd.isna(isi) or isi <= 0):
                    temuan.append(
                        TemuanValidasi(
                            sheet="daftar_barang",
                            row=_row_num(df_brg, idx),
                            kolom="isi_per_satuan_besar",
                            tingkat=_TINGKAT_PERINGATAN,
                            pesan=f"Satuan_Besar '{sb}' diisi, namun Isi_Per_Satuan_Besar kosong atau <= 0.",
                        )
                    )

    # 2. Validasi Catat_Harian
    if "catat_harian" in sheets:
        df_h = sheets["catat_harian"]

        if "tanggal" in df_h.columns:
            parsed = pd.to_datetime(df_h["tanggal"], format="mixed", dayfirst=True, errors="coerce")
            for idx in df_h.index[parsed.isna()]:
                temuan.append(
                    TemuanValidasi(
                        sheet="catat_harian",
                        row=_row_num(df_h, idx),
                        kolom="tanggal",
                        tingkat=_TINGKAT_PERINGATAN,
                        pesan=f"Tanggal '{df_h.loc[idx, 'tanggal']}' tidak valid. Gunakan format YYYY-MM-DD.",
                    )
                )

        if "aktivitas" in df_h.columns:
            for idx, val in df_h["aktivitas"].items():
                akt = " ".join(str(val).strip().lower().split()) if pd.notna(val) else ""
                if akt not in AKTIVITAS_MAP:
                    temuan.append(
                        TemuanValidasi(
                            sheet="catat_harian",
                            row=_row_num(df_h, idx),
                            kolom="aktivitas",
                            tingkat=_TINGKAT_ERROR,
                            pesan=f"Aktivitas '{val}' tidak dikenal. Pilih aktivitas persis dari dropdown yang tersedia.",
                        )
                    )

        if "nama_barang" in df_h.columns and nama_barang_valid:
            for idx, val in df_h["nama_barang"].items():
                nb_key = " ".join(str(val).strip().lower().split()) if pd.notna(val) else ""
                if not nb_key or nb_key not in nama_barang_valid:
                    temuan.append(
                        TemuanValidasi(
                            sheet="catat_harian",
                            row=_row_num(df_h, idx),
                            kolom="nama_barang",
                            tingkat=_TINGKAT_PERINGATAN,
                            pesan=f"Nama barang '{val}' belum terdaftar di sheet Daftar_Barang.",
                        )
                    )

        if "jumlah" in df_h.columns:
            qty_num = pd.to_numeric(df_h["jumlah"], errors="coerce")
            for idx in df_h.index[qty_num.isna() | (qty_num < 0)]:
                temuan.append(
                    TemuanValidasi(
                        sheet="catat_harian",
                        row=_row_num(df_h, idx),
                        kolom="jumlah",
                        tingkat=_TINGKAT_PERINGATAN,
                        pesan=f"Jumlah '{df_h.loc[idx, 'jumlah']}' harus berupa angka >= 0.",
                    )
                )

        if "satuan" in df_h.columns and "nama_barang" in df_h.columns:
            valid_global_sat = set(SATUAN_SEDERHANA_VALID) | {"liter"}
            for idx, r in df_h.iterrows():
                sat = str(r.get("satuan", "")).strip().lower() if pd.notna(r.get("satuan")) else ""
                nb_key = " ".join(str(r.get("nama_barang", "")).strip().lower().split())
                item_sats = satuan_terdaftar_per_item.get(nb_key, set())
                if not sat or (sat not in item_sats and sat not in valid_global_sat):
                    temuan.append(
                        TemuanValidasi(
                            sheet="catat_harian",
                            row=_row_num(df_h, idx),
                            kolom="satuan",
                            tingkat=_TINGKAT_PERINGATAN,
                            pesan=f"Satuan '{r.get('satuan')}' tidak sesuai dengan satuan barang di Daftar_Barang.",
                        )
                    )

    # 3. Validasi Biaya_Operasional
    if "biaya_operasional" in sheets:
        df_b = sheets["biaya_operasional"]
        if "tanggal" in df_b.columns:
            parsed = pd.to_datetime(df_b["tanggal"], format="mixed", dayfirst=True, errors="coerce")
            for idx in df_b.index[parsed.isna()]:
                temuan.append(
                    TemuanValidasi(
                        sheet="biaya_operasional",
                        row=_row_num(df_b, idx),
                        kolom="tanggal",
                        tingkat=_TINGKAT_PERINGATAN,
                        pesan=f"Tanggal biaya '{df_b.loc[idx, 'tanggal']}' tidak valid. Gunakan format YYYY-MM-DD.",
                    )
                )
        if "nominal_rp" in df_b.columns:
            nom = pd.to_numeric(df_b["nominal_rp"], errors="coerce")
            for idx in df_b.index[nom.isna() | (nom < 0)]:
                temuan.append(
                    TemuanValidasi(
                        sheet="biaya_operasional",
                        row=_row_num(df_b, idx),
                        kolom="nominal_rp",
                        tingkat=_TINGKAT_PERINGATAN,
                        pesan=f"Nominal biaya '{df_b.loc[idx, 'nominal_rp']}' harus angka >= 0.",
                    )
                )
        if "untuk_lini" in df_b.columns:
            for idx, val in df_b["untuk_lini"].items():
                ul = " ".join(str(val).strip().upper().split()) if pd.notna(val) else ""
                if ul not in UNTUK_LINI_MAP:
                    temuan.append(
                        TemuanValidasi(
                            sheet="biaya_operasional",
                            row=_row_num(df_b, idx),
                            kolom="untuk_lini",
                            tingkat=_TINGKAT_PERINGATAN,
                            pesan=f"Untuk_Lini '{val}' tidak dikenal. Pilih dari dropdown Untuk_Lini.",
                        )
                    )

    # 4. Validasi Cek_Stok_Fisik
    if "cek_stok_fisik" in sheets:
        df_op = sheets["cek_stok_fisik"]
        if "tanggal_cek" in df_op.columns:
            parsed = pd.to_datetime(df_op["tanggal_cek"], format="mixed", dayfirst=True, errors="coerce")
            for idx in df_op.index[parsed.isna()]:
                temuan.append(
                    TemuanValidasi(
                        sheet="cek_stok_fisik",
                        row=_row_num(df_op, idx),
                        kolom="tanggal_cek",
                        tingkat=_TINGKAT_PERINGATAN,
                        pesan=f"Tanggal_Cek '{df_op.loc[idx, 'tanggal_cek']}' tidak valid.",
                    )
                )
        if "nama_barang" in df_op.columns and nama_barang_valid:
            for idx, val in df_op["nama_barang"].items():
                nb_key = " ".join(str(val).strip().lower().split()) if pd.notna(val) else ""
                if not nb_key or nb_key not in nama_barang_valid:
                    temuan.append(
                        TemuanValidasi(
                            sheet="cek_stok_fisik",
                            row=_row_num(df_op, idx),
                            kolom="nama_barang",
                            tingkat=_TINGKAT_PERINGATAN,
                            pesan=f"Nama barang '{val}' pada Cek_Stok_Fisik tidak ada di Daftar_Barang.",
                        )
                    )
        if "stok_fisik_aktual" in df_op.columns:
            qty_num = pd.to_numeric(df_op["stok_fisik_aktual"], errors="coerce")
            for idx in df_op.index[qty_num.isna() | (qty_num < 0)]:
                temuan.append(
                    TemuanValidasi(
                        sheet="cek_stok_fisik",
                        row=_row_num(df_op, idx),
                        kolom="stok_fisik_aktual",
                        tingkat=_TINGKAT_PERINGATAN,
                        pesan=f"Stok_Fisik_Aktual '{df_op.loc[idx, 'stok_fisik_aktual']}' harus angka >= 0.",
                    )
                )

    # 5. Validasi bobot MANUAL di _pengaturan_alokasi (jika ada)
    if "_pengaturan_alokasi" in sheets:
        df_al = sheets["_pengaturan_alokasi"]
        if not df_al.empty and "cara_bagi" in df_al.columns:
            for idx, r in df_al.iterrows():
                cb = str(r.get("cara_bagi", "")).strip().upper()
                if cb not in KUNCI_ALOKASI_VALID:
                    temuan.append(
                        TemuanValidasi(
                            sheet="pengaturan_sistem",
                            row=_row_num(df_al, idx),
                            kolom="cara_bagi",
                            tingkat=_TINGKAT_PERINGATAN,
                            pesan=f"Cara_Bagi '{cb}' tidak valid. Pilih MANUAL, PENDAPATAN, atau SAMA_RATA.",
                        )
                    )
                elif cb == "MANUAL":
                    tot = sum(
                        float(pd.to_numeric(r.get(c, 0), errors="coerce") or 0)
                        for c in ("bobot_ayam", "bobot_telur", "bobot_pakan", "bobot_vitamin")
                    )
                    if abs(tot - 100.0) > 0.1:
                        temuan.append(
                            TemuanValidasi(
                                sheet="pengaturan_sistem",
                                row=_row_num(df_al, idx),
                                kolom="bobot_ayam",
                                tingkat=_TINGKAT_PERINGATAN,
                                pesan=f"Total bobot MANUAL untuk '{r.get('keterangan_biaya', '?')}' adalah {tot:.1f}%, seharusnya 100%.",
                            )
                        )

    # 6. Duplikat persis (abaikan _row)
    for s_name, df_s in sheets.items():
        if s_name.startswith("_") or df_s.empty:
            continue
        df_check = df_s.drop(columns=["_row"], errors="ignore")
        dup_mask = df_check.duplicated(keep="first")
        for idx in df_s.index[dup_mask]:
            temuan.append(
                TemuanValidasi(
                    sheet=s_name,
                    row=_row_num(df_s, idx),
                    kolom=None,
                    tingkat=_TINGKAT_INFO,
                    pesan="Baris ini merupakan duplikat persis dari baris sebelumnya.",
                )
            )

    return temuan


def validasi_kualitas(sheets: Dict[str, pd.DataFrame]) -> List[TemuanValidasi]:
    """Validasi kualitas data (otomatis menyesuaikan format Sederhana atau Lengkap)."""
    if deteksi_format_excel(sheets) == "SEDERHANA":
        return _validasi_kualitas_sederhana(sheets)

    temuan: List[TemuanValidasi] = []

    # 1. Validasi master_item
    item_master_valid: Set[str] = set()
    satuan_master_valid: Set[str] = set()

    if "master_item" in sheets:
        df_master = sheets["master_item"]
        col_id = "id_item" if "id_item" in df_master.columns else "kode_item"

        if col_id in df_master.columns:
            duplicated_mask = df_master.duplicated(subset=[col_id], keep=False)
            for idx in df_master.index[duplicated_mask]:
                val = df_master.loc[idx, col_id]
                temuan.append(
                    TemuanValidasi(
                        sheet="master_item",
                        row=_row_num(df_master, idx),
                        kolom=col_id,
                        tingkat=_TINGKAT_PERINGATAN,
                        pesan=f"Ditemukan duplikat {col_id} '{val}' pada sheet master_item.",
                    )
                )
            item_master_valid = set(df_master[col_id].dropna().astype(str).str.strip())

        if "lini" in df_master.columns:
            for idx, val in df_master["lini"].items():
                if pd.notna(val) and str(val).strip().upper() not in JENIS_LINI_VALID:
                    temuan.append(
                        TemuanValidasi(
                            sheet="master_item",
                            row=_row_num(df_master, idx),
                            kolom="lini",
                            tingkat=_TINGKAT_ERROR,
                            pesan=f"Nilai lini '{val}' tidak valid. Harus salah satu dari {sorted(JENIS_LINI_VALID)}.",
                        )
                    )

        if "satuan_dasar" in df_master.columns:
            satuan_master_valid = set(df_master["satuan_dasar"].dropna().astype(str).str.strip())

    # 2. Himpun satuan valid (dari konversi_satuan + master_item)
    satuan_konversi_valid: Set[str] = set(satuan_master_valid)
    if "konversi_satuan" in sheets:
        df_konv = sheets["konversi_satuan"]
        for c in ("satuan", "satuan_asal", "satuan_tujuan"):
            if c in df_konv.columns:
                satuan_konversi_valid.update(df_konv[c].dropna().astype(str).str.strip())

    # 3. Validasi transaksi_stok
    if "transaksi_stok" in sheets:
        df_stok = sheets["transaksi_stok"]
        col_item = "id_item" if "id_item" in df_stok.columns else "kode_item"

        if col_item in df_stok.columns and item_master_valid:
            for idx, val in df_stok[col_item].items():
                if pd.notna(val) and str(val).strip() not in item_master_valid:
                    temuan.append(
                        TemuanValidasi(
                            sheet="transaksi_stok",
                            row=_row_num(df_stok, idx),
                            kolom=col_item,
                            tingkat=_TINGKAT_PERINGATAN,
                            pesan=f"Item '{val}' tidak terdaftar di master_item.",
                        )
                    )

        if "satuan" in df_stok.columns and satuan_konversi_valid:
            for idx, val in df_stok["satuan"].items():
                if pd.notna(val) and str(val).strip() not in satuan_konversi_valid:
                    temuan.append(
                        TemuanValidasi(
                            sheet="transaksi_stok",
                            row=_row_num(df_stok, idx),
                            kolom="satuan",
                            tingkat=_TINGKAT_PERINGATAN,
                            pesan=f"Satuan '{val}' tidak terdaftar di konversi_satuan.",
                        )
                    )

        if "jenis_transaksi" in df_stok.columns:
            for idx, val in df_stok["jenis_transaksi"].items():
                if pd.notna(val) and str(val).strip().upper() not in JENIS_TRANSAKSI_VALID:
                    temuan.append(
                        TemuanValidasi(
                            sheet="transaksi_stok",
                            row=_row_num(df_stok, idx),
                            kolom="jenis_transaksi",
                            tingkat=_TINGKAT_PERINGATAN,
                            pesan=f"Jenis transaksi '{val}' tidak valid. Harus salah satu dari {sorted(JENIS_TRANSAKSI_VALID)}.",
                        )
                    )

        if "jenis_transaksi" in df_stok.columns and "lini_tujuan" in df_stok.columns:
            for idx, r in df_stok.iterrows():
                jt = str(r.get("jenis_transaksi", "")).strip().upper()
                lt = str(r.get("lini_tujuan", "")).strip() if pd.notna(r.get("lini_tujuan")) else ""
                if jt == "PAKAI_INTERNAL" and not lt:
                    temuan.append(
                        TemuanValidasi(
                            sheet="transaksi_stok",
                            row=_row_num(df_stok, idx),
                            kolom="lini_tujuan",
                            tingkat=_TINGKAT_PERINGATAN,
                            pesan="lini_tujuan wajib diisi pada transaksi PAKAI_INTERNAL.",
                        )
                    )

        if "qty" in df_stok.columns:
            seri_qty = pd.to_numeric(df_stok["qty"], errors="coerce")
            for idx in df_stok.index[seri_qty < 0]:
                temuan.append(
                    TemuanValidasi(
                        sheet="transaksi_stok",
                        row=_row_num(df_stok, idx),
                        kolom="qty",
                        tingkat=_TINGKAT_PERINGATAN,
                        pesan=f"Nilai qty ({seri_qty[idx]}) bernilai negatif.",
                    )
                )

    # 4. Validasi transfer_antar_lini jika ada
    if "transfer_antar_lini" in sheets:
        df_trf = sheets["transfer_antar_lini"]
        if "sisi" in df_trf.columns:
            for idx, val in df_trf["sisi"].items():
                if pd.notna(val) and str(val).strip().upper() not in SISI_VALID:
                    temuan.append(
                        TemuanValidasi(
                            sheet="transfer_antar_lini",
                            row=_row_num(df_trf, idx),
                            kolom="sisi",
                            tingkat=_TINGKAT_PERINGATAN,
                            pesan=f"Sisi transfer '{val}' tidak valid. Harus KELUAR atau MASUK.",
                        )
                    )

    # 5. Validasi penjualan jika ada
    if "penjualan" in sheets:
        df_pj = sheets["penjualan"]
        if "pembeli_tipe" in df_pj.columns:
            for idx, val in df_pj["pembeli_tipe"].items():
                if pd.notna(val) and str(val).strip().upper() not in PEMBELI_TIPE_VALID:
                    temuan.append(
                        TemuanValidasi(
                            sheet="penjualan",
                            row=_row_num(df_pj, idx),
                            kolom="pembeli_tipe",
                            tingkat=_TINGKAT_PERINGATAN,
                            pesan=f"Tipe pembeli '{val}' tidak valid. Harus LUAR atau INTERNAL.",
                        )
                    )

    # 6. Duplikat persis di sheet manapun
    for s_name, df_s in sheets.items():
        if s_name.startswith("_") or df_s.empty:
            continue
        df_check = df_s.drop(columns=["_row"], errors="ignore")
        dup_mask = df_check.duplicated(keep="first")
        for idx in df_s.index[dup_mask]:
            temuan.append(
                TemuanValidasi(
                    sheet=s_name,
                    row=_row_num(df_s, idx),
                    kolom=None,
                    tingkat=_TINGKAT_INFO,
                    pesan="Baris ini merupakan duplikat persis dari baris sebelumnya.",
                )
            )

    return temuan
