"""Aturan bisnis penjadwalan ketring 5 hari kerja (fungsi murni, mudah dites)."""
from datetime import date, timedelta

MAX_QTY = 10
MAX_LINES = 15


def parse_date(s):
    try:
        return date.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def validate_lines(body: dict, today: date, min_lead_days: int, time_slots: list[str]):
    """Kembalikan (lines, week_start, errors). Semua tanggal harus Senin-Jumat pada minggu yang sama."""
    errors = []
    raw = body.get("lines")
    if not isinstance(raw, list) or not raw:
        return [], None, ["lines wajib berisi minimal 1 entri"]
    if len(raw) > MAX_LINES:
        return [], None, [f"lines maksimal {MAX_LINES} entri"]
    lines, seen, weeks = [], set(), set()
    for i, ln in enumerate(raw):
        d = parse_date(ln.get("date"))
        mid, qty, slot = ln.get("menu_id"), ln.get("qty", 1), ln.get("time_slot")
        if not d:
            errors.append(f"lines[{i}].date harus YYYY-MM-DD")
            continue
        if d.weekday() > 4:
            errors.append(f"lines[{i}].date {d} bukan hari kerja (Senin-Jumat)")
        if d < today + timedelta(days=min_lead_days):
            errors.append(f"lines[{i}].date {d} melewati batas pemesanan (minimal H-{min_lead_days})")
        if not isinstance(mid, int) or isinstance(mid, bool):
            errors.append(f"lines[{i}].menu_id harus integer")
        if not isinstance(qty, int) or isinstance(qty, bool) or not 1 <= qty <= MAX_QTY:
            errors.append(f"lines[{i}].qty harus 1..{MAX_QTY}")
        if slot not in time_slots:
            errors.append(f"lines[{i}].time_slot harus salah satu dari {time_slots}")
        if (d, mid) in seen:
            errors.append(f"lines[{i}] duplikat (tanggal, menu)")
        seen.add((d, mid))
        weeks.add(d - timedelta(days=d.weekday()))
        lines.append({"date": d.isoformat(), "menu_id": mid, "qty": qty, "time_slot": slot})
    if len(weeks) > 1:
        errors.append("Semua tanggal harus berada pada minggu yang sama")
    week_start = min(weeks) if weeks else None
    declared = parse_date(body.get("week_start")) if body.get("week_start") else None
    if body.get("week_start") and (not declared or declared.weekday() != 0 or declared != week_start):
        errors.append("week_start harus hari Senin dan sesuai minggu pada lines")
    return lines, week_start, errors


def is_full_week(lines: list[dict], week_start: date) -> bool:
    days = {ln["date"] for ln in lines}
    return all((week_start + timedelta(days=i)).isoformat() in days for i in range(5))


def price(lines_priced: list[dict], full_week: bool, discount_percent: int):
    subtotal = sum(ln["unit_price"] * ln["qty"] for ln in lines_priced)
    discount = subtotal * discount_percent // 100 if full_week else 0
    return subtotal, discount, subtotal - discount
