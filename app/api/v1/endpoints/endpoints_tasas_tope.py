from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.dependencias import requiere_rol, usuario_actual
from app.db.sesion import obtener_sesion
from app.models.enumeraciones import RolCodigo
from app.schemas.schemas_auth import UsuarioActual
from app.schemas.schemas_tasas_tope import TasaTopeCrear, TasaTopeRespuesta
from app.services import servicio_tasas_tope

router = APIRouter(prefix="/tasas-tope", tags=["Topes de interés"])
admin_sistema = requiere_rol(RolCodigo.ADMIN_SIS)


@router.get("/vigente", response_model=TasaTopeRespuesta, summary="Topes de interés vigentes para una moneda")
def obtener_vigente(
    moneda: str = Query(pattern=r"^[A-Z]{3}$", examples=["PEN"]),
    _: UsuarioActual = Depends(usuario_actual),
    db: Session = Depends(obtener_sesion),
):
    return servicio_tasas_tope.vigente(db, moneda)


@router.get("", response_model=list[TasaTopeRespuesta], summary="Historial de topes de interés")
def listar(_: UsuarioActual = Depends(admin_sistema), db: Session = Depends(obtener_sesion)):
    return servicio_tasas_tope.listar(db)


@router.post("", response_model=TasaTopeRespuesta, status_code=status.HTTP_201_CREATED, summary="Registra un nuevo tope de interés")
def registrar(datos: TasaTopeCrear, usuario: UsuarioActual = Depends(admin_sistema), db: Session = Depends(obtener_sesion)):
    return servicio_tasas_tope.registrar(db, datos, usuario)
