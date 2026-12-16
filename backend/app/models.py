from datetime import date, datetime, timezone
from .extensions import db


def now():
    return datetime.now(timezone.utc)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(254), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False)
    active = db.Column(db.Boolean, nullable=False, default=True)
    session_version = db.Column(db.Integer, nullable=False, default=1)

    def public(self):
        return dict(
            id=self.id,
            name=self.name,
            email=self.email,
            role=self.role,
            active=self.active,
        )


class Medicine(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, index=True)
    category = db.Column(db.String(80), nullable=False)
    strength = db.Column(db.String(80), nullable=False)
    minimum_stock = db.Column(db.Integer, nullable=False, default=10)
    unit_price_minor = db.Column(db.Integer)
    wholesale_price_minor = db.Column(db.Integer)
    family = db.Column(db.String(120))
    brand = db.Column(db.String(120))
    reference_key = db.Column(db.String(64), unique=True)
    barcode = db.Column(db.String(64), index=True, unique=True)
    prescription_register = db.Column(
        db.Boolean, nullable=False, default=False, server_default=db.false()
    )
    generic_name = db.Column(db.String(160))
    dosage_form = db.Column(db.String(80))
    route = db.Column(db.String(80))
    release_type = db.Column(db.String(80))
    conditions = db.Column(db.JSON(none_as_null=True))
    archived = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    __table_args__ = (db.CheckConstraint("minimum_stock >= 0"),)


class Batch(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    medicine_id = db.Column(
        db.Integer, db.ForeignKey("medicine.id"), nullable=False, index=True
    )
    number = db.Column(db.String(80), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    purchase_date = db.Column(db.Date, nullable=False)
    manufacturing_date = db.Column(db.Date)
    expiry_date = db.Column(db.Date, nullable=False, index=True)
    archived = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    medicine = db.relationship(Medicine)
    __table_args__ = (
        db.UniqueConstraint("medicine_id", "number"),
        db.CheckConstraint("quantity >= 0"),
        db.CheckConstraint("expiry_date >= purchase_date"),
    )


class Invoice(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=now)
    request_key = db.Column(db.String(64), unique=True, nullable=False)
    request_digest = db.Column(db.String(64), nullable=False)
    receipt = db.Column(db.JSON, nullable=False)
    product_search = db.Column(db.Text)


class Sale(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    batch_id = db.Column(db.Integer, db.ForeignKey("batch.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=now, index=True
    )
    request_key = db.Column(db.String(64), unique=True, nullable=False)
    request_digest = db.Column(db.String(64))
    product_snapshot = db.Column(db.JSON(none_as_null=True))
    unit_price_minor = db.Column(db.Integer)
    discount_bps = db.Column(db.Integer)
    buyer_type = db.Column(db.String(16))
    tax_status = db.Column(db.String(16))
    tax_bps = db.Column(db.Integer)
    tax_minor = db.Column(db.BigInteger)
    discount_minor = db.Column(db.BigInteger)
    total_minor = db.Column(db.BigInteger)
    invoice_id = db.Column(
        db.Integer, db.ForeignKey("invoice.id", name="fk_sale_invoice_id"), index=True
    )
    batch = db.relationship(Batch)
    __table_args__ = (db.CheckConstraint("quantity > 0"),)


class PrescriptionSale(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sale_id = db.Column(db.Integer, db.ForeignKey("sale.id"), nullable=False)
    details = db.Column(db.JSON, nullable=False)
    sale = db.relationship(Sale)
    __table_args__ = (db.UniqueConstraint("sale_id", name="uq_prescription_sale"),)


class Movement(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    batch_id = db.Column(
        db.Integer, db.ForeignKey("batch.id"), nullable=False, index=True
    )
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    kind = db.Column(db.String(20), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    tax_category = db.Column(db.String(24))
    reason = db.Column(db.String(255), nullable=False, default="")
    request_key = db.Column(db.String(64), unique=True, nullable=False)
    request_digest = db.Column(db.String(64))
    product_snapshot = db.Column(db.JSON(none_as_null=True))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=now)
    batch = db.relationship(Batch)
    user = db.relationship(User)


class Settings(db.Model):
    id = db.Column(db.Integer, primary_key=True, default=1)
    near_expiry_days = db.Column(db.Integer, nullable=False, default=7)
    filer_tax_bps = db.Column(db.Integer)
    non_filer_tax_bps = db.Column(db.Integer)
    reorder_days = db.Column(db.Integer, nullable=False, default=30)
    discount_bps = db.Column(db.Integer, nullable=False, default=0, server_default="0")
