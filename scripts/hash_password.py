"""
hash_password.py — Generator hash SHA-256 untuk Secrets Streamlit Community Cloud.
Contoh pemakaian:
    venv\\Scripts\\python.exe scripts/hash_password.py "PasswordRahasia123"
"""

from __future__ import annotations

import argparse
import getpass
import hashlib


def main() -> None:
    parser = argparse.ArgumentParser(description="Buat hash SHA-256 password untuk secrets.toml")
    parser.add_argument("password", nargs="?", help="Password teks polos (kosongkan untuk input tersembunyi)")
    parser.add_argument("--salt", default="", help="Opsional salt tambahan")
    args = parser.parse_args()

    pwd = args.password if args.password is not None else getpass.getpass("Masukkan password: ")
    digest = hashlib.sha256(f"{args.salt}{pwd}".encode("utf-8")).hexdigest()
    hasil = f"{args.salt}${digest}" if args.salt else digest
    print(hasil)


if __name__ == "__main__":
    main()
