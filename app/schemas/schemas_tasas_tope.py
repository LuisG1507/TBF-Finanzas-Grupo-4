from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class TasaTopeCrear(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    moneda: str = Field(pattern=r"^[A-Z]{3}$", examples=["PEN"])
    vigente_desde: date
    vigente_hasta: date | None = Field(default=None, description="Último día de vigencia, incluido.")
    compensatoria_max_pct: Decimal = Field(gt=0, max_digits=10, decimal_places=7, examples=["114.68"])
    fuente: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def ordenar_fechas(self):
        if self.vigente_hasta is not None and self.vigente_hasta < self.vigente_desde:
            raise ValueError("El último día de vigencia no puede ser anterior al primero.")
        return self


class TasaTopeRespuesta(BaseModel):
    id_tasa_tope: int
    moneda: str
    vigente_desde: date
    vigente_hasta: date | None
    compensatoria_max_pct: Decimal
    moratoria_max_pct: Decimal
    fuente: str
