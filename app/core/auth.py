"""
auth.py — Utilitas autentikasi pengguna (SHA-256 + hmac.compare_digest) untuk A&S Farm.
Membaca kredensial dari st.secrets['auth'], dengan fallback dev lokal bila belum dikonfigurasi.
"""

from __future__ import annotations

import hashlib
import hmac
from typing import Any, Dict, Tuple

from app.core.db import _safe_get_secret_section, is_postgres_mode

_DEV_DEFAULT_USER = "admin"
_DEV_DEFAULT_NAME = "Pengelola A&S Farm (Mode Lokal)"
_DEV_DEFAULT_HASH = "240be518fabd2724ddb6f04eeb1da5967448d7e831c08c8fa822809f74c720a9"


def hash_password(password: str, salt: str = "") -> str:
    """Hasilkan hash SHA-256 hex untuk disimpan pada Secrets Streamlit Cloud."""
    raw = f"{salt}{password}".encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    return f"{salt}${digest}" if salt else digest


def _verify_hash(password: str, stored_hash: str) -> bool:
    """Verifikasi password terhadap hash SHA-256 menggunakan perbandingan konstan."""
    target = str(stored_hash or "").strip()
    if not target:
        return False

    if "$" in target:
        prefix, hex_part = target.split("$", 1)
        if prefix.lower() == "sha256":
            salt = ""
            expected = hex_part.strip().lower()
        else:
            salt = prefix
            expected = hex_part.strip().lower()
    else:
        salt = ""
        expected = target.lower()

    computed = hashlib.sha256(f"{salt}{password}".encode("utf-8")).hexdigest().lower()
    if len(computed) != len(expected):
        return False
    return hmac.compare_digest(computed, expected)


def has_auth_secrets() -> bool:
    """True jika st.secrets['auth'] telah dikonfigurasi."""
    sec = _safe_get_secret_section("auth")
    if not sec:
        return False
    if "users" in sec and isinstance(sec["users"], dict) and len(sec["users"]) > 0:
        return True
    return bool(sec.get("username") and sec.get("password_hash"))


def _load_users_map() -> Tuple[Dict[str, Dict[str, str]], bool]:
    """Muat daftar pengguna dari st.secrets['auth'] atau fallback dev lokal."""
    sec = _safe_get_secret_section("auth")
    users: Dict[str, Dict[str, str]] = {}

    if sec:
        raw_users = sec.get("users")
        if isinstance(raw_users, dict):
            for uname, info in raw_users.items():
                if isinstance(info, dict):
                    users[str(uname).strip()] = {
                        "password_hash": str(info.get("password_hash", "")).strip(),
                        "display_name": str(info.get("display_name") or info.get("name") or uname).strip(),
                    }
        elif sec.get("username") and sec.get("password_hash"):
            uname = str(sec["username"]).strip()
            users[uname] = {
                "password_hash": str(sec["password_hash"]).strip(),
                "display_name": str(sec.get("display_name") or sec.get("name") or uname).strip(),
            }

    if users:
        return users, False

    # Fail-closed pada mode cloud/PostgreSQL bila st.secrets['auth'] belum dikonfigurasi
    if is_postgres_mode():
        return {}, False

    return {
        _DEV_DEFAULT_USER: {
            "password_hash": _DEV_DEFAULT_HASH,
            "display_name": _DEV_DEFAULT_NAME,
        }
    }, True


def verify_credentials(username: str, password: str) -> Tuple[bool, str, str]:
    """
    Verifikasi username dan password.
    Return: (berhasil, username_kanonik, nama_tampilan).
    """
    uname = str(username or "").strip()
    pwd = str(password or "")
    if not uname or not pwd:
        return False, "", ""

    users, _ = _load_users_map()
    record = users.get(uname)
    if record is None:
        # Lakukan pembandingan dummy agar waktu respons konsisten
        _verify_hash(pwd, _DEV_DEFAULT_HASH)
        return False, "", ""

    if _verify_hash(pwd, record.get("password_hash", "")):
        return True, uname, record.get("display_name", uname)
    return False, "", ""
