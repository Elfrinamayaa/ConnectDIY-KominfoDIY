import sqlite3
import os

# Lokasi database
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.path.join(BASE_DIR, 'database', 'connectdiy.db')


# Membuat koneksi database
def get_db_connection():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


# Membuat tabel database
def init_db():
    conn = get_db_connection()

    schema_path = os.path.join(BASE_DIR, 'database', 'schema.sql')

    with open(schema_path, 'r', encoding='utf-8') as file:
        conn.executescript(file.read())

    conn.commit()
    conn.close()

    print("Database ConnectDIY berhasil dibuat!")