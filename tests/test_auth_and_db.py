"""
test_auth_and_db.py — Pengujian abstraksi dual-mode DB (SQLite/PostgreSQL),
autentikasi SHA-256, gerbang Login/Logout, dan keutuhan 4 menu utama.
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.auth import hash_password, verify_credentials
from app.core.db import (
    DB_PATH,
    _convert_qmark_to_named,
    adapt_sql,
    get_database_url,
    is_postgres_mode,
)


class TestDualModeDB:
    """Uji translasi SQL PostgreSQL dan deteksi mode database."""

    def test_adapt_sql_postgresql(self) -> None:
        ddl = (
            "CREATE TABLE IF NOT EXISTS x ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "dibuat_pada TEXT DEFAULT (datetime('now','localtime')))"
        )
        pg_ddl = adapt_sql(ddl, "postgresql")
        assert "SERIAL PRIMARY KEY" in pg_ddl
        assert "DEFAULT CURRENT_TIMESTAMP" in pg_ddl
        assert "AUTOINCREMENT" not in pg_ddl

        q_gc = "SELECT GROUP_CONCAT(_row, '|') AS rows FROM fact_stok"
        pg_gc = adapt_sql(q_gc, "postgresql")
        assert "STRING_AGG(CAST(_row AS TEXT), '|')" in pg_gc

    def test_convert_qmark_mengabaikan_literal_string(self) -> None:
        sql = "SELECT * FROM fact_stok WHERE keterangan = 'apa?' AND id_item = ? AND periode = ?"
        sa_sql, params = _convert_qmark_to_named(sql, ("PAK001", "2024-01"))
        assert sa_sql == "SELECT * FROM fact_stok WHERE keterangan = 'apa?' AND id_item = :p0 AND periode = :p1"
        assert params == {"p0": "PAK001", "p1": "2024-01"}

    def test_normalisasi_postgres_url_dan_isolation_tmp_path(self, tmp_path: Path) -> None:
        expected = "postgresql+psycopg://user:pass@host.supabase.com:6543/postgres"
        for raw_prefix in ("postgres://", "postgresql://", "postgresql+psycopg2://", "postgresql+psycopg://"):
            with patch(
                "app.core.db._safe_get_secret_section",
                return_value={"url": f"{raw_prefix}user:pass@host.supabase.com:6543/postgres"},
            ):
                assert get_database_url() == expected
                assert is_postgres_mode(DB_PATH) is True
                # Path khusus pytest tetap memakai SQLite lokal agar tidak menyentuh Supabase
                assert is_postgres_mode(tmp_path / "unit.db") is False


class TestAuthSHA256:
    """Uji hashing SHA-256 dan verifikasi kredensial."""

    def test_hash_dan_verify_dev_fallback(self) -> None:
        with patch("app.core.auth._safe_get_secret_section", return_value={}), patch(
            "app.core.auth.is_postgres_mode", return_value=False
        ):
            ok, uname, name = verify_credentials("admin", "admin123")
            assert ok is True
            assert uname == "admin"
            assert "A&S Farm" in name

            ok_bad, _, _ = verify_credentials("admin", "salah")
            assert ok_bad is False

            ok_unknown, _, _ = verify_credentials("tidak_ada", "admin123")
            assert ok_unknown is False

    def test_secrets_multi_user_dan_salted_hash(self) -> None:
        salted = hash_password("rahasiaKu!", salt="asfarm2026")
        plain = hash_password("petugas123")
        mock_sec = {
            "users": {
                "pemilik": {"password_hash": salted, "display_name": "Pemilik Utama"},
                "petugas": {"password_hash": plain, "display_name": "Petugas Kandang"},
            }
        }
        with patch("app.core.auth._safe_get_secret_section", return_value=mock_sec):
            ok1, u1, n1 = verify_credentials("pemilik", "rahasiaKu!")
            assert ok1 is True and u1 == "pemilik" and n1 == "Pemilik Utama"

            ok2, u2, n2 = verify_credentials("petugas", "petugas123")
            assert ok2 is True and u2 == "petugas" and n2 == "Petugas Kandang"

            ok_fail, _, _ = verify_credentials("pemilik", "salah")
            assert ok_fail is False


class TestLoginDanMenuAppTest:
    """Uji alur Login -> Auto-load -> 4 Menu -> Logout menggunakan Streamlit AppTest."""

    def test_login_gate_lalu_masuk_dan_keluar(self) -> None:
        with patch("app.core.db._safe_get_secret_section", return_value={}), patch(
            "app.core.auth._safe_get_secret_section", return_value={}
        ):
            at = AppTest.from_file(str(PROJECT_ROOT / "app" / "app.py"), default_timeout=20)
            at.run()
            assert not at.exception
            assert at.session_state["authenticated"] is False

            # Login gagal dengan password salah
            at.text_input(key="login_username").set_value("admin")
            at.text_input(key="login_password").set_value("salah")
            at.button[0].click()  # form submit button 'Masuk'
            at.run()
            assert not at.exception
            assert at.session_state["authenticated"] is False
            assert len(at.error) >= 1

            # Login berhasil dengan kredensial valid
            at.text_input(key="login_username").set_value("admin")
            at.text_input(key="login_password").set_value("admin123")
            at.button[0].click()
            at.run()
            assert not at.exception
            assert at.session_state["authenticated"] is True
            assert at.session_state["data_siap"] is True

            # Klik tombol Keluar (Logout) di sidebar
            logout_btns = [b for b in at.sidebar.button if b.label == "Keluar"]
            assert len(logout_btns) == 1
            logout_btns[0].click()
            at.run()
            assert not at.exception
            assert at.session_state["authenticated"] is False


class TestPostgresTransactionSafetyDanEmptyStateHTML:
    """Uji regresi Bug 1 (PostgreSQL InFailedSqlTransaction) & Bug 2 (HTML Empty State)."""

    def test_empty_state_html_tanpa_indentasi_code_block(self) -> None:
        from app.core.ui_theme import render_empty_state

        captured = []
        with patch("app.core.ui_theme.st.markdown", side_effect=lambda body, **kw: captured.append((body, kw))):
            render_empty_state()

        assert len(captured) == 1
        html, kw = captured[0]
        assert kw.get("unsafe_allow_html") is True
        assert "Belum Ada Data yang Diproses" in html
        assert "Kelola Data" in html
        for forbidden in ("Langkah 1", "Langkah 2", "Langkah 3", "[Belum Ada Data]"):
            assert forbidden not in html
        # Tidak boleh ada baris kosong di dalam blok HTML maupun baris berindentasi >=4 spasi
        assert "\n\n" not in html
        for ln in html.splitlines():
            assert not ln.startswith("    "), f"Ditemukan baris HTML berindentasi >=4 spasi: {ln!r}"

    def test_urutan_sidebar_dan_toggle_tema_ringkas(self) -> None:
        with patch("app.core.db._safe_get_secret_section", return_value={}), patch(
            "app.core.auth._safe_get_secret_section", return_value={}
        ):
            at = AppTest.from_file(str(PROJECT_ROOT / "app" / "app.py"), default_timeout=20)
            at.run()
            at.text_input(key="login_username").set_value("admin")
            at.text_input(key="login_password").set_value("admin123")
            at.button[0].click()
            at.run()
            assert not at.exception
            assert at.session_state["authenticated"] is True

            # Brand harus muncul di markdown sidebar pertama sebelum filter/footer
            sidebar_mds = [m.value for m in at.sidebar.markdown]
            assert any("A&amp;S FARM" in v for v in sidebar_mds)
            assert "A&amp;S FARM" in sidebar_mds[0]
            # Pengaturan tema ringkas berada di sidebar bawah sebagai toggle Mode Gelap
            toggles = [t for t in at.sidebar.toggle if t.label == "Mode Gelap"]
            assert len(toggles) == 1
            toggles[0].set_value(True).run()
            assert not at.exception
            assert at.session_state["tema_tampilan"] == "Gelap"

    def test_audit_fixes_empty_sheet_inf_fail_closed_dan_report(self, tmp_path: Path) -> None:
        import io
        import sqlite3
        import pandas as pd
        from app.core import etl, formatting, report, validator

        # 1. Sheet Cek_Stok_Fisik & Pengaturan_Sistem kosong (header only) lolos validasi_struktur
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as w:
            pd.DataFrame(
                columns=["Kode_Barang", "Nama_Barang", "Lini_Usaha", "Satuan_Dasar"]
            ).to_excel(w, sheet_name="Daftar_Barang", index=False)
            pd.DataFrame(
                columns=["Tanggal", "Aktivitas", "Nama_Barang", "Jumlah", "Satuan"]
            ).to_excel(w, sheet_name="Catat_Harian", index=False)
            pd.DataFrame(
                columns=["Tanggal", "Keterangan_Biaya", "Nominal_Rp", "Untuk_Lini"]
            ).to_excel(w, sheet_name="Biaya_Operasional", index=False)
            pd.DataFrame(
                columns=["Tanggal_Cek", "Nama_Barang", "Stok_Fisik_Aktual", "Satuan"]
            ).to_excel(w, sheet_name="Cek_Stok_Fisik", index=False)
            pd.DataFrame(
                columns=["Parameter", "Nilai"]
            ).to_excel(w, sheet_name="Pengaturan_Sistem", index=False)

        sheets = etl.extract(buf.getvalue())
        hv = validator.validasi_struktur(sheets)
        assert hv.valid is True, [str(t) for t in hv.temuan]

        # 2. Formatting aman untuk inf / -inf
        assert formatting.format_rupiah(float("inf")) == "-"
        assert formatting.format_rupiah(float("-inf")) == "-"
        assert formatting.format_persen(float("inf")) == "-"
        assert formatting.singkat_rupiah(float("-inf")) == "-"
        assert formatting.safe_float("2,5", 0.0) == 2.5
        assert formatting.safe_float("abc", 1.5) == 1.5

        # 3. Auth fail-closed pada mode PostgreSQL bila [auth] kosong
        with patch("app.core.auth._safe_get_secret_section", return_value={}), patch(
            "app.core.auth.is_postgres_mode", return_value=True
        ):
            ok, _, _ = verify_credentials("admin", "admin123")
            assert ok is False

        # 4. Report Excel/PDF aman pada DB parsial tanpa InFailedSqlTransaction
        db_partial = tmp_path / "partial.db"
        conn = sqlite3.connect(str(db_partial))
        conn.execute(
            "CREATE TABLE hasil_laba (lini TEXT, periode TEXT, skenario TEXT, "
            "pendapatan_eksternal REAL, laba_rekonsiliasi REAL, selisih_laba REAL)"
        )
        conn.execute(
            "INSERT INTO hasil_laba VALUES ('AYAM', '2024-01', 'POKOK', 100000, 25000, 0)"
        )
        conn.commit()
        xl_bytes = report.buat_laporan_excel(conn)
        pdf_bytes = report.buat_laporan_pdf(conn)
        conn.close()
        assert len(xl_bytes) > 0 and len(pdf_bytes) > 0

    def test_get_connection_dan_load_aman_dari_infailed_transaction(self, tmp_path: Path) -> None:
        import sqlite3
        import pandas as pd
        from app.core import etl

        class _StrictTxProxy:
            """Simulasi perilaku PostgreSQL: error SQL meng-abort transaksi sampai rollback() dipanggil."""

            def __init__(self, inner: sqlite3.Connection) -> None:
                self._inner = inner
                self.aborted = False
                self.rollback_calls = 0

            def execute(self, sql, *args, **kwargs):
                if self.aborted:
                    raise RuntimeError("InFailedSqlTransaction: current transaction is aborted")
                try:
                    return self._inner.execute(sql, *args, **kwargs)
                except Exception:
                    self.aborted = True
                    raise

            def commit(self):
                if self.aborted:
                    raise RuntimeError("InFailedSqlTransaction: cannot commit aborted transaction")
                self._inner.commit()

            def rollback(self):
                self._inner.rollback()
                self.aborted = False
                self.rollback_calls += 1

            def close(self):
                self._inner.close()

            def __getattr__(self, item):
                return getattr(self._inner, item)

        db_file = tmp_path / "strict_pg_sim.db"
        raw_conn = sqlite3.connect(str(db_file))
        proxy = _StrictTxProxy(raw_conn)

        with patch("app.core.etl._db_get_connection", return_value=proxy):
            conn = etl.get_connection(db_file)
            assert proxy.aborted is False
            # Pastikan DROP TABLE IF EXISTS dim_item langsung berhasil tanpa InFailedSqlTransaction
            conn.execute("DROP TABLE IF EXISTS dim_item")
            conn.close()

        # Uji juga run_etl penuh pada database kosong memakai data template sederhana
        from app.templates.make_template_sederhana import buat_template_sederhana_excel

        excel_bytes = buat_template_sederhana_excel()
        sukses, pesan, total_rows = etl.run_etl(excel_bytes, db_file)
        assert sukses is True, pesan
        assert total_rows > 0
        assert isinstance(pd.read_excel, object)
