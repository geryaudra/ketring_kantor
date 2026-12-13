"""Model rekomendasi statistik ringan (tanpa dependensi ML berat).

Metode: skor = campuran (a) popularitas global/per-hari dan (b) kemiripan kosinus antar-item
(vektor jumlah pesanan per pengguna, item-based collaborative filtering), dikurangi penalti
pengulangan agar rencana mingguan bervariasi.
"""
import csv
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone

LIMITATIONS = [
    "Dilatih pada data SINTETIS 80 pengguna x 8 minggu; belum mencerminkan perilaku pelanggan nyata.",
    "Hanya memakai ID menu: tidak memahami rasa, bahan, alergi, atau diet kecuali lewat tag yang dikirim klien.",
    "Cold start: pengguna tanpa riwayat hanya mendapat urutan popularitas; menu baru (belum ada di model) mendapat skor netral.",
    "Tidak ada umpan balik daring: model hanya berubah bila dilatih ulang dan versi barunya dirilis.",
    "Bukan pengganti ketentuan kesehatan/alergi. Filter exclude_tags wajib dipakai untuk pantangan.",
]


def train(rows: list[dict], version: str = "v1") -> dict:
    total = len(rows)
    pop = Counter(int(r["menu_id"]) for r in rows)
    by_day = defaultdict(Counter)
    user_items = defaultdict(Counter)  # vektor jumlah pesanan per pengguna
    for r in rows:
        by_day[int(r["weekday"])][int(r["menu_id"])] += 1
        user_items[r["user_id"]][int(r["menu_id"])] += 1
    norm, dot = Counter(), Counter()
    for vec in user_items.values():
        for a, ca in vec.items():
            norm[a] += ca * ca
            for b, cb in vec.items():
                if a != b:
                    dot[(a, b)] += ca * cb
    neigh = defaultdict(dict)
    for (a, b), d in dot.items():  # kosinus antar-item (item-based collaborative filtering)
        neigh[a][b] = d / math.sqrt(norm[a] * norm[b])
    raw = json.dumps(rows, sort_keys=True).encode()
    return {
        "version": version,
        "method": "popularitas + item-based collaborative filtering (kosinus) + popularitas per hari",
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n_rows": total,
        "n_users": len({r["user_id"] for r in rows}),
        "data_sha256": hashlib.sha256(raw).hexdigest(),
        "popularity": {str(k): v / total for k, v in pop.items()},
        "weekday_popularity": {str(d): {str(k): v / sum(c.values()) for k, v in c.items()} for d, c in by_day.items()},
        "neighbors": {str(a): {str(b): round(s, 5) for b, s in sorted(n.items(), key=lambda x: -x[1])[:8]}
                      for a, n in neigh.items()},
    }


def load_csv(path) -> list[dict]:
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


class Recommender:
    W_POP, W_COOC, REPEAT_PENALTY, SAME_CATEGORY_PENALTY = 0.25, 0.75, 1.0, 0.3

    def __init__(self, model: dict):
        self.m = model
        mx = max(model["popularity"].values()) if model["popularity"] else 1.0
        self.pop = {int(k): v / mx for k, v in model["popularity"].items()}
        self.wd = {int(d): {int(k): v for k, v in x.items()} for d, x in model["weekday_popularity"].items()}
        self.neigh = {int(a): {int(b): s for b, s in n.items()} for a, n in model["neighbors"].items()}

    @property
    def meta(self):
        return {k: self.m[k] for k in ("version", "method", "trained_at", "n_rows", "n_users", "data_sha256")}

    def _co(self, menu_id: int, history: list[int]):
        hs = set(history)
        co, best = 0.0, None
        for h in hs:
            sc = 1.0 if h == menu_id else self.neigh.get(h, {}).get(menu_id, 0.0)  # kesukaan sendiri = kemiripan 1
            co += sc
            if best is None or sc > best[1]:
                best = (h, sc)
        return co / max(len(hs), 1), best

    def scores(self, candidates: list[dict], history: list[int]):
        """Skor dasar per kandidat. Dengan riwayat: ko-okurensi dinormalkan antar kandidat agar
        personalisasi tidak tertutup popularitas (temuan evaluasi: bobot popularitas 0.4 terlalu dominan)."""
        if not history:
            return {c["id"]: (self.pop.get(c["id"], 0.0), "populer di antara pelanggan (belum ada riwayat Anda)")
                    for c in candidates}
        raw = {c["id"]: self._co(c["id"], history) for c in candidates}
        mx = max((v[0] for v in raw.values()), default=0.0) or 1.0
        out = {}
        for cid, (co, best) in raw.items():
            sc = self.W_POP * self.pop.get(cid, 0.0) + self.W_COOC * (co / mx)
            if best and best[0] == cid:
                why = "menu yang pernah Anda pesan"
            elif best and best[1] > 0:
                why = f"disukai pelanggan yang juga memesan menu #{best[0]}"
            else:
                why = "populer di antara pelanggan"
            out[cid] = (sc, why)
        return out

    def rank(self, candidates: list[dict], history: list[int], limit: int = 5):
        recent = set(history[-5:])
        base = self.scores(candidates, history)
        out = []
        for c in candidates:
            s, why = base[c["id"]]
            if c["id"] in recent:  # variasi: jangan terus menawarkan yang baru saja dipesan
                s -= 0.15
                why += " (baru saja dipesan)"
            out.append({"menu_id": c["id"], "name": c.get("name"), "score": round(s, 4), "reason": why})
        out.sort(key=lambda x: (-x["score"], x["menu_id"]))
        return out[:limit]

    def weekly_plan(self, candidates: list[dict], history: list[int], days: int = 5):
        used, plan, prev_cat = Counter(), [], None
        base = self.scores(candidates, history)
        names = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat"]
        for d in range(days):
            best = None
            for c in candidates:
                s, why = base[c["id"]]
                s = 0.7 * s + 0.3 * self.wd.get(d, {}).get(c["id"], 0.0) * 10
                s -= self.REPEAT_PENALTY * used[c["id"]]
                if prev_cat and c.get("category") == prev_cat:
                    s -= self.SAME_CATEGORY_PENALTY
                key = (s, -c["id"])
                if best is None or key > best[0]:
                    best = (key, c, s, why)
            _, c, s, why = best
            used[c["id"]] += 1
            prev_cat = c.get("category")
            plan.append({"weekday": names[d], "day_index": d, "menu_id": c["id"], "name": c.get("name"),
                         "category": c.get("category"), "score": round(s, 4), "reason": why})
        return plan
