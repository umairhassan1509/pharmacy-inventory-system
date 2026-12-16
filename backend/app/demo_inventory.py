"""Populate the separate desktop demonstration database from the bundled catalog."""

from datetime import date, timedelta
from itertools import batched
from random import Random

from flask import current_app

from .extensions import db
from .calendar import pharmacy_today
from .models import Batch, Medicine, Movement, Settings, User
from .registry import CONDITIONS_BY_REGISTRATION, indexed_listings, listing_identity_counts

OPENING_PREFIX = "catalog-demo-v1:"
DEMO_MEDICINE_COUNT = 25_000


def seed_demo_inventory():
    if current_app.config.get("DEMO_INVENTORY") is not True:
        raise RuntimeError("Select the desktop demo database before loading demo inventory.")

    # Desktop holds an exclusive lock on the demo profile. The transaction also
    # keeps a failed first launch from leaving a partially populated database.
    with db.session.begin():
        db.session.get(Settings, 1, with_for_update=True)
        if db.session.scalar(db.select(Movement.id).where(
            Movement.request_key == f"{OPENING_PREFIX}1"
        )) is not None:
            return

        admin = db.session.scalar(db.select(User.id).where(
            User.role == "admin", User.active.is_(True)
        ).limit(1))
        if admin is None:
            raise RuntimeError("Create the demo administrator before loading the inventory.")

        counts = listing_identity_counts()
        eligible = {}
        for row, name, generic, identity, _ in indexed_listings():
            registration = row["registration"]
            if name and registration and len(row["name"]) <= 120 and len(row["composition"]) <= 160:
                strength = f"DRAP #{registration}" if counts[identity] > 1 else "See pack label"
                eligible.setdefault((name, generic, registration), (row, strength))
        featured = [product for product in eligible.values() if product[0]["registration"] in CONDITIONS_BY_REGISTRATION]
        remaining = [product for product in eligible.values() if product[0]["registration"] not in CONDITIONS_BY_REGISTRATION]
        products = featured + Random(0).sample(remaining, DEMO_MEDICINE_COUNT - len(featured))
        today = pharmacy_today()
        for group in batched(enumerate(products, start=1), 500):
            medicines = [
                Medicine(
                    name=row["name"],
                    generic_name=row["composition"],
                    strength=strength,
                    category="Medicine",
                    brand="Panadol" if row["registration"] in CONDITIONS_BY_REGISTRATION else None,
                    conditions=CONDITIONS_BY_REGISTRATION.get(row["registration"]),
                    minimum_stock=8,
                    unit_price_minor=10000 + (index % 300) * 100,
                    wholesale_price_minor=8000 + (index % 300) * 80,
                )
                for index, (row, strength) in group
            ]
            db.session.add_all(medicines)
            db.session.flush()

            batches = [
                Batch(
                    medicine_id=medicine.id, number=f"SIM-{index:05d}",
                    quantity=4 + index % 45, purchase_date=today - timedelta(days=14),
                    manufacturing_date=today - timedelta(days=120),
                    expiry_date=today + timedelta(days=1 + index % 7 if index % 97 == 0 else 180 + index % 365),
                )
                for (index, _), medicine in zip(group, medicines, strict=True)
            ]
            db.session.add_all(batches)
            db.session.flush()

            db.session.execute(db.insert(Movement), [
                {
                    "batch_id": batch.id, "user_id": admin, "kind": "received",
                    "quantity": batch.quantity, "reason": "Demo opening stock",
                    "request_key": f"{OPENING_PREFIX}{index}",
                    "product_snapshot": dict(medicine_id=med.id, medicine=med.name, brand=med.brand, strength=med.strength, batch=batch.number),
                }
                for (index, _), batch, med in zip(group, batches, medicines, strict=True)
            ])
