import re
from flask import Blueprint, abort, g, jsonify, request
from sqlalchemy import update
from sqlalchemy.orm import joinedload
from .calendar import pharmacy_today
from .audit_identity import digest, product_snapshot
from .extensions import db
from .models import Batch, Medicine, Movement
from .pricing import BUYER_PRICE_FIELDS, buyer_price, hundredths, pricing_terms
from .security import roles_required
from .services import batch_dict, lookup_key, medicine_rows, medicine_stock, product_key, settings
from .validation import body, day, integer, request_key, text

inventory = Blueprint("inventory", __name__, url_prefix="/api")


CATALOG_FIELDS = {"generic_name": 160, "dosage_form": 80, "route": 80, "release_type": 80}
CONDITION_LIMIT = 40
TAX_CATEGORIES = {"DEFAULT", "STANDARD-RATED", "REDUCED-RATED", "ZERO-RATED", "EXEMPT"}


def stock_match(medicine, quantity):
    return {
        "id": medicine.id,
        "name": medicine.name,
        "brand": medicine.brand,
        "generic_name": medicine.generic_name,
        "strength": medicine.strength,
        "dosage_form": medicine.dosage_form,
        "route": medicine.route,
        "release_type": medicine.release_type,
        "usable_stock": int(quantity),
    }


@inventory.get("/medicines")
@roles_required()
def medicines():
    return jsonify(
        medicines=medicine_rows(request.args.get("q", "")[:120], include_lookup=True)
    )


@inventory.get("/medicines/lookup")
@roles_required()
def lookup_medicines():
    mode = request.args.get("mode")
    query = lookup_key(text(request.args, "q", 200))
    if mode not in ("medicine", "condition", "generic"):
        abort(400, "Choose medicine name, generic name, or disease name.")
    rows = list(db.session.execute(medicine_stock().order_by(Medicine.name, Medicine.id)))
    if mode == "condition":
        return jsonify(
            medicines=[
                stock_match(med, quantity)
                for med, quantity in rows
                if quantity > 0 and query in map(lookup_key, med.conditions or [])
            ]
        )
    if mode == "generic":
        return jsonify(medicines=[
            stock_match(med, quantity) for med, quantity in rows
            if all(term in lookup_key(med.generic_name) for term in query.split())
        ])

    matches = []
    for med, quantity in rows:
        name = f"{med.brand or ''} {med.name}"
        exact = query in {lookup_key(value) for value in (
            name, med.name, med.brand, f"{name} {med.strength}", f"{med.name} {med.strength}", med.barcode,
        )}
        if not exact and not all(term in lookup_key(f"{name} {med.strength}") for term in query.split()):
            continue
        key = product_key(med)
        alternatives = []
        if exact and not quantity and key is not None and g.user.role == "admin":
            alternatives = [
                stock_match(candidate, stock)
                for candidate, stock in rows
                if stock > 0 and candidate.id != med.id and product_key(candidate) == key
            ]
        item = stock_match(med, quantity)
        item["alternatives"] = alternatives
        matches.append(item)
    return jsonify(medicines=matches)


def update_lookup_fields(med, data, identity_changed):
    if g.user.role != "admin":
        if CATALOG_FIELDS.keys() & data.keys() or "conditions" in data:
            abort(403, "Only the administrator can edit medicine lookup details.")
        if identity_changed and (
            med.conditions or any(getattr(med, field) for field in CATALOG_FIELDS)
        ):
            abort(403, "Ask the administrator to review the lookup details before changing this medicine's name or strength.")
        return

    for field, maximum in CATALOG_FIELDS.items():
        if field in data:
            value = data[field]
            if not isinstance(value, str) or len(value.strip()) > maximum or any(
                character in value for character in "\r\n"
            ):
                abort(400, f"{field} must be a single line of at most {maximum} characters.")
            setattr(med, field, value.strip() or None)
        elif identity_changed:
            setattr(med, field, None)

    if "conditions" in data:
        values = data["conditions"]
        if not isinstance(values, list) or len(values) > CONDITION_LIMIT:
            abort(400, f"Enter up to {CONDITION_LIMIT} disease names.")
        conditions = {}
        for value in values:
            if not isinstance(value, str) or "\n" in value or "\r" in value:
                abort(400, "Enter one disease name per line.")
            name = " ".join(value.split())
            if not name or len(name) > 120:
                abort(400, "Each disease name must be between 1 and 120 characters.")
            conditions.setdefault(lookup_key(name), name)
        med.conditions = list(conditions.values()) or None
    elif identity_changed:
        med.conditions = None


@inventory.route("/medicines", methods=["POST"])
@inventory.route("/medicines/<int:medicine_id>", methods=["PUT"])
@roles_required("inventory")
def save_medicine(medicine_id=None):
    data = body()
    med = (
        db.get_or_404(Medicine, medicine_id, with_for_update=True)
        if medicine_id
        else Medicine()
    )
    if med.archived:
        abort(404, "Medicine was not found.")
    name, strength = text(data, "name"), text(data, "strength", 80)
    identity_changed = medicine_id is not None and (
        lookup_key(name), lookup_key(strength)
    ) != (lookup_key(med.name), lookup_key(med.strength))
    # Existing stock must not be reclassified accidentally by an ordinary edit.
    changed_variant = identity_changed or (medicine_id is not None and (
        (isinstance(data.get("brand"), str) and lookup_key(data["brand"]) != lookup_key(med.brand)) or
        any(isinstance(data.get(field), str) and lookup_key(data[field]) != lookup_key(getattr(med, field))
            for field in CATALOG_FIELDS)
    ))
    update_lookup_fields(med, data, identity_changed)
    if changed_variant and db.session.scalar(db.select(Batch.id).where(
        Batch.medicine_id == medicine_id, Batch.archived.is_(False), Batch.quantity > 0
    ).limit(1)) and data.get("identity_correction") is not True:
        abort(409, "Existing stock has a different identity. Confirm a label correction, or create a distinct product variant.")

    for key, field, label in (
        ("unit_price", "unit_price_minor", "Sale Price 1"),
        ("wholesale_price", "wholesale_price_minor", "Sale Price 2"),
    ):
        if key in data:
            if g.user.role != "admin":
                abort(403, "Only the administrator can set product prices.")
            price = data[key]
            setattr(med, field, None if price in (None, "") else hundredths(price, label, 999_999_999))

    if "prescription_register" in data:
        if g.user.role != "admin":
            abort(403, "Only the administrator can change prescription register settings.")
        if type(data["prescription_register"]) is not bool:
            abort(400, "Prescription register must be true or false.")
        med.prescription_register = data["prescription_register"]

    for field in ("brand", "family"):
        if field in data:
            value = data[field]
            if not isinstance(value, str) or len(" ".join(value.split())) > 120:
                abort(400, "Brand and product family names must be at most 120 characters.")
            setattr(med, field, " ".join(value.split()) or None)

    if "barcode" in data:
        barcode = data["barcode"]
        if not isinstance(barcode, str):
            abort(400, "Enter a valid barcode.")
        barcode = barcode.strip().upper()
        if barcode and not re.fullmatch(r"[A-Z0-9._-]{1,64}", barcode):
            abort(400, "Barcode must contain up to 64 letters, digits, periods, underscores, or hyphens.")
        if barcode and db.session.scalar(
            db.select(Medicine.id).where(
                Medicine.barcode == barcode,
                Medicine.id != (medicine_id or 0),
            )
        ):
            abort(409, "That barcode is already assigned to another product.")
        med.barcode = barcode or None
    if not medicine_id and data.get("reference_key"):
        from .registry import reference_keys
        reference_key = data["reference_key"]
        if not isinstance(reference_key, str) or reference_key not in reference_keys():
            abort(400, "Invalid catalog reference.")
        if db.session.scalar(db.select(Medicine.id).where(Medicine.reference_key == reference_key)):
            abort(409, "This catalog listing is already imported. Open the existing medicine or add a distinct variant.")
        med.reference_key = reference_key
    med.name = name
    med.category = text(data, "category", 80)
    med.strength = strength
    med.minimum_stock = integer(data, "minimum_stock")
    db.session.add(med)
    db.session.commit()
    return jsonify(id=med.id), 200 if medicine_id else 201


@inventory.get("/batches")
@roles_required()
def batches():
    stmt = (
        db.select(Batch)
        .join(Batch.medicine)
        .where(Batch.archived.is_(False), Medicine.archived.is_(False))
        .options(joinedload(Batch.medicine))
        .order_by(Batch.expiry_date, Batch.id)
    )
    if request.args.get("medicine_id"):
        try:
            medicine_id = int(request.args["medicine_id"])
        except ValueError:
            abort(400, "Invalid medicine ID.")
        stmt = stmt.where(Batch.medicine_id == medicine_id)
    result = [batch_dict(b) for b in db.session.scalars(stmt)]
    status = request.args.get("status")
    stock = request.args.get("stock")
    if status not in (None, "", "normal", "near_expiry", "expired") or stock not in (None, "", "available", "empty", "usable"):
        abort(400, "Unknown batch filter.")
    if status:
        result = [b for b in result if b["status"] == status]
    if stock == "available":
        result = [b for b in result if b["quantity"] > 0]
    if stock == "usable":
        result = [b for b in result if b["quantity"] > 0 and b["status"] != "expired"]
    if stock == "empty":
        result = [b for b in result if b["quantity"] == 0]
    return jsonify(batches=result)


@inventory.get("/fefo/<int:medicine_id>")
@roles_required()
def fefo(medicine_id):
    medicine = db.get_or_404(Medicine, medicine_id)
    if medicine.archived:
        abort(404, "Medicine was not found.")
    eligible = list(db.session.scalars(
        db.select(Batch)
        .where(
            Batch.medicine_id == medicine_id,
            Batch.quantity > 0,
            Batch.archived.is_(False),
            Batch.expiry_date >= pharmacy_today(),
        )
        .order_by(Batch.expiry_date, Batch.id)
    ))
    return jsonify(
        batch=batch_dict(eligible[0]) if eligible else None,
        batches=[batch_dict(batch) for batch in eligible],
        pricing=pricing_terms(medicine.unit_price_minor, 0),
        buyer_pricing={
            buyer: pricing_terms(buyer_price(medicine, buyer), 0)
            for buyer in BUYER_PRICE_FIELDS
        },
    )


@inventory.post("/receipts")
@roles_required("inventory")
def receive():
    data = body()
    key = request_key(data)
    medicine_id = integer(data, "medicine_id", 1)
    number = text(data, "number", 80)
    quantity = integer(data, "quantity", 1)
    purchased, expiry = day(data, "purchase_date"), day(data, "expiry_date")
    tax_category = data.get("tax_category", "DEFAULT")
    if not isinstance(tax_category, str) or tax_category not in TAX_CATEGORIES:
        abort(400, "Choose a valid tax category.")
    manufactured = None
    if data.get("manufacturing_date") not in (None, ""):
        manufactured = day(data, "manufacturing_date")
    today = pharmacy_today()
    if purchased > today or expiry < purchased:
        abort(400, "Check the purchase and expiry dates.")
    if manufactured is not None and manufactured > purchased:
        abort(400, "Manufacturing date must be on or before the purchase date.")
    receipt_digest = digest([medicine_id, number, quantity, purchased.isoformat(), expiry.isoformat(), manufactured.isoformat() if manufactured else None, tax_category])
    # Locking the medicine also serializes creation of a new batch identity.
    med = db.session.scalar(
        db.select(Medicine).where(Medicine.id == medicine_id).with_for_update()
    )
    if not med or med.archived:
        abort(404, "Medicine was not found.")
    prior = db.session.scalar(db.select(Movement).where(Movement.request_key == key))
    if prior:
        if prior.request_digest:
            if prior.kind != "received" or prior.user_id != g.user.id or prior.request_digest != receipt_digest:
                abort(409, "Request key has already been used for a different operation.")
            return jsonify(id=prior.batch_id, replayed=True)
        if (
            prior.kind != "received"
            or prior.quantity != quantity
            or prior.user_id != g.user.id
            or prior.batch.medicine_id != medicine_id
            or prior.batch.number != number
            or prior.batch.expiry_date != expiry
            or prior.batch.purchase_date != purchased
            or prior.batch.manufacturing_date != manufactured
            or (prior.tax_category or "DEFAULT") != tax_category
        ):
            abort(409, "Request key has already been used for a different operation.")
        return jsonify(id=prior.batch_id, replayed=True)
    if expiry < today:
        abort(400, "This batch has expired. Receive a batch with an expiry date of today or later.")
    batch = db.session.scalar(
        db.select(Batch)
        .where(Batch.medicine_id == medicine_id, Batch.number == number)
        .with_for_update()
    )
    if batch and batch.archived:
        abort(409, "This batch belongs to the archived trial stock.")
    if batch:
        if batch.expiry_date != expiry or batch.purchase_date != purchased:
            abort(
                409,
                "Existing batch dates must match. Use a separate batch number for a different batch.",
            )
        if batch.quantity + quantity > 100000000:
            abort(400, "Batch stock limit exceeded.")
        if manufactured is not None:
            if batch.manufacturing_date not in (None, manufactured):
                abort(409, "Manufacturing date must match the existing batch.")
            batch.manufacturing_date = manufactured
        batch.quantity += quantity
    else:
        batch = Batch(
            medicine_id=medicine_id,
            number=number,
            quantity=quantity,
            purchase_date=purchased,
            manufacturing_date=manufactured,
            expiry_date=expiry,
        )
        db.session.add(batch)
        db.session.flush()
    db.session.add(
        Movement(
            batch_id=batch.id,
            user_id=g.user.id,
            kind="received",
            quantity=quantity,
            tax_category=tax_category,
            request_key=key,
            request_digest=receipt_digest,
            product_snapshot=product_snapshot(batch),
        )
    )
    db.session.commit()
    return jsonify(id=batch.id), 201


@inventory.post("/adjustments")
@roles_required("inventory")
def adjust():
    data = body()
    key = request_key(data)
    batch_id = integer(data, "batch_id", 1)
    quantity = integer(data, "quantity", -100000000)
    reason = text(data, "reason", 255)
    if quantity >= 0:
        abort(400, "Adjustments only remove stock. Use Receive stock to add units.")
    prior = db.session.scalar(db.select(Movement).where(Movement.request_key == key))
    if prior:
        if (
            prior.kind,
            prior.batch_id,
            prior.quantity,
            prior.reason,
            prior.user_id,
        ) != ("adjusted", batch_id, quantity, reason, g.user.id):
            abort(409, "Request key has already been used.")
        return jsonify(id=prior.id, replayed=True)
    result = db.session.execute(
        update(Batch)
        .where(
            Batch.id == batch_id,
            Batch.archived.is_(False),
            Batch.medicine.has(Medicine.archived.is_(False)),
            Batch.quantity + quantity >= 0,
            Batch.quantity + quantity <= 100000000,
        )
        .values(quantity=Batch.quantity + quantity)
    )
    if result.rowcount != 1:
        abort(409, "Batch is unavailable or adjustment exceeds stock limits.")
    movement = Movement(
        batch_id=batch_id,
        user_id=g.user.id,
        kind="adjusted",
        quantity=quantity,
        reason=reason,
        request_key=key,
        product_snapshot=product_snapshot(db.session.get(Batch, batch_id)),
    )
    db.session.add(movement)
    db.session.commit()
    return jsonify(id=movement.id), 201
