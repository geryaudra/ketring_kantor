"""Membangkitkan data riwayat pesanan SINTETIS (bukan data nyata) untuk melatih model.

Setiap pengguna punya 'persona' selera; pilihan menu = 70% selera persona + 30% acak.
Seed tetap -> hasil reproducible.   Pakai:  python train/generate_data.py
"""
import csv
import random
from pathlib import Path

PERSONAS = {  # menu_id -> bobot (id mengacu ke seed Katalog)
    "pedas": {2: 5, 1: 2, 11: 2, 4: 1},
    "tradisional": {3: 5, 4: 3, 10: 4, 5: 2},
    "sehat": {7: 5, 8: 4, 12: 4, 9: 3, 6: 2},
    "praktis": {5: 4, 1: 4, 11: 3, 9: 2},
}
ALL_MENUS = list(range(1, 13))


def generate(n_users=80, n_weeks=8, seed=42):
    rnd = random.Random(seed)
    rows = []
    for u in range(n_users):
        persona = list(PERSONAS)[u % len(PERSONAS)]
        weights = PERSONAS[persona]
        for w in range(n_weeks):
            if rnd.random() < 0.15:  # tidak pesan di minggu ini
                continue
            for wd in range(5):
                if rnd.random() < 0.1:  # cuti/WFH di hari itu
                    continue
                if rnd.random() < 0.7:
                    ids, ws = zip(*weights.items(), strict=True)
                    mid = rnd.choices(ids, weights=ws)[0]
                else:
                    mid = rnd.choice(ALL_MENUS)
                rows.append({"user_id": f"u{u:03d}", "week": w, "weekday": wd, "menu_id": mid})
    return rows


if __name__ == "__main__":
    out = Path(__file__).resolve().parents[1] / "data" / "sample_orders.csv"
    rows = generate()
    with out.open("w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=["user_id", "week", "weekday", "menu_id"])
        wr.writeheader()
        wr.writerows(rows)
    print(f"{len(rows)} baris -> {out}")
