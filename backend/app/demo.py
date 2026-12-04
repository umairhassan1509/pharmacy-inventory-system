"""Populate a new, isolated desktop demo profile."""

from datetime import date, timedelta
from uuid import uuid4

from flask import current_app

from .extensions import db
from .models import Batch, Medicine, Movement, Settings


def seed_demo_catalog(admin_id):
    if current_app.config.get("DESKTOP_DEMO") is not True:
        raise RuntimeError("The demo catalog requires a separate demo profile.")

    settings = db.session.get(Settings, 1, with_for_update=True)
    if db.session.scalar(db.select(Medicine.id).limit(1)) is not None:
        db.session.rollback()
        return

    paracetamol_tablets = {
        "generic_name": "Paracetamol",
        "strength": "500 mg",
        "dosage_form": "Tablet",
        "route": "Oral",
        "release_type": "Immediate",
        "category": "Medicine",
    }
    panadol = Medicine(
        **paracetamol_tablets,
        brand="Panadol", name="Original (200 tablets)", barcode="08964001549222",
        conditions=["Fever"], unit_price_minor=15000, minimum_stock=5,
    )
    extra = Medicine(
        brand="Panadol", name="Extra (100 tablets)", barcode="08964001549246",
        strength="500 mg / 65 mg", generic_name="Paracetamol / Caffeine",
        category="Medicine", unit_price_minor=25000, minimum_stock=5,
    )
    ponstan = Medicine(
        brand="Ponstan", name="Forte (2 tablets)",
        barcode="08964004390319", strength="500 mg", generic_name="Mefenamic acid",
        category="Medicine", unit_price_minor=23000, minimum_stock=5,
    )
    qusel = Medicine(
        brand="Qusel", name="Film-coated tablets (30 tablets)",
        barcode="08961100971572", strength="25 mg", generic_name="Quetiapine",
        category="Medicine", unit_price_minor=17000, minimum_stock=5,
        prescription_register=True,
    )
    shampoo = Medicine(
        brand="Dove", name="Dryness Care Shampoo", strength="360 mL", barcode="8961014264524",
        category="Personal care", unit_price_minor=60000, minimum_stock=5,
    )
    out_of_stock = Medicine(
        **paracetamol_tablets,
        name="Demo Paracetamol Tablets", barcode="DEMO-PARA-500", conditions=["Fever"],
        unit_price_minor=10000, minimum_stock=5,
    )
    db.session.add_all([panadol, extra, ponstan, qusel, shampoo, out_of_stock])

    today = date.today()
    batches = [
        (panadol, "DEMO-EXPIRED", 5, -2),
        (panadol, "DEMO-EXPIRING", 12, 6),
        (panadol, "DEMO-FRESH", 24, 365),
        (extra, "DEMO-EXTRA", 18, 365),
        (ponstan, "DEMO-FORTE", 20, 365),
        (qusel, "DEMO-RX", 4, 365),
        (shampoo, "DEMO-DOVE", 20, 365),
    ]
    for product, number, quantity, days_to_expiry in batches:
        batch = Batch(
            medicine=product, number=number, quantity=quantity,
            purchase_date=today - timedelta(days=30),
            expiry_date=today + timedelta(days=days_to_expiry),
        )
        db.session.add(Movement(
            batch=batch, user_id=admin_id, kind="received", quantity=quantity,
            reason="Opening demo stock", request_key=str(uuid4()),
        ))

    settings.near_expiry_days = 7
    settings.discount_bps = 1000
    db.session.commit()
