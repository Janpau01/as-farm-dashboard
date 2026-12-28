"""
db.py — Abstraksi koneksi database dual-mode (Supabase PostgreSQL / fallback SQLite lokal).
Kompatibel dengan SQLAlchemy Connection maupun sqlite3.Connection langsung.
"""

from __future__ import annotations

import logging
import os
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Set, Tuple, Union

import pandas as pd

logger = logging.getLogger(__name__)

DB_PATH: Path = Path(__file__).resolve().parent.parent.parent / "data" / "app.db"

_ENGINE_CACHE: Dict[str, Any] = {}


def _safe_get_secret_section(section: str) -> Dict[str, Any]:
    """Ambil section dari st.secrets secara aman tanpa gagal saat berjalan offline/testing."""
    try:
        import streamlit as st
        if hasattr(st, "secrets") and section in st.secrets:
            sec = st.secrets[section]
            return dict(sec)
    except Exception:
        pass
    return {}


def _normalize_pg_url(url: str) -> str:
    """Normalisasi awalan URL PostgreSQL agar konsisten memakai driver psycopg (psycopg3)."""
    clean = str(url or "").strip()
    for prefix in ("postgres://", "postgresql://", "postgresql+psycopg2://", "postgresql+psycopg://"):
        if clean.startswith(prefix):
            return "postgresql+psycopg://" + clean[len(prefix):]
    return clean


def get_database_url() -> Optional[str]:
    """Ambil URL database PostgreSQL/Supabase dari st.secrets['database']['url'] atau env."""
    sec = _safe_get_secret_section("database")
    url = str(sec.get("url", "") or os.environ.get("AS_FARM_DATABASE_URL", "")).strip()
    if not url:
        return None
    return _normalize_pg_url(url)


def _is_default_db_target(db_path: Optional[Union[Path, str]]) -> bool:
    """True jika target mengarah ke database utama aplikasi (bukan file uji tmp_path)."""
    if db_path is None:
        return True
    try:
        return Path(db_path).resolve() == DB_PATH.resolve()
    except Exception:
        return str(db_path) == str(DB_PATH)


def is_postgres_mode(db_path: Optional[Union[Path, str]] = DB_PATH) -> bool:
    """True jika aplikasi aktif terhubung ke PostgreSQL/Supabase."""
    return bool(get_database_url()) and _is_default_db_target(db_path)


def _get_pg_engine(url: str):
    """Bangun atau ambil ulang SQLAlchemy Engine untuk PostgreSQL/Supabase."""
    norm_url = _normalize_pg_url(url)
    if norm_url in _ENGINE_CACHE:
        return _ENGINE_CACHE[norm_url]
    try:
        from sqlalchemy import create_engine

        connect_args: Dict[str, Any] = {
            # Wajib dinonaktifkan untuk kompatibilitas Supabase Transaction Pooler (port 6543 / PgBouncer)
            "prepare_threshold": None,
        }
        if "sslmode=" not in norm_url and "localhost" not in norm_url and "127.0.0.1" not in norm_url:
            connect_args["sslmode"] = "require"

        engine = create_engine(
            norm_url,
            pool_pre_ping=True,
            pool_recycle=300,
            connect_args=connect_args,
        )
    except ImportError as exc:
        raise RuntimeError(
            "Package 'sqlalchemy' atau 'psycopg[binary]' belum terpasang. "
            "Jalankan: pip install sqlalchemy 'psycopg[binary]'"
        ) from exc
    _ENGINE_CACHE[norm_url] = engine
    return engine


def get_connection(db_path: Optional[Union[Path, str]] = DB_PATH):
    """
    Buat dan kembalikan koneksi database:
    - Supabase/PostgreSQL via SQLAlchemy bila st.secrets['database']['url'] tersedia dan target default.
    - SQLite lokal (data/app.db atau db_path khusus) sebagai fallback offline.
    """
    if is_postgres_mode(db_path):
        url = get_database_url()
        assert url is not None
        engine = _get_pg_engine(url)
        return engine.connect()

    target = Path(db_path) if db_path is not None else DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target))
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=OFF;")
    return conn


def get_dialect(conn: Any) -> str:
    """Identifikasi dialek koneksi ('postgresql' atau 'sqlite')."""
    if isinstance(conn, sqlite3.Connection):
        return "sqlite"
    if hasattr(conn, "dialect"):
        name = str(getattr(conn.dialect, "name", "sqlite")).lower()
        if "postgres" in name:
            return "postgresql"
        return name
    if hasattr(conn, "engine") and hasattr(conn.engine, "dialect"):
        name = str(getattr(conn.engine.dialect, "name", "sqlite")).lower()
        if "postgres" in name:
            return "postgresql"
        return name
    return "sqlite"


@contextmanager
def borrow_connection(db_or_conn: Any) -> Iterator[Any]:
    """Pinjam koneksi yang sudah ada atau buka koneksi baru dan tutup otomatis setelah selesai."""
    if isinstance(db_or_conn, sqlite3.Connection) or (
        hasattr(db_or_conn, "execute") and hasattr(db_or_conn, "commit")
    ):
        yield db_or_conn
        return

    conn = get_connection(db_or_conn)
    try:
        yield conn
    finally:
        close_conn(conn)


def commit_conn(conn: Any) -> None:
    """Commit transaksi secara aman untuk sqlite3 maupun SQLAlchemy Connection."""
    if hasattr(conn, "commit"):
        conn.commit()


def rollback_conn(conn: Any) -> None:
    """Rollback transaksi secara aman untuk sqlite3 maupun SQLAlchemy Connection."""
    try:
        if hasattr(conn, "rollback"):
            conn.rollback()
    except Exception:
        pass


def close_conn(conn: Any) -> None:
    """Tutup koneksi database secara aman."""
    try:
        if hasattr(conn, "close"):
            conn.close()
    except Exception:
        pass


def adapt_sql(sql: str, dialect: str) -> str:
    """Sesuaikan sintaks SQL agar kompatibel pada SQLite maupun PostgreSQL."""
    if dialect != "postgresql":
        return sql

    out = re.sub(
        r"INTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT",
        "SERIAL PRIMARY KEY",
        sql,
        flags=re.IGNORECASE,
    )
    out = re.sub(
        r"DEFAULT\s*\(\s*datetime\s*\(\s*'now'\s*,\s*'localtime'\s*\)\s*\)",
        "DEFAULT CURRENT_TIMESTAMP",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(
        r"GROUP_CONCAT\s*\(\s*([^,()]+?)\s*,\s*([^)]+?)\s*\)",
        r"STRING_AGG(CAST(\1 AS TEXT), \2)",
        out,
        flags=re.IGNORECASE,
    )
    return out


def _convert_qmark_to_named(sql: str, params: Optional[Sequence[Any]]) -> Tuple[str, Dict[str, Any]]:
    """Konversi placeholder '?' ke named parameters :p0, :p1,... untuk SQLAlchemy text()."""
    if not params:
        return sql, {}

    out_chars: List[str] = []
    param_dict: Dict[str, Any] = {}
    in_single_quote = False
    p_idx = 0
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'":
            out_chars.append(ch)
            if in_single_quote and i + 1 < n and sql[i + 1] == "'":
                out_chars.append("'")
                i += 2
                continue
            in_single_quote = not in_single_quote
        elif ch == "?" and not in_single_quote:
            key = f"p{p_idx}"
            out_chars.append(f":{key}")
            if p_idx < len(params):
                param_dict[key] = params[p_idx]
            p_idx += 1
        else:
            out_chars.append(ch)
        i += 1

    return "".join(out_chars), param_dict


def exec_sql(conn: Any, sql: str, params: Optional[Union[Tuple[Any, ...], List[Any], Dict[str, Any]]] = None):
    """Eksekusi perintah SQL dengan penyesuaian dialek & parameter otomatis."""
    dialect = get_dialect(conn)
    adapted = adapt_sql(sql, dialect)

    if dialect == "postgresql" and adapted.strip().upper().startswith("PRAGMA"):
        return None

    if isinstance(conn, sqlite3.Connection):
        if params is not None:
            return conn.execute(adapted, params)
        return conn.execute(adapted)

    from sqlalchemy import text
    if isinstance(params, dict):
        return conn.execute(text(adapted), params)
    sa_sql, sa_params = _convert_qmark_to_named(adapted, params)
    if sa_params:
        return conn.execute(text(sa_sql), sa_params)
    return conn.execute(text(sa_sql))


def fetchone_sql(conn: Any, sql: str, params: Optional[Union[Tuple[Any, ...], List[Any], Dict[str, Any]]] = None):
    """Eksekusi query dan ambil satu baris hasil."""
    res = exec_sql(conn, sql, params)
    if res is None:
        return None
    return res.fetchone()


def fetchall_sql(conn: Any, sql: str, params: Optional[Union[Tuple[Any, ...], List[Any], Dict[str, Any]]] = None) -> List[Any]:
    """Eksekusi query dan ambil seluruh baris hasil."""
    res = exec_sql(conn, sql, params)
    if res is None:
        return []
    return list(res.fetchall())


def read_sql_df(
    sql: str,
    db_or_conn: Any,
    params: Optional[Union[Tuple[Any, ...], List[Any], Dict[str, Any]]] = None,
) -> pd.DataFrame:
    """Jalankan SELECT query dan kembalikan DataFrame secara aman di SQLite maupun PostgreSQL."""
    with borrow_connection(db_or_conn) as conn:
        dialect = get_dialect(conn)
        adapted = adapt_sql(sql, dialect)

        if isinstance(conn, sqlite3.Connection):
            if params is not None:
                return pd.read_sql_query(adapted, conn, params=params)
            return pd.read_sql_query(adapted, conn)

        res = exec_sql(conn, adapted, params)
        if res is None:
            return pd.DataFrame()
        rows = res.fetchall()
        cols = list(res.keys())
        return pd.DataFrame(rows, columns=cols)


def write_df(
    df: Optional[pd.DataFrame],
    table_name: str,
    conn: Any,
    if_exists: str = "append",
) -> None:
    """Tulis DataFrame ke tabel SQLite atau PostgreSQL."""
    if df is None or df.empty:
        return
    dialect = get_dialect(conn)
    if dialect == "postgresql":
        df.to_sql(
            table_name,
            conn,
            if_exists=if_exists,
            index=False,
            method="multi",
            chunksize=500,
        )
    else:
        df.to_sql(table_name, conn, if_exists=if_exists, index=False)


def list_tables(conn: Any) -> Set[str]:
    """Daftar nama tabel yang ada pada database aktif."""
    dialect = get_dialect(conn)
    if dialect == "postgresql":
        rows = fetchall_sql(
            conn,
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'",
        )
    else:
        rows = fetchall_sql(
            conn,
            "SELECT name FROM sqlite_master WHERE type='table'",
        )
    return {str(r[0]) for r in rows if r and r[0]}


def ensure_column(conn: Any, table_name: str, col_name: str, col_type: str = "TEXT") -> None:
    """Tambahkan kolom bila belum ada (aman untuk SQLite dan PostgreSQL)."""
    if table_name not in list_tables(conn):
        return
    dialect = get_dialect(conn)
    if dialect == "postgresql":
        rows = fetchall_sql(
            conn,
            "SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=?",
            (table_name,),
        )
        cols = {str(r[0]) for r in rows}
    else:
        rows = fetchall_sql(conn, f"PRAGMA table_info({table_name})")
        cols = {str(r[1]) for r in rows}

    if cols and col_name not in cols:
        exec_sql(conn, f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type}")
