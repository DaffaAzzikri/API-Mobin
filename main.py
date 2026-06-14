from fastapi import Depends, FastAPI, HTTPException, status, File, UploadFile, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from firebase_admin import credentials, auth
from pydantic import BaseModel
import firebase_admin
import cloudinary
import psycopg2
import cloudinary.uploader
import logging
import os
from datetime import datetime
from database import DB_CONFIG, get_connection
from dotenv import load_dotenv

app = FastAPI(title="Backend Mobin API")
security = HTTPBearer(auto_error=False)

load_dotenv()


def safe_rollback(conn):
    try:
        if conn is not None and not getattr(conn, "closed", False):
            conn.rollback()
    except Exception:
        pass


def safe_close_cursor(cur):
    try:
        if cur is not None and not getattr(cur, "closed", False):
            cur.close()
    except Exception:
        pass


def safe_close_connection(conn):
    try:
        if conn is not None and not getattr(conn, "closed", False):
            conn.close()
    except Exception:
        pass

cloudinary.config(
    cloud_name=os.getenv("CLOUDINARY_NAME"),
    api_key=os.getenv("CLOUDINARY_KEY"),
    api_secret=os.getenv("CLOUDINARY_SECRET"),
)

@app.get("/test-db")
def test_db():
    return {"message": "PostgreSQL Connected"}

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc):
    return JSONResponse(
        status_code=422,
        content={"message": "Validasi Gagal", "detail": str(exc.errors())},
    )

if not firebase_admin._apps:
    cred = credentials.Certificate("service-account.json")
    firebase_admin.initialize_app(cred)

def verify_firebase_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(security)
):
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Token tidak ditemukan"
        )

    try:
        decoded_token = auth.verify_id_token(
            credentials.credentials
        )
        return decoded_token

    except Exception:
        raise HTTPException(
            status_code=401,
            detail="Token tidak valid"
        )


def get_current_db_user(
    user_payload: dict = Depends(verify_firebase_token)
):
    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute(
            """
            SELECT
                id,
                firebase_uid,
                nama,
                email,
                role,
                is_active
            FROM users
            WHERE firebase_uid = %s
            """,
            (user_payload["uid"],),
        )
        row = cur.fetchone()

        if not row:
            raise HTTPException(status_code=403, detail="User tidak terdaftar")

        if not row[5]:
            raise HTTPException(status_code=403, detail="Akun telah dinonaktifkan")

        return {
            "id": row[0],
            "firebase_uid": row[1],
            "nama": row[2],
            "email": row[3],
            "role": row[4],
            "is_active": row[5],
        }
    except HTTPException:
        safe_rollback(conn)
        raise
    except Exception as e:
        safe_rollback(conn)
        logging.error(f"Error get_current_db_user: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        safe_close_cursor(cur)
        safe_close_connection(conn)


def require_super_admin(
    current_user: dict = Depends(get_current_db_user)
):
    if current_user["role"] != "Super Admin":
        raise HTTPException(
            status_code=403,
            detail="Akses ditolak. Hanya Super Admin."
        )

    return current_user


class BarangRequest(BaseModel):
    nama_barang: str
    sku: str
    kategori: str
    harga: int
    supplier: str
    stok: int
    stok_minimum: int
    image_url: str

class DashboardResponse(BaseModel):
    total_produk: int
    tersedia: int
    stok_rendah: int
    habis: int
    total_nilai_inventaris: int

@app.post("/api/v1/barang", status_code=status.HTTP_201_CREATED)
async def create_barang(
    nama_barang: str = Form(...),
    sku: str = Form(...),
    kategori: str = Form(...),
    harga: int = Form(0),
    supplier: str = Form(""),
    stok: int = Form(0),
    stok_minimum: int = Form(0),
    file_gambar: UploadFile = File(...),
    current_user: dict = Depends(get_current_db_user),
):
    conn = get_connection()
    cur = conn.cursor()

    try:
        upload_result = cloudinary.uploader.upload(file_gambar.file)
        image_url = upload_result.get("secure_url")

        cur.execute(
            """
            INSERT INTO barang (
                nama_barang, sku, kategori, harga, supplier, stok, stok_minimum, image_url, uid_pembuat
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id
            """,
            (nama_barang, sku, kategori, harga, supplier, stok, stok_minimum, image_url, current_user["firebase_uid"]),
        )
        new_id = cur.fetchone()[0]
        conn.commit()

        cur.execute(
            """
            SELECT id, nama_barang, sku, kategori, harga, supplier, stok, stok_minimum, image_url, uid_pembuat, created_at
            FROM barang
            WHERE id = %s
            """,
            (new_id,),
        )
        row = cur.fetchone()
        barang_data = {
            "id": row[0],
            "nama_barang": row[1],
            "sku": row[2],
            "kategori": row[3],
            "harga": row[4],
            "supplier": row[5],
            "stok": row[6],
            "stok_minimum": row[7],
            "image_url": row[8],
            "uid_pembuat": row[9],
            "created_at": row[10],
        }

        catat_log(
            f"Menambahkan barang: {nama_barang}",
            current_user["nama"]
        )

        return {"message": "Barang berhasil dibuat", "data": barang_data}

    except psycopg2.errors.UniqueViolation:
        safe_rollback(conn)
        raise HTTPException(status_code=400, detail="SKU sudah digunakan")
    except HTTPException:
        safe_rollback(conn)
        raise
    except Exception as e:
        safe_rollback(conn)
        logging.error(f"Error Upload: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        safe_close_cursor(cur)
        safe_close_connection(conn)

@app.get("/api/v1/barang")
def get_semua_barang(current_user: dict = Depends(get_current_db_user)):
    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute(
            """
            SELECT id, nama_barang, sku, kategori, harga, supplier, stok, stok_minimum, image_url, uid_pembuat, created_at
            FROM barang
            ORDER BY created_at DESC, id DESC
            """
        )
        rows = cur.fetchall()
        data = [
            {
                "id": row[0],
                "nama_barang": row[1],
                "sku": row[2],
                "kategori": row[3],
                "harga": row[4],
                "supplier": row[5],
                "stok": row[6],
                "stok_minimum": row[7],
                "image_url": row[8],
                "uid_pembuat": row[9],
                "created_at": row[10],
            }
            for row in rows
        ]
        return {"message": "Berhasil", "data": data}
    finally:
        cur.close()
        conn.close()

@app.get("/api/v1/dashboard")
def get_dashboard_summary(
    current_user: dict = Depends(get_current_db_user)
):
    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute(
            """
            SELECT
                COUNT(*)::int AS total_produk,
                SUM(CASE WHEN stok > stok_minimum THEN 1 ELSE 0 END)::int AS tersedia,
                SUM(CASE WHEN stok > 0 AND stok <= stok_minimum THEN 1 ELSE 0 END)::int AS stok_rendah,
                SUM(CASE WHEN stok <= 0 THEN 1 ELSE 0 END)::int AS habis,
                COALESCE(SUM(harga * stok), 0)::int AS total_nilai_inventaris
            FROM barang
            """
        )
        row = cur.fetchone()
        return {
            "message": "Berhasil",
            "data": {
                "total_produk": row[0] or 0,
                "tersedia": row[1] or 0,
                "stok_rendah": row[2] or 0,
                "habis": row[3] or 0,
                "total_nilai_inventaris": row[4] or 0,
            }
        }
    finally:
        cur.close()
        conn.close()

@app.get("/api/v1/dashboard/perlu-perhatian")
def get_perlu_perhatian(
    current_user: dict = Depends(get_current_db_user)
):
    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute(
            """
            SELECT id, nama_barang, sku, kategori, harga, supplier, stok, stok_minimum, image_url, uid_pembuat, created_at
            FROM barang
            WHERE stok <= stok_minimum
            ORDER BY created_at DESC, id DESC
            """
        )
        rows = cur.fetchall()
        data = [
            {
                "id": row[0],
                "nama_barang": row[1],
                "sku": row[2],
                "kategori": row[3],
                "harga": row[4],
                "supplier": row[5],
                "stok": row[6],
                "stok_minimum": row[7],
                "image_url": row[8],
                "uid_pembuat": row[9],
                "created_at": row[10],
            }
            for row in rows
        ]
        return {"message": "Berhasil", "data": data}
    finally:
        cur.close()
        conn.close()

@app.put("/api/v1/barang/{barang_id}")
def update_barang(
    barang_id: int,
    payload: BarangRequest,
    current_user: dict = Depends(get_current_db_user)
):
    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute(
            """
            UPDATE barang
            SET nama_barang = %s,
                sku = %s,
                kategori = %s,
                harga = %s,
                supplier = %s,
                stok = %s,
                stok_minimum = %s,
                image_url = %s
            WHERE id = %s
            RETURNING id, nama_barang, sku, kategori, harga, supplier, stok, stok_minimum, image_url, uid_pembuat, created_at
            """,
            (
                payload.nama_barang,
                payload.sku,
                payload.kategori,
                payload.harga,
                payload.supplier,
                payload.stok,
                payload.stok_minimum,
                payload.image_url,
                barang_id,
            ),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Barang tidak ditemukan")

        conn.commit()

        catat_log(
            f"Mengubah barang: {payload.nama_barang}",
            current_user["nama"]
        )

        return {
            "message": f"Barang ID {barang_id} berhasil diperbarui",
            "data": {
                "id": row[0],
                "nama_barang": row[1],
                "sku": row[2],
                "kategori": row[3],
                "harga": row[4],
                "supplier": row[5],
                "stok": row[6],
                "stok_minimum": row[7],
                "image_url": row[8],
                "uid_pembuat": row[9],
                "created_at": row[10],
            },
        }
    except psycopg2.errors.UniqueViolation:
        conn.rollback()
        raise HTTPException(status_code=400, detail="SKU sudah digunakan")
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        cur.close()
        conn.close()

@app.delete("/api/v1/barang/{barang_id}")
def delete_barang(
    barang_id: int,
    current_user: dict = Depends(get_current_db_user)
):
    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute("SELECT nama_barang FROM barang WHERE id = %s", (barang_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Barang tidak ditemukan")

        cur.execute("DELETE FROM barang WHERE id = %s", (barang_id,))
        conn.commit()

        catat_log(
            f"Menghapus barang: {row[0]}",
            current_user["nama"]
        )

        return {"message": f"Barang {row[0]} berhasil dihapus"}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        cur.close()
        conn.close()

@app.get("/api/v1/auth/me")
def get_current_user(current_user: dict = Depends(get_current_db_user)):
    return {
        "message": "Autentikasi berhasil",
        "uid": current_user["firebase_uid"],
        "email": current_user["email"]
    }

class UserRequest(BaseModel):
    nama: str
    email: str
    role: str

class UserUpdateRequest(BaseModel):
    nama: str
    is_active: bool

def catat_log(aksi: str, nama_admin: str):
    conn = psycopg2.connect(**DB_CONFIG)
    cur = conn.cursor()

    try:
        cur.execute(
            """
            INSERT INTO logs (
                aksi,
                nama_admin
            ) VALUES (%s, %s)
            """,
            (aksi, nama_admin),
        )
        conn.commit()
    except HTTPException:
        safe_rollback(conn)
        raise
    except Exception as e:
        safe_rollback(conn)
        logging.error(f"Error catat_log: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        safe_close_cursor(cur)
        safe_close_connection(conn)


@app.get("/api/v1/users")
def get_semua_user(current_user: dict = Depends(require_super_admin)):
    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute(
            """
            SELECT
                id,
                firebase_uid,
                nama,
                email,
                role,
                is_active,
                created_at
            FROM users
            ORDER BY id ASC
            """
        )
        rows = cur.fetchall()
        data = [
            {
                "id": row[0],
                "firebase_uid": row[1],
                "nama": row[2],
                "email": row[3],
                "role": row[4],
                "is_active": row[5],
                "created_at": row[6],
            }
            for row in rows
        ]
        return {"message": "Berhasil mengambil data admin", "data": data}
    finally:
        cur.close()
        conn.close()

@app.post("/api/v1/users", status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserRequest,
    current_user: dict = Depends(require_super_admin),
):
    conn = get_connection()
    cur = conn.cursor()

    try:
        firebase_uid = f"user_{int(datetime.now().timestamp())}"
        cur.execute(
            """
            INSERT INTO users (
                firebase_uid,
                nama,
                email,
                role,
                is_active
            ) VALUES (%s, %s, %s, %s, TRUE) RETURNING id
            """,
            (firebase_uid, payload.nama, payload.email, payload.role),
        )
        new_id = cur.fetchone()[0]
        conn.commit()

        catat_log(
            f"Menambahkan admin baru: {payload.nama}",
            current_user["nama"],
        )

        user_data = {
            "id": new_id,
            "firebase_uid": firebase_uid,
            "nama": payload.nama,
            "email": payload.email,
            "role": payload.role,
            "is_active": True,
            "created_at": datetime.now(),
        }
        return {"message": "Admin berhasil ditambahkan", "data": user_data}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        logging.error(f"Error create_user: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        cur.close()
        conn.close()

@app.put("/api/v1/users/{user_id}")
def update_user(
    user_id: int,
    payload: UserUpdateRequest,
    current_user: dict = Depends(require_super_admin),
):
    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute(
            """
            UPDATE users
            SET
                nama = %s,
                is_active = %s
            WHERE id = %s
            RETURNING
                id,
                firebase_uid,
                nama,
                email,
                role,
                is_active,
                created_at
            """,
            (payload.nama, payload.is_active, user_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Admin tidak ditemukan")

        conn.commit()

        status_teks = "mengaktifkan" if payload.is_active else "menonaktifkan"
        catat_log(
            f"Memperbarui data & {status_teks} akun: {payload.nama}",
            current_user["nama"],
        )

        return {
            "message": "Data admin berhasil diperbarui",
            "data": {
                "id": row[0],
                "firebase_uid": row[1],
                "nama": row[2],
                "email": row[3],
                "role": row[4],
                "is_active": row[5],
                "created_at": row[6],
            },
        }
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        logging.error(f"Error update_user: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        cur.close()
        conn.close()

@app.get("/api/v1/logs")
def get_semua_log(current_user: dict = Depends(require_super_admin)):
    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute(
            """
            SELECT
                id,
                aksi,
                nama_admin,
                created_at
            FROM logs
            ORDER BY created_at DESC, id DESC
            """
        )
        rows = cur.fetchall()
        data = [
            {
                "id": row[0],
                "aksi": row[1],
                "nama_admin": row[2],
                "created_at": row[3],
            }
            for row in rows
        ]
        return {"message": "Berhasil", "data": data}
    finally:
        cur.close()
        conn.close()

class RiwayatRequest(BaseModel):
    barang_id: int
    jenis: str  # masuk / keluar
    jumlah: int
    keterangan: str

@app.post("/api/v1/transaksi")
def transaksi_barang(
    payload: RiwayatRequest,
    current_user: dict = Depends(get_current_db_user)
):
    if payload.jumlah <= 0:
        raise HTTPException(status_code=400, detail="Jumlah transaksi harus lebih dari 0")

    if payload.jenis not in ["masuk", "keluar"]:
        raise HTTPException(status_code=400, detail="Jenis transaksi harus 'masuk' atau 'keluar'")

    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute(
            """
            SELECT id, nama_barang, image_url, stok
            FROM barang
            WHERE id = %s
            """,
            (payload.barang_id,),
        )
        barang = cur.fetchone()
        if not barang:
            raise HTTPException(status_code=404, detail="Barang tidak ditemukan")

        barang_id = barang[0]
        nama_barang = barang[1]
        image_url = barang[2]
        stok_lama = barang[3]

        if payload.jenis == "masuk":
            stok_baru = stok_lama + payload.jumlah
        else:
            if stok_lama < payload.jumlah:
                raise HTTPException(status_code=400, detail="Stok tidak mencukupi")
            stok_baru = stok_lama - payload.jumlah

        cur.execute(
            """
            UPDATE barang
            SET stok = %s
            WHERE id = %s
            """,
            (stok_baru, barang_id),
        )

        cur.execute(
            """
            INSERT INTO riwayat_transaksi (
                barang_id, nama_barang, image_url, jenis, jumlah, keterangan, admin_uid, admin_nama
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id, tanggal
            """,
            (
                barang_id,
                nama_barang,
                image_url,
                payload.jenis,
                payload.jumlah,
                payload.keterangan,
                current_user["firebase_uid"],
                current_user["nama"],
            ),
        )
        riwayat_id, tanggal_db = cur.fetchone()
        conn.commit()

        catat_log(
            f"Transaksi {payload.jenis} {payload.jumlah} unit untuk barang {nama_barang}",
            current_user["nama"]
        )

        riwayat_baru = {
            "id": riwayat_id,
            "barang_id": barang_id,
            "nama_barang": nama_barang,
            "image_url": image_url,
            "jenis": payload.jenis,
            "jumlah": payload.jumlah,
            "keterangan": payload.keterangan,
            "admin_uid": current_user["firebase_uid"],
            "admin": current_user["nama"],
            "tanggal": tanggal_db,
        }
        return {"message": "Transaksi berhasil", "data": riwayat_baru}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        logging.error(f"Error Transaksi: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        cur.close()
        conn.close()

@app.get("/api/v1/riwayat")
def get_riwayat(current_user: dict = Depends(get_current_db_user)):
    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute(
            """
            SELECT
                id,
                barang_id,
                nama_barang,
                image_url,
                jenis,
                jumlah,
                keterangan,
                admin_uid,
                admin_nama,
                tanggal
            FROM riwayat_transaksi
            ORDER BY tanggal DESC, id DESC
            """
        )
        rows = cur.fetchall()
        data = [
            {
                "id": row[0],
                "barang_id": row[1],
                "nama_barang": row[2],
                "image_url": row[3],
                "jenis": row[4],
                "jumlah": row[5],
                "keterangan": row[6],
                "admin_uid": row[7],
                "admin": row[8],
                "tanggal": row[9],
            }
            for row in rows
        ]
        return {"message": "Berhasil", "data": data}
    finally:
        cur.close()
        conn.close()

@app.get("/api/v1/riwayat/summary")
def get_riwayat_summary(
    current_user: dict = Depends(get_current_db_user)
):
    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute(
            """
            SELECT
                COALESCE(
                    SUM(CASE WHEN jenis = 'masuk' THEN jumlah ELSE 0 END),
                    0
                )::int AS stok_masuk,
                COALESCE(
                    SUM(CASE WHEN jenis = 'keluar' THEN jumlah ELSE 0 END),
                    0
                )::int AS stok_keluar
            FROM riwayat_transaksi
            """
        )
        row = cur.fetchone()
        return {
            "message": "Berhasil",
            "data": {
                "stok_masuk": row[0] or 0,
                "stok_keluar": row[1] or 0,
            }
        }
    finally:
        cur.close()
        conn.close()

@app.get("/api/v1/dashboard/pergerakan-terakhir")
def get_pergerakan_terakhir(
    current_user: dict = Depends(get_current_db_user)
):
    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute(
            """
            SELECT
                id,
                barang_id,
                nama_barang,
                image_url,
                jenis,
                jumlah,
                keterangan,
                admin_uid,
                admin_nama,
                tanggal
            FROM riwayat_transaksi
            ORDER BY tanggal DESC, id DESC
            LIMIT 5
            """
        )
        rows = cur.fetchall()
        data = [
            {
                "id": row[0],
                "barang_id": row[1],
                "nama_barang": row[2],
                "image_url": row[3],
                "jenis": row[4],
                "jumlah": row[5],
                "keterangan": row[6],
                "admin_uid": row[7],
                "admin": row[8],
                "tanggal": row[9],
            }
            for row in rows
        ]
        return {"message": "Berhasil", "data": data}
    finally:
        cur.close()
        conn.close()