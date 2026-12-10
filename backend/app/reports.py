import csv
import io
from datetime import date, datetime, time, timedelta, timezone
from flask import Blueprint, Response, abort, current_app, g, jsonify, request
from sqlalchemy.orm import joinedload
from .extensions import db
from .models import Batch, Invoice, Medicine, Movement, Sale
from .pricing import display_amount, sale_amounts, sale_tax_amounts
from .practice import practice_opening_units
from .security import roles_required
from .registry import medicine_listing_count, registration_records
from .services import batch_dict, medicine_rows

reports = Blueprint("reports", __name__, url_prefix="/api")


@reports.get("/dashboard")
@roles_required()
def dashboard():
    medicines = medicine_rows(include_lookup=True)
    batches = [
        batch_dict(b)
        for b in db.session.scalars(
            db.select(Batch)
            .options(joinedload(Batch.medicine))
            .join(Batch.medicine)
            .where(Batch.quantity > 0, Batch.archived.is_(False), Medicine.archived.is_(False))
            .order_by(Batch.expiry_date)
        )
    ]
    alerts = [b for b in batches if b["status"] != "normal"]
    usable_by_medicine = {}
    for batch in batches:
        if batch["status"] == "expired":
            continue
        medicine_id = batch["medicine_id"]
        if medicine_id not in usable_by_medicine:
            usable_by_medicine[medicine_id] = {
                "id": medicine_id,
                "name": batch["medicine"],
                "brand": batch["brand"],
                "strength": batch["strength"],
                "units": 0,
                "batches": [],
            }
        row = usable_by_medicine[medicine_id]
        row["units"] += batch["quantity"]
        row["batches"].append({field: batch[field] for field in ("id", "number", "quantity", "expiry_date")})
    usable_stock = sorted(usable_by_medicine.values(), key=lambda row: (-row["units"], row["name"].casefold()))
    today = date.today()
    today_start = local_midnight_utc(today)
    tomorrow_start = local_midnight_utc(today + timedelta(days=1))
    sold = db.session.scalar(
        active_sales(db.select(db.func.coalesce(db.func.sum(Sale.quantity), 0)))
        .where(Sale.created_at >= today_start, Sale.created_at < tomorrow_start)
    )
    recent_movements = db.session.scalars(
        db.select(Movement)
        .join(Movement.batch).join(Batch.medicine)
        .where(Batch.archived.is_(False), Medicine.archived.is_(False))
        .options(joinedload(Movement.batch).joinedload(Batch.medicine))
        .order_by(Movement.id.desc())
        .limit(4)
    )
    preview_units = (
        practice_opening_units()
        if not usable_stock and current_app.config.get("SHOW_EMPTY_STOCK_PREVIEW")
        else None
    )

    return jsonify(
        medicine_count=len({m["family_key"] for m in medicines}),
        reference_medicines=len(registration_records()),
        total_medicines=medicine_listing_count(medicines),
        practice_inventory=current_app.config.get("PRACTICE_INVENTORY", False),
        practice_usable_units=preview_units,
        usable_units=sum(row["units"] for row in usable_stock),
        usable_stock=usable_stock,
        low_stock_count=sum(m["low_stock"] for m in medicines),
        near_expiry_count=sum(b["status"] == "near_expiry" for b in batches),
        expired_count=sum(b["status"] == "expired" for b in batches),
        sold_today=int(sold),
        out_of_stock_count=sum(m["usable_stock"] == 0 for m in medicines),
        sales_summary=sales_summary(today) if g.user.role in ("admin", "manager") else None,
        recent_activity=[
            {
                "id": movement.id,
                "medicine": movement.batch.medicine.name,
                "brand": movement.batch.medicine.brand,
                "kind": movement.kind,
                "quantity": movement.quantity,
                "created_at": movement.created_at.replace(tzinfo=timezone.utc).isoformat(),
            }
            for movement in recent_movements
        ],
        alerts=alerts,
        low_stock=[m for m in medicines if m["low_stock"]],
    )


def local_midnight_utc(day):
    # Sales timestamps are stored in UTC. Dashboard dates follow the server's local calendar.
    return datetime.combine(day, time.min).astimezone(timezone.utc).replace(tzinfo=None)


def active_sales(statement):
    return (statement.join(Sale.batch).join(Batch.medicine)
            .where(Batch.archived.is_(False), Medicine.archived.is_(False)))


def sales_summary(today):
    days = [today - timedelta(days=ago) for ago in range(6, -1, -1)]
    boundaries = [local_midnight_utc(day) for day in days]
    tomorrow = local_midnight_utc(today + timedelta(days=1))
    # Group by local day without requiring database-specific timezone functions.
    slot = db.case(
        *((Sale.created_at < end, index) for index, end in enumerate(boundaries[1:])),
        else_=6,
    )
    net_by_day = dict(db.session.execute(
        active_sales(db.select(slot, db.func.coalesce(db.func.sum(Sale.total_minor), 0)))
        .where(Sale.created_at >= boundaries[0], Sale.created_at < tomorrow)
        .group_by(slot)
    ).all())
    bills = db.session.scalar(
        db.select(db.func.count(Invoice.id)).where(
            Invoice.created_at >= boundaries[-1], Invoice.created_at < tomorrow,
            Invoice.id.in_(active_sales(db.select(Sale.invoice_id))),
        )
    )
    return {
        "bills_today": bills,
        "days": [
            {"date": day.isoformat(), "net_pkr": display_amount(int(net_by_day.get(index, 0)))}
            for index, day in enumerate(days)
        ],
    }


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
                .join(Batch.medicine)
                .where(Batch.archived.is_(False), Medicine.archived.is_(False))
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
                **sale_tax_amounts(s),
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
