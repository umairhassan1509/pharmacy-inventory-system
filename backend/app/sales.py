from datetime import date, timezone
from flask import Blueprint, abort, g, jsonify, request
from sqlalchemy import update
from sqlalchemy.orm import joinedload
from .extensions import db
from .models import Batch, Medicine, Movement, PrescriptionSale, Sale, Settings
from .pricing import pricing_terms, sale_amounts
from .security import roles_required
from .validation import body, day, integer, request_key, text

sales = Blueprint("sales", __name__, url_prefix="/api")


def prescription_details(data):
    if not isinstance(data, dict) or data.get("verified") is not True:
        abort(400, "Verify the signed prescription and complete the register details.")
    prescribed_on = day(data, "prescription_date")
    if prescribed_on > date.today():
        abort(400, "Prescription date cannot be in the future.")
    fields = {
        "patient_name": 120,
        "patient_address": 250,
        "collector_name": 120,
        "prescriber_name": 120,
        "prescription_reference": 120,
        "manufacturer": 120,
    }
    details = {field: text(data, field, limit) for field, limit in fields.items()}
    for field, limit in (
        ("collector_address", 250),
        ("collector_phone", 40),
        ("prescriber_registration", 80),
    ):
        value = data.get(field, "")
        if not isinstance(value, str) or len(value.strip()) > limit:
            abort(400, f"{field} must be at most {limit} characters.")
        details[field] = value.strip()
    details["prescription_date"] = prescribed_on.isoformat()
    return details


@sales.get("/prescription-register")
@roles_required("pharmacist")
def prescription_register():
    try:
        page = int(request.args.get("page", 1))
    except ValueError:
        abort(400, "Invalid page.")
    result = db.paginate(
        db.select(PrescriptionSale)
        .options(joinedload(PrescriptionSale.sale))
        .order_by(PrescriptionSale.id.desc()),
        page=max(1, page),
        per_page=30,
        error_out=False,
    )
    return jsonify(
        pages=result.pages,
        page=result.page,
        entries=[
            {
                **entry.details,
                "register_number": entry.id,
                "sold_at": entry.sale.created_at.replace(tzinfo=timezone.utc).isoformat(),
                "quantity": entry.sale.quantity,
            }
            for entry in result.items
        ],
    )


@sales.post("/sales")
@roles_required("pharmacist")
def record_sale():
    data = body()
    batch_id, quantity = integer(data, "batch_id", 1), integer(data, "quantity", 1)
    key = request_key(data)
    if set(data) - {"batch_id", "quantity", "request_key", "prescription", "expected_pricing"}:
        abort(400, "Sales use the administrator's configured price and discount.")
    prior = db.session.scalar(db.select(Sale).where(Sale.request_key == key))
    if prior:
        if (prior.batch_id, prior.quantity, prior.user_id) != (
            batch_id,
            quantity,
            g.user.id,
        ):
            abort(409, "Request key has already been used for a different sale.")
        entry = db.session.scalar(
            db.select(PrescriptionSale).where(PrescriptionSale.sale_id == prior.id)
        )
        details = data.get("prescription")
        if entry or details is not None:
            if not entry or details is None or any(
                entry.details.get(field, "") != value
                for field, value in prescription_details(details).items()
            ):
                abort(409, "Request key has already been used with different prescription details.")
        response = {"id": prior.id, "replayed": True}
        if entry:
            response["register_number"] = entry.id
        if prior.unit_price_minor is not None:
            response["pricing"] = sale_amounts(prior)
        return jsonify(response)

    # Lock the catalog entry against a concurrent change to the register requirement.
    medicine = db.session.scalar(
        db.select(Medicine)
        .join(Batch, Batch.medicine_id == Medicine.id)
        .where(Batch.id == batch_id)
        .with_for_update()
    )
    if medicine is None:
        abort(409, "Batch unavailable. Refresh the batch list.")
    rate = db.session.scalar(
        db.select(Settings.discount_bps).where(Settings.id == 1).with_for_update(read=True)
    )
    price = medicine.unit_price_minor
    terms = pricing_terms(price, rate)
    if "expected_pricing" in data and data["expected_pricing"] != terms:
        abort(409, "The configured price or discount changed. Reload pricing before recording the sale.")
    if price is None and rate:
        abort(409, "Ask the administrator to set a unit price before applying a discount.")
    details = None
    if medicine.prescription_register:
        details = prescription_details(data.get("prescription"))
    elif data.get("prescription") is not None:
        abort(409, "This product is not marked for the prescription register. Refresh and check your selection.")

    # One guarded UPDATE prevents concurrent cashiers from overselling a batch.
    changed = db.session.execute(
        update(Batch)
        .where(
            Batch.id == batch_id,
            Batch.quantity >= quantity,
            Batch.expiry_date >= date.today(),
        )
        .values(quantity=Batch.quantity - quantity)
    )
    if changed.rowcount != 1:
        abort(
            409,
            "Insufficient stock, expired batch, or batch unavailable. Refresh the batch list.",
        )
    gross = price * quantity if price is not None else None
    discount = (gross * rate + 5_000) // 10_000 if gross is not None else None
    sale = Sale(
        batch_id=batch_id,
        user_id=g.user.id,
        quantity=quantity,
        request_key=key,
        unit_price_minor=price,
        discount_bps=rate,
        discount_minor=discount,
        total_minor=gross - discount if gross is not None else None,
    )
    db.session.add(sale)
    db.session.add(
        Movement(
            batch_id=batch_id,
            user_id=g.user.id,
            kind="sold",
            quantity=-quantity,
            request_key=key,
        )
    )
    response = {}
    if details is not None:
        batch = db.session.get(Batch, batch_id)
        purchased = sum(db.session.scalars(
            db.select(Movement.quantity)
            .where(Movement.batch_id == batch_id, Movement.kind == "received")
            .with_for_update()
        ))
        details.update(
            medicine=medicine.name,
            strength=medicine.strength,
            batch_number=batch.number,
            expiry_date=batch.expiry_date.isoformat(),
            batch_quantity_received=int(purchased),
            batch_balance=batch.quantity,
            recorded_by=g.user.name,
        )
        db.session.flush()
        entry = PrescriptionSale(sale_id=sale.id, details=details)
        db.session.add(entry)
        db.session.flush()
        response["register_number"] = entry.id
    db.session.commit()
    if price is not None:
        response["pricing"] = sale_amounts(sale)
    return jsonify(id=sale.id, **response), 201
