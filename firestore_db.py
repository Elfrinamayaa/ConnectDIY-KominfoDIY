import os
import json
from datetime import datetime, timezone

import firebase_admin
from firebase_admin import credentials, firestore
from google.api_core.exceptions import AlreadyExists
from google.cloud.firestore_v1.base_query import FieldFilter
from dotenv import load_dotenv

load_dotenv()


# =================================================
# KONEKSI
#   - di laptop : membaca file firebase-key.json
#   - di Vercel : membaca isi kunci dari FIREBASE_KEY_JSON
# =================================================

def _siapkan_firebase():
    try:
        firebase_admin.get_app()
        return
    except ValueError:
        pass

    kunci_json = os.getenv('FIREBASE_KEY_JSON')

    if kunci_json:
        cred = credentials.Certificate(json.loads(kunci_json))
    else:
        path = os.getenv('FIREBASE_KEY_PATH', 'firebase-key.json')

        if not os.path.isabs(path):
            path = os.path.join(os.path.dirname(os.path.abspath(__file__)), path)

        if not os.path.exists(path):
            raise RuntimeError(f'File kunci Firebase tidak ditemukan: {path}')

        cred = credentials.Certificate(path)

    firebase_admin.initialize_app(cred)


_siapkan_firebase()
db = firestore.client()


# =================================================
# PEMBANTU
# =================================================

def sekarang():
    return datetime.now(timezone.utc)


def _ke_dict(doc):
    data = doc.to_dict() or {}
    data['id'] = doc.id
    return data


def _hapus_hasil_query(query):
    for doc in query.stream():
        doc.reference.delete()


# =================================================
# PENGGUNA
# =================================================

def get_user(username):
    doc = db.collection('users').document(username.lower()).get()
    return _ke_dict(doc) if doc.exists else None


def get_user_by_email(email):
    query = (
        db.collection('users')
        .where(filter=FieldFilter('email', '==', email.lower()))
        .limit(1)
    )

    for doc in query.stream():
        return _ke_dict(doc)

    return None


def create_user(username, email, password_hash, display_name=None, role='user'):
    """Mengembalikan True kalau berhasil, False kalau username sudah dipakai."""
    username = username.lower()

    data = {
        'username': username,
        'email': email.lower(),
        'password_hash': password_hash,
        'display_name': display_name or username,
        'subtitle': '',
        'info_banner': '',
        'info_active': False,
        'theme': 'marun',
        'role': role,
        'created_at': sekarang(),
    }

    try:
        db.collection('users').document(username).create(data)
        return True
    except AlreadyExists:
        return False


def update_user(username, **fields):
    db.collection('users').document(username.lower()).update(fields)


def list_users():
    users = [_ke_dict(d) for d in db.collection('users').stream()]
    users.sort(key=lambda u: u.get('created_at') or sekarang(), reverse=True)
    return users


def delete_user(username):
    """Menghapus pengguna beserta semua tautan, klik, dan fotonya."""
    username = username.lower()

    _hapus_hasil_query(
        db.collection('clicks').where(filter=FieldFilter('username', '==', username))
    )
    _hapus_hasil_query(
        db.collection('links').where(filter=FieldFilter('username', '==', username))
    )

    db.collection('images').document(username).delete()
    db.collection('users').document(username).delete()


# =================================================
# TAUTAN
# =================================================

def list_links(username):
    query = db.collection('links').where(
        filter=FieldFilter('username', '==', username.lower())
    )

    links = [_ke_dict(d) for d in query.stream()]
    links.sort(key=lambda l: l.get('sort_order', 0))

    return links


def get_link(link_id):
    doc = db.collection('links').document(link_id).get()
    return _ke_dict(doc) if doc.exists else None


def add_link(username, title, url, icon, category, sort_order):
    ref = db.collection('links').document()

    ref.set({
        'username': username.lower(),
        'title': title,
        'url': url,
        'icon': icon,
        'category': category,
        'sort_order': sort_order,
        'is_active': True,
        'click_count': 0,
        'created_at': sekarang(),
    })

    return ref.id


def update_link(link_id, **fields):
    db.collection('links').document(link_id).update(fields)


def delete_link(link_id):
    _hapus_hasil_query(
        db.collection('clicks').where(filter=FieldFilter('link_id', '==', link_id))
    )

    db.collection('links').document(link_id).delete()


# =================================================
# KLIK
# =================================================

def add_click(link_id, username):
    db.collection('clicks').document().set({
        'link_id': link_id,
        'username': username.lower(),
        'created_at': sekarang(),
    })

    db.collection('links').document(link_id).update({
        'click_count': firestore.Increment(1)
    })


def list_clicks(username):
    query = db.collection('clicks').where(
        filter=FieldFilter('username', '==', username.lower())
    )

    clicks = [_ke_dict(d) for d in query.stream()]
    clicks.sort(key=lambda c: c['created_at'], reverse=True)

    return clicks


# =================================================
# FOTO (logo dan latar)
# =================================================

def get_images(username):
    doc = db.collection('images').document(username.lower()).get()
    data = doc.to_dict() if doc.exists else {}

    return {
        'logo': data.get('logo', ''),
        'background': data.get('background', ''),
    }


def set_image(username, field, value):
    """field: 'logo' atau 'background'. value: teks base64, atau '' untuk menghapus."""
    db.collection('images').document(username.lower()).set(
        {field: value}, merge=True
    )