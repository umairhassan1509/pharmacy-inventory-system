from datetime import date, timezone
from hashlib import sha256
import json
from uuid import uuid4
from flask import Blueprint, abort, g, jsonify, request
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload
from .calendar import pharmacy_today
from .audit_identity import digest as request_digest, product_snapshot
from .extensions import db
from .models import Batch, Invoice, Medicine, Movement, PrescriptionSale, Sale, Settings
from .pricing import (
    FBR_SCHEMES, buyer_price, display_amount, fbr_tax_rate, pricing_terms, sale_amounts, sale_tax_amounts,
    tax_amount, tax_rate, tax_rates, tax_scheme, tax_selection, validate_buyer,
)
from .security import roles_required
from .validation import body, day, integer, request_key, text

sales = Blueprint("sales", __name__, url_prefix="/api")
TAX_KEYS = {"tax_status", "expected_tax_bps"}


@sales.get("/sale-tax")
@roles_required("pharmacist")
def sale_tax():
    return jsonify(rates=tax_rates(db.session.get(Settings, 1)), schemes=FBR_SCHEMES)


def current_tax_rate(data, status, scheme="configured"):
    if status == "not_checked":
        return None
    if scheme != "configured":
        return fbr_tax_rate(data, status, scheme)
    settings = db.session.scalar(db.select(Settings).where(Settings.id == 1).with_for_update(read=True))
    return tax_rate(data, status, settings)


def prescription_details(data):
    if not isinstance(data, dict) or data.get("verified") is not True:
        abort(400, "Verify the signed prescription and complete the register details.")
    prescribed_on = day(data, "prescription_date")
    if prescribed_on > pharmacy_today():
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
    if set(data) - ({"batch_id", "quantity", "request_key", "prescription", "expected_pricing", "buyer_type"} | TAX_KEYS):
        abort(400, "Sales use the configured product price and the selected buyer type.")
    buyer_type = data.get("buyer_type", "customer")
    validate_buyer(buyer_type)
    status = tax_selection(data)
    prior = db.session.scalar(db.select(Sale).where(Sale.request_key == key))
    if prior:
        if prior.request_digest and prior.request_digest != request_digest(data):
            abort(409, "Request key has already been used for a different sale payload.")
        if not prior.request_digest and "expected_pricing" in data and data["expected_pricing"] != pricing_terms(prior.unit_price_minor, prior.discount_bps or 0):
            abort(409, "Request key has already been used with different pricing.")
        if (prior.batch_id, prior.quantity, prior.user_id) != (
            batch_id,
            quantity,
            g.user.id,
        ):
            abort(409, "Request key has already been used for a different sale.")
        if prior.buyer_type != buyer_type and (prior.buyer_type is not None or "buyer_type" in data):
            abort(409, "Request key has already been used with a different buyer type.")
        if (prior.tax_status or "not_checked", prior.tax_bps) != (status, data.get("expected_tax_bps")):
            abort(409, "Request key has already been used with different tax details.")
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
            response["pricing"] = sale_pricing_response(prior)
        return jsonify(response)

    tax_bps = current_tax_rate(data, status)
    sale, _, register = record_line(
        data, batch_id, quantity, key, buyer_type=buyer_type, require_price=tax_bps is not None,
    )
    sale.request_digest = request_digest(data)
    if "tax_status" in data:
        sale.tax_status = status
        sale.tax_bps = tax_bps
        sale.tax_minor = tax_amount(sale.total_minor, tax_bps)
    db.session.commit()
    response = {"id": sale.id}
    if register is not None:
        response["register_number"] = register.id
    if sale.unit_price_minor is not None:
        response["pricing"] = sale_pricing_response(sale)
    return jsonify(response), 201


def sale_pricing_response(sale):
    pricing = sale_amounts(sale)
    if sale.tax_status:
        pricing.update(sale_tax_amounts(sale))
    return pricing


def record_line(data, batch_id, quantity, key, *, buyer_type, invoice=None, require_price=False):
    # Lock the catalog entry against a concurrent change to the register requirement.
    medicine = db.session.scalar(
        db.select(Medicine)
        .join(Batch, Batch.medicine_id == Medicine.id)
        .where(Batch.id == batch_id, Batch.archived.is_(False), Medicine.archived.is_(False))
        .with_for_update()
    )
    if medicine is None:
        abort(409, "Batch unavailable. Refresh the batch list.")
    price = buyer_price(medicine, buyer_type)
    terms = pricing_terms(price, 0)
    if "expected_pricing" in data and data["expected_pricing"] != terms:
        abort(409, "The sale price changed. Reload pricing before recording the sale.")
    if price is None and (invoice is not None or require_price or buyer_type == "shopkeeper"):
        tier = 2 if buyer_type == "shopkeeper" else 1
        abort(409, f"Ask the administrator to set Sale Price {tier} for {medicine.name} before billing.")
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
            Batch.expiry_date >= pharmacy_today(),
        )
        .values(quantity=Batch.quantity - quantity)
    )
    if changed.rowcount != 1:
        abort(
            409,
            f"{medicine.name}: insufficient stock, expired batch, or batch unavailable. Refresh the batch list.",
        )
    gross = price * quantity if price is not None else None
    sale = Sale(
        batch_id=batch_id,
        user_id=g.user.id,
        quantity=quantity,
        request_key=key,
        unit_price_minor=price,
        discount_bps=0,
        buyer_type=buyer_type,
        discount_minor=0 if gross is not None else None,
        total_minor=gross,
        invoice_id=invoice.id if invoice is not None else None,
    )
    batch = db.session.get(Batch, batch_id)
    sale.product_snapshot = product_snapshot(batch)
    db.session.add(sale)
    db.session.add(
        Movement(
            batch_id=batch_id,
            user_id=g.user.id,
            kind="sold",
            product_snapshot=sale.product_snapshot,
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
    buyer = request.args.get("buyer_type")
    stmt = db.select(Invoice).order_by(Invoice.id.desc())
    if buyer:
        validate_buyer(buyer)
        stmt = stmt.where(Invoice.receipt["buyer_type"].as_string() == buyer)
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
                "buyer_type": invoice.receipt.get("buyer_type"),
                "tax_status": invoice.receipt.get("tax_status"),
                "sale_price": invoice.receipt.get("sale_price"),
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
    if set(data) - ({"request_key", "items", "buyer_type", "tax_scheme"} | TAX_KEYS):
        abort(400, "Submit checkout items, buyer type, tax status, and request key.")
    key = request_key(data)
    buyer_type = data.get("buyer_type", "customer")
    validate_buyer(buyer_type)
    status = tax_selection(data)
    scheme = tax_scheme(data, buyer_type, status)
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

    snapshot = {"items": items, "buyer_type": buyer_type}
    if "tax_status" in data:
        snapshot.update(tax_status=status, expected_tax_bps=data.get("expected_tax_bps"))
    if "tax_scheme" in data:
        snapshot["tax_scheme"] = scheme
    digest = sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
    # Receipts created before buyer selection used only the items in the retry digest.

    def replay(prior):
        if "buyer_type" not in data and "tax_status" not in data and "buyer_type" not in prior.receipt:
            return replay_invoice(prior, sha256(json.dumps(items, sort_keys=True).encode()).hexdigest())
        return replay_invoice(prior, digest)

    prior = db.session.scalar(db.select(Invoice).where(Invoice.request_key == key))
    if prior:
        return replay(prior)

    tax_bps = current_tax_rate(data, status, scheme)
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
    total = 0
    tax = 0
    for batch_id, item in sorted(lines.items()):
        sale, batch, register = record_line(
            item, batch_id, item["quantity"], str(uuid4()),
            invoice=invoice, buyer_type=buyer_type,
        )
        total += sale.total_minor
        cumulative_tax = tax_amount(total, tax_bps)
        sale.tax_status = status
        sale.tax_bps = tax_bps
        sale.tax_minor = cumulative_tax - tax if cumulative_tax is not None else None
        tax = cumulative_tax or 0
        product = batch.medicine
        snapshots[batch_id] = {
            "medicine_id": product.id,
            "batch_id": batch.id,
            "name": product.name,
            "brand": product.brand,
            "strength": product.strength,
            "batch_number": batch.number,
            "quantity": sale.quantity,
            "register_number": register.id if register is not None else None,
            **sale_amounts(sale),
        }

    invoice.receipt = {
        "recorded_by": g.user.name,
        "buyer_type": buyer_type,
        "items": [snapshots[batch_id] for batch_id in lines],
        "sale_price": 2 if buyer_type == "shopkeeper" else 1,
        "tax_status": status,
        "tax_percent": display_amount(tax_bps),
        "tax_pkr": display_amount(tax) if tax_bps is not None else None,
        "subtotal_pkr": display_amount(total),
        "discount_percent": "0.00",
        "discount_pkr": "0.00",
        "total_pkr": display_amount(total + tax),
    }
    if scheme != "configured":
        invoice.receipt["tax_scheme"] = scheme
    invoice.product_search = "\n".join(
        " ".join(str(item.get(key) or "") for key in ("brand", "name", "strength")).strip()
        for item in invoice.receipt["items"]
    ).lower()
    db.session.commit()
    return jsonify(invoice=invoice_response(invoice)), 201
