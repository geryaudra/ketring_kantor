"""Melatih model dan menyimpannya sebagai berkas JSON berversi.  Pakai: python train/train.py [versi]"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[1] / "libs" / "platform_kit"))  # hanya untuk eksekusi lokal
from app.model import load_csv, train  # noqa: E402

if __name__ == "__main__":
    version = sys.argv[1] if len(sys.argv) > 1 else "v1"
    model = train(load_csv(ROOT / "data" / "sample_orders.csv"), version)
    out = ROOT / "models" / f"recommender-{version}.json"
    out.write_text(json.dumps(model, indent=1, ensure_ascii=False))
    print(f"model {version}: {model['n_rows']} baris, {model['n_users']} pengguna -> {out}")
