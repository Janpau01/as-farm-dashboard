"""
formatting.py — Fungsi pemformatan: Rupiah, tanggal, warna lini, label teks polos (tanpa emoji).
"""

import math
from typing import Any, Optional
from app.core.schema import LINI_COLORS

WARNA_LINI = LINI_COLORS


def safe_float(val: Any, default: float = 0.0) -> float:
    """Konversi nilai ke float secara aman (menangani None, NaN, inf, koma, teks)."""
    if val is None:
        return default
    try:
        s = str(val).strip().replace(",", ".")
        if not s or s.lower() in ("nan", "none", "nat", "inf", "-inf", "+inf"):
            return default
        v = float(s)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError, OverflowError):
        return default


def safe_int(val: Any, default: int = 0) -> int:
    """Konversi nilai ke int secara aman."""
    return int(round(safe_float(val, float(default))))


def get_lini_color(lini: str) -> str:
    """Kembalikan kode warna hex untuk lini tertentu."""
    return LINI_COLORS.get(lini.upper() if lini else "", "#6B7280")


def format_rupiah(nilai: Optional[float], prefix: str = "Rp") -> str:
    """Format angka menjadi string Rupiah, misal: Rp1.234.567."""
    if nilai is None or (isinstance(nilai, float) and (nilai != nilai)):
        return "-"
    try:
        v = float(nilai)
        if not math.isfinite(v):
            return "-"
        nilai_int = int(round(v))
        negatif = nilai_int < 0
        nilai_abs = abs(nilai_int)
        s = f"{nilai_abs:,}".replace(",", ".")
        return f"-{prefix}{s}" if negatif else f"{prefix}{s}"
    except (TypeError, ValueError, OverflowError):
        return "-"


def format_tanggal(tanggal) -> str:
    """Format tanggal menjadi dd-mm-yyyy."""
    if tanggal is None:
        return "-"
    try:
        import pandas as pd
        t = pd.Timestamp(tanggal)
        if pd.isna(t):
            return "-"
        return t.strftime("%d-%m-%Y")
    except Exception:
        return str(tanggal)


def format_persen(nilai: Optional[float], desimal: int = 1) -> str:
    """Format angka menjadi persen, misal: 12,3%."""
    if nilai is None or (isinstance(nilai, float) and (nilai != nilai)):
        return "-"
    try:
        v = float(nilai)
        if not math.isfinite(v):
            return "-"
        return f"{v:.{desimal}f}%".replace(".", ",")
    except (TypeError, ValueError, OverflowError):
        return "-"


def warna_lini(lini: str) -> str:
    """Kembalikan kode warna hex untuk lini tertentu."""
    return WARNA_LINI.get(lini.upper() if lini else "", "#6B7280")


def warna_latar_lini(lini: str, opacity: float = 0.15) -> str:
    """Kembalikan warna latar dengan opasitas untuk kartu lini."""
    hex_warna = warna_lini(lini)
    r = int(hex_warna[1:3], 16)
    g = int(hex_warna[3:5], 16)
    b = int(hex_warna[5:7], 16)
    return f"rgba({r},{g},{b},{opacity})"


def label_lini(lini: str) -> str:
    """Kembalikan label teks polos untuk lini usaha."""
    peta = {
        "AYAM": "Lini AYAM",
        "TELUR": "Lini TELUR",
        "PAKAN": "Lini PAKAN",
        "VITAMIN": "Lini VITAMIN",
    }
    return peta.get(lini.upper() if lini else "", lini)


def label_jenis_anomali(jenis: str) -> str:
    """Kembalikan label mudah dipahami untuk jenis catatan stok bermasalah."""
    peta = {
        "SELISIH_STOK": "[Selisih] Stok Fisik vs Catatan",
        "TRANSFER_TIDAK_COCOK": "[Perlu Dicek] Pemakaian Antar Lini",
        "MIXED_INVENTORY": "[Perlu Dicek] Satuan / Stok Minus",
    }
    return peta.get(jenis, jenis)


def label_tingkat(tingkat: str) -> str:
    """Kembalikan badge teks polos untuk tingkat keparahan."""
    peta = {
        "RENDAH": "[Normal]",
        "SEDANG": "[Perlu Dicek]",
        "TINGGI": "[Selisih Tinggi]",
    }
    return peta.get(tingkat, f"[{tingkat}]" if tingkat else "-")


def singkat_rupiah(nilai: Optional[float]) -> str:
    """Format singkat Rupiah (juta/miliar) untuk kartu KPI."""
    if nilai is None or (isinstance(nilai, float) and (nilai != nilai)):
        return "-"
    try:
        v = float(nilai)
        if not math.isfinite(v):
            return "-"
        negatif = v < 0
        v_abs = abs(v)
        if v_abs >= 1_000_000_000:
            s = f"Rp{v_abs/1_000_000_000:.1f} M"
        elif v_abs >= 1_000_000:
            s = f"Rp{v_abs/1_000_000:.1f} jt"
        elif v_abs >= 1_000:
            s = f"Rp{v_abs/1_000:.1f} rb"
        else:
            s = f"Rp{v_abs:.0f}"
        return f"-{s}" if negatif else s
    except (TypeError, ValueError, OverflowError):
        return "-"
