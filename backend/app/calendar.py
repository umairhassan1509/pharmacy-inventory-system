"""Business calendar for the Pakistan pharmacy, independent of host timezone."""
from datetime import datetime, time, timedelta, timezone

PHARMACY_ZONE = timezone(timedelta(hours=5))


def pharmacy_today():
    return datetime.now(PHARMACY_ZONE).date()


def local_midnight_utc(day):
    return datetime.combine(day, time.min, PHARMACY_ZONE).astimezone(timezone.utc).replace(tzinfo=None)
