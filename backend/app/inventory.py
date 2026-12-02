from datetime import date
from flask import Blueprint, abort, g, jsonify, request
from sqlalchemy import update
from sqlalchemy.orm import joinedload
from .extensions import db
from .models import Batch, Medicine, Movement
from .security import roles_required
from .services import batch_dict, medicine_rows
from .validation import body, day, integer, request_key, text

inventory = Blueprint("inventory", __name__, url_prefix="/api")


@inventory.get("/medicines")
@roles_required()
def medicines():
    return jsonify(medicines=medicine_rows(request.args.get("q", "")[:120]))


@inventory.route("/medicines", methods=["POST"])
@inventory.route("/medicines/<int:medicine_id>", methods=["PUT"])
@roles_required("inventory")
def save_medicine(medicine_id=None):
    data = body()
    med = db.get_or_404(Medicine, medicine_id) if medicine_id else Medicine()
    med.name = text(data, "name")
    med.category = text(data, "category", 80)
    med.strength = text(data, "strength", 80)
    med.minimum_stock = integer(data, "minimum_stock")
    db.session.add(med)
    db.session.commit()
    return jsonify(id=med.id), 200 if medicine_id else 201


@inventory.get("/batches")
@roles_required()
def batches():
    stmt = (
        db.select(Batch)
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
    if status:
        result = [b for b in result if b["status"] == status]
    if stock == "available":
        result = [b for b in result if b["quantity"] > 0]
    if stock == "empty":
        result = [b for b in result if b["quantity"] == 0]
    return jsonify(batches=result)


@inventory.get("/fefo/<int:medicine_id>")
@roles_required()
def fefo(medicine_id):
    db.get_or_404(Medicine, medicine_id)
    batch = db.session.scalar(
        db.select(Batch)
        .where(
            Batch.medicine_id == medicine_id,
            Batch.quantity > 0,
            Batch.expiry_date >= date.today(),
        )
        .order_by(Batch.expiry_date, Batch.id)
        .limit(1)
    )
    return jsonify(batch=batch_dict(batch) if batch else None)


@inventory.post("/receipts")
@roles_required("inventory")
def receive():
    data = body()
    key = request_key(data)
    medicine_id = integer(data, "medicine_id", 1)
    number = text(data, "number", 80)
    quantity = integer(data, "quantity", 1)
    purchased, expiry = day(data, "purchase_date"), day(data, "expiry_date")
    if purchased > date.today() or expiry < purchased:
        abort(400, "Check the purchase and expiry dates.")
    # Locking the medicine also serializes creation of a new batch identity.
    med = db.session.scalar(
        db.select(Medicine).where(Medicine.id == medicine_id).with_for_update()
    )
    if not med:
        abort(404, "Medicine was not found.")
    prior = db.session.scalar(db.select(Movement).where(Movement.request_key == key))
    if prior:
        if (
            prior.kind != "received"
            or prior.quantity != quantity
            or prior.user_id != g.user.id
            or prior.batch.medicine_id != medicine_id
            or prior.batch.number != number
            or prior.batch.expiry_date != expiry
            or prior.batch.purchase_date != purchased
        ):
            abort(409, "Request key has already been used for a different operation.")
        return jsonify(id=prior.batch_id, replayed=True)
    batch = db.session.scalar(
        db.select(Batch)
        .where(Batch.medicine_id == medicine_id, Batch.number == number)
        .with_for_update()
    )
    if batch:
        if batch.expiry_date != expiry or batch.purchase_date != purchased:
            abort(
                409,
                "Existing batch dates must match. Use a separate batch number for a different batch.",
            )
        if batch.quantity + quantity > 100000000:
            abort(400, "Batch stock limit exceeded.")
        batch.quantity += quantity
    else:
        batch = Batch(
            medicine_id=medicine_id,
            number=number,
            quantity=quantity,
            purchase_date=purchased,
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
            request_key=key,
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
    if quantity == 0:
        abort(400, "Adjustment must change stock.")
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
    )
    db.session.add(movement)
    db.session.commit()
    return jsonify(id=movement.id), 201
