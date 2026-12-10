"""Load named sample inventory in the isolated Windows practice database."""

from datetime import date, timedelta
from functools import lru_cache
import re

from flask import current_app

from .extensions import db
from .models import Batch, Medicine, Movement, Settings, User
from .registry import CONDITIONS_BY_REGISTRATION, registration_records


PRACTICE_COUNT = 1000
KNOWN_PACKS = {
    "101138": ("Panadol", "500 mg · 200 tablets", "08964001549222"),
    "101141": ("Panadol", "500 mg / 65 mg · 100 tablets", "08964001549246"),
}
TABLET_OR_CAPSULE = re.compile(r"\b(?:tablet|capsule)s?\b", re.I)
VETERINARY = re.compile(r"\b(?:veterinary|vet|livestock|poultry|bolus|animal)\b", re.I)


def practice_products():
    records = [row for row, _ in registration_records()]
    yield from (row for row in records if row["registration"] in KNOWN_PACKS)
    yield from (
        row for row in records
        if row["registration"] not in KNOWN_PACKS
        and TABLET_OR_CAPSULE.search(row["name"])
        and not VETERINARY.search(row["name"] + " " + row["holder"])
    )


@lru_cache(maxsize=1)
def practice_opening_stock():
    stock = []
    seen = set()
    for row in practice_products():
        name = row["name"]
        key = name.casefold()
        if key in seen or not name.strip() or len(name) > 120 or not row["composition"]:
            continue
        seen.add(key)
        number = len(stock) + 1
        stock.append((number, row, 12 + number % 38))
        if number == PRACTICE_COUNT:
            break
    return tuple(stock)


def practice_opening_units():
    return sum(quantity for _, _, quantity in practice_opening_stock())


def seed_practice_inventory():
    if current_app.config.get("PRACTICE_INVENTORY") is not True:
        raise RuntimeError("Practice inventory requires a practice database.")
    # Use one database transaction, even if two launchers attempt first setup.
    db.session.get(Settings, 1, with_for_update=True)
    previous = db.session.scalar(
        db.select(Movement.id).where(Movement.request_key.like("practice-opening-v1:%")).limit(1)
    )
    if previous is not None:
        db.session.rollback()
        return
    administrator = db.session.scalar(db.select(User.id).where(User.role == "admin").limit(1))
    if administrator is None:
        raise RuntimeError("Create the practice administrator before loading stock.")

    active_names = {}
    by_barcode = {}
    for med in db.session.scalars(db.select(Medicine)):
        if not med.archived:
            active_names.setdefault(med.name.casefold(), med)
        if med.barcode:
            by_barcode[med.barcode] = med

    today = date.today()
    for number, row, quantity in practice_opening_stock():
        name = row["name"]
        key = name.casefold()
        brand, strength, barcode = KNOWN_PACKS.get(row["registration"], (None, "See pack label", None))
        med = active_names.get(key)
        if barcode and barcode in by_barcode and not by_barcode[barcode].archived:
            med = by_barcode[barcode]
        if med is None:
            med = Medicine(
                name=name, brand=brand, barcode=barcode if barcode not in by_barcode else None,
                category="Practice stock", strength=strength, minimum_stock=5,
                generic_name=row["composition"] if len(row["composition"]) <= 160 else None,
                conditions=list(CONDITIONS_BY_REGISTRATION[row["registration"]])
                if row["registration"] in CONDITIONS_BY_REGISTRATION else None,
                unit_price_minor=100 * (100 + number % 400),
                wholesale_price_minor=100 * (75 + number % 400),
            )
            db.session.add(med)
        elif med.wholesale_price_minor is None:
            med.wholesale_price_minor = 100 * (75 + number % 400)
        batch = Batch(
            medicine=med, number=f"PRACTICE-{number:04d}", quantity=quantity,
            purchase_date=today, expiry_date=today + timedelta(days=180 + number % 90),
        )
        db.session.add(Movement(
            batch=batch, user_id=administrator, kind="received", quantity=quantity,
            reason="Practice opening stock", request_key=f"practice-opening-v1:{number}",
        ))
    db.session.commit()
