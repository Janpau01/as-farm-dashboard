"""
p07_parameter.py — Pengaturan Aturan Hitung & Pembagian Biaya Bersama (tanpa emoji).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.allocation import jalankan_alokasi
from app.core.db import close_conn, commit_conn, exec_sql, read_sql_df, rollback_conn, write_df
from app.core.etl import DB_PATH, get_connection
from app.core.formatting import format_rupiah, safe_float, safe_int
from app.core.profit import jalankan_hitung_laba
from app.core.reconcile_stock import jalankan_rekonsiliasi_stok
from app.core.reconcile_transfer import jalankan_rekonsiliasi_transfer
from app.core.schema import KUNCI_ALOKASI_VALID, PARAMETER_DEFAULT
from app.core.ui_theme import render_empty_state


_safe_float = safe_float
_safe_int = safe_int


def _bersihkan_alokasi_df(df: pd.DataFrame) -> pd.DataFrame:
    """Saring baris jenis_biaya kosong, hapus duplikat, dan normalkan kolom bobot."""
    if df is None or df.empty:
        return pd.DataFrame(
            columns=["jenis_biaya", "kunci", "bobot_ayam", "bobot_telur", "bobot_pakan", "bobot_vitamin"]
        )
    out = df.copy()
    out["jenis_biaya"] = out["jenis_biaya"].where(out["jenis_biaya"].notna(), "").astype(str).str.strip()
    out = out[(out["jenis_biaya"] != "") & (out["jenis_biaya"].str.lower() != "nan")].copy()
    if out.empty:
        return out
    out = out.drop_duplicates(subset=["jenis_biaya"], keep="first").reset_index(drop=True)
    out["kunci"] = (
        out.get("kunci", pd.Series(["SAMA_RATA"] * len(out)))
        .where(lambda s: s.notna(), "SAMA_RATA")
        .astype(str)
        .str.strip()
        .str.upper()
    )
    out.loc[~out["kunci"].isin(KUNCI_ALOKASI_VALID), "kunci"] = "SAMA_RATA"
    for c in ("bobot_ayam", "bobot_telur", "bobot_pakan", "bobot_vitamin"):
        if c not in out.columns:
            out[c] = 0.0
        else:
            out[c] = out[c].apply(lambda v: _safe_float(v, 0.0))
    return out[["jenis_biaya", "kunci", "bobot_ayam", "bobot_telur", "bobot_pakan", "bobot_vitamin"]]


def _simpan_param(param_dict: dict) -> None:
    conn = get_connection(DB_PATH)
    try:
        for k, v in param_dict.items():
            exec_sql(
                conn,
                """
                INSERT INTO param (parameter, nilai, keterangan) VALUES (?, ?, '')
                ON CONFLICT (parameter) DO UPDATE SET nilai = excluded.nilai, keterangan = excluded.keterangan
                """,
                (k, str(v)),
            )
        commit_conn(conn)
    except Exception:
        rollback_conn(conn)
        raise
    finally:
        close_conn(conn)


def _simpan_alokasi_config(df: pd.DataFrame) -> None:
    df_clean = _bersihkan_alokasi_df(df)
    conn = get_connection(DB_PATH)
    try:
        exec_sql(conn, "DELETE FROM alokasi_config")
        if not df_clean.empty:
            write_df(df_clean, "alokasi_config", conn, if_exists="append")
        commit_conn(conn)
    except Exception:
        rollback_conn(conn)
        raise
    finally:
        close_conn(conn)


def render(embedded: bool = False):
    if not embedded:
        st.title("Aturan Hitung & Pembagian Biaya")

    if not st.session_state.get("data_siap"):
        render_empty_state()
        return

    with st.expander("Penjelasan Cara Sistem Menghitung Keuntungan", expanded=False):
        st.markdown(
            """
            - **Lini AYAM dan TELUR**: biaya produksi dihitung dari biaya operasional langsung dan pakan/vitamin yang dipakai dari lini lain.
            - **Lini PAKAN dan VITAMIN**: modal barang terjual dihitung dari harga beli rata-rata.
            - **Harga Pokok (Modal)** vs **Harga Jual Pasar**: total keuntungan gabungan 4 lini usaha selalu sama pada kedua cara hitung.
            """
        )

    conn = get_connection(DB_PATH)
    try:
        param_df = read_sql_df("SELECT parameter, nilai FROM param", conn)
        alokasi_df = read_sql_df("SELECT * FROM alokasi_config", conn)
    finally:
        close_conn(conn)

    param = {r["parameter"]: r["nilai"] for _, r in param_df.iterrows()} if not param_df.empty else dict(PARAMETER_DEFAULT)

    if st.session_state.get("param_success_msg"):
        st.success(st.session_state.pop("param_success_msg"))

    st.markdown("#### Batas Toleransi Audit Stok & Pemakaian")
    col1, col2 = st.columns(2)
    with col1:
        tol_persen = st.number_input(
            "Toleransi Selisih Stok (%)",
            min_value=0.0,
            max_value=100.0,
            value=min(100.0, max(0.0, _safe_float(param.get("toleransi_stok_persen"), 2.0))),
            step=0.5,
            help="Selisih stok dalam persen yang masih dianggap wajar.",
        )
        tol_abs = st.number_input(
            "Toleransi Selisih Stok Minimal (Unit)",
            min_value=0.0,
            value=max(0.0, _safe_float(param.get("toleransi_stok_abs_default"), 0.0)),
            step=1.0,
            help="Batas minimal selisih dalam unit satuan dasar.",
        )
        tol_hari = st.number_input(
            "Toleransi Beda Hari Pemakaian Antar Lini",
            min_value=0,
            max_value=30,
            value=min(30, max(0, _safe_int(param.get("toleransi_tanggal_transfer_hari"), 1))),
            step=1,
            help="Beda hari maksimal antara catatan keluar dan masuk.",
        )

    with col2:
        tol_qty_persen = st.number_input(
            "Toleransi Beda Jumlah Pemakaian (%)",
            min_value=0.0,
            max_value=100.0,
            value=min(100.0, max(0.0, _safe_float(param.get("toleransi_qty_transfer_persen"), 0.0))),
            step=0.5,
            help="Beda persentase jumlah keluar vs masuk yang ditoleransi.",
        )
        hk_val = str(param.get("hitung_kerugian_selisih_stok", "ya")).strip().lower()
        hitung_kerugian = st.selectbox(
            "Masukkan Kerugian Selisih Stok ke Biaya?",
            options=["ya", "tidak"],
            index=0 if hk_val == "ya" else 1,
        )
        harga_default = st.number_input(
            "Harga Pasar Cadangan (Rp)",
            min_value=0.0,
            value=max(0.0, _safe_float(param.get("harga_transfer_pasar_default"), 0.0)),
            step=1000.0,
            help="Dipakai jika tidak ada transaksi penjualan luar pada bulan tersebut.",
        )

    st.markdown("---")
    st.markdown("#### Aturan Pembagian Biaya Bersama ke 4 Lini")

    if not alokasi_df.empty:
        alokasi_edit = st.data_editor(
            alokasi_df,
            column_config={
                "jenis_biaya": st.column_config.TextColumn("Keterangan Biaya"),
                "kunci": st.column_config.SelectboxColumn(
                    "Cara Bagi",
                    options=list(KUNCI_ALOKASI_VALID),
                    help="MANUAL: pakai bobot %. PENDAPATAN: sesuai proporsi penjualan. SAMA_RATA: 25% tiap lini.",
                ),
                "bobot_ayam": st.column_config.NumberColumn("Bobot AYAM (%)", min_value=0, max_value=100),
                "bobot_telur": st.column_config.NumberColumn("Bobot TELUR (%)", min_value=0, max_value=100),
                "bobot_pakan": st.column_config.NumberColumn("Bobot PAKAN (%)", min_value=0, max_value=100),
                "bobot_vitamin": st.column_config.NumberColumn("Bobot VITAMIN (%)", min_value=0, max_value=100),
            },
            width="stretch",
            key="alokasi_editor",
            num_rows="dynamic",
        )
    else:
        st.info("Belum ada aturan pembagian biaya. Tambahkan baris atau isi di sheet Pengaturan_Sistem.")
        alokasi_edit = pd.DataFrame(
            columns=["jenis_biaya", "kunci", "bobot_ayam", "bobot_telur", "bobot_pakan", "bobot_vitamin"]
        )

    alokasi_clean = _bersihkan_alokasi_df(alokasi_edit)
    if not alokasi_clean.empty and "kunci" in alokasi_clean.columns:
        for _, r in alokasi_clean[alokasi_clean["kunci"] == "MANUAL"].iterrows():
            total_b = sum(
                _safe_float(r.get(c), 0.0)
                for c in ["bobot_ayam", "bobot_telur", "bobot_pakan", "bobot_vitamin"]
            )
            if abs(total_b - 100) > 0.1:
                st.warning(f"Total bobot untuk '{r.get('jenis_biaya', '?')}' saat ini {total_b:.1f}%, harus 100%.")

    st.markdown("---")
    col_btn, _ = st.columns([1, 2])
    with col_btn:
        hitung_ulang = st.button(
            "Simpan & Hitung Ulang Semua",
            type="primary",
            width="stretch",
        )

    if hitung_ulang:
        param_baru = {
            "toleransi_stok_persen": str(tol_persen),
            "toleransi_stok_abs_default": str(tol_abs),
            "toleransi_tanggal_transfer_hari": str(int(tol_hari)),
            "toleransi_qty_transfer_persen": str(tol_qty_persen),
            "hitung_kerugian_selisih_stok": hitung_kerugian,
            "harga_transfer_pasar_default": str(harga_default),
        }
        try:
            _simpan_param(param_baru)
            _simpan_alokasi_config(alokasi_clean)
        except Exception as e:
            st.error(f"Gagal menyimpan pengaturan: {e}")
            return

        with st.spinner("Sedang menghitung ulang seluruh data..."):
            conn2 = get_connection(DB_PATH)
            try:
                exec_sql(conn2, "DELETE FROM hasil_anomali")
                exec_sql(conn2, "DELETE FROM hasil_laba")
                exec_sql(conn2, "DELETE FROM hasil_alokasi")
                commit_conn(conn2)

                n_stok = jalankan_rekonsiliasi_stok(conn2)
                n_tr = jalankan_rekonsiliasi_transfer(conn2)
                n_al = jalankan_alokasi(conn2)
                konsisten, pesan_k = jalankan_hitung_laba(conn2)

                st.session_state["konsistensi_laba"] = konsisten
                st.session_state["pesan_konsistensi"] = pesan_k
                st.session_state["param_success_msg"] = (
                    f"[Berhasil] Perhitungan diperbarui: {n_stok} catatan stok, {n_tr} catatan pemakaian antar lini, {n_al} pembagian biaya."
                )
                st.cache_data.clear()
                st.rerun()
            except Exception as e:
                rollback_conn(conn2)
                st.error(f"Gagal menghitung ulang: {e}")
            finally:
                close_conn(conn2)

    st.markdown("---")
    st.markdown("#### Simulasi Perubahan Keuntungan (Harga Modal vs Harga Pasar)")
    conn3 = get_connection(DB_PATH)
    try:
        laba_pokok = read_sql_df(
            "SELECT lini, SUM(laba_rekonsiliasi) AS laba_pokok FROM hasil_laba WHERE skenario='POKOK' GROUP BY lini",
            conn3,
        )
        laba_pasar = read_sql_df(
            "SELECT lini, SUM(laba_rekonsiliasi) AS laba_pasar FROM hasil_laba WHERE skenario='PASAR' GROUP BY lini",
            conn3,
        )

        if not laba_pokok.empty and not laba_pasar.empty:
            merged = laba_pokok.merge(laba_pasar, on="lini", how="outer").fillna(0)
            merged["perubahan"] = merged["laba_pasar"] - merged["laba_pokok"]
            merged["perubahan_persen"] = merged.apply(
                lambda r: (r["perubahan"] / r["laba_pokok"] * 100) if r["laba_pokok"] != 0 else None,
                axis=1,
            )
            st.dataframe(
                pd.DataFrame({
                    "Lini Usaha": merged["lini"],
                    "Keuntungan (Harga Modal)": merged["laba_pokok"].apply(format_rupiah),
                    "Keuntungan (Harga Pasar)": merged["laba_pasar"].apply(format_rupiah),
                    "Selisih Dampak": merged["perubahan"].apply(format_rupiah),
                    "Perubahan (%)": merged["perubahan_persen"].apply(
                        lambda x: f"{x:+.1f}%" if x is not None and not pd.isna(x) else "-"
                    ),
                }),
                width="stretch",
                hide_index=True,
            )
    except Exception as e:
        rollback_conn(conn3)
        st.info(f"Data simulasi belum tersedia: {e}")
    finally:
        close_conn(conn3)
