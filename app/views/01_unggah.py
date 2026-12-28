"""
01_unggah.py — Halaman 1: Unggah & Kualitas Data.
Mendukung Template Sederhana (4 sheet inti) dan Template Lengkap (10 sheet).
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.views.p01_unggah import render  # noqa: F401
