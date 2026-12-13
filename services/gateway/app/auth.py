"""Autentikasi token (JWT HS256) di gateway. Tidak ada kredensial di kode: semua dari environment."""
import hashlib
import hmac
import time
from functools import wraps

import jwt
from flask import current_app, g, jsonify, request

ITERATIONS = 100_000


def hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), ITERATIONS).hex()


def parse_users(spec: str) -> dict:
    """Format: 'username:role:salt:hexhash;username2:role:salt:hexhash' (lihat scripts/make_user.py)."""
    users = {}
    for item in filter(None, (spec or "").split(";")):
        username, role, salt, digest = item.strip().split(":")
        users[username] = {"role": role, "salt": salt, "hash": digest}
    return users


def verify_login(username: str, password: str):
    u = current_app.config["USERS"].get(username)
    # hitung hash tetap dilakukan agar waktu respons tidak membocorkan keberadaan username
    salt = u["salt"] if u else "x"
    digest = hash_password(password or "", salt)
    if u and hmac.compare_digest(digest, u["hash"]):
        return u["role"]
    return None


def issue_token(username: str, role: str) -> str:
    now = int(time.time())
    payload = {"sub": username, "role": role, "iat": now, "exp": now + current_app.config["TOKEN_TTL"]}
    return jwt.encode(payload, current_app.config["JWT_SECRET"], algorithm="HS256")


def login_required(roles=None):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            hdr = request.headers.get("Authorization", "")
            if not hdr.startswith("Bearer "):
                return jsonify(error="unauthorized", message="Token Bearer wajib"), 401
            try:
                claims = jwt.decode(hdr[7:], current_app.config["JWT_SECRET"], algorithms=["HS256"])
            except jwt.ExpiredSignatureError:
                return jsonify(error="token_expired", message="Token kedaluwarsa"), 401
            except jwt.InvalidTokenError:
                return jsonify(error="unauthorized", message="Token tidak valid"), 401
            g.user, g.role = claims["sub"], claims.get("role", "employee")
            if roles and g.role not in roles:
                return jsonify(error="forbidden", message="Hak akses tidak mencukupi"), 403
            return fn(*a, **kw)
        return wrapper
    return deco
