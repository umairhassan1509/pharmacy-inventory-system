"""Retire seeded trial products and batches without deleting history."""

from alembic import op
import sqlalchemy as sa

revision = "23af04ec7391"
down_revision = "9937a108bd15"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("medicine", "batch"):
        op.add_column(table, sa.Column("archived", sa.Boolean(), nullable=False, server_default=sa.false()))

    db = op.get_bind()
    medicine = sa.table("medicine", sa.column("barcode"), sa.column("name"), sa.column("archived"))
    batch = sa.table("batch", sa.column("id"), sa.column("number"), sa.column("archived"))
    movement = sa.table("movement", sa.column("batch_id"), sa.column("kind"), sa.column("reason"))

    op.execute(medicine.update().where(sa.or_(
        medicine.c.barcode.like("DEMO-MED-%"),
        medicine.c.barcode == "DEMO-PARA-500",
        sa.func.lower(medicine.c.name).like("demo medicine %"),
        sa.func.lower(medicine.c.name) == "demo paracetamol tablets",
    )).values(archived=True))

    seed_receipts = sa.select(movement.c.batch_id).where(
        movement.c.kind == "received", movement.c.reason == "Opening demo stock"
    )
    db.execute(batch.update().where(
        batch.c.number.like("DEMO-%"), batch.c.id.in_(seed_receipts),
    ).values(archived=True))


def downgrade():
    op.drop_column("batch", "archived")
    op.drop_column("medicine", "archived")
