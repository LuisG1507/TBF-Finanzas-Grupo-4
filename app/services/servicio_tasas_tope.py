"""Consulta, registro y aplicación de los límites para tasas pactadas."""
from datetime import date, timedelta

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from app.core.tiempo import hoy_lima
from app.models.catalogo import Moneda
from app.models.enumeraciones import AccionBitacora, EntidadBitacora
from app.models.tasa_tope import TasaTope
from app.schemas.schemas_auth import UsuarioActual
from app.schemas.schemas_clientes import CondicionCrear
from app.schemas.schemas_tasas_tope import TasaTopeCrear, TasaTopeRespuesta
from app.services import servicio_bitacora
from app.services.finance.finance_tasas import PROPORCION_MAXIMA_MORATORIA, tasa_efectiva_anual_pct


def _tope_en_fecha(db: Session, moneda_id: int, fecha: date) -> TasaTope | None:
    return db.scalar(
        select(TasaTope).where(
            TasaTope.moneda_id == moneda_id,
            TasaTope.vigente_desde <= fecha,
            or_(TasaTope.vigente_hasta.is_(None), TasaTope.vigente_hasta >= fecha),
        ).order_by(TasaTope.vigente_desde.desc()).limit(1)
    )


def _respuesta(tope: TasaTope) -> TasaTopeRespuesta:
    return TasaTopeRespuesta(
        id_tasa_tope=tope.id_tasa_tope,
        moneda=tope.moneda.codigo_iso,
        vigente_desde=tope.vigente_desde,
        vigente_hasta=tope.vigente_hasta,
        compensatoria_max_pct=tope.compensatoria_max_pct,
        moratoria_max_pct=tope.compensatoria_max_pct * PROPORCION_MAXIMA_MORATORIA,
        fuente=tope.fuente,
    )


def listar(db: Session) -> list[TasaTopeRespuesta]:
    topes = db.scalars(select(TasaTope).options(joinedload(TasaTope.moneda))
                       .order_by(TasaTope.vigente_desde.desc(), TasaTope.moneda_id))
    return [_respuesta(tope) for tope in topes]


def vigente(db: Session, codigo: str) -> TasaTopeRespuesta:
    moneda_id = db.scalar(select(Moneda.id_moneda).where(Moneda.codigo_iso == codigo))
    tope = _tope_en_fecha(db, moneda_id, hoy_lima()) if moneda_id is not None else None
    if tope is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No hay un tope vigente para {codigo}.")
    return _respuesta(tope)


def registrar(db: Session, datos: TasaTopeCrear, actor: UsuarioActual) -> TasaTopeRespuesta:
    # La fila de moneda serializa las altas, incluso cuando aún no hay topes para esa moneda.
    moneda = db.scalar(select(Moneda).where(Moneda.codigo_iso == datos.moneda).with_for_update())
    if moneda is None:
        raise HTTPException(422, f"La moneda «{datos.moneda}» no existe.")
    anterior = db.scalar(
        select(TasaTope).where(TasaTope.moneda_id == moneda.id_moneda)
        .order_by(TasaTope.vigente_desde.desc()).limit(1)
    )
    detalle = datos.model_dump(mode="json")
    if anterior is not None:
        if datos.vigente_desde <= anterior.vigente_desde:
            raise HTTPException(status.HTTP_409_CONFLICT, "La nueva vigencia debe empezar después del último tope registrado.")
        fin = datos.vigente_desde - timedelta(days=1)
        if anterior.vigente_hasta is None or anterior.vigente_hasta > fin:
            anterior.vigente_hasta = fin
            detalle["cerrado"] = {"id_tasa_tope": anterior.id_tasa_tope, "vigente_hasta": fin.isoformat()}
    nuevo = TasaTope(
        moneda=moneda, vigente_desde=datos.vigente_desde, vigente_hasta=datos.vigente_hasta,
        compensatoria_max_pct=datos.compensatoria_max_pct, fuente=datos.fuente,
    )
    db.add(nuevo)
    db.flush()
    servicio_bitacora.registrar(db, actor.id_usuario, EntidadBitacora.TASA_TOPE, nuevo.id_tasa_tope, AccionBitacora.ALTA, detalle)
    respuesta = _respuesta(nuevo)
    db.commit()
    return respuesta


def validar_condicion(db: Session, moneda: Moneda, datos: CondicionCrear, desde: date) -> None:
    db.execute(select(Moneda.id_moneda).where(Moneda.id_moneda == moneda.id_moneda).with_for_update(read=True))
    tope = _tope_en_fecha(db, moneda.id_moneda, desde)
    if tope is None:
        raise HTTPException(
            422,
            f"No hay un tope de interés para {moneda.codigo_iso} vigente el {desde:%d/%m/%Y}. "
            "Pide al administrador del sistema que lo registre.",
        )
    for nombre, tasa, maximo in (
        ("compensatoria", datos.tasa_compensatoria, tope.compensatoria_max_pct),
        ("moratoria", datos.tasa_moratoria, tope.compensatoria_max_pct * PROPORCION_MAXIMA_MORATORIA),
    ):
        tea = tasa_efectiva_anual_pct(tasa.tasa_pct, tasa.tipo, tasa.plazo_dias, tasa.capitalizacion_dias)
        if tea > maximo:
            raise HTTPException(
                422,
                f"La tasa {nombre} equivale a {tea:.9f} % anual y supera el tope de "
                f"{maximo} % anual en {moneda.codigo_iso}. Fuente: {tope.fuente}.",
            )
