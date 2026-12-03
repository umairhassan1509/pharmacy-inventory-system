"""Add the administrator discount and immutable sale pricing amounts."""

from alembic import op
import sqlalchemy as sa

revision = "afe2310d88c4"
down_revision = "d96e100a2ce3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "settings", sa.Column("discount_bps", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column("medicine", sa.Column("unit_price_minor", sa.Integer()))
    op.add_column("sale", sa.Column("unit_price_minor", sa.Integer()))
    op.add_column("sale", sa.Column("discount_bps", sa.Integer()))
    op.add_column("sale", sa.Column("discount_minor", sa.BigInteger()))
    op.add_column("sale", sa.Column("total_minor", sa.BigInteger()))


def downgrade():
    for field in ("total_minor", "discount_minor", "discount_bps", "unit_price_minor"):
        op.drop_column("sale", field)
    op.drop_column("medicine", "unit_price_minor")
    op.drop_column("settings", "discount_bps")
