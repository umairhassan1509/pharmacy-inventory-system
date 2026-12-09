"""Store the buyer type for sales recorded with buyer-based pricing."""

from alembic import op
import sqlalchemy as sa

revision = "9937a108bd15"
down_revision = "b47dce531f80"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("sale", sa.Column("buyer_type", sa.String(16)))


def downgrade():
    op.drop_column("sale", "buyer_type")
