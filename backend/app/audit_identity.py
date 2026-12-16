import hashlib
import json


def digest(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def product_snapshot(batch):
    medicine = batch.medicine
    return dict(medicine_id=medicine.id, medicine=medicine.name, brand=medicine.brand,
                strength=medicine.strength, batch=batch.number)


def historical_identity(record):
    if record.product_snapshot:
        return {**record.product_snapshot, "identity_source": "recorded"}
    # Older confirmed invoices may already contain the original labels. Recover
    # only unambiguous matches; never infer an old identity from a renamed item.
    from .extensions import db
    from .models import Invoice, Movement, Sale
    sale = record if isinstance(record, Sale) else None
    if isinstance(record, Movement) and record.kind == "sold":
        sale = db.session.scalar(db.select(Sale).where(Sale.request_key == record.request_key))
    if sale and sale.product_snapshot:
        return {**sale.product_snapshot, "identity_source": "recorded"}
    if sale and sale.invoice_id:
        invoice = db.session.get(Invoice, sale.invoice_id)
        items = invoice.receipt.get("items", []) if invoice else []
        candidates = [item for item in items if item.get("batch_number") == sale.batch.number
                      and item.get("quantity") == sale.quantity]
        if len(candidates) == 1 and candidates[0].get("name"):
            item = candidates[0]
            return dict(medicine_id=sale.batch.medicine_id, medicine=item["name"],
                        brand=item.get("brand"), strength=item.get("strength"),
                        batch=item["batch_number"], identity_source="recorded invoice")
    return {**product_snapshot(record.batch), "identity_source": "legacy/current label"}
