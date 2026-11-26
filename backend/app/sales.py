from datetime import date
from flask import Blueprint, abort, g, jsonify
from sqlalchemy import update
from .extensions import db
from .models import Batch, Movement, Sale
from .security import roles_required
from .validation import body, integer, request_key

sales = Blueprint("sales", __name__, url_prefix="/api")


@sales.post("/sales")
@roles_required("pharmacist")
def record_sale():
    data = body()
    batch_id, quantity = integer(data, "batch_id", 1), integer(data, "quantity", 1)
    key = request_key(data)
    prior = db.session.scalar(db.select(Sale).where(Sale.request_key == key))
    if prior:
        if (prior.batch_id, prior.quantity, prior.user_id) != (
            batch_id,
            quantity,
            g.user.id,
        ):
            abort(409, "Request key has already been used for a different sale.")
        return jsonify(id=prior.id, replayed=True)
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
    sale = Sale(
        batch_id=batch_id, user_id=g.user.id, quantity=quantity, request_key=key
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
    db.session.commit()
    return jsonify(id=sale.id), 201
