"""Add product families, wholesale prices and receipt tax snapshots."""

from alembic import op
import sqlalchemy as sa

revision = "78d09f6c41ae"
down_revision = "23af04ec7391"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("medicine", sa.Column("family", sa.String(120)))
    op.add_column("medicine", sa.Column("wholesale_price_minor", sa.Integer()))
    op.add_column("settings", sa.Column("filer_tax_bps", sa.Integer()))
    op.add_column("settings", sa.Column("non_filer_tax_bps", sa.Integer()))
    op.add_column("sale", sa.Column("tax_status", sa.String(16)))
    op.add_column("sale", sa.Column("tax_bps", sa.Integer()))
    op.add_column("sale", sa.Column("tax_minor", sa.BigInteger()))


def downgrade():
    for table, columns in (
        ("sale", ("tax_minor", "tax_bps", "tax_status")),
        ("settings", ("non_filer_tax_bps", "filer_tax_bps")),
        ("medicine", ("wholesale_price_minor", "family")),
    ):
        for name in columns:
            op.drop_column(table, name)
