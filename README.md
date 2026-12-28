# Dashboard Business Intelligence A&S Farm
## Rekonsiliasi Stok dan Laba Antar Lini Usaha Peternakan Ayam

Proyek Kerja Praktek: **"Pengembangan Interactive Business Intelligence Dashboard untuk Rekonsiliasi Stok dan Laba Antar Lini pada Usaha Peternakan Ayam A&S Farm"**

---

## 📌 Ringkasan Eksekutif & Konteks Bisnis
**A&S Farm** mengelola empat lini usaha utama (*profit centers*):
1. **AYAM**: Peternakan ayam broiler dan petelur (satuan: `ekor`).
2. **TELUR**: Produksi telur konsumsi, omega, dan fertil (satuan: `butir`).
3. **PAKAN**: Pengadaan dan pencampuran pakan ternak (satuan: `kg`).
4. **VITAMIN**: Pengadaan suplemen dan vitamin ternak (satuan: `liter`/`botol`).

Kandang, tenaga kerja, dan biaya umum diperlakukan sebagai **BIAYA BERSAMA** (*shared costs*) yang dialokasikan ke 4 lini.

### Masalah Utama yang Diselesaikan
Lini **PAKAN** dan **VITAMIN** bersifat *dual-use*: sebagian digunakan internal oleh lini **AYAM** dan **TELUR**, dan sebagian lagi dijual ke pihak luar. Kondisi ini memicu:
- Stok antar lini sering tidak sinkron karena mutasi tidak tercatat lengkap.
- Transfer antar lini (sisi `KELUAR` vs `MASUK`) banyak yang tidak berpasangan atau kuantitasnya berbeda.
- Laba per lini menjadi bias dan tidak dapat ditelusuri. Selisih antara laba yang dilaporkan pemilik dengan laba hasil rekonsiliasi disebut **Selisih Laba Rekonsiliasi** (*Profit Reconciliation Gap*).

Aplikasi ini dibangun menggunakan aturan eksplisit (*rule-based*, tanpa Machine Learning / cloud external API) yang berjalan 100% lokal di komputer pengguna.

---

## 🛠️ Tech Stack & Prasyarat
- **Python**: 3.11+ (diuji pada Python 3.13)
- **Framework Dashboard**: Streamlit (>=1.36.0, menggunakan `st.navigation` dan `st.Page`)
- **Manipulasi & Analisis Data**: Pandas, NumPy
- **Visualisasi Interaktif**: Plotly (Grafik Batang Stacked, Garis, Donut, Diagram Alir Sankey, Waterfall)
- **Penyimpanan Data Lokal**: SQLite (`sqlite3` bawaan Python)
- **Otomasi Dokumen & Laporan**: OpenPyXL, XlsxWriter, ReportLab (PDF generator)
- **Pengujian & Evaluasi**: Pytest

---

## 📁 Struktur Direktori Proyek
```text
as_farm_dashboard/
├── app/
│   ├── app.py                     # Entry point utama, st.navigation, global sidebar, filter
│   ├── views/                     # 8 halaman Streamlit (01_unggah.py s/d 08_ekspor.py)
│   │   ├── 01_unggah.py           # Unggah Excel & tabel temuan kualitas data
│   │   ├── 02_ringkasan.py        # KPI Eksekutif, tren pendapatan & laba
│   │   ├── 03_kartu_lini.py       # Kartu performa 4 lini & rasio internal vs eksternal
│   │   ├── 04_rekonsiliasi_stok.py# Tabel selisih stok teoretis vs fisik & drill-down
│   │   ├── 05_transfer.py         # Diagram Sankey aliran transfer & pencocokan KELUAR-MASUK
│   │   ├── 06_laba.py             # Laba dilaporkan vs rekonsiliasi, Waterfall, toggle POKOK/PASAR
│   │   ├── 07_parameter.py        # Editor parameter, alokasi biaya bersama & analisis sensitivitas
│   │   └── 08_ekspor.py           # Ekspor laporan multi-sheet Excel & PDF formal
│   ├── core/                      # Logika murni Python (terpisah dari Streamlit)
│   │   ├── schema.py              # Definisi skema tabel, sheet, enum, konstanta warna
│   │   ├── validator.py           # Validasi struktur sheet & kualitas data
│   │   ├── etl.py                 # Extract, Transform, Load ke database SQLite
│   │   ├── reconcile_stock.py     # Rekonsiliasi stok teoretis (Anomali A & C)
│   │   ├── reconcile_transfer.py  # Pencocokan transfer internal (Anomali B)
│   │   ├── allocation.py          # Alokasi biaya bersama (MANUAL, PENDAPATAN, SAMA_RATA)
│   │   ├── profit.py              # Perhitungan laba per lini (skenario POKOK & PASAR)
│   │   ├── report.py              # Generator berkas Excel dan PDF
│   │   └── formatting.py          # Utilitas format Rupiah (titik), tanggal, warna hex
│   ├── templates/
│   │   └── make_template.py       # Pembuat template Excel kosong siap pakai
│   └── data/                      # app.db (SQLite) & berkas sample
├── scripts/
│   ├── generate_sample_data.py    # Generator data contoh realistis (36 kasus anomali)
│   └── evaluate_detection.py      # Evaluasi deteksi recall & presisi vs ground truth
├── tests/
│   ├── conftest.py                # Fixtures database SQLite & mock DataFrame
│   └── test_core.py               # 42 pengujian unit pytest
├── requirements.txt
└── README.md
```

---

## 🚀 Panduan Instalasi & Menjalankan Aplikasi

### 1. Kloning & Persiapan Environment
Pastikan Python 3.11+ sudah terpasang di komputer Anda.
```bash
# Pindah ke direktori proyek
cd as_farm_dashboard

# Buat virtual environment (opsional namun disarankan)
python -m venv venv

# Aktifkan virtual environment
# Windows (PowerShell):
.\venv\Scripts\Activate.ps1
# Linux / macOS:
source venv/bin/activate
```

### 2. Pasang Dependensi
```bash
pip install -r requirements.txt
```

### 3. Generate Data Contoh & Ground Truth (Opsional jika ingin membuat ulang)
```bash
python scripts/generate_sample_data.py
```
Perintah ini akan membuat:
- `data/sample/data_contoh_as_farm.xlsx` (berkas Excel realistis 3 bulan data)
- `data/sample/ground_truth_anomali.csv` (daftar 36 anomali terkendali)

### 4. Jalankan Dashboard Streamlit
```bash
streamlit run app/app.py
```
Aplikasi otomatis terbuka di peramban web pada alamat `http://localhost:8501`.

---

## 📊 Skema Berkas Excel Input (.xlsx)

Setiap sheet dilengkapi kolom internal `_row` (nomor baris asli pada Excel) untuk kebutuhan drill-down dan audit jejak data:

| No | Sheet | Kolom Wajib / Spesifikasi | Keterangan |
|---|---|---|---|
| 1 | `master_item` | `id_item`, `nama_item`, `lini`, `kategori`, `satuan_dasar` | Lini: `AYAM`, `TELUR`, `PAKAN`, `VITAMIN` |
| 2 | `konversi_satuan` | `id_item`, `satuan`, `faktor_ke_dasar` | Contoh: 1 karung = 50 kg, 1 tray = 30 butir |
| 3 | `transaksi_stok` | `tanggal`, `id_item`, `jenis_transaksi`, `qty`, `satuan`, `nilai`, `lini_tujuan`, `no_ref`, `keterangan` | `jenis_transaksi`: `BELI`, `PRODUKSI`, `JUAL`, `PAKAI_INTERNAL`, `TRANSFER_MASUK`, `TRANSFER_KELUAR`, `SUSUT`. `lini_tujuan` wajib diisi saat `PAKAI_INTERNAL`. |
| 4 | `transfer_antar_lini` | `tanggal`, `id_item`, `qty`, `satuan`, `lini_asal`, `lini_tujuan`, `sisi`, `no_ref`, `nilai` | `sisi`: `KELUAR` atau `MASUK` (Opsional, default dipakai jika kosong) |
| 5 | `penjualan` | `tanggal`, `id_item`, `qty`, `satuan`, `harga_satuan`, `pembeli_tipe` | `pembeli_tipe`: `LUAR` atau `INTERNAL` |
| 6 | `biaya` | `tanggal`, `jenis_biaya`, `nilai`, `lini_penanggung` | `lini_penanggung`: `AYAM`, `TELUR`, `PAKAN`, `VITAMIN`, `BERSAMA` |
| 7 | `stock_opname` | `tanggal`, `id_item`, `qty_fisik`, `satuan` | Hasil perhitungan fisik berkala |
| 8 | `alokasi_biaya` | `jenis_biaya`, `kunci`, `bobot_ayam`, `bobot_telur`, `bobot_pakan`, `bobot_vitamin` | `kunci`: `MANUAL`, `PENDAPATAN`, `SAMA_RATA` (Opsional) |
| 9 | `parameter` | `parameter`, `nilai`, `keterangan` | Toleransi stok, tanggal, persentase, skenario transfer |
| 10 | `laba_dilaporkan` | `periode`, `lini`, `laba` | Laba yang dilaporkan pemilik sebelum rekonsiliasi |

---

## 📐 Rumus & Aturan Rekonsiliasi

### A. Rekonsiliasi Stok per Item (Anomali A)
Dihitung untuk setiap pasangan `stock_opname` berurutan pada item yang sama:
$$\text{Stok Teoretis} = \text{Stok Awal} + \text{BELI} + \text{PRODUKSI} + \text{TRANSFER\_MASUK} - \text{JUAL} - \text{PAKAI\_INTERNAL} - \text{TRANSFER\_KELUAR} - \text{SUSUT}$$
$$\text{Selisih Stok} = \text{Stok Fisik} - \text{Stok Teoretis}$$

**Ambang Batas Toleransi**:
$$\text{Ambang} = \max\left(\frac{\text{toleransi\_persen}}{100} \times |\text{Stok Teoretis}|, \text{toleransi\_abs}\right)$$

Jika $|\text{Selisih Stok}| > \text{Ambang}$, dicatat sebagai **Anomali A (SELISIH_STOK)** dengan klasifikasi:
- **RENDAH**: $|\text{Selisih}| \le 2 \times \text{Ambang}$
- **SEDANG**: $2 \times \text{Ambang} < |\text{Selisih}| \le 5 \times \text{Ambang}$
- **TINGGI**: $|\text{Selisih}| > 5 \times \text{Ambang}$

### B. Pencocokan Transfer Antar Lini (Anomali B)
Pencocokan *greedy* antara baris `sisi=KELUAR` dan `sisi=MASUK`:
- `id_item`, `lini_asal`, dan `lini_tujuan` harus sama.
- $|\text{Tanggal MASUK} - \text{Tanggal KELUAR}| \le \text{toleransi\_tanggal\_hari}$ (default: 1 hari).
- $|\text{Qty MASUK} - \text{Qty KELUAR}| \le \text{toleransi\_qty\_persen}$ (default: 0%).
- Satu transaksi `KELUAR` hanya boleh dipasangkan dengan tepat satu `MASUK`.

Jika tidak berpasangan $\rightarrow$ **Anomali B1** (*tidak ada pasangan*).  
Jika berpasangan tapi beda kuantitas $\rightarrow$ **Anomali B2** (*qty beda*).

### C. Mixed-Inventory Anomaly (Anomali C)
Terdeteksi jika salah satu dari kondisi berikut terpenuhi:
1. Satuan transaksi tidak ada di tabel `konversi_satuan` atau tidak dapat dikonversi.
2. Transaksi suatu item tercatat di lini yang berbeda dari definisi di `master_item`.
3. Item yang sama muncul dengan kategori yang berbeda.
4. Saldo berjalan (*running balance*) per item bernilai negatif akibat kombinasi `JUAL` + `PAKAI_INTERNAL` melebihi stok tersedia.

### D. Alokasi Biaya Bersama
Biaya dengan `lini_penanggung = 'BERSAMA'` dialokasikan ke 4 lini menurut metode:
- **MANUAL**: Berdasarkan persentase bobot tetap yang ditentukan pemilik (total 100%).
- **PENDAPATAN**: Proporsional terhadap pendapatan eksternal masing-masing lini pada periode terkait.
- **SAMA_RATA**: Masing-masing lini menerima porsi 25%.
- **Validasi Konservasi Biaya**: $\sum \text{Alokasi Lini} = \text{Total Biaya Bersama} \pm \text{Rp1}$.

### E. Laba Hasil Rekonsiliasi & Uji Konsistensi Konsolidasi
$$\text{Laba Lini} = \text{Pendapatan Lini} - \text{Harga Pokok Lini} - \text{Beban Langsung} - \text{Beban Bersama Teralokasi}$$

Di mana:
$$\text{Pendapatan Lini} = \text{Pendapatan Eksternal (Penjualan LUAR)} + \text{Pendapatan Internal (Nilai Transfer KELUAR)}$$
$$\text{Harga Pokok Lini} = \text{HPP Barang Terjual} + \text{Biaya Transfer Masuk} + \text{Nilai Susut} + \text{Kerugian Selisih Stok}$$

**Dua Skenario Penilaian Transfer Internal**:
1. **Skenario POKOK**: Nilai transfer dihitung berdasarkan Biaya Rata-rata Tertimbang (*Weighted Average Cost* / WAC).
2. **Skenario PASAR**: Nilai transfer dihitung berdasarkan rata-rata harga jual eksternal item pada periode tersebut.

**Uji Konsistensi Wajib (Konsolidasi)**:
Karena nilai transfer internal yang merupakan *Pendapatan Internal* bagi lini pengirim sama persis dengan *Biaya Transfer Masuk* bagi lini penerima, keduanya saling meniadakan (*cancelling out*) saat dikonsolidasikan. Maka:
$$\text{Total Laba Konsolidasi (POKOK)} = \text{Total Laba Konsolidasi (PASAR)} \pm \text{Rp1}$$
Jika tidak sama, sistem menampilkan peringatan merah pada dashboard.

---

## 📌 Asumsi dan Batasan Bisnis
1. **Perlakuan Biaya Produksi Ayam & Telur**: Lini yang memproduksi sendiri (AYAM dan TELUR) tidak menghitung HPP dari harga beli untuk komoditas hasil ternaknya; biaya produksi telah tertangkap secara menyeluruh melalui Beban Langsung (pakan internal, vaksin, kandang) dan Biaya Transfer Masuk.
2. **Dual-Use Inventory**: Lini PAKAN dan VITAMIN membeli dari vendor luar dengan harga beli riil. Saat dipakai oleh kandang AYAM atau TELUR, mutasi dicatat sebagai `TRANSFER_KELUAR` / `PAKAI_INTERNAL`.
3. **Pencatatan Stok Opname**: Stok opname dianggap sebagai titik kalibrasi kebenaran fisik. Selisih negatif (stok fisik < teoretis) diakui sebagai kerugian selisih stok jika parameter `hitung_kerugian_selisih_stok = ya`.
4. **Isolasi Penuh**: Seluruh pemrosesan berjalan secara lokal di komputer tanpa transmisi data ke API eksternal atau cloud.

---

## 🧪 Hasil Evaluasi Deteksi & Pengujian

### 1. Hasil Pengujian Unit (Pytest)
Pengujian otomatis mencakup 42 test cases yang menguji formula stok, toleransi ambang, matching transfer, alokasi biaya bersama, uji konsistensi konsolidasi, validator, dan konversi satuan:
```text
============================= test session starts =============================
platform win32 -- Python 3.13.3, pytest-9.2.0, pluggy-1.7.0
rootdir: C:\Users\Administrator\.gemini\antigravity\scratch\as_farm_dashboard
collected 42 items

tests\test_core.py ..........................................            [100%]

============================= 42 passed in 12.44s =============================
```

### 2. Hasil Evaluasi Deteksi terhadap Ground Truth
Dijalankan melalui `python scripts/evaluate_detection.py` pada data contoh berisi 36 kasus anomali terkendali (12 jenis A, 12 jenis B, 12 jenis C):

```text
=================================================================
EVALUASI DETEKSI ANOMALI - A&S FARM BI DASHBOARD
=================================================================
Ground Truth dimuat: 36 kasus disisipkan.
  - Jenis A: 12 kasus
  - Jenis B: 12 kasus
  - Jenis C: 12 kasus

Total Anomali Terdeteksi: 43

HASIL EVALUASI PER JENIS ANOMALI:
-----------------------------------------------------------------
Jenis        Disisipkan   Terdeteksi   TP     Recall (%)   Presisi (%) 
-----------------------------------------------------------------
A (Stok)     12           19           12     100.0        63.2        
B (Transfer) 12           12           12     100.0        100.0       
C (Mixed)    12           12           12     100.0        100.0       
-----------------------------------------------------------------
TOTAL        36           43           36     100.0        83.7        
=================================================================
STATUS: LULUS TARGET KINERJA (Recall >= 90% dan Presisi >= 80%) [OK]
```
- **Tingkat Deteksi (Recall) Keseluruhan**: **100.0%** (Melampaui target minimum 90%)
- **Presisi Keseluruhan**: **83.7%** (Melampaui target minimum 80%)
- **Uji Konsistensi Laba Konsolidasi**: **POKOK = Rp22.093.328** vs **PASAR = Rp22.093.328** (Selisih Rp0 $\rightarrow$ **KONSISTEN 100%**).
