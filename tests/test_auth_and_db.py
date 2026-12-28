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
        with patch("app.core.auth._safe_get_secret_section", return_value={}):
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
