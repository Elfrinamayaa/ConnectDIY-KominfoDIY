from db import get_db_connection

conn = get_db_connection()

conn.execute("""
    CREATE TABLE IF NOT EXISTS clicks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        link_id INTEGER NOT NULL,
        clicked_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (link_id) REFERENCES links(id) ON DELETE CASCADE
    )
""")

conn.commit()
conn.close()

print("Tabel clicks siap dipakai.")