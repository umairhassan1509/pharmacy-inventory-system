from datetime import date, timezone
from hashlib import sha256
import json
from uuid import uuid4
from flask import Blueprint, abort, g, jsonify, request
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload
from .extensions import db
from .models import Batch, Invoice, Medicine, Movement, PrescriptionSale, Sale
from .pricing import buyer_discount, display_amount, pricing_terms, sale_amounts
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
    if set(data) - {"batch_id", "quantity", "request_key", "prescription", "expected_pricing", "buyer_type"}:
        abort(400, "Sales use the configured product price and the selected buyer type.")
    buyer_type = data.get("buyer_type", "customer")
    rate = buyer_discount(buyer_type)
    prior = db.session.scalar(db.select(Sale).where(Sale.request_key == key))
    if prior:
        if (prior.batch_id, prior.quantity, prior.user_id) != (
            batch_id,
            quantity,
            g.user.id,
        ):
            abort(409, "Request key has already been used for a different sale.")
        if prior.buyer_type != buyer_type and (prior.buyer_type is not None or "buyer_type" in data):
            abort(409, "Request key has already been used with a different buyer type.")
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

    sale, _, register = record_line(data, batch_id, quantity, key, buyer_type=buyer_type, rate=rate)
    db.session.commit()
    response = {"id": sale.id}
    if register is not None:
        response["register_number"] = register.id
    if sale.unit_price_minor is not None:
        response["pricing"] = sale_amounts(sale)
    return jsonify(response), 201


def record_line(data, batch_id, quantity, key, *, buyer_type, rate, invoice=None):
    # Lock the catalog entry against a concurrent change to the register requirement.
    medicine = db.session.scalar(
        db.select(Medicine)
        .join(Batch, Batch.medicine_id == Medicine.id)
        .where(Batch.id == batch_id, Batch.archived.is_(False), Medicine.archived.is_(False))
        .with_for_update()
    )
    if medicine is None:
        abort(409, "Batch unavailable. Refresh the batch list.")
    price = medicine.unit_price_minor
    terms = pricing_terms(price, rate)
    if "expected_pricing" in data and data["expected_pricing"] != terms:
        abort(409, "The price or buyer discount does not match. Reload pricing before recording the sale.")
    if price is None and invoice is not None:
        abort(409, f"Ask the administrator to set a unit price for {medicine.name} before billing.")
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
            f"{medicine.name}: insufficient stock, expired batch, or batch unavailable. Refresh the batch list.",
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
        buyer_type=buyer_type,
        discount_minor=discount,
        total_minor=gross - discount if gross is not None else None,
        invoice_id=invoice.id if invoice is not None else None,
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
    batch = db.session.get(Batch, batch_id)
    register = None
    if details is not None:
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
        register = PrescriptionSale(sale_id=sale.id, details=details)
        db.session.add(register)
        db.session.flush()
    return sale, batch, register


def invoice_response(invoice):
    return {
        "number": invoice.id,
        "sold_at": invoice.created_at.replace(tzinfo=timezone.utc).isoformat(),
        **invoice.receipt,
    }


@sales.get("/invoices")
@roles_required("pharmacist")
def invoices():
    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        abort(400, "Invalid page.")
    query = " ".join(request.args.get("q", "")[:120].lower().split())
    stmt = db.select(Invoice).order_by(Invoice.id.desc())
    if query:
        number = query.removeprefix("#")
        match = Invoice.product_search.contains(query, autoescape=True)
        if number.isascii() and number.isdecimal() and len(number) <= 10:
            match = db.or_(Invoice.id == int(number), match)
        stmt = stmt.where(match)
    result = db.paginate(
        stmt,
        page=page,
        per_page=20,
        error_out=False,
    )
    return jsonify(
        invoices=[
            {
                "number": invoice.id,
                "sold_at": invoice.created_at.replace(tzinfo=timezone.utc).isoformat(),
                "total_pkr": invoice.receipt["total_pkr"],
            }
            for invoice in result.items
        ],
        pages=result.pages,
        page=result.page,
    )


@sales.get("/invoices/<int:invoice_id>")
@roles_required("pharmacist")
def get_invoice(invoice_id):
    return jsonify(invoice=invoice_response(db.get_or_404(Invoice, invoice_id)))


def replay_invoice(invoice, digest):
    if invoice.user_id != g.user.id or invoice.request_digest != digest:
        abort(409, "This request key is already used for another bill.")
    return jsonify(invoice=invoice_response(invoice), replayed=True)


@sales.post("/invoices")
@roles_required("pharmacist")
def checkout():
    data = body()
    if set(data) - {"request_key", "items", "buyer_type"}:
        abort(400, "Submit checkout items, buyer type, and request key.")
    key = request_key(data)
    buyer_type = data.get("buyer_type", "customer")
    rate = buyer_discount(buyer_type)
    items = data.get("items")
    if not isinstance(items, list) or not 1 <= len(items) <= 100:
        abort(400, "A bill must have between 1 and 100 batch lines.")

    lines = {}
    for item in items:
        if not isinstance(item, dict) or set(item) - {
            "batch_id", "quantity", "prescription", "expected_pricing"
        }:
            abort(400, "Use the configured price and discount for each item.")
        batch_id = integer(item, "batch_id", 1)
        integer(item, "quantity", 1)
        if batch_id in lines:
            abort(400, "Combine repeated scans of the same batch into one quantity.")
        if not isinstance(item.get("expected_pricing"), dict):
            abort(400, "Reload pricing before recording the bill.")
        lines[batch_id] = item

    digest = sha256(json.dumps({"items": items, "buyer_type": buyer_type}, sort_keys=True).encode()).hexdigest()
    # Receipts created before buyer selection used only the items in the retry digest.

    def replay(prior):
        if "buyer_type" not in data and "buyer_type" not in prior.receipt:
            return replay_invoice(prior, sha256(json.dumps(items, sort_keys=True).encode()).hexdigest())
        return replay_invoice(prior, digest)

    prior = db.session.scalar(db.select(Invoice).where(Invoice.request_key == key))
    if prior:
        return replay(prior)

    invoice = Invoice(user_id=g.user.id, request_key=key, request_digest=digest, receipt={})
    db.session.add(invoice)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        prior = db.session.scalar(db.select(Invoice).where(Invoice.request_key == key))
        if prior:
            return replay(prior)
        raise

    snapshots = {}
    discounts = 0
    total = 0
    for batch_id, item in sorted(lines.items()):
        sale, batch, register = record_line(
            item, batch_id, item["quantity"], str(uuid4()),
            invoice=invoice, buyer_type=buyer_type, rate=rate,
        )
        product = batch.medicine
        snapshots[batch_id] = {
            "name": product.name,
            "brand": product.brand,
            "strength": product.strength,
            "batch_number": batch.number,
            "quantity": sale.quantity,
            "register_number": register.id if register is not None else None,
            **sale_amounts(sale),
        }
        discounts += sale.discount_minor
        total += sale.total_minor

    invoice.receipt = {
        "recorded_by": g.user.name,
        "buyer_type": buyer_type,
        "items": [snapshots[batch_id] for batch_id in lines],
        "subtotal_pkr": display_amount(total + discounts),
        "discount_percent": display_amount(rate),
        "discount_pkr": display_amount(discounts),
        "total_pkr": display_amount(total),
    }
    invoice.product_search = "\n".join(
        " ".join(str(item.get(key) or "") for key in ("brand", "name", "strength")).strip()
        for item in invoice.receipt["items"]
    ).lower()
    db.session.commit()
    return jsonify(invoice=invoice_response(invoice)), 201
