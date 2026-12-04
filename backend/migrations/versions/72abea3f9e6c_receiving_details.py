"""Record batch manufacturing dates and receipt tax categories."""

from alembic import op
import sqlalchemy as sa

revision = "72abea3f9e6c"
down_revision = "bf152fbb4c31"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("batch", sa.Column("manufacturing_date", sa.Date()))
    op.add_column("movement", sa.Column("tax_category", sa.String(24)))


def downgrade():
    op.drop_column("movement", "tax_category")
    op.drop_column("batch", "manufacturing_date")
