"""Registra los topes de tasas y la aceptación por condición de crédito."""

from alembic import op
import sqlalchemy as sa


revision = "9bcd129ae37f"
down_revision = "cce6249bff1e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tasa_tope",
        sa.Column("id_tasa_tope", sa.Integer(), primary_key=True),
        sa.Column("moneda_id", sa.Integer(), sa.ForeignKey("moneda.id_moneda"), nullable=False),
        sa.Column("vigente_desde", sa.Date(), nullable=False),
        sa.Column("vigente_hasta", sa.Date(), nullable=True),
        sa.Column("compensatoria_max_pct", sa.Numeric(10, 7), nullable=False),
        sa.Column("fuente", sa.Text(), nullable=False),
        sa.UniqueConstraint("moneda_id", "vigente_desde"),
        sa.CheckConstraint("compensatoria_max_pct > 0", name="compensatoria_positiva"),
        sa.CheckConstraint("vigente_hasta >= vigente_desde", name="vigencia_ordenada"),
    )
    op.add_column("condicion_credito", sa.Column("condiciones_aceptadas_en", sa.DateTime(timezone=True)))
    op.add_column("condicion_credito", sa.Column("datos_autorizados_en", sa.DateTime(timezone=True)))
    op.add_column("condicion_credito", sa.Column("version_texto", sa.String(30)))
    op.execute("ALTER TYPE entidadbitacora ADD VALUE IF NOT EXISTS 'TASA_TOPE'")


def downgrade() -> None:
    op.drop_column("condicion_credito", "version_texto")
    op.drop_column("condicion_credito", "datos_autorizados_en")
    op.drop_column("condicion_credito", "condiciones_aceptadas_en")
    op.drop_table("tasa_tope")
    # Se conserva el valor del enum para poder leer la bitácora histórica.
