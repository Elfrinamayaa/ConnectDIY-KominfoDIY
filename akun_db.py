"""
Operasi akun yang menyentuh banyak koleksi Firestore sekaligus.

Username dipakai sebagai ID dokumen (users, images) dan sebagai penanda
pemilik di links dan clicks, jadi mengganti username berarti memindahkan
semuanya ke ID yang baru.
"""

import firestore_db as fs

try:
    from google.cloud.firestore_v1.base_query import FieldFilter
except ImportError:                      # versi lama
    FieldFilter = None

UKURAN_BATCH = 400                       # batas Firestore: 500 operasi


def _milik(koleksi, username):
    """Semua dokumen di koleksi itu yang dimiliki username tersebut."""
    ref = fs.db.collection(koleksi)

    if FieldFilter:
        q = ref.where(filter=FieldFilter('username', '==', username))
    else:
        q = ref.where('username', '==', username)

    return list(q.stream())


def _ubah_pemilik(dokumen, username):
    """Mengganti field username pada banyak dokumen (dipecah per batch)."""
    for i in range(0, len(dokumen), UKURAN_BATCH):
        batch = fs.db.batch()

        for d in dokumen[i:i + UKURAN_BATCH]:
            batch.update(d.reference, {'username': username})

        batch.commit()


def ganti_username(lama, baru):
    """Memindahkan seluruh data akun dari username lama ke username baru.

    Mengembalikan False kalau username baru sudah dipakai. Kalau ada
    kegagalan di tengah jalan, perubahan dibatalkan lalu errornya
    diteruskan.
    """
    db = fs.db

    ref_lama = db.collection('users').document(lama)
    ref_baru = db.collection('users').document(baru)

    snap = ref_lama.get()

    if not snap.exists:
        raise ValueError('akun tidak ditemukan')

    data = snap.to_dict()
    data['username'] = baru

    # .create gagal kalau dokumennya sudah ada, jadi tidak bisa menimpa akun lain
    try:
        ref_baru.create(data)
    except Exception as e:
        if e.__class__.__name__ == 'AlreadyExists':
            return False
        raise

    tautan = _milik('links', lama)
    klik = _milik('clicks', lama)

    img_lama = db.collection('images').document(lama)
    img_snap = img_lama.get()

    try:
        _ubah_pemilik(tautan, baru)
        _ubah_pemilik(klik, baru)

        if img_snap.exists:
            db.collection('images').document(baru).set(img_snap.to_dict())

    except Exception:
        # batalkan: kembalikan pemilik, hapus dokumen baru
        _ubah_pemilik(_milik('links', baru), lama)
        _ubah_pemilik(_milik('clicks', baru), lama)
        db.collection('images').document(baru).delete()
        ref_baru.delete()
        raise

    # semuanya sudah pindah: hapus yang lama
    if img_snap.exists:
        img_lama.delete()

    ref_lama.delete()

    return True