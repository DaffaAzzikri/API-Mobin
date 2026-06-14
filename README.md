# 📦 Backend Mobin API

REST API backend untuk **Mobin** — aplikasi manajemen inventaris barang. Dibangun menggunakan **FastAPI** dengan autentikasi **Firebase**, database **PostgreSQL**, dan upload gambar via **Cloudinary**.

---

## 🛠️ Tech Stack

| Teknologi | Fungsi |
|---|---|
| **FastAPI** | Web framework utama |
| **PostgreSQL** | Database relasional |
| **psycopg2** | PostgreSQL driver untuk Python |
| **Firebase Admin SDK** | Autentikasi & verifikasi token |
| **Cloudinary** | Upload & hosting gambar |
| **Pydantic** | Validasi request body |
| **python-dotenv** | Manajemen environment variable |

---

## 📁 Struktur Project

```
API-Mobin/
├── main.py              # Entry point & seluruh endpoint API
├── database.py          # Konfigurasi & koneksi PostgreSQL
├── service-account.json # Firebase service account (tidak di-push)
├── .env                 # Environment variables (tidak di-push)
├── .gitignore
└── README.md
```

---

## ⚙️ Instalasi & Setup

### 1. Clone Repository

```bash
git clone https://github.com/DaffaAzzikri/API-Mobin.git
cd API-Mobin
```

### 2. Buat Virtual Environment

```bash
python -m venv venv
```

Aktifkan:
- **Windows:** `venv\Scripts\activate`
- **Linux/Mac:** `source venv/bin/activate`

### 3. Install Dependencies

```bash
pip install fastapi uvicorn psycopg2-binary firebase-admin cloudinary python-dotenv python-multipart
```

### 4. Konfigurasi Environment

Buat file `.env` di root project:

```env
CLOUDINARY_NAME=your_cloud_name
CLOUDINARY_KEY=your_api_key
CLOUDINARY_SECRET=your_api_secret
```

### 5. Firebase Service Account

Letakkan file `service-account.json` dari Firebase Console di root project.

### 6. Setup Database PostgreSQL

Buat tabel-tabel berikut di database PostgreSQL:

```sql
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    firebase_uid VARCHAR UNIQUE NOT NULL,
    nama VARCHAR NOT NULL,
    email VARCHAR NOT NULL,
    role VARCHAR NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE barang (
    id SERIAL PRIMARY KEY,
    nama_barang VARCHAR NOT NULL,
    sku VARCHAR UNIQUE NOT NULL,
    kategori VARCHAR NOT NULL,
    harga INTEGER DEFAULT 0,
    supplier VARCHAR DEFAULT '',
    stok INTEGER DEFAULT 0,
    stok_minimum INTEGER DEFAULT 0,
    image_url TEXT,
    uid_pembuat VARCHAR,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE riwayat_transaksi (
    id SERIAL PRIMARY KEY,
    barang_id INTEGER REFERENCES barang(id),
    nama_barang VARCHAR,
    image_url TEXT,
    jenis VARCHAR NOT NULL,
    jumlah INTEGER NOT NULL,
    keterangan TEXT,
    admin_uid VARCHAR,
    admin_nama VARCHAR,
    tanggal TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE logs (
    id SERIAL PRIMARY KEY,
    aksi TEXT NOT NULL,
    nama_admin VARCHAR NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### 7. Jalankan Server

```bash
uvicorn main:app --reload
```

Server akan berjalan di `http://localhost:8000`

---

## 🔐 Autentikasi

Semua endpoint (kecuali `/test-db`) membutuhkan **Firebase ID Token** pada header:

```
Authorization: Bearer <firebase_id_token>
```

### Role-Based Access

| Role | Akses |
|---|---|
| **Admin** | CRUD Barang, Transaksi, Dashboard, Riwayat |
| **Super Admin** | Semua akses Admin + Manajemen User & Logs |

---

## 📖 API Endpoints

### Health Check

| Method | Endpoint | Deskripsi | Auth |
|---|---|---|---|
| `GET` | `/test-db` | Cek koneksi database | ❌ |

---

### 🔑 Auth

| Method | Endpoint | Deskripsi | Auth |
|---|---|---|---|
| `GET` | `/api/v1/auth/me` | Mendapatkan info user yang sedang login | ✅ |

**Response:**
```json
{
    "message": "Autentikasi berhasil",
    "uid": "firebase_uid",
    "email": "user@email.com"
}
```

---

### 📊 Dashboard

| Method | Endpoint | Deskripsi | Auth |
|---|---|---|---|
| `GET` | `/api/v1/dashboard` | Ringkasan inventaris (total produk, tersedia, stok rendah, habis, nilai inventaris) | ✅ |
| `GET` | `/api/v1/dashboard/perlu-perhatian` | Daftar barang dengan stok ≤ stok minimum | ✅ |
| `GET` | `/api/v1/dashboard/pergerakan-terakhir` | 5 transaksi terakhir | ✅ |

**Response `/api/v1/dashboard`:**
```json
{
    "message": "Berhasil",
    "data": {
        "total_produk": 50,
        "tersedia": 40,
        "stok_rendah": 7,
        "habis": 3,
        "total_nilai_inventaris": 15000000
    }
}
```

---

### 📦 Barang (Inventaris)

| Method | Endpoint | Deskripsi | Auth |
|---|---|---|---|
| `GET` | `/api/v1/barang` | Mendapatkan semua data barang | ✅ |
| `POST` | `/api/v1/barang` | Menambahkan barang baru (multipart/form-data) | ✅ |
| `PUT` | `/api/v1/barang/{barang_id}` | Memperbarui data barang | ✅ |
| `DELETE` | `/api/v1/barang/{barang_id}` | Menghapus barang | ✅ |

**Body `POST /api/v1/barang` (form-data):**

| Field | Tipe | Wajib |
|---|---|---|
| `nama_barang` | string | ✅ |
| `sku` | string | ✅ |
| `kategori` | string | ✅ |
| `harga` | integer | ❌ (default: 0) |
| `supplier` | string | ❌ (default: "") |
| `stok` | integer | ❌ (default: 0) |
| `stok_minimum` | integer | ❌ (default: 0) |
| `file_gambar` | file | ✅ |

**Body `PUT /api/v1/barang/{barang_id}` (JSON):**
```json
{
    "nama_barang": "Laptop Asus TUF",
    "sku": "LPT-001",
    "kategori": "Elektronik",
    "harga": 15000000,
    "supplier": "PT Asus Indonesia",
    "stok": 25,
    "stok_minimum": 5,
    "image_url": "https://res.cloudinary.com/xxx/image.jpg"
}
```

---

### 🔄 Transaksi (Stok Masuk / Keluar)

| Method | Endpoint | Deskripsi | Auth |
|---|---|---|---|
| `POST` | `/api/v1/transaksi` | Melakukan transaksi stok masuk/keluar | ✅ |
| `GET` | `/api/v1/riwayat` | Mendapatkan semua riwayat transaksi | ✅ |
| `GET` | `/api/v1/riwayat/summary` | Ringkasan total stok masuk & keluar | ✅ |

**Body `POST /api/v1/transaksi` (JSON):**
```json
{
    "barang_id": 1,
    "jenis": "masuk",
    "jumlah": 10,
    "keterangan": "Restok dari supplier"
}
```

> **Catatan:** Nilai `jenis` hanya boleh `"masuk"` atau `"keluar"`. Transaksi keluar akan gagal jika stok tidak mencukupi.

---

### 👥 Manajemen User *(Super Admin Only)*

| Method | Endpoint | Deskripsi | Auth |
|---|---|---|---|
| `GET` | `/api/v1/users` | Mendapatkan semua data user | 🔒 Super Admin |
| `POST` | `/api/v1/users` | Menambahkan user baru | 🔒 Super Admin |
| `PUT` | `/api/v1/users/{user_id}` | Memperbarui nama & status aktif user | 🔒 Super Admin |

**Body `POST /api/v1/users` (JSON):**
```json
{
    "nama": "Admin Baru",
    "email": "admin@email.com",
    "role": "Admin"
}
```

**Body `PUT /api/v1/users/{user_id}` (JSON):**
```json
{
    "nama": "Admin Updated",
    "is_active": true
}
```

---

### 📋 Activity Logs *(Super Admin Only)*

| Method | Endpoint | Deskripsi | Auth |
|---|---|---|---|
| `GET` | `/api/v1/logs` | Mendapatkan semua log aktivitas | 🔒 Super Admin |

**Response:**
```json
{
    "message": "Berhasil",
    "data": [
        {
            "id": 1,
            "aksi": "Menambahkan barang: Laptop Asus",
            "nama_admin": "Super Admin",
            "created_at": "2026-06-14T10:30:00"
        }
    ]
}
```

---

## 📌 Error Response

Semua error menggunakan format konsisten:

```json
{
    "detail": "Pesan error"
}
```

| Status Code | Deskripsi |
|---|---|
| `400` | Bad Request (SKU duplikat, stok tidak cukup, validasi gagal) |
| `401` | Token tidak valid atau tidak ditemukan |
| `403` | Akses ditolak (user tidak terdaftar / bukan Super Admin / akun nonaktif) |
| `404` | Data tidak ditemukan |
| `422` | Validasi request gagal |
| `500` | Internal Server Error |

---

## 📝 Dokumentasi Interaktif

FastAPI menyediakan dokumentasi API otomatis:

- **Swagger UI:** `http://localhost:8000/docs`
- **ReDoc:** `http://localhost:8000/redoc`

---

## 👨‍💻 Dibuat Oleh

**Kelompok Mobin** — Mahasiswa Teknologi Informasi, Universitas Lambung Mangkurat
