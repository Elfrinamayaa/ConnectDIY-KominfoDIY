"""
Membuat akun ADMIN ConnectDIY di Firestore.

Cara pakai (dari folder proyek, dengan venv aktif):

    python buat_admin.py

Akun admin tidak bisa didaftarkan lewat website, jadi hanya bisa dibuat
dengan skrip ini. Jangan membagikan skrip ini beserta password-mu.
"""

import re
from getpass import getpass

from werkzeug.security import generate_password_hash

import firestore_db as fs

USERNAME_RE = re.compile(r'^[a-z0-9_]{3,20}$')
EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


def tanya(teks, cek, pesan):
    """Mengulang pertanyaan sampai jawabannya lolos pemeriksaan."""
    while True:
        jawab = input(teks).strip().lower()

        if cek(jawab):
            return jawab

        print('  ->', pesan)


def main():
    print('=== Buat akun admin ConnectDIY ===\n')

    username = tanya(
        'Username admin (huruf kecil/angka/_, 3-20 karakter): ',
        USERNAME_RE.match,
        'Username tidak valid.',
    )

    ada = fs.get_user(username)

    if ada:
        if ada.get('role') == 'admin':
            print(f'\n@{username} sudah menjadi admin. Tidak ada yang diubah.')
            return

        ya = input(f'\n@{username} sudah ada sebagai pengguna biasa. '
                   'Jadikan admin? (y/n): ').strip().lower()

        if ya == 'y':
            fs.update_user(username, role='admin')
            print(f'\nSelesai: @{username} sekarang admin.')
        else:
            print('\nDibatalkan.')

        return

    email = tanya('Email: ', EMAIL_RE.match, 'Format email tidak valid.')

    if fs.get_user_by_email(email):
        print('\nEmail itu sudah dipakai akun lain. Dibatalkan.')
        return

    nama = input('Nama tampilan (boleh kosong): ').strip() or 'Admin'

    while True:
        password = getpass('Password (minimal 8 karakter): ')

        if len(password) < 8:
            print('  -> Password minimal 8 karakter.')
            continue

        if getpass('Ulangi password: ') != password:
            print('  -> Password tidak sama.')
            continue

        break

    berhasil = fs.create_user(
        username=username,
        email=email,
        password_hash=generate_password_hash(password),
        display_name=nama,
    )

    if berhasil:
        # jadikan admin (akun dibuat dulu sebagai pengguna biasa)
        fs.update_user(username, role='admin')

        print(f'\nSelesai: admin @{username} dibuat. Silakan masuk lewat /masuk.')
    else:
        print('\nGagal: username itu sudah dipakai.')


if __name__ == '__main__':
    main()