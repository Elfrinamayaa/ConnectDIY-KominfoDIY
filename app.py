import base64
import re
from datetime import datetime, timedelta, timezone
from functools import wraps
from io import BytesIO

from flask import (
    Flask, render_template, request, redirect, url_for, session, flash,
    abort, g
)
from PIL import Image, ImageOps, UnidentifiedImageError
from werkzeug.security import generate_password_hash, check_password_hash

import akun_db
import firestore_db as fs
from config import SECRET_KEY

app = Flask(__name__)
app.secret_key = SECRET_KEY

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    MAX_CONTENT_LENGTH=24 * 1024 * 1024,   # total satu kali kirim form
)

Image.MAX_IMAGE_PIXELS = 100_000_000


# =================================================
# PENGATURAN
# =================================================

USERNAME_RE = re.compile(r'^[a-z0-9_]{3,20}$')
EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')

# nama yang tidak boleh dipakai sebagai username (bentrok dengan alamat halaman)
RESERVED = {
    'admin', 'login', 'masuk', 'keluar', 'logout', 'daftar', 'register',
    'dashboard', 'tautan', 'publik', 'static', 'api', 'go', 'u', 'www',
}

ICON_LABELS = [
    ('website', 'Website'),
    ('pengaduan', 'Pengaduan'),
    ('instagram', 'Instagram'),
    ('youtube', 'YouTube'),
    ('whatsapp', 'WhatsApp'),
    ('facebook', 'Facebook'),
    ('x', 'X'),
    ('tiktok', 'TikTok'),
    ('email', 'Email'),
    ('lokasi', 'Lokasi'),
    ('dokumen', 'Dokumen'),
    ('tautan', 'Tautan'),
    ('instansi', 'Instansi'),
]

AVAILABLE_ICONS = [key for key, _ in ICON_LABELS]
AVAILABLE_CATEGORIES = ['Tautan Utama', 'Media Sosial']

MAKS_TAUTAN = 20

# (kode, nama, warna atas, warna bawah)
TEMA_LABELS = [
    ('marun', 'Marun', '#6b1a2d', '#2a0712'),
    ('biru', 'Biru', '#2554a8', '#071634'),
    ('hijau', 'Hijau', '#1f7f5a', '#04201a'),
    ('polos', 'Putih', '#ffffff', '#e4dfd6'),
    ('gelap', 'Hitam', '#34343a', '#0f0f12'),
    ('netral', 'Netral', '#8d8d94', '#2a2a2e'),
]

THEMES = [kode for kode, _, _, _ in TEMA_LABELS]

# (kode, nama) bentuk tombol di halaman publik
BENTUK_LABELS = [
    ('oval', 'Oval'),
    ('membulat', 'Kotak membulat'),
    ('kotak', 'Kotak'),
]

BENTUK = [kode for kode, _ in BENTUK_LABELS]

MAKS_UNGGAH = 10 * 1024 * 1024                      # per file
BATAS_BYTE = {'logo': 90_000, 'background': 420_000}  # hasil setelah dikompres

# foto hanya boleh berupa data gambar buatan aplikasi sendiri
GAMBAR_RE = re.compile(r'^data:image/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+$')


# =================================================
# PEMBANTU
# =================================================

def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        username = session.get('username')

        if not username:
            flash('Silakan masuk terlebih dahulu.', 'error')
            return redirect(url_for('login'))

        user = fs.get_user(username)

        # akun sudah dihapus (misalnya oleh admin)
        if not user:
            session.clear()
            flash('Akunmu tidak ditemukan.', 'error')
            return redirect(url_for('login'))

        g.user = user
        return f(*args, **kwargs)
    return wrapper


def admin_required(f):
    """Hanya akun ber-role admin. Pengguna biasa melihat 404 (halamannya
    seolah tidak ada)."""
    @wraps(f)
    @login_required
    def wrapper(*args, **kwargs):
        if g.user.get('role') != 'admin':
            abort(404)

        return f(*args, **kwargs)
    return wrapper


def pengguna_required(f):
    """Halaman milik pengguna (tautan, tampilan). Admin hanya memantau, jadi
    kalau admin membukanya, dialihkan ke panel admin."""
    @wraps(f)
    @login_required
    def wrapper(*args, **kwargs):
        if g.user.get('role') == 'admin':
            return redirect(url_for('admin_dashboard'))

        return f(*args, **kwargs)
    return wrapper


def halaman_awal():
    """Tujuan setelah masuk: admin ke panel admin, pengguna ke dashboard."""
    if session.get('role') == 'admin':
        return url_for('admin_dashboard')

    return url_for('dashboard')


def links_saya():
    """Tautan milik pengguna yang sedang masuk (dibaca sekali per halaman)."""
    if 'links' not in g:
        g.links = fs.list_links(g.user['username'])
    return g.links


BULAN = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun',
         'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des']


@app.template_filter('tanggal')
def tanggal(ts):
    if not ts:
        return '-'

    return f'{ts.day} {BULAN[ts.month - 1]} {ts.year}'


def waktu_lalu(ts):
    if not ts:
        return '-'

    detik = int((datetime.now(timezone.utc) - ts).total_seconds())

    if detik < 60:
        return 'baru saja'
    if detik < 3600:
        return f'{detik // 60} mnt lalu'
    if detik < 86400:
        return f'{detik // 3600} jam lalu'

    return f'{detik // 86400} hari lalu'


def rapikan_urutan(username, prioritas=None):
    """Menomori ulang urutan 1, 2, 3, ... tanpa lubang atau kembar."""
    links = fs.list_links(username)

    links.sort(key=lambda l: (
        l.get('sort_order', 0),
        0 if l['id'] == prioritas else 1,
        l['created_at'],
    ))

    for nomor, link in enumerate(links, 1):
        if link.get('sort_order') != nomor:
            fs.update_link(link['id'], sort_order=nomor)


def validasi_tautan(form):
    title = form.get('title', '').strip()
    url = form.get('url', '').strip()
    icon = form.get('icon', '')
    category = form.get('category', '')

    try:
        sort_order = int(form.get('sort_order', '1'))
    except ValueError:
        sort_order = 0

    data = {
        'title': title,
        'url': url,
        'icon': icon,
        'category': category,
        'sort_order': sort_order,
    }

    error = None

    if not title or len(title) > 40:
        error = 'Nama tautan wajib diisi (maksimal 40 karakter).'
    elif (not url.startswith(('http://', 'https://'))
          or ' ' in url or len(url) > 500):
        error = 'URL harus diawali http:// atau https:// dan tanpa spasi.'
    elif icon not in AVAILABLE_ICONS:
        error = 'Pilih salah satu ikon.'
    elif category not in AVAILABLE_CATEGORIES:
        error = 'Kategori tidak valid.'
    elif not 1 <= sort_order <= MAKS_TAUTAN:
        error = f'Urutan harus antara 1 dan {MAKS_TAUTAN}.'

    return error, data


def ambil_tautan_milik_saya(link_id):
    """Mengambil tautan, hanya kalau memang milik pengguna yang masuk."""
    link = fs.get_link(link_id)

    if not link or link['username'] != g.user['username']:
        abort(404)

    return link


def ambil_tampilan(user):
    """Logo, foto latar, dan tema milik seorang pengguna (sudah divalidasi)."""
    gambar = fs.get_images(user['username'])

    logo = gambar['logo'] if GAMBAR_RE.match(gambar['logo']) else ''
    foto = gambar['background'] if GAMBAR_RE.match(gambar['background']) else ''

    tema = user.get('theme', 'marun')

    if tema not in THEMES:
        tema = 'marun'

    return logo, foto, tema


def ambil_bentuk(user):
    """Bentuk tombol milik seorang pengguna (sudah divalidasi)."""
    bentuk = user.get('button_style', 'oval')

    if bentuk not in BENTUK:
        bentuk = 'oval'

    return bentuk


def proses_gambar(berkas, jenis):
    """
    Mengecilkan dan mengompres gambar unggahan menjadi teks base64 (JPEG).
    jenis: 'logo' (dipotong persegi) atau 'background'.
    Melempar ValueError dengan pesan yang bisa ditampilkan ke pengguna.
    """
    data = berkas.stream.read(MAKS_UNGGAH + 1)

    if len(data) > MAKS_UNGGAH:
        raise ValueError('ukuran file maksimal 10 MB.')

    try:
        img = Image.open(BytesIO(data))

        if img.format not in ('JPEG', 'PNG', 'WEBP'):
            raise ValueError('hanya format JPG, PNG, atau WebP.')

        if img.format == 'JPEG':
            img.draft('RGB', (1800, 1800))   # baca versi kecil, hemat memori

        img = ImageOps.exif_transpose(img)
        img.load()
    except ValueError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError,
            Image.DecompressionBombError):
        raise ValueError('file bukan gambar yang valid.')

    # PNG transparan: letakkan di atas warna putih
    if img.mode in ('RGBA', 'LA') or (
            img.mode == 'P' and 'transparency' in img.info):
        img = img.convert('RGBA')
        latar = Image.new('RGB', img.size, (255, 255, 255))
        latar.paste(img, mask=img.split()[-1])
        img = latar
    else:
        img = img.convert('RGB')

    lanczos = Image.Resampling.LANCZOS

    if jenis == 'logo':
        img = ImageOps.fit(img, (320, 320), lanczos)
    else:
        img.thumbnail((1280, 1920), lanczos)

    batas = BATAS_BYTE[jenis]

    for _ in range(4):
        for kualitas in (85, 75, 65, 55, 45, 35):
            buf = BytesIO()
            img.save(buf, 'JPEG', quality=kualitas, optimize=True)

            if buf.tell() <= batas:
                teks = base64.b64encode(buf.getvalue()).decode()
                return 'data:image/jpeg;base64,' + teks

        img = img.resize(
            (int(img.width * 0.8), int(img.height * 0.8)), lanczos
        )

    raise ValueError('gambar terlalu rumit, coba gambar lain.')


@app.context_processor
def data_umum():
    user = g.get('user')

    if not user:
        return {}

    return {'me': user, 'jumlah_tautan': len(links_saya())}


# =================================================
# BERANDA
# =================================================

@app.route('/')
def beranda():
    if 'username' in session:
        return redirect(halaman_awal())
    return redirect(url_for('login'))


# =================================================
# DAFTAR
# =================================================

@app.route('/daftar', methods=['GET', 'POST'])
def register():
    if 'username' in session:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        nama = request.form.get('display_name', '').strip()
        username = request.form.get('username', '').strip().lower()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        konfirmasi = request.form.get('confirm', '')

        error = None

        if not nama or len(nama) > 40:
            error = 'Nama tampilan wajib diisi (maksimal 40 karakter).'
        elif not USERNAME_RE.match(username):
            error = ('Username 3-20 karakter, hanya huruf kecil, '
                     'angka, dan garis bawah (_).')
        elif username in RESERVED:
            error = 'Username itu tidak boleh dipakai. Pilih yang lain.'
        elif not EMAIL_RE.match(email):
            error = 'Format email tidak valid.'
        elif len(password) < 8:
            error = 'Password minimal 8 karakter.'
        elif password != konfirmasi:
            error = 'Konfirmasi password tidak sama.'
        elif fs.get_user_by_email(email):
            error = 'Email itu sudah terdaftar. Silakan masuk.'

        if not error:
            berhasil = fs.create_user(
                username=username,
                email=email,
                password_hash=generate_password_hash(password),
                display_name=nama,
            )

            if not berhasil:
                error = 'Username itu sudah dipakai. Pilih yang lain.'

        if error:
            flash(error, 'error')
            return render_template('auth/register.html', form=request.form)

        flash('Akun berhasil dibuat. Silakan masuk.', 'success')
        return redirect(url_for('login'))

    return render_template('auth/register.html', form={})


# =================================================
# MASUK / KELUAR
# =================================================

@app.route('/masuk', methods=['GET', 'POST'])
def login():
    if 'username' in session:
        return redirect(halaman_awal())

    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')

        user = fs.get_user_by_email(email) if email else None

        if user and check_password_hash(user['password_hash'], password):
            session.clear()
            session['username'] = user['username']
            session['role'] = user.get('role', 'user')

            return redirect(halaman_awal())

        flash('Email atau password salah.', 'error')
        return render_template('auth/login.html', email=email)

    return render_template('auth/login.html', email='')


@app.route('/keluar')
def logout():
    session.clear()
    flash('Kamu sudah keluar.', 'success')
    return redirect(url_for('login'))


# =================================================
# DASHBOARD PENGGUNA
# =================================================

@app.route('/dashboard')
@pengguna_required
def dashboard():
    username = g.user['username']

    links = links_saya()
    clicks = fs.list_clicks(username)

    sekarang = datetime.now(timezone.utc)
    batas7 = sekarang - timedelta(days=7)
    batas14 = sekarang - timedelta(days=14)

    total_klik = sum(l.get('click_count', 0) for l in links)

    klik_7 = sum(1 for c in clicks if c['created_at'] >= batas7)
    klik_sebelumnya = sum(
        1 for c in clicks if batas14 <= c['created_at'] < batas7
    )

    if klik_sebelumnya:
        growth = round((klik_7 - klik_sebelumnya) / klik_sebelumnya * 100)
    else:
        growth = None

    judul = {l['id']: l['title'] for l in links}

    recent = [
        {
            'title': judul.get(c['link_id'], '(tautan dihapus)'),
            'waktu': waktu_lalu(c['created_at']),
        }
        for c in clicks[:5]
    ]

    logo, foto, tema = ambil_tampilan(g.user)

    return render_template(
        'user/dashboard.html',
        links=links,
        total_klik=total_klik,
        klik_7=klik_7,
        growth=growth,
        recent=recent,
        logo=logo, foto=foto, tema=tema,
        bentuk=ambil_bentuk(g.user),
    )


# =================================================
# TAUTAN: TAMBAH / EDIT / HAPUS / AKTIF / URUTAN
# =================================================

@app.route('/tautan/tambah', methods=['GET', 'POST'])
@pengguna_required
def add_link():
    username = g.user['username']
    links = links_saya()

    if request.method == 'POST':
        if len(links) >= MAKS_TAUTAN:
            flash(f'Maksimal {MAKS_TAUTAN} tautan per akun.', 'error')
            return redirect(url_for('dashboard'))

        error, data = validasi_tautan(request.form)

        if error:
            flash(error, 'error')
            return render_template(
                'user/form_link.html', mode='tambah', link=data,
                icon_labels=ICON_LABELS, categories=AVAILABLE_CATEGORIES,
            )

        link_id = fs.add_link(
            username, data['title'], data['url'],
            data['icon'], data['category'], data['sort_order'],
        )

        rapikan_urutan(username, prioritas=link_id)

        flash('Tautan berhasil ditambahkan.', 'success')
        return redirect(url_for('dashboard') + '#tautan')

    link = {
        'title': '',
        'url': 'https://',
        'icon': '',
        'category': AVAILABLE_CATEGORIES[0],
        'sort_order': len(links) + 1,
    }

    return render_template(
        'user/form_link.html', mode='tambah', link=link,
        icon_labels=ICON_LABELS, categories=AVAILABLE_CATEGORIES,
    )


@app.route('/tautan/edit/<link_id>', methods=['GET', 'POST'])
@pengguna_required
def edit_link(link_id):
    link = ambil_tautan_milik_saya(link_id)

    if request.method == 'POST':
        error, data = validasi_tautan(request.form)

        if error:
            flash(error, 'error')
            data['id'] = link_id
            return render_template(
                'user/form_link.html', mode='edit', link=data,
                icon_labels=ICON_LABELS, categories=AVAILABLE_CATEGORIES,
            )

        fs.update_link(link_id, **data)
        rapikan_urutan(g.user['username'], prioritas=link_id)

        flash('Tautan berhasil diperbarui.', 'success')
        return redirect(url_for('dashboard') + '#tautan')

    return render_template(
        'user/form_link.html', mode='edit', link=link,
        icon_labels=ICON_LABELS, categories=AVAILABLE_CATEGORIES,
    )


@app.route('/tautan/hapus/<link_id>', methods=['POST'])
@pengguna_required
def delete_link(link_id):
    ambil_tautan_milik_saya(link_id)

    fs.delete_link(link_id)
    rapikan_urutan(g.user['username'])

    flash('Tautan berhasil dihapus.', 'success')
    return redirect(url_for('dashboard') + '#tautan')


@app.route('/tautan/toggle/<link_id>', methods=['POST'])
@pengguna_required
def toggle_link(link_id):
    link = ambil_tautan_milik_saya(link_id)

    fs.update_link(link_id, is_active=not link.get('is_active', True))

    return redirect(url_for('dashboard') + '#tautan')


@app.route('/tautan/pindah/<link_id>/<direction>', methods=['POST'])
@pengguna_required
def move_link(link_id, direction):
    ambil_tautan_milik_saya(link_id)

    if direction not in ('up', 'down'):
        abort(404)

    links = fs.list_links(g.user['username'])
    ids = [l['id'] for l in links]

    i = ids.index(link_id)
    j = i - 1 if direction == 'up' else i + 1

    if 0 <= j < len(links):
        a, b = links[i], links[j]

        fs.update_link(a['id'], sort_order=b['sort_order'])
        fs.update_link(b['id'], sort_order=a['sort_order'])

    return redirect(url_for('dashboard') + '#tautan')


# =================================================
# PENGATURAN TAMPILAN
# =================================================

@app.route('/tampilan', methods=['GET', 'POST'])
@pengguna_required
def tampilan():
    user = g.user
    username = user['username']

    logo, foto, tema = ambil_tampilan(user)

    nilai = {
        'display_name': user.get('display_name', ''),
        'subtitle': user.get('subtitle', ''),
        'info_banner': user.get('info_banner', ''),
        'info_active': bool(user.get('info_active')),
        'theme': tema,
        'button_style': ambil_bentuk(user),
    }

    if request.method == 'POST':
        nilai = {
            'display_name': request.form.get('display_name', '').strip(),
            'subtitle': request.form.get('subtitle', '').strip(),
            'info_banner': request.form.get('info_banner', '').strip(),
            'info_active': 'info_active' in request.form,
            'theme': request.form.get('theme', ''),
            'button_style': request.form.get('button_style', ''),
        }

        error = None

        if not nilai['display_name'] or len(nilai['display_name']) > 40:
            error = 'Nama tampilan wajib diisi (maksimal 40 karakter).'
        elif len(nilai['subtitle']) > 80:
            error = 'Deskripsi singkat maksimal 80 karakter.'
        elif len(nilai['info_banner']) > 160:
            error = 'Banner info maksimal 160 karakter.'
        elif nilai['theme'] not in THEMES:
            error = 'Pilih salah satu tema warna.'
        elif nilai['button_style'] not in BENTUK:
            error = 'Pilih salah satu bentuk tombol.'

        # proses semua gambar dulu, supaya tidak tersimpan setengah-setengah
        gambar_baru = {}

        if not error:
            for jenis, nama in (('logo', 'Logo'), ('background', 'Foto latar')):
                berkas = request.files.get(jenis)

                if berkas and berkas.filename:
                    try:
                        gambar_baru[jenis] = proses_gambar(berkas, jenis)
                    except ValueError as e:
                        error = f'{nama}: {e}'
                        break

                elif request.form.get('hapus_' + jenis):
                    gambar_baru[jenis] = ''

        if error:
            flash(error, 'error')
        else:
            fs.update_user(username, **nilai)

            for jenis, isi in gambar_baru.items():
                fs.set_image(username, jenis, isi)

            flash('Tampilan berhasil disimpan.', 'success')
            return redirect(url_for('tampilan'))

    return render_template(
        'user/tampilan.html',
        v=nilai, logo=logo, foto=foto, tema_list=TEMA_LABELS,
        bentuk_list=BENTUK_LABELS,
    )


# =================================================
# PROFIL AKUN (PENGGUNA & ADMIN)
# =================================================

@app.route('/profil', methods=['GET', 'POST'])
@login_required
def profil():
    user = g.user
    username = user['username']

    nilai = {
        'display_name': user.get('display_name', ''),
        'username': username,
        'email': user.get('email', ''),
    }

    if request.method == 'POST':
        nilai = {
            'display_name': request.form.get('display_name', '').strip(),
            'username': request.form.get('username', '').strip().lower().lstrip('@'),
            'email': request.form.get('email', '').strip().lower(),
        }

        lama = request.form.get('password_lama', '')
        baru = request.form.get('password_baru', '')
        konfirmasi = request.form.get('konfirmasi', '')

        username_berubah = nilai['username'] != username
        email_berubah = nilai['email'] != user.get('email', '')
        pemilik_email = fs.get_user_by_email(nilai['email']) if email_berubah else None

        error = None

        if not nilai['display_name'] or len(nilai['display_name']) > 40:
            error = 'Nama wajib diisi (maksimal 40 karakter).'
        elif not USERNAME_RE.match(nilai['username']):
            error = ('Username 3-20 karakter, hanya huruf kecil, '
                     'angka, dan garis bawah (_).')
        elif username_berubah and nilai['username'] in RESERVED:
            error = 'Username itu tidak boleh dipakai. Pilih yang lain.'
        elif username_berubah and fs.get_user(nilai['username']):
            error = 'Username itu sudah dipakai. Pilih yang lain.'
        elif not EMAIL_RE.match(nilai['email']):
            error = 'Format email tidak valid.'
        elif pemilik_email and pemilik_email['username'] != username:
            error = 'Email itu sudah dipakai akun lain.'
        elif baru and len(baru) < 8:
            error = 'Password baru minimal 8 karakter.'
        elif baru and baru != konfirmasi:
            error = 'Konfirmasi password baru tidak sama.'
        elif (email_berubah or baru) and not check_password_hash(
                user['password_hash'], lama):
            error = ('Untuk mengubah email atau password, isi password '
                     'saat ini dengan benar.')

        if error:
            flash(error, 'error')
        else:
            perubahan = {
                'display_name': nilai['display_name'],
                'email': nilai['email'],
            }

            if baru:
                perubahan['password_hash'] = generate_password_hash(baru)

            fs.update_user(username, **perubahan)

            if username_berubah:
                try:
                    berhasil = akun_db.ganti_username(username, nilai['username'])
                except Exception:
                    berhasil = None

                if berhasil:
                    session['username'] = nilai['username']
                elif berhasil is False:
                    flash('Username itu sudah dipakai. Pilih yang lain.', 'error')
                    return redirect(url_for('profil'))
                else:
                    flash('Data lain tersimpan, tetapi username gagal diganti. '
                          'Coba lagi nanti.', 'error')
                    return redirect(url_for('profil'))

            flash('Profil berhasil disimpan.', 'success')
            return redirect(url_for('profil'))

    return render_template(
        'profil.html',
        v=nilai, akun=user,
        layout='admin/base.html' if user.get('role') == 'admin'
                else 'user/base.html',
    )


# =================================================
# PANEL ADMIN (HANYA MEMANTAU & MENGELOLA)
# =================================================

SEJAK = datetime(1970, 1, 1, tzinfo=timezone.utc)


def semua_tautan():
    """Seluruh tautan dari semua pengguna (satu kali baca)."""
    return [
        dict(d.to_dict(), id=d.id)
        for d in fs.db.collection('links').stream()
    ]


def data_pantau():
    """Daftar pengguna (beserta jumlah tautan & klik) dan daftar semua
    tautan (beserta nama pemiliknya), keduanya dari yang terbaru."""
    semua = fs.list_users()
    tautan = semua_tautan()

    tautan.sort(key=lambda l: l.get('created_at') or SEJAK, reverse=True)

    hitung = {}

    for l in tautan:
        h = hitung.setdefault(l['username'], {'tautan': 0, 'aktif': 0, 'klik': 0})
        h['tautan'] += 1
        h['aktif'] += 1 if l.get('is_active', True) else 0
        h['klik'] += l.get('click_count', 0)

    pengguna = []

    for u in semua:
        h = hitung.get(u['username'], {'tautan': 0, 'aktif': 0, 'klik': 0})

        pengguna.append(dict(
            u,
            jumlah_tautan=h['tautan'],
            jumlah_aktif=h['aktif'],
            total_klik=h['klik'],
        ))

    nama = {u['username']: u.get('display_name', u['username']) for u in semua}

    for l in tautan:
        l['pemilik'] = nama.get(l['username'], l['username'])
        l['waktu'] = waktu_lalu(l.get('created_at'))

    return pengguna, tautan


def tujuan_aman(url, bawaan):
    """Alamat kembali hanya boleh berupa halaman admin."""
    if url and url.startswith('/admin'):
        return url

    return bawaan


@app.route('/admin')
@admin_required
def admin_dashboard():
    pengguna, tautan = data_pantau()

    biasa = [u for u in pengguna if u.get('role', 'user') != 'admin']

    batas7 = datetime.now(timezone.utc) - timedelta(days=7)

    baru7 = sum(
        1 for u in biasa
        if u.get('created_at') and u['created_at'] >= batas7
    )

    return render_template(
        'admin/dashboard.html',
        total_pengguna=len(biasa),
        baru7=baru7,
        total_tautan=len(tautan),
        tautan_aktif=sum(1 for l in tautan if l.get('is_active', True)),
        total_klik=sum(l.get('click_count', 0) for l in tautan),
        pengguna_baru=biasa[:5],
        tautan_baru=tautan[:6],
    )


@app.route('/admin/pengguna')
@admin_required
def admin_pengguna():
    pengguna, _ = data_pantau()

    return render_template('admin/pengguna.html', pengguna=pengguna)


@app.route('/admin/pengguna/<username>')
@admin_required
def admin_pengguna_detail(username):
    pengguna, tautan = data_pantau()

    ditemukan = [u for u in pengguna if u['username'] == username.lower()]

    if not ditemukan:
        abort(404)

    milik = [l for l in tautan if l['username'] == ditemukan[0]['username']]
    milik.sort(key=lambda l: l.get('sort_order', 0))

    return render_template(
        'admin/pengguna_detail.html',
        u=ditemukan[0], tautan=milik,
    )


@app.route('/admin/tautan')
@admin_required
def admin_tautan():
    _, tautan = data_pantau()

    return render_template('admin/tautan.html', tautan=tautan)


@app.route('/admin/pengguna/hapus/<username>', methods=['POST'])
@admin_required
def admin_hapus_pengguna(username):
    target = fs.get_user(username)

    if not target:
        abort(404)

    if target['username'] == g.user['username']:
        flash('Kamu tidak bisa menghapus akunmu sendiri.', 'error')
    elif target.get('role') == 'admin':
        flash('Akun admin tidak bisa dihapus dari sini.', 'error')
    else:
        fs.delete_user(target['username'])
        flash(f"Akun @{target['username']} beserta seluruh tautannya dihapus.",
              'success')

    return redirect(url_for('admin_pengguna'))


@app.route('/admin/tautan/hapus/<link_id>', methods=['POST'])
@admin_required
def admin_hapus_tautan(link_id):
    tautan = fs.get_link(link_id)

    if not tautan:
        abort(404)

    fs.delete_link(link_id)
    rapikan_urutan(tautan['username'])

    flash(f"Tautan \"{tautan['title']}\" milik @{tautan['username']} dihapus.",
          'success')

    return redirect(tujuan_aman(
        request.form.get('kembali'), url_for('admin_tautan')
    ))


# =================================================
# HALAMAN PUBLIK (DIBUKA SIAPA SAJA)
# =================================================

@app.route('/u/<username>')
def public_page(username):
    user = fs.get_user(username)

    # akun admin tidak punya halaman publik
    if not user or user.get('role') == 'admin':
        abort(404)

    links = [
        l for l in fs.list_links(user['username'])
        if l.get('is_active', True)
    ]

    utama = [l for l in links if l['category'] == 'Tautan Utama']
    sosial = [l for l in links if l['category'] == 'Media Sosial']

    logo, foto, tema = ambil_tampilan(user)

    return render_template(
        'publik.html',
        user=user, utama=utama, sosial=sosial,
        logo=logo, foto=foto, tema=tema,
        bentuk=ambil_bentuk(user),
    )


@app.route('/go/<link_id>')
def go_link(link_id):
    """Mencatat klik, lalu meneruskan pengunjung ke tujuan sebenarnya."""
    link = fs.get_link(link_id)

    if not link or not link.get('is_active', True):
        abort(404)

    try:
        fs.add_click(link_id, link['username'])
    except Exception:
        # gagal mencatat klik tidak boleh menghalangi pengunjung
        pass

    return redirect(link['url'])


@app.errorhandler(404)
def tidak_ditemukan(e):
    # halaman yang dibuka pengunjung dari luar (alamat tautan seseorang):
    # jangan arahkan ke beranda aplikasi, cukup minta periksa alamatnya
    publik = request.path.startswith(('/u/', '/go/'))

    return render_template('404.html', publik=publik), 404


@app.errorhandler(413)
def terlalu_besar(e):
    flash('Ukuran unggahan terlalu besar.', 'error')

    if 'username' in session:
        return redirect(url_for('tampilan'))

    return redirect(url_for('login'))


if __name__ == '__main__':
    app.run(debug=True)