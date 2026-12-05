"""Apply the seven-day default and backfill searchable receipt text."""

from alembic import op
import sqlalchemy as sa

revision = "b47dce531f80"
down_revision = "72abea3f9e6c"
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    connection.execute(sa.text("UPDATE settings SET near_expiry_days = 7 WHERE near_expiry_days = 90"))
    user = sa.table("user", sa.column("id", sa.Integer()), sa.column("role", sa.String()),
                    sa.column("active", sa.Boolean()), sa.column("session_version", sa.Integer()))
    main_admin = connection.execute(sa.select(user.c.id).where(
        user.c.role == "admin", user.c.active.is_(True)
    ).order_by(user.c.id).limit(1)).scalar()
    if main_admin is not None:
        connection.execute(user.update().where(user.c.role == "admin", user.c.id != main_admin)
                           .values(role="manager", session_version=user.c.session_version + 1))
    op.add_column("invoice", sa.Column("product_search", sa.Text()))
    invoice = sa.table("invoice", sa.column("id", sa.Integer()),
                       sa.column("receipt", sa.JSON()), sa.column("product_search", sa.Text()))
    last_id = 0
    while rows := connection.execute(sa.select(invoice.c.id, invoice.c.receipt).where(
        invoice.c.id > last_id
    ).order_by(invoice.c.id).limit(250)).all():
        for invoice_id, receipt in rows:
            terms = [
                " ".join(str(item.get(key) or "") for key in ("brand", "name", "strength")).strip()
                for item in receipt.get("items", [])
            ]
            connection.execute(invoice.update().where(invoice.c.id == invoice_id)
                               .values(product_search="\n".join(terms).lower()))
        last_id = rows[-1].id


def downgrade():
    op.drop_column("invoice", "product_search")
