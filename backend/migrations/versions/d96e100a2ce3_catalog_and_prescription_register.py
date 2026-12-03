"""Add brand groups, barcodes and the separate prescription sales register."""

from alembic import op
import sqlalchemy as sa

revision = "d96e100a2ce3"
down_revision = "b84a9210d6e2"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("medicine", sa.Column("brand", sa.String(120)))
    op.add_column("medicine", sa.Column("barcode", sa.String(64)))
    op.add_column(
        "medicine",
        sa.Column("prescription_register", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_medicine_barcode", "medicine", ["barcode"], unique=True)
    op.create_table(
        "prescription_sale",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("sale_id", sa.Integer(), sa.ForeignKey("sale.id"), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.UniqueConstraint("sale_id", name="uq_prescription_sale"),
    )


def downgrade():
    op.drop_table("prescription_sale")
    op.drop_index("ix_medicine_barcode", table_name="medicine")
    for field in ("prescription_register", "barcode", "brand"):
        op.drop_column("medicine", field)
