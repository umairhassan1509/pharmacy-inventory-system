import csv
import io
from datetime import date, timedelta, timezone
from flask import Blueprint, Response, abort, current_app, g, jsonify, request
from sqlalchemy.orm import joinedload
from .calendar import pharmacy_today, local_midnight_utc
from .audit_identity import historical_identity
from .extensions import db
from .models import Batch, Invoice, Medicine, Movement, Sale
from .pricing import display_amount, sale_amounts, sale_tax_amounts
from .security import roles_required
from .registry import registration_records
from .services import batch_dict, medicine_rows, settings

reports = Blueprint("reports", __name__, url_prefix="/api")


def stocked_batches():
    return (
        db.select(Batch)
        .options(joinedload(Batch.medicine))
        .join(Batch.medicine)
        .where(Batch.quantity > 0, Batch.archived.is_(False), Medicine.archived.is_(False))
        .order_by(Batch.expiry_date, Batch.id)
    )


def usable_breakdown(batches):
    products = {}
    for batch in batches:
        med = batch.medicine
        row = products.setdefault(med.id, {
            "id": med.id, "name": med.name, "brand": med.brand,
            "strength": med.strength, "units": 0, "batches": [],
        })
        row["units"] += batch.quantity
        row["batches"].append({
            "id": batch.id, "number": batch.number,
            "quantity": batch.quantity, "expiry_date": batch.expiry_date.isoformat(),
        })
    return products


@reports.get("/usable-stock")
@roles_required()
def usable_stock_page():
    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        abort(400, "Invalid page.")

    today = pharmacy_today()
    grouped = (
        stocked_batches().with_only_columns(
            Batch.medicine_id, db.func.sum(Batch.quantity).label("units"),
        )
        .where(Batch.expiry_date >= today)
        .order_by(None).group_by(Batch.medicine_id).subquery()
    )
    total = db.session.scalar(db.select(db.func.count()).select_from(grouped))
    page_size = 10
    pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, pages)
    ids = list(db.session.scalars(
        db.select(grouped.c.medicine_id)
        .join(Medicine, Medicine.id == grouped.c.medicine_id)
        .order_by(grouped.c.units.desc(), db.func.lower(Medicine.name), Medicine.id)
        .offset((page - 1) * page_size).limit(page_size)
    ))
    products = usable_breakdown(db.session.scalars(
        stocked_batches().where(Batch.medicine_id.in_(ids), Batch.expiry_date >= today)
    ))
    return jsonify(rows=[products[id] for id in ids if id in products], page=page, pages=pages, total=total)


@reports.get("/dashboard")
@roles_required()
def dashboard():
    medicines = medicine_rows(include_lookup=True)
    today = pharmacy_today()
    statement = stocked_batches()
    alerts = [
        batch_dict(batch) for batch in db.session.scalars(
            statement.where(Batch.expiry_date <= today + timedelta(days=settings().near_expiry_days))
        )
    ]
    summary = request.args.get("summary") == "1"
    breakdown = {}
    if not summary:
        products = usable_breakdown(db.session.scalars(statement.where(Batch.expiry_date >= today)))
        breakdown["usable_stock"] = sorted(products.values(), key=lambda row: (-row["units"], row["name"].casefold()))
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
    return jsonify(
        demo_inventory=current_app.config.get("DEMO_INVENTORY") is True,
        medicine_count=len({m["family_key"] for m in medicines}),
        reference_medicines=len(registration_records()),
        total_medicines=len(medicines),
        usable_units=sum(row["usable_stock"] for row in medicines),
        **breakdown,
        low_stock_count=sum(m["low_stock"] for m in medicines),
        near_expiry_count=sum(b["status"] == "near_expiry" for b in alerts),
        expired_count=sum(b["status"] == "expired" for b in alerts),
        sold_today=int(sold),
        out_of_stock_count=sum(m["usable_stock"] == 0 for m in medicines),
        sales_summary=sales_summary(today) if g.user.role in ("admin", "manager") else None,
        recent_activity=[
            {
                "id": movement.id,
                **historical_identity(movement),
                "kind": movement.kind,
                "quantity": movement.quantity,
                "created_at": movement.created_at.replace(tzinfo=timezone.utc).isoformat(),
            }
            for movement in recent_movements
        ],
        alerts=alerts,
        low_stock=[
            {field: m[field] for field in ("id", "name", "brand", "strength", "usable_stock", "minimum_stock", "reorder_quantity")}
            if summary else m
            for m in medicines if m["low_stock"]
        ],
    )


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
                **historical_identity(m),
                kind=m.kind,
                quantity=m.quantity,
                tax_category=m.tax_category,
                reason=m.reason,
                user=m.user.name,
                created_at=m.created_at.replace(tzinfo=timezone.utc).isoformat(),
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
                    Sale.created_at >= local_midnight_utc(date.fromisoformat(start))
                )
            if end:
                stmt = stmt.where(
                    Sale.created_at < local_midnight_utc(date.fromisoformat(end) + timedelta(days=1))
                )
            if start and end and start > end:
                abort(400, "Start date must precede end date.")
        except (ValueError, OverflowError):
            abort(400, "Invalid report date.")
        rows = [
            dict(
                id=s.id,
                **historical_identity(s),
                quantity=s.quantity,
                user_id=s.user_id,
                invoice_number=s.invoice_id,
                created_at=s.created_at.replace(tzinfo=timezone.utc).isoformat(),
                **sale_amounts(s),
                **sale_tax_amounts(s),
            )
            for s in db.session.scalars(stmt)
        ]
    else:
        abort(400, "Unknown report type.")
    if request.args.get("format") == "csv":
        output = io.StringIO()
        fields = {
            "stock": "id name category brand strength minimum_stock usable_stock low_stock sold_last_30_days reorder_quantity",
            "expiry": "id medicine_id medicine brand strength number quantity purchase_date manufacturing_date expiry_date status",
            "sales": "id medicine_id medicine brand strength batch identity_source quantity user_id invoice_number created_at unit_price_pkr discount_percent discount_pkr total_pkr tax_status tax_percent tax_pkr amount_payable_pkr",
        }[kind].split()
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        if rows:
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
