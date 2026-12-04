import csv
import io
from datetime import date
from flask import Blueprint, Response, abort, jsonify, request
from sqlalchemy.orm import joinedload
from .extensions import db
from .models import Batch, Movement, Sale
from .pricing import sale_amounts
from .security import roles_required
from .services import batch_dict, medicine_rows

reports = Blueprint("reports", __name__, url_prefix="/api")


@reports.get("/dashboard")
@roles_required()
def dashboard():
    medicines = medicine_rows()
    batches = [
        batch_dict(b)
        for b in db.session.scalars(
            db.select(Batch)
            .options(joinedload(Batch.medicine))
            .where(Batch.quantity > 0)
            .order_by(Batch.expiry_date)
        )
    ]
    alerts = [b for b in batches if b["status"] != "normal"]
    sold = db.session.scalar(
        db.select(db.func.coalesce(db.func.sum(Sale.quantity), 0)).where(
            db.func.date(Sale.created_at) == date.today()
        )
    )
    return jsonify(
        medicine_count=len(medicines),
        usable_units=sum(m["usable_stock"] for m in medicines),
        low_stock_count=sum(m["low_stock"] for m in medicines),
        near_expiry_count=sum(b["status"] == "near_expiry" for b in batches),
        expired_count=sum(b["status"] == "expired" for b in batches),
        sold_today=int(sold),
        alerts=alerts[:8],
        low_stock=[m for m in medicines if m["low_stock"]][:8],
    )


@reports.get("/movements")
@roles_required()
def movements():
    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        abort(400, "Invalid page.")
    result = db.paginate(
        db.select(Movement)
        .options(
            joinedload(Movement.batch).joinedload(Batch.medicine),
            joinedload(Movement.user),
        )
        .order_by(Movement.id.desc()),
        page=page,
        per_page=50,
        error_out=False,
    )
    return jsonify(
        total=result.total,
        pages=result.pages,
        page=page,
        movements=[
            dict(
                id=m.id,
                medicine=m.batch.medicine.name,
                batch=m.batch.number,
                kind=m.kind,
                quantity=m.quantity,
                tax_category=m.tax_category,
                reason=m.reason,
                user=m.user.name,
                created_at=m.created_at.isoformat(),
            )
            for m in result.items
        ],
    )


@reports.get("/reports")
@roles_required("manager")
def report():
    kind = request.args.get("kind", "stock")
    if kind == "stock":
        rows = medicine_rows()
    elif kind == "expiry":
        rows = [
            batch_dict(b)
            for b in db.session.scalars(
                db.select(Batch)
                .options(joinedload(Batch.medicine))
                .order_by(Batch.expiry_date)
            )
        ]
    elif kind == "sales":
        stmt = (
            db.select(Sale)
            .options(joinedload(Sale.batch).joinedload(Batch.medicine))
            .order_by(Sale.id.desc())
        )
        try:
            start, end = request.args.get("from"), request.args.get("to")
            if start:
                stmt = stmt.where(
                    db.func.date(Sale.created_at) >= date.fromisoformat(start)
                )
            if end:
                stmt = stmt.where(
                    db.func.date(Sale.created_at) <= date.fromisoformat(end)
                )
            if start and end and start > end:
                abort(400, "Start date must precede end date.")
        except ValueError:
            abort(400, "Invalid report date.")
        rows = [
            dict(
                id=s.id,
                medicine=s.batch.medicine.name,
                batch=s.batch.number,
                quantity=s.quantity,
                user_id=s.user_id,
                invoice_number=s.invoice_id,
                created_at=s.created_at.isoformat(),
                **sale_amounts(s),
            )
            for s in db.session.scalars(stmt)
        ]
    else:
        abort(400, "Unknown report type.")
    if request.args.get("format") == "csv":
        output = io.StringIO()
        if rows:
            writer = csv.DictWriter(output, fieldnames=rows[0].keys())
            writer.writeheader()
            for row in rows:
                # Prevent spreadsheet formula execution in exported user-entered text.
                writer.writerow(
                    {
                        k: (
                            "'" + v
                            if isinstance(v, str)
                            and v.startswith(("=", "+", "-", "@", "\t", "\r"))
                            else v
                        )
                        for k, v in row.items()
                    }
                )
        return Response(
            output.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": f"attachment; filename={kind}.csv"},
        )
    return jsonify(rows=rows)
