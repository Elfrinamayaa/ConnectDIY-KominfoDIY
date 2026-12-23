# ConnectDIY

Platform tautan multi-pengguna ala Linktree untuk **Diskominfo DIY**. Setiap pengguna mendaftar, mengelola tautannya sendiri, mengatur tampilan halaman publiknya, lalu membagikan satu alamat singkat (`/u/<username>`). Administrator memantau seluruh pengguna dan tautan dari panel terpisah.

---

## Fitur

### Pengguna
- Daftar dan masuk dengan **email + password** (password disimpan sebagai hash).
- **Kelola tautan**: tambah, ubah, hapus, aktif/nonaktifkan, dan atur urutan. Tiap tautan punya judul, URL, ikon, dan kategori (Tautan Utama / Media Sosial).
- **Tampilan Halaman**:
  - nama tampilan, subjudul, dan banner "Info"
  - unggah **logo** dan **foto latar**
  - pilihan tema: Marun, Biru, Hijau, Putih, Hitam, dan Netral (cocok untuk foto latar)
  - pilihan bentuk tombol: Oval, Kotak membulat, Kotak
  - **pratinjau langsung** yang sama dengan halaman publik
- **Profil Saya**: ubah nama, username, email, dan password. Perubahan email atau password meminta password saat ini.
- **Halaman publik** `/u/<username>`, responsif di HP, tablet, dan laptop.
- **Pencatatan klik** untuk setiap tautan.

### Administrator
- **Ringkasan**: jumlah pengguna, tautan, klik, dan data terbaru.
- **Pengguna**: daftar yang bisa dicari, detail per pengguna, dan hapus pengguna beserta seluruh datanya.
- **Semua Tautan**: pantau dan hapus tautan siapa pun.
- Admin hanya memantau dan mengelola. Admin tidak punya halaman publik dan tidak mengelola tautan sendiri.
- Halaman admin tampil sebagai **404** bagi pengguna biasa, sehingga tidak terlihat keberadaannya.

### Keamanan
- Password di-hash (Werkzeug).
- Tidak ada pendaftaran admin lewat web. Akun admin hanya dibuat dengan skrip `buat_admin.py`.
- Konfirmasi hapus memakai atribut `data-*`, bukan JavaScript inline, untuk mencegah XSS dari judul tautan.
- Pengalihan setelah aksi admin dibatasi ke alamat `/admin` saja.
- Username yang bentrok dengan rute aplikasi (misalnya `admin`, `login`) tidak bisa dipakai.
- Kunci rahasia tidak pernah ikut ke Git (lihat `.gitignore`).

---

## Teknologi

| Bagian | Yang dipakai |
|---|---|
| Backend | Python 3, Flask, Jinja2 |
| Database | Firebase Firestore (`firebase-admin`) |
| Gambar | Pillow (diubah ukurannya, disimpan sebagai base64 di Firestore) |
| Autentikasi | Sesi Flask dan hash password Werkzeug |
| Frontend | HTML, CSS, dan JavaScript biasa |
| Deploy | Vercel |

---

## Struktur Proyek

```
ConnectDIY/
├── app.py                  # aplikasi Flask: semua rute
├── config.py               # konfigurasi (SECRET_KEY dari .env)
├── firestore_db.py         # lapisan data Firestore
├── akun_db.py              # ganti username (memindahkan data terkait)
├── buat_admin.py           # skrip membuat akun admin
├── requirements.txt
├── .gitignore
├── static/
│   ├── css/
│   │   ├── admin.css       # dashboard pengguna dan panel admin
│   │   ├── auth.css        # halaman masuk, daftar, dan 404
│   │   └── publik.css      # halaman publik
│   └── images/logo.png
└── templates/
    ├── 404.html
    ├── profil.html
    ├── publik.html
    ├── _ikon.html
    ├── auth/               # login.html, register.html
    ├── user/               # base, dashboard, form_link, tampilan
    └── admin/              # base, dashboard, pengguna, pengguna_detail, tautan
```

---

## Struktur Data (Firestore)

| Koleksi | ID dokumen | Isi |
|---|---|---|
| `users` | username (huruf kecil) | username, email, password_hash, display_name, subtitle, info_banner, info_active, theme, button_style, role (`user`/`admin`), created_at |
| `images` | username | logo dan background (data URI base64) |
| `links` | otomatis | username, title, url, icon, category, sort_order, is_active, click_count, created_at |
| `clicks` | otomatis | link_id, username, created_at |

---

## Menjalankan di Komputer Sendiri

### 1. Unduh proyek

```bash
git clone https://github.com/Elfrinamayaa/ConnectDIY-KominfoDIY.git
cd ConnectDIY-KominfoDIY
```

### 2. Buat virtual environment dan pasang dependensi

```bash
python -m venv venv
venv\Scripts\activate        # Windows
# source venv/bin/activate   # macOS / Linux

pip install -r requirements.txt
```

### 3. Siapkan Firebase

1. Buka [Firebase Console](https://console.firebase.google.com) dan buat proyek.
2. Aktifkan **Firestore Database**.
3. Buka **Project settings → Service accounts → Generate new private key**.
4. Simpan file hasil unduhan sebagai **`firebase-key.json`** di folder utama proyek.

> ⚠️ `firebase-key.json` adalah kunci master database. **Jangan pernah** di-commit, dibagikan, atau ditempel di chat. File ini sudah masuk `.gitignore`.

### 4. Buat file `.env`

Di folder utama proyek, buat file bernama `.env`:

```
SECRET_KEY=isi-dengan-kunci-acak-buatanmu
```

Cara membuat nilainya:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Aplikasi akan berhenti dengan pesan error kalau `SECRET_KEY` belum diisi.

### 5. Buat akun admin

```bash
python buat_admin.py
```

Isi username, email, nama, dan password (minimal 8 karakter). Akun admin hanya bisa dibuat dengan cara ini.

### 6. Jalankan aplikasi

```bash
python app.py
```

Buka `http://127.0.0.1:5000`.

---

## Alamat Penting

| Alamat | Fungsi |
|---|---|
| `/daftar` | Pendaftaran pengguna baru |
| `/masuk` | Masuk |
| `/dashboard` | Dashboard pengguna |
| `/tampilan` | Pengaturan tampilan halaman |
| `/profil` | Profil Saya |
| `/u/<username>` | Halaman publik milik pengguna |
| `/admin` | Panel admin (khusus administrator) |

---

## Variabel Lingkungan

| Nama | Wajib | Keterangan |
|---|---|---|
| `SECRET_KEY` | Ya | Kunci untuk menandatangani sesi |
| `FIREBASE_KEY_JSON` | Saat deploy | Isi lengkap file service account (JSON) sebagai teks. Dipakai di hosting yang tidak menyimpan file. Secara lokal cukup memakai `firebase-key.json`. |

---

## Deploy ke Vercel

1. Hubungkan repositori GitHub ini ke Vercel.
2. Di **Settings → Environment Variables**, isi `SECRET_KEY` dan `FIREBASE_KEY_JSON`.
3. Deploy.

**Catatan batas unggahan:** fungsi serverless Vercel membatasi ukuran request sekitar **4,5 MB**. Foto yang lebih besar dari itu tidak bisa diunggah di versi deploy. Gunakan foto yang lebih kecil.

---

## Catatan Penting

- Gambar (logo dan foto latar) disimpan sebagai base64 di Firestore. Logo dikecilkan ke 320 px (maks. ± 90 KB) dan foto latar dikompres (maks. ± 420 KB).
- Mengganti username mengubah alamat publik. Alamat lama akan menjadi 404.
- Halaman 404 untuk alamat publik (`/u/...`) hanya menampilkan tombol **Tutup**, tidak mengarah ke beranda aplikasi.

---

## Pengembang

**Elfrina Maya Prayela** (NIM 24051130009)
Dosen pembimbing: Akhsin Nurlayli

Dikembangkan untuk Diskominfo DIY.