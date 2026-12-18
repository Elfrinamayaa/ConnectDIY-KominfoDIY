from werkzeug.security import generate_password_hash
from db import get_db_connection

def create_admin():
    print("=== BUAT AKUN ADMIN CONNECTDIY ===")

    username = input("Masukkan username admin: ").strip()
    password = input("Masukkan password admin: ").strip()

    if not username or not password:
        print("Username dan password wajib diisi!")
        return

    if len(password) < 8:
        print("Password minimal 8 karakter!")
        return

    hashed_password = generate_password_hash(password)

    conn = get_db_connection()

    try:
        conn.execute(
            "INSERT INTO admins (username, password) VALUES (?, ?)",
            (username, hashed_password)
        )

        conn.commit()
        print("Akun admin berhasil dibuat!")

    except Exception as e:
        print("Gagal membuat akun admin:", e)

    finally:
        conn.close()


if __name__ == "__main__":
    create_admin()