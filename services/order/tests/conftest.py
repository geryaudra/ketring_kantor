import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "libs" / "platform_kit"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402


@pytest.fixture()
def client(tmp_path):
    app = create_app({"DB_PATH": str(tmp_path / "c.db"), "INTERNAL_TOKEN": "tok"})
    c = app.test_client()
    c.environ_base["HTTP_X_INTERNAL_TOKEN"] = "tok"
    return c
