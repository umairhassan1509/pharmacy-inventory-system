"""Add medicine catalog fields for stock lookups."""

from alembic import op
import sqlalchemy as sa

revision = "b84a9210d6e2"
down_revision = "a6ff22c80f4a"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("medicine") as table:
        table.add_column(sa.Column("generic_name", sa.String(160)))
        table.add_column(sa.Column("dosage_form", sa.String(80)))
        table.add_column(sa.Column("route", sa.String(80)))
        table.add_column(sa.Column("release_type", sa.String(80)))
        table.add_column(sa.Column("conditions", sa.JSON(none_as_null=True)))


def downgrade():
    with op.batch_alter_table("medicine") as table:
        for column in ("conditions", "release_type", "route", "dosage_form", "generic_name"):
            table.drop_column(column)
