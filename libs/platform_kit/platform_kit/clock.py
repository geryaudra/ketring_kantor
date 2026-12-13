"""Jam aplikasi yang bisa dibekukan lewat APP_FAKE_TODAY (untuk tes dan demo)."""
import os
from datetime import date, timedelta


def today() -> date:
    fake = os.environ.get("APP_FAKE_TODAY")
    return date.fromisoformat(fake) if fake else date.today()


def monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def working_days(week_start: date) -> list[date]:
    return [week_start + timedelta(days=i) for i in range(5)]
