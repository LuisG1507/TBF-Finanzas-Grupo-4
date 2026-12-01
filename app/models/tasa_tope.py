from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, ForeignKey, Numeric, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.catalogo import Moneda


class TasaTope(Base):
    __tablename__ = "tasa_tope"
    __table_args__ = (
        UniqueConstraint("moneda_id", "vigente_desde"),
        CheckConstraint("compensatoria_max_pct > 0", name="compensatoria_positiva"),
        CheckConstraint("vigente_hasta >= vigente_desde", name="vigencia_ordenada"),
    )

    id_tasa_tope: Mapped[int] = mapped_column(primary_key=True)
    moneda_id: Mapped[int] = mapped_column(ForeignKey("moneda.id_moneda"))
    vigente_desde: Mapped[date] = mapped_column(Date)
    vigente_hasta: Mapped[date | None] = mapped_column(Date)
    compensatoria_max_pct: Mapped[Decimal] = mapped_column(Numeric(10, 7))
    fuente: Mapped[str] = mapped_column(Text)

    moneda: Mapped[Moneda] = relationship()
