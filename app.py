from datetime import datetime, timedelta, timezone

from flask import (
    Flask, render_template, request,
    redirect, url_for, session, flash, abort
)

from werkzeug.security import check_password_hash
from db import get_db_connection
from config import SECRET_KEY

app = Flask(__name__)
app.secret_key = SECRET_KEY


# PILIHAN IKON (nama ikon, label yang tampil di form)
ICON_LABELS = [
    ('website', 'Website'),
    ('pengaduan', 'Pengaduan'),
    ('instagram', 'Instagram'),
    ('youtube', 'YouTube'),
    ('whatsapp', 'WhatsApp'),
    ('facebook', 'Facebook'),
    ('x', 'X / Twitter'),
    ('tiktok', 'TikTok'),
    ('email', 'Email'),
    ('lokasi', 'Lokasi'),
    ('dokumen', 'Dokumen'),
    ('tautan', 'Tautan'),
    ('instansi', 'Instansi'),
]

AVAILABLE_ICONS = [k for k, _ in ICON_LABELS]

# Konversi data lama (karakter emoji) ke nama ikon baru.
# Ditulis sebagai kode Unicode, jadi tidak ada emoji di kode ini.
EMOJI_TO_KEY = {
    '\U0001F310': 'website',            # globe
    '\U0001F4E2': 'pengaduan',          # pengeras suara
    '\U0001F4F8': 'instagram',          # kamera
    '\U0001F4F7': 'instagram',          # kamera (versi lain)
    '\u25B6\uFE0F': 'youtube',          # tombol play
    '\U0001F4DE': 'whatsapp',           # telepon
    '\U0001F4CD': 'lokasi',             # pin lokasi
    '\u2709\uFE0F': 'email',            # amplop
    '\U0001F4C4': 'dokumen',            # dokumen
    '\U0001F517': 'tautan',             # rantai
    '\U0001F3DB\uFE0F': 'instansi',     # gedung
    '\u2139\uFE0F': 'tautan',           # info
}

# PILIHAN KATEGORI
AVAILABLE_CATEGORIES = [
    'Layanan', 'Ikuti Kami'
]

# PENGATURAN BAWAAN HALAMAN PUBLIK
DEFAULT_SETTINGS = {
    'site_title': 'DISKOMINFO DIY',
    'site_subtitle': 'Dinas Komunikasi dan Informatika DIY',
    'info_banner': 'Layanan pengaduan dibuka Senin-Jumat, 08.00-16.00 WIB',
    'info_active': '1',
}


# =========================================================
# PERSIAPAN DATABASE (otomatis, aman dijalankan berulang)
# =========================================================

def siapkan_database():

    conn = get_db_connection()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS clicks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            link_id INTEGER NOT NULL,
            clicked_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (link_id) REFERENCES links(id) ON DELETE CASCADE
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    """)

    for k, v in DEFAULT_SETTINGS.items():
        conn.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
            (k, v)
        )

    # ubah ikon emoji lama menjadi nama ikon
    for emoji, key in EMOJI_TO_KEY.items():
        conn.execute(
            "UPDATE links SET icon = ? WHERE icon = ?",
            (key, emoji)
        )

    # kategori Kontak sudah dihapus: pindahkan tautan lama ke kategori lain
    conn.execute(
        "UPDATE links SET category = 'Ikuti Kami' "
        "WHERE category = 'Kontak' "
        "AND icon IN ('instagram', 'facebook', 'x', 'tiktok', 'youtube')"
    )

    conn.execute(
        "UPDATE links SET category = 'Layanan' WHERE category = 'Kontak'"
    )

    conn.commit()
    conn.close()


siapkan_database()


# =========================================================
# FUNGSI BANTU
# =========================================================

def get_settings():
    conn = get_db_connection()
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    conn.close()

    data = dict(DEFAULT_SETTINGS)
    data.update({r['key']: r['value'] for r in rows})

    return data


def save_setting(conn, key, value):
    conn.execute(
        "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
        (key, value)
    )


def waktu_lalu(ts):
    """Ubah waktu UTC dari database jadi teks seperti '5 mnt lalu'."""
    try:
        t = datetime.strptime(ts, '%Y-%m-%d %H:%M:%S')
    except (TypeError, ValueError):
        return ''

    sekarang = datetime.now(timezone.utc).replace(tzinfo=None)
    selisih = (sekarang - t).total_seconds()

    if selisih < 60:
        return 'baru saja'
    if selisih < 3600:
        return f'{int(selisih // 60)} mnt lalu'
    if selisih < 86400:
        return f'{int(selisih // 3600)} jam lalu'

    return f'{int(selisih // 86400)} hari lalu'


@app.context_processor
def inject_admin_info():
    """Jumlah tautan untuk lencana di sidebar admin."""
    if 'admin_id' in session:
        conn = get_db_connection()
        n = conn.execute("SELECT COUNT(*) FROM links").fetchone()[0]
        conn.close()
        return {'jumlah_tautan': n}

    return {}


# =========================================================
# HALAMAN AWAL & HALAMAN PUBLIK
# =========================================================

@app.route('/')
def beranda():
    """Halaman pertama: arahkan ke login (atau dashboard kalau sudah login)."""
    if 'admin_id' in session:
        return redirect(url_for('admin_dashboard'))

    return redirect(url_for('admin_login'))


@app.route('/publik')
def index():

    conn = get_db_connection()

    links = conn.execute(
        """
        SELECT * FROM links
        WHERE is_active = 1
        ORDER BY sort_order ASC, id ASC
        """
    ).fetchall()

    conn.close()

    layanan = [l for l in links if l['category'] == 'Layanan']
    ikuti = [l for l in links if l['category'] == 'Ikuti Kami']

    return render_template(
        'index.html',
        layanan=layanan,
        ikuti=ikuti,
        s=get_settings()
    )


@app.route('/go/<int:link_id>')
def go_link(link_id):
    """Catat klik, lalu alihkan pengunjung ke tautan tujuan."""

    conn = get_db_connection()

    link = conn.execute(
        "SELECT url FROM links WHERE id = ? AND is_active = 1",
        (link_id,)
    ).fetchone()

    if link is None:
        conn.close()
        abort(404)

    conn.execute(
        "INSERT INTO clicks (link_id) VALUES (?)",
        (link_id,)
    )

    conn.commit()
    conn.close()

    return redirect(link['url'])


# =========================================================
# ADMIN: LOGIN
# =========================================================

@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():

    if 'admin_id' in session:
        return redirect(url_for('admin_dashboard'))

    if request.method == 'POST':

        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        conn = get_db_connection()

        admin = conn.execute(
            "SELECT * FROM admins WHERE username = ?",
            (username,)
        ).fetchone()

        conn.close()

        if admin and check_password_hash(admin['password'], password):

            session.clear()
            session['admin_id'] = admin['id']
            session['admin_username'] = admin['username']

            flash('Login berhasil!', 'success')

            return redirect(url_for('admin_dashboard'))

        flash('Username atau password salah!', 'error')

    return render_template('admin/login.html')


# =========================================================
# ADMIN: DASHBOARD
# =========================================================

@app.route('/admin/dashboard')
def admin_dashboard():

    if 'admin_id' not in session:
        return redirect(url_for('admin_login'))

    conn = get_db_connection()

    links = conn.execute(
        """
        SELECT l.*,
               (SELECT COUNT(*) FROM clicks c
                WHERE c.link_id = l.id) AS click_count
        FROM links l
        ORDER BY l.sort_order ASC, l.id ASC
        """
    ).fetchall()

    total_klik = conn.execute(
        "SELECT COUNT(*) FROM clicks"
    ).fetchone()[0]

    klik_7 = conn.execute(
        "SELECT COUNT(*) FROM clicks "
        "WHERE clicked_at >= datetime('now', '-7 days')"
    ).fetchone()[0]

    klik_prev = conn.execute(
        "SELECT COUNT(*) FROM clicks "
        "WHERE clicked_at >= datetime('now', '-14 days') "
        "AND clicked_at < datetime('now', '-7 days')"
    ).fetchone()[0]

    terbaru = conn.execute(
        """
        SELECT l.title, c.clicked_at
        FROM clicks c
        JOIN links l ON l.id = c.link_id
        ORDER BY c.id DESC
        LIMIT 5
        """
    ).fetchall()

    conn.close()

    # persentase naik/turun dibanding minggu lalu
    if klik_prev > 0:
        growth = round((klik_7 - klik_prev) / klik_prev * 100)
    else:
        growth = None

    recent = [
        {'title': r['title'], 'waktu': waktu_lalu(r['clicked_at'])}
        for r in terbaru
    ]

    return render_template(
        'admin/dashboard.html',
        links=links,
        total_klik=total_klik,
        klik_7=klik_7,
        growth=growth,
        recent=recent,
        s=get_settings()
    )


# =========================================================
# ADMIN: STATISTIK KLIK
# =========================================================

@app.route('/admin/statistik')
def admin_statistik():

    if 'admin_id' not in session:
        return redirect(url_for('admin_login'))

    conn = get_db_connection()

    links = conn.execute(
        """
        SELECT l.*,
               (SELECT COUNT(*) FROM clicks c
                WHERE c.link_id = l.id) AS click_count
        FROM links l
        ORDER BY click_count DESC, l.id ASC
        """
    ).fetchall()

    rows = conn.execute(
        """
        SELECT date(clicked_at, '+7 hours') AS d, COUNT(*) AS n
        FROM clicks
        WHERE clicked_at >= datetime('now', '-8 days')
        GROUP BY d
        """
    ).fetchall()

    conn.close()

    peta = {r['d']: r['n'] for r in rows}

    # 7 hari terakhir dalam WIB
    hari_ini = (datetime.now(timezone.utc) + timedelta(hours=7)).date()

    harian = []

    for i in range(6, -1, -1):
        d = hari_ini - timedelta(days=i)
        harian.append({
            'label': d.strftime('%d/%m'),
            'n': peta.get(d.isoformat(), 0)
        })

    maks = max([h['n'] for h in harian] + [1])

    for h in harian:
        h['persen'] = round(h['n'] / maks * 100)

    total = sum(l['click_count'] for l in links)
    maks_link = max([l['click_count'] for l in links] + [1])

    return render_template(
        'admin/statistik.html',
        links=links,
        harian=harian,
        total=total,
        maks_link=maks_link
    )


# =========================================================
# ADMIN: BANNER INFO & TAMPILAN HALAMAN
# =========================================================

@app.route('/admin/banner', methods=['GET', 'POST'])
def admin_banner():

    if 'admin_id' not in session:
        return redirect(url_for('admin_login'))

    if request.method == 'POST':

        teks = request.form.get('info_banner', '').strip()
        aktif = '1' if request.form.get('info_active') else '0'

        if len(teks) > 160:
            flash('Teks banner maksimal 160 karakter!', 'error')
            return redirect(url_for('admin_banner'))

        conn = get_db_connection()
        save_setting(conn, 'info_banner', teks)
        save_setting(conn, 'info_active', aktif)
        conn.commit()
        conn.close()

        flash('Banner info berhasil diperbarui!', 'success')

        return redirect(url_for('admin_banner'))

    return render_template('admin/banner.html', s=get_settings())


@app.route('/admin/tampilan', methods=['GET', 'POST'])
def admin_tampilan():

    if 'admin_id' not in session:
        return redirect(url_for('admin_login'))

    if request.method == 'POST':

        judul = request.form.get('site_title', '').strip()
        sub = request.form.get('site_subtitle', '').strip()

        if not judul or not sub:
            flash('Judul dan subjudul wajib diisi!', 'error')
            return redirect(url_for('admin_tampilan'))

        conn = get_db_connection()
        save_setting(conn, 'site_title', judul)
        save_setting(conn, 'site_subtitle', sub)
        conn.commit()
        conn.close()

        flash('Tampilan halaman berhasil diperbarui!', 'success')

        return redirect(url_for('admin_tampilan'))

    return render_template('admin/tampilan.html', s=get_settings())


# =========================================================
# ADMIN: TAMBAH TAUTAN
# =========================================================

@app.route('/admin/links/add', methods=['GET', 'POST'])
def add_link():

    if 'admin_id' not in session:
        return redirect(url_for('admin_login'))

    if request.method == 'POST':

        title = request.form.get('title', '').strip()
        url = request.form.get('url', '').strip()
        icon = request.form.get('icon', '')
        category = request.form.get('category', '')
        sort_order = request.form.get('sort_order', '')

        if not title or not url:
            flash('Nama dan URL wajib diisi!', 'error')
            return redirect(url_for('add_link'))

        if icon not in AVAILABLE_ICONS:
            flash('Pilihan ikon tidak valid!', 'error')
            return redirect(url_for('add_link'))

        if category not in AVAILABLE_CATEGORIES:
            flash('Kategori tidak valid!', 'error')
            return redirect(url_for('add_link'))

        try:
            sort_order = int(sort_order)
        except ValueError:
            flash('Urutan harus dipilih!', 'error')
            return redirect(url_for('add_link'))

        if sort_order not in range(1, 11):
            flash('Urutan hanya boleh 1 sampai 10!', 'error')
            return redirect(url_for('add_link'))

        if not url.startswith(('http://', 'https://')):
            flash('URL harus diawali http:// atau https://', 'error')
            return redirect(url_for('add_link'))

        conn = get_db_connection()

        conn.execute(
            """
            INSERT INTO links
            (title, url, icon, category, sort_order)
            VALUES (?, ?, ?, ?, ?)
            """,
            (title, url, icon, category, sort_order)
        )

        conn.commit()
        conn.close()

        flash('Tautan berhasil ditambahkan!', 'success')

        return redirect(url_for('admin_dashboard'))

    return render_template(
        'admin/add_link.html',
        icon_labels=ICON_LABELS,
        categories=AVAILABLE_CATEGORIES
    )


# =========================================================
# ADMIN: EDIT TAUTAN
# =========================================================

@app.route('/admin/links/edit/<int:link_id>', methods=['GET', 'POST'])
def edit_link(link_id):

    if 'admin_id' not in session:
        return redirect(url_for('admin_login'))

    conn = get_db_connection()

    link = conn.execute(
        "SELECT * FROM links WHERE id = ?",
        (link_id,)
    ).fetchone()

    if not link:
        conn.close()
        flash('Tautan tidak ditemukan!', 'error')
        return redirect(url_for('admin_dashboard'))

    if request.method == 'POST':

        title = request.form.get('title', '').strip()
        url = request.form.get('url', '').strip()
        icon = request.form.get('icon', '')
        category = request.form.get('category', '')
        sort_order = request.form.get('sort_order', '')

        if not title or not url:
            conn.close()
            flash('Nama dan URL wajib diisi!', 'error')
            return redirect(url_for('edit_link', link_id=link_id))

        if icon not in AVAILABLE_ICONS:
            conn.close()
            flash('Pilihan ikon tidak valid!', 'error')
            return redirect(url_for('edit_link', link_id=link_id))

        if category not in AVAILABLE_CATEGORIES:
            conn.close()
            flash('Kategori tidak valid!', 'error')
            return redirect(url_for('edit_link', link_id=link_id))

        try:
            sort_order = int(sort_order)
        except ValueError:
            conn.close()
            flash('Urutan harus dipilih!', 'error')
            return redirect(url_for('edit_link', link_id=link_id))

        if sort_order not in range(1, 11):
            conn.close()
            flash('Urutan hanya boleh 1 sampai 10!', 'error')
            return redirect(url_for('edit_link', link_id=link_id))

        if not url.startswith(('http://', 'https://')):
            conn.close()
            flash('URL harus diawali http:// atau https://', 'error')
            return redirect(url_for('edit_link', link_id=link_id))

        conn.execute(
            """
            UPDATE links
            SET title = ?,
                url = ?,
                icon = ?,
                category = ?,
                sort_order = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (title, url, icon, category, sort_order, link_id)
        )

        conn.commit()
        conn.close()

        flash('Tautan berhasil diperbarui!', 'success')

        return redirect(url_for('admin_dashboard'))

    conn.close()

    return render_template(
        'admin/edit_link.html',
        link=link,
        icon_labels=ICON_LABELS,
        categories=AVAILABLE_CATEGORIES
    )


# =========================================================
# ADMIN: HAPUS, AKTIF/NONAKTIF, URUTAN
# =========================================================

@app.route('/admin/links/delete/<int:link_id>', methods=['POST'])
def delete_link(link_id):

    if 'admin_id' not in session:
        return redirect(url_for('admin_login'))

    conn = get_db_connection()

    conn.execute(
        "DELETE FROM clicks WHERE link_id = ?",
        (link_id,)
    )

    conn.execute(
        "DELETE FROM links WHERE id = ?",
        (link_id,)
    )

    conn.commit()
    conn.close()

    flash('Tautan berhasil dihapus!', 'success')

    return redirect(url_for('admin_dashboard'))


@app.route('/admin/links/toggle/<int:link_id>', methods=['POST'])
def toggle_link(link_id):

    if 'admin_id' not in session:
        return redirect(url_for('admin_login'))

    conn = get_db_connection()

    conn.execute(
        """
        UPDATE links
        SET is_active = CASE
            WHEN is_active = 1 THEN 0
            ELSE 1
        END,
        updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (link_id,)
    )

    conn.commit()
    conn.close()

    flash('Status tautan berhasil diperbarui!', 'success')

    return redirect(url_for('admin_dashboard'))


@app.route('/admin/links/move/<int:link_id>/<direction>', methods=['POST'])
def move_link(link_id, direction):

    if 'admin_id' not in session:
        return redirect(url_for('admin_login'))

    conn = get_db_connection()

    rows = conn.execute(
        "SELECT id FROM links ORDER BY sort_order ASC, id ASC"
    ).fetchall()

    ids = [r['id'] for r in rows]

    if link_id in ids and direction in ('up', 'down'):

        i = ids.index(link_id)
        j = i - 1 if direction == 'up' else i + 1

        if 0 <= j < len(ids):
            ids[i], ids[j] = ids[j], ids[i]

        for pos, lid in enumerate(ids, start=1):
            conn.execute(
                "UPDATE links SET sort_order = ? WHERE id = ?",
                (min(pos, 10), lid)
            )

        conn.commit()

    conn.close()

    return redirect(url_for('admin_dashboard'))


# =========================================================
# ADMIN: LOGOUT
# =========================================================

@app.route('/admin/logout')
def admin_logout():

    session.clear()

    flash('Berhasil logout!', 'success')

    return redirect(url_for('admin_login'))


if __name__ == '__main__':
    app.run(debug=True)