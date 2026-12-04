"""Populate a desktop test catalog with known packs and generated stock."""

from datetime import date, timedelta
from uuid import uuid4

from flask import current_app

from .extensions import db
from .models import Batch, Medicine, Movement, Settings

STARTER_BARCODES = {
    "08964001549222", "08964001549246", "08964004390319",
    "08961100971572", "8961014264524", "DEMO-PARA-500",
}
GENERATED_MEDICINE_COUNT = 995


def seed_demo_catalog(admin_id, *, separate_profile=True):
    allowed = "DESKTOP_DEMO" if separate_profile else "DESKTOP_TEST_RECORDS"
    if current_app.config.get(allowed) is not True:
        raise RuntimeError("The desktop test catalog is unavailable.")

    settings = db.session.get(Settings, 1, with_for_update=True)
    existing = db.session.execute(
        db.select(Medicine.barcode, Medicine.category)
        .order_by(Medicine.id)
        .limit(len(STARTER_BARCODES) + 1)
        .with_for_update()
    ).all()
    starter_only = {code for code, _ in existing} == STARTER_BARCODES and (
        separate_profile or all(category.startswith("Test stock · ") for _, category in existing)
    )
    if existing and not starter_only:
        db.session.rollback()
        return False

    products, batches = ([], []) if existing else starter_catalog(separate_profile)
    for number in range(1, GENERATED_MEDICINE_COUNT + 1):
        sku = f"{number:04d}"
        pack_size = 10 * (1 + (number - 1) % 5)
        product = Medicine(
            brand=f"Demo Brand {(number - 1) // 5 + 1:03d}",
            name=f"Demo Medicine {sku}",
            barcode=f"DEMO-MED-{sku}",
            category="Test stock · Medicine",
            strength=f"Test pack of {pack_size}",
            unit_price_minor=100 * (50 + number % 351),
            minimum_stock=8,
        )
        products.append(product)
        if number % 59 == 0:
            continue
        days_to_expiry = 7 if number % 41 == 0 else 365 + number % 120
        quantity = 1 + number % 60
        batches.append((product, f"DEMO-BATCH-{sku}", quantity, days_to_expiry))

    db.session.add_all(products)
    today = date.today()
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

    if separate_profile and not existing:
        settings.near_expiry_days = 7
        settings.discount_bps = 1000
    db.session.commit()
    return True


def starter_catalog(separate_profile):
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
    products = [panadol, extra, ponstan, qusel, shampoo, out_of_stock]
    if not separate_profile:
        for product in products:
            product.category = f"Test stock · {product.category}"
    batches = [
        (panadol, "DEMO-EXPIRED", 5, -2),
        (panadol, "DEMO-EXPIRING", 12, 6),
        (panadol, "DEMO-FRESH", 24, 365),
        (extra, "DEMO-EXTRA", 18, 365),
        (ponstan, "DEMO-FORTE", 20, 365),
        (qusel, "DEMO-RX", 4, 365),
        (shampoo, "DEMO-DOVE", 20, 365),
    ]
    return products, batches
