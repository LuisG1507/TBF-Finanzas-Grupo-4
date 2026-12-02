"""Agrega períodos de gracia total y parcial a compras y cuotas."""

from alembic import op
import sqlalchemy as sa


revision = "d4f86495aec1"
down_revision = "9bcd129ae37f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("compra", sa.Column("gracia_total", sa.Integer(), server_default="0", nullable=False))
    op.add_column("compra", sa.Column("gracia_parcial", sa.Integer(), server_default="0", nullable=False))
    op.add_column("cuota", sa.Column("tipo_gracia", sa.String(1), server_default="S", nullable=False))
    op.create_check_constraint(
        "gracia_en_cuotas", "compra",
        "gracia_total >= 0 AND gracia_parcial >= 0 AND "
        "(gracia_total + gracia_parcial = 0 OR (modalidad = 'CUOTAS' AND gracia_total + gracia_parcial < num_cuotas))",
    )
    op.create_check_constraint("tipo_gracia_valido", "cuota", "tipo_gracia IN ('S', 'P', 'T')")


def downgrade() -> None:
    op.drop_constraint(op.f("ck_cuota_tipo_gracia_valido"), "cuota", type_="check")
    op.drop_constraint(op.f("ck_compra_gracia_en_cuotas"), "compra", type_="check")
    op.drop_column("cuota", "tipo_gracia")
    op.drop_column("compra", "gracia_parcial")
    op.drop_column("compra", "gracia_total")
