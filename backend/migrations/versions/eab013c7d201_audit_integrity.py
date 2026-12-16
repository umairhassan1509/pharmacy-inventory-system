"""Preserve transaction identity and exact retry payloads."""
from alembic import op
import sqlalchemy as sa

revision = "eab013c7d201"
down_revision = "78d09f6c41ae"
branch_labels = None
depends_on = None


def upgrade():
    # Additive ALTERs avoid rebuilding legacy SQLite tables and losing unnamed checks.
    op.add_column("medicine", sa.Column("reference_key", sa.String(64)))
    op.create_index("uq_medicine_reference_key", "medicine", ["reference_key"], unique=True)
    for table in ("sale", "movement"):
        op.add_column(table, sa.Column("request_digest", sa.String(64)))
        op.add_column(table, sa.Column("product_snapshot", sa.JSON(none_as_null=True)))


def downgrade():
    for table in ("movement", "sale"):
        op.drop_column(table, "product_snapshot")
        op.drop_column(table, "request_digest")
    op.drop_index("uq_medicine_reference_key", table_name="medicine")
    op.drop_column("medicine", "reference_key")
