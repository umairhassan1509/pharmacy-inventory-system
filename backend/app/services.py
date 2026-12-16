from datetime import datetime, timedelta, timezone
from flask import g
from sqlalchemy import func
from .calendar import pharmacy_today
from .extensions import db
from .models import Batch, Medicine, Sale, Settings
from .pricing import display_amount


def settings():
    if "pharmacy_settings" not in g:
        g.pharmacy_settings = db.session.get(Settings, 1)
    return g.pharmacy_settings


def expiry_status(batch):
    remaining = (batch.expiry_date - pharmacy_today()).days
    if remaining < 0:
        return "expired"
    return "near_expiry" if remaining <= settings().near_expiry_days else "normal"


def batch_dict(batch):
    return dict(
        id=batch.id,
        medicine_id=batch.medicine_id,
        medicine=batch.medicine.name,
        brand=batch.medicine.brand,
        strength=batch.medicine.strength,
        number=batch.number,
        quantity=batch.quantity,
        purchase_date=batch.purchase_date.isoformat(),
        manufacturing_date=batch.manufacturing_date.isoformat() if batch.manufacturing_date else None,
        expiry_date=batch.expiry_date.isoformat(),
        status=expiry_status(batch),
    )


def medicine_stock():
    usable = (
        db.select(Batch.medicine_id, func.sum(Batch.quantity).label("usable"))
        .where(Batch.expiry_date >= pharmacy_today(), Batch.archived.is_(False))
        .group_by(Batch.medicine_id)
        .subquery()
    )
    return (db.select(Medicine, func.coalesce(usable.c.usable, 0))
            .outerjoin(usable, usable.c.medicine_id == Medicine.id)
            .where(Medicine.archived.is_(False)))


def lookup_key(value):
    return " ".join((value or "").split()).casefold()


def product_key(medicine):
    parts = (medicine.generic_name, medicine.strength, medicine.dosage_form, medicine.route, medicine.release_type)
    return tuple(map(lookup_key, parts)) if all(parts) else None


def product_family(medicine):
    brand = " ".join((medicine.brand or "").casefold().split())
    family = " ".join((medicine.family or "").casefold().split())
    # Legacy installations used the brand field as the product family.
    return (brand, family) if brand or family else ("", medicine.id)


def medicine_rows(query="", *, include_lookup=False, include_family=False):
    since = datetime.now(timezone.utc) - timedelta(days=30)
    sold = (
        db.select(Batch.medicine_id, func.sum(Sale.quantity).label("sold"))
        .join(Sale, Sale.batch_id == Batch.id)
        .where(Sale.created_at >= since, Batch.archived.is_(False))
        .group_by(Batch.medicine_id)
        .subquery()
    )
    stmt = medicine_stock().add_columns(func.coalesce(sold.c.sold, 0)).outerjoin(
        sold, sold.c.medicine_id == Medicine.id
    )
    if query:
        stmt = stmt.where(Medicine.name.contains(query, autoescape=True))
    rows = []
    for med, quantity, sold_quantity in db.session.execute(
        stmt.order_by(Medicine.name)
    ):
        target = max(
            med.minimum_stock * 2, (int(sold_quantity) * settings().reorder_days + 29) // 30
        )
        rows.append(
            dict(
                id=med.id,
                name=med.name,
                category=med.category,
                brand=med.brand,
                strength=med.strength,
                minimum_stock=med.minimum_stock,
                usable_stock=int(quantity),
                low_stock=quantity <= med.minimum_stock,
                sold_last_30_days=int(sold_quantity),
                reorder_quantity=max(0, target - int(quantity)),
            )
        )
        if include_family or include_lookup:
            rows[-1]["family_key"] = product_family(med)
        if include_lookup:
            rows[-1].update(
                brand=med.brand,
                family=med.family,
                wholesale_price=display_amount(med.wholesale_price_minor),
                unit_price=display_amount(med.unit_price_minor),
                barcode=med.barcode,
                prescription_register=med.prescription_register,
                generic_name=med.generic_name,
                dosage_form=med.dosage_form,
                route=med.route,
                release_type=med.release_type,
                conditions=med.conditions or [],
            )
    return rows
