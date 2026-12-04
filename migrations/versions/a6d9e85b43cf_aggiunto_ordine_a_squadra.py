"""Aggiunto un ordine esplicito alle squadre

Revision ID: a6d9e85b43cf
Revises: 252a9e69d08d
Create Date: 2026-12-02

"""
from alembic import op
import sqlalchemy as sa


revision = "a6d9e85b43cf"
down_revision = "252a9e69d08d"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("squadra", schema = None) as batch_op:
        batch_op.add_column(sa.Column("ordine", sa.Integer(), server_default = "0", nullable = False))

    connection = op.get_bind()
    squadre = connection.execute(
        sa.text("SELECT id, gara_id FROM squadra ORDER BY gara_id, id")
    ).fetchall()
    prossimi_ordini = {}
    for squadra in squadre:
        ordine = prossimi_ordini.get(squadra.gara_id, 0)
        connection.execute(
            sa.text("UPDATE squadra SET ordine = :ordine WHERE id = :id"),
            {"ordine": ordine, "id": squadra.id},
        )
        prossimi_ordini[squadra.gara_id] = ordine + 1


def downgrade():
    with op.batch_alter_table("squadra", schema = None) as batch_op:
        batch_op.drop_column("ordine")
