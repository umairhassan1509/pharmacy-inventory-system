"""Add multi-item checkout invoices and link their sales lines."""

from alembic import op
import sqlalchemy as sa

revision = "bf152fbb4c31"
down_revision = "afe2310d88c4"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "invoice",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("user.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("request_key", sa.String(64), unique=True, nullable=False),
        sa.Column("request_digest", sa.String(64), nullable=False),
        sa.Column("receipt", sa.JSON(), nullable=False),
    )
    with op.batch_alter_table(
        "sale",
        table_args=(sa.CheckConstraint("quantity > 0"),) if op.get_bind().dialect.name == "sqlite" else (),
    ) as table:
        table.add_column(sa.Column("invoice_id", sa.Integer()))
        table.create_foreign_key("fk_sale_invoice_id", "invoice", ["invoice_id"], ["id"])
        table.create_index("ix_sale_invoice_id", ["invoice_id"])


def downgrade():
    with op.batch_alter_table(
        "sale",
        table_args=(sa.CheckConstraint("quantity > 0"),) if op.get_bind().dialect.name == "sqlite" else (),
    ) as table:
        table.drop_index("ix_sale_invoice_id")
        table.drop_constraint("fk_sale_invoice_id", type_="foreignkey")
        table.drop_column("invoice_id")
    op.drop_table("invoice")
