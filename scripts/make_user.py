"""Membuat entri GATEWAY_USERS (username:role:salt:hash). Pakai: python scripts/make_user.py budi employee"""
import getpass
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "libs" / "platform_kit"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services" / "gateway"))
from app.auth import hash_password  # noqa: E402

if __name__ == "__main__":
    user, role = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "employee"
    pw = sys.argv[3] if len(sys.argv) > 3 else getpass.getpass("Password: ")
    salt = secrets.token_hex(8)
    print(f"{user}:{role}:{salt}:{hash_password(pw, salt)}")
