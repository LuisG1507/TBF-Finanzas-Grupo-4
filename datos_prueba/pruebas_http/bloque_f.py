"""Prueba por HTTP los períodos de gracia y migra un esquema E con compras y pagos."""
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import MetaData, create_engine, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from app.core.configuracion import configuracion
from app.core.tiempo import ZONA_LIMA
from app.db.sesion import SesionLocal
from app.db.seeds import cargar_seeds
from app.models import Bitacora
from app.models.enumeraciones import AccionBitacora, EntidadBitacora
from datos_prueba.pruebas_http.flujo_completo import alta_tienda, aplicar_migraciones, inventario, servidor_local
from datos_prueba.verificar_bloque_f import CASOS, centimos

D = Decimal


def _alta_cliente(api, admin, clave, documento, *, limite="800", efectiva="3", max_meses=6):
    return api.llamar("POST", "/clientes", 201, token=admin, datos={
        "tipo_documento": "DNI", "numero_documento": documento, "nombres": "Cliente", "apellidos": "Gracia",
        "password": clave, "condicion": {
            "moneda": "PEN", "limite_credito": limite, "max_meses": max_meses, "dia_corte": 20, "hora_corte": "18:00", "dia_pago": 26,
            "vigente_desde": "2026-08-01", "tasa_compensatoria": {"tipo": "EFECTIVA", "tasa_pct": efectiva, "plazo_tasa": 30},
            "tasa_moratoria": {"tipo": "NOMINAL", "tasa_pct": "12", "plazo_tasa": 360, "capitalizacion": 1},
        },
    })


def _datos_de_compra(cliente, producto, **cambios):
    return {
        "cliente_id": cliente["id_cliente"], "modalidad": "CUOTAS", "num_cuotas": 3, "fecha_hora_compra": "2026-08-15T10:00:00",
        "items": [{"producto_id": producto["id_producto"], "cantidad": 1}], **cambios,
    }


def _migrar_compras_existentes(temporal, api, admin, clave):
    cliente = _alta_cliente(api, admin, clave, "98000101")
    usuario = api.llamar("GET", "/auth/yo", token=admin)["id_usuario"]
    meta = MetaData()
    with temporal.begin() as conexion:
        meta.reflect(bind=conexion)

        def insertar(tabla, **datos):
            return conexion.execute(meta.tables[tabla].insert().values(**datos)).inserted_primary_key[0]

        tabla_condicion = meta.tables["condicion_credito"]
        id_condicion = cliente["condicion"]["id_condicion"]
        momento = datetime(2026, 11, 28, 10, tzinfo=ZONA_LIMA)
        conexion.execute(tabla_condicion.update().where(tabla_condicion.c.id_condicion == id_condicion).values(
            condiciones_aceptadas_en=momento, datos_autorizados_en=momento, version_texto="2026-11-v1",
        ))
        id_cliente = cliente["id_cliente"]
        compra = insertar(
            "compra", cliente_id=id_cliente, condicion_id=id_condicion, modalidad="CUOTAS", num_cuotas=3,
            fecha_hora_compra=datetime(2026, 8, 15, 10, tzinfo=ZONA_LIMA), monto_total=D(300), tep_aplicada=D(3),
            fecha_corte_asignada=date(2026, 8, 20), fecha_primer_pago=date(2026, 9, 26), dias_gracia=11,
            capital_capitalizado=D("303.27"), estado="VIGENTE",
        )
        cuotas = []
        for numero, fila in enumerate((
            ("303.27", "9.10", "98.11", "107.21", "205.16"),
            ("205.16", "6.15", "101.06", "107.21", "104.10"),
            ("104.10", "3.12", "104.10", "107.22", "0.00"),
        ), 1):
            inicial, interes, amortizacion, monto, final = map(D, fila)
            cuotas.append(insertar(
                "cuota", compra_id=compra, numero_cuota=numero, fecha_vencimiento=date(2026, 8 + numero, 26),
                saldo_inicial=inicial, interes=interes, amortizacion=amortizacion, monto_cuota=monto,
                saldo_final=final, estado="PAGADA" if numero == 1 else "PENDIENTE",
            ))
        estado = insertar(
            "estado_cuenta", cliente_id=id_cliente, anio=2026, mes=9, fecha_corte=date(2026, 9, 20), fecha_pago=date(2026, 9, 26),
            total_capital=D("98.11"), total_interes_comp=D("9.10"), total_interes_mora=D(0), total_pagar=D("107.21"), estado="PAGADO",
        )
        insertar("estado_cuenta_detalle", estado_cuenta_id=estado, cuota_id=cuotas[0], compra_id=compra,
                 tipo_item="CUOTA", monto=D("107.21"), orden=1)
        insertar("pago", cliente_id=id_cliente, usuario_id=usuario, estado_cuenta_id=estado,
                 fecha_hora_pago=datetime(2026, 9, 26, 12, tzinfo=ZONA_LIMA), monto_pagado=D("107.21"), monto_mora_aplicado=D(0),
                 monto_interes_comp_aplicado=D("9.10"), monto_capital_aplicado=D("98.11"), estado="REGISTRADO")
        tablas = [t for t in meta.sorted_tables if t.name != "alembic_version"]
        antes = {t.name: conexion.execute(select(t).order_by(*t.primary_key)).all() for t in tablas}

    aplicar_migraciones(temporal.url)
    with temporal.connect() as conexion:
        despues = {t.name: conexion.execute(select(t).order_by(*t.primary_key)).all() for t in tablas}
        assert antes == despues, "El upgrade debe conservar cada valor previo de compras, cuotas, estados y pagos."
    ver = api.llamar("GET", f"/compras/{compra}", token=admin)
    api.comprobar(ver["gracia_total"] == ver["gracia_parcial"] == 0 and [q["tipo_gracia"] for q in ver["cronograma"]] == ["S"] * 3,
                  "Los registros anteriores se leen como sin gracia mensual")
    api.comprobar(ver["tcea_pct"] == "42.5650862" and ver["cronograma"][0]["estado"] == "PAGADA", "TCEA y pago anteriores intactos")
    titular = api.iniciar_sesion(cliente["usuario"], clave, "CLIENTE")
    vieja = api.llamar("POST", "/mi-cuenta/condiciones/aceptar", token=titular, datos={
        "id_condicion": id_condicion, "acepta_condiciones": True, "autoriza_datos": True,
    })
    api.comprobar(vieja["version_texto"] == "2026-11-v1" and vieja["condiciones_aceptadas_en"].startswith("2026-11-28"),
                  "Una aceptación anterior conserva su versión y fecha")
    print("RESULTADO: migración de 9bcd129ae37f a d4f86495aec1 con compra, cuotas, pago y aceptación existentes.")


def _comparar_escenarios(api, admin, base):
    for dias, total, parcial, cuotas, tcea in CASOS:
        plan = api.llamar("POST", "/finanzas/frances", datos={
            "capital": "300", "tipo_tasa": "EFECTIVA", "tasa_pct": "3", "plazo_tasa": 30, "periodo_pago": 30,
            "num_cuotas": 3, "dias_gracia": dias, "gracia_total": total, "gracia_parcial": parcial,
        })
        tipos = ["T"] * total + ["P"] * parcial + ["S"] * (3 - total - parcial)
        api.comprobar([f["tipo_gracia"] for f in plan["cronograma"]] == tipos, "Orden total, parcial, sin gracia")
        api.comprobar([D(f["cuota"]) for f in plan["cronograma"]] == list(map(D, cuotas)), "Cuotas de control del calculador")
        api.comprobar(D(plan["total_a_pagar"]) == sum(map(D, cuotas)), "El total es la suma de los pagos")
        if dias == 11:
            compra = api.llamar("POST", "/compras/simular", token=admin, datos={**base, "gracia_total": total, "gracia_parcial": parcial})
            api.comprobar([D(q["monto_cuota"]) for q in compra["cronograma"]] == list(map(D, cuotas))
                          and compra["tcea_pct"] == tcea and compra["dias_gracia"] == dias, "Simulación de compra, fechas y TCEA")
            api.comprobar((compra["gracia_total"], compra["gracia_parcial"]) == (total, parcial), "Meses de gracia en el contrato de compra")
    for invalido in (
        {"gracia_total": 2, "gracia_parcial": 1}, {"gracia_total": -1}, {"gracia_parcial": -1},
        {"modalidad": "FIN_DE_MES", "num_cuotas": None, "gracia_total": 1},
        {"modalidad": "FIN_DE_MES", "num_cuotas": None, "gracia_parcial": 1}, {"gracia_parcial": 1.5}, {"gracia_total": True},
    ):
        for ruta in ("/compras/simular", "/compras"):
            api.llamar("POST", ruta, 422, token=admin, datos={**base, **invalido})


def _emitir_del_cliente(api, admin, cliente, mes):
    estados = api.llamar("POST", "/estados-cuenta/generar", token=admin, datos={"anio": 2026, "mes": mes})
    return [e for e in estados if e["cliente_id"] == cliente["id_cliente"]]


def _capital(api, admin, cliente):
    respuesta = api.llamar("GET", f"/clientes/{cliente['id_cliente']}/credito-disponible", token=admin)
    return D(respuesta["capital_pendiente"]), D(respuesta["credito_disponible"])


def _registrar_pago(api, admin, estado, fecha, **importes):
    ruta = f"/pagos/estados-cuenta/{estado['id_estado_cuenta']}"
    exigible = api.llamar("GET", f"{ruta}/exigible?fecha_pago={fecha}", token=admin)
    for campo, esperado in importes.items():
        api.comprobar(D(exigible[campo]) == D(esperado), f"Importe exigible de {campo}")
    return api.llamar("POST", ruta, 201, token=admin, datos={"monto_pagado": exigible["total_exigible"], "fecha_pago": fecha})


def _probar_cobro(api, admin, clave, cliente, producto):
    base = _datos_de_compra(cliente, producto)
    compra = api.llamar("POST", "/compras", 201, token=admin, datos={**base, "gracia_total": 1, "gracia_parcial": 1})
    ruta = f"/compras/{compra['id_compra']}"
    cronograma = compra["cronograma"]
    api.comprobar([q["tipo_gracia"] for q in cronograma] == ["T", "P", "S"] and compra["tcea_pct"] == "42.5771857",
                  "Persisten los tipos de gracia y la TCEA de los flujos reales")
    api.comprobar(compra["fecha_primer_pago"] == "2026-10-26" and D(compra["cuota"]) == D("321.74"),
                  "El primer pago es el parcial y la cuota francesa es la siguiente")
    api.comprobar(D(cronograma[0]["saldo_final"]) == D("312.37") and D(cronograma[0]["monto_cuota"]) == 0
                  and D(cronograma[1]["saldo_final"]) == D("312.37"), "Total capitaliza y parcial conserva el saldo")
    api.comprobar(_capital(api, admin, cliente) == (D("312.37"), D("0")), "La compra cabe por S/ 300, el saldo refleja la capitalización comprometida")
    api.llamar("POST", "/compras", 409, token=admin, datos=base)

    fuera = _alta_cliente(api, admin, clave, "98000103")
    ajeno = api.iniciar_sesion(fuera["usuario"], clave, "CLIENTE")
    api.aceptar_credito(ajeno)
    anulable = api.llamar("POST", "/compras", 201, token=admin, datos=_datos_de_compra(fuera, producto, gracia_total=1))
    api.comprobar(not _emitir_del_cliente(api, admin, cliente, 9), "Setiembre no emite un estado para el período T")
    api.comprobar(not _emitir_del_cliente(api, admin, fuera, 9), "Tampoco emite para otra compra con gracia total")
    anulada = api.llamar("POST", f"/compras/{anulable['id_compra']}/anular", token=admin, datos={"motivo": "Prueba de anulación"})
    api.comprobar(anulada["estado"] == "ANULADA" and _capital(api, admin, fuera) == (D(0), D(800)), "Anular devuelve el crédito programado")

    titular = api.iniciar_sesion(cliente["usuario"], clave, "CLIENTE")
    with patch("app.services.servicio_resumen.hoy_lima", return_value=date(2026, 9, 27)):
        mi_cuenta = api.llamar("GET", "/mi-cuenta/resumen", token=titular)
        posicion = mi_cuenta["posicion"]
        api.comprobar(posicion["dias_atraso"] == 0 and D(posicion["mora_acumulada"]) == 0
                      and posicion["proximo_vencimiento"] == "2026-10-26", "La gracia total no vence ni aparece como próximo pago o mora")
        tablero = api.llamar("GET", "/dashboard", token=admin)
        api.comprobar(not tablero["cuotas_del_mes"], "La gracia total no cuenta en las cuotas del mes del tablero")
    api.comprobar(all(c["id_compra"] != compra["id_compra"] for c in api.llamar("GET", "/mi-cuenta/compras", token=ajeno)), "Aislamiento del cronograma del titular")
    parcial, = _emitir_del_cliente(api, admin, cliente, 10)
    api.comprobar(D(parcial["total_capital"]) == 0 and D(parcial["total_interes_comp"]) == D("9.37"), "El estado parcial cobra solo interés")
    detalle = api.llamar("GET", f"/estados-cuenta/{parcial['id_estado_cuenta']}", token=admin)
    api.comprobar([i["numero_cuota"] for i in detalle["detalles"]] == [2], "Solo la segunda cuota aparece en el estado")
    api.llamar("POST", ruta + "/anular", 409, token=admin, datos={"motivo": "Ya hay estado emitido"})

    base_mora = D("9.37")
    mora = centimos(base_mora * ((1 + D("0.12") / 360) ** 6 - 1))
    extra = centimos(base_mora * (D("1.03") ** (D(6) / 30) - 1))
    pago = _registrar_pago(api, admin, parcial, "2026-11-02", dias_mora=6, capital=0,
                           interes_mora=mora, interes_comp_atraso=extra, total_exigible=base_mora + mora + extra)
    api.comprobar(D(pago["aplicado_mora"]) == mora and D(pago["aplicado_capital"]) == 0
                  and D(pago["aplicado_interes_comp"]) == base_mora + extra, "Prelación de una cuota parcial en mora")
    api.comprobar(_capital(api, admin, cliente)[0] == D("312.37"), "Pagar solo interés conserva el capital")

    ultima, = _emitir_del_cliente(api, admin, cliente, 11)
    _registrar_pago(api, admin, ultima, "2026-11-26", capital="312.37", interes_mora=0, total_exigible="321.74")
    final = api.llamar("GET", ruta, token=admin)
    api.comprobar(final["estado"] == "CANCELADA" and [q["estado"] for q in final["cronograma"]] == ["PENDIENTE", "PAGADA", "PAGADA"],
                  "La fila T nunca queda como pagada ni impide cerrar la compra")
    propias = api.llamar("GET", "/mi-cuenta/compras", token=titular)
    api.comprobar(propias[0] == final, "El titular ve el mismo cronograma y tipos, con compra cerrada")
    api.comprobar(_capital(api, admin, cliente) == (D(0), D(300)), "El saldo y el disponible se restituyen")
    api.llamar("POST", f"/clientes/{cliente['id_cliente']}/baja", token=admin)
    with SesionLocal() as db:
        entradas = db.scalars(select(Bitacora).where(Bitacora.entidad == EntidadBitacora.COMPRA, Bitacora.entidad_id == compra["id_compra"])).all()
        api.comprobar(len(entradas) == 1 and entradas[0].accion == AccionBitacora.ALTA and entradas[0].detalle["gracia_total"] == 1
                      and entradas[0].detalle["gracia_parcial"] == 1, "La compra registra ambas gracias en la bitácora")


def _probar_parcial_sin_interes(api, admin, clave, producto):
    cliente = _alta_cliente(api, admin, clave, "98000104", efectiva="0")
    api.aceptar_credito(api.iniciar_sesion(cliente["usuario"], clave, "CLIENTE"))
    compra = api.llamar("POST", "/compras", 201, token=admin, datos=_datos_de_compra(cliente, producto, num_cuotas=2, gracia_parcial=1))
    api.comprobar(compra["fecha_primer_pago"] == "2026-10-26" and compra["tcea_pct"] == "0.0000000", "P sin interés tiene flujo de cero")
    api.comprobar(not _emitir_del_cliente(api, admin, cliente, 9), "La gracia parcial de cero tampoco genera cobro")
    estado, = _emitir_del_cliente(api, admin, cliente, 10)
    _registrar_pago(api, admin, estado, "2026-10-26", total_exigible=300)
    guardada = api.llamar("GET", f"/compras/{compra['id_compra']}", token=admin)
    api.comprobar(guardada["estado"] == "CANCELADA", "Una P de cero no deja una compra sin poder cerrar")


def _probar_capitalizacion_fuera_de_rango(api, admin, clave, unidad_id):
    cliente = _alta_cliente(api, admin, clave, "98000105", limite="1000000000", max_meses=120)
    producto = api.llamar("POST", "/productos", 201, token=admin, datos={
        "codigo": "GRACIA120", "nombre": "Caso límite de almacenamiento", "unidad_id": unidad_id,
        "precio_contado": "1000000000", "precio_lista": "1000000000", "permite_cuotas": True,
    })
    datos = _datos_de_compra(cliente, producto, num_cuotas=120, gracia_total=119)
    for ruta in ("/compras/simular", "/compras"):
        respuesta = api.llamar("POST", ruta, 422, token=admin, datos=datos)
        api.comprobar("tamaño máximo" in respuesta["detail"], "La capitalización que no cabe en PostgreSQL se rechaza al validar")


def main():
    esquema = "bizon_bloque_f_" + uuid4().hex
    url = make_url(configuracion.url_base_datos)
    compartido = create_engine(url)
    temporal = create_engine(url.update_query_dict({"options": f"-csearch_path={esquema}"}))
    antes = inventario(compartido)
    enlace_previo = SesionLocal.kw["bind"]
    admin_previo = (configuracion.admin_sistema_usuario, configuracion.admin_sistema_password)
    with compartido.begin() as conexion:
        conexion.execute(CreateSchema(esquema))
    try:
        aplicar_migraciones(temporal.url, "9bcd129ae37f")
        SesionLocal.configure(bind=temporal)
        clave = uuid4().hex
        configuracion.admin_sistema_usuario = "bloque.f.sistema"
        configuracion.admin_sistema_password = clave
        cargar_seeds()
        with servidor_local() as api:
            sistema = api.iniciar_sesion("bloque.f.sistema", clave, "ADMIN_SIS")
            alta_tienda(api, sistema, "20880000108", "Tienda preexistente F", "bloque.f.legado", clave)
            legado = api.iniciar_sesion("bloque.f.legado", clave, "ADMIN_NEG")
            _migrar_compras_existentes(temporal, api, legado, clave)
            alta_tienda(api, sistema, "20880000109", "Tienda F", "bloque.f.negocio", clave)
            admin = api.iniciar_sesion("bloque.f.negocio", clave, "ADMIN_NEG")
            cliente = _alta_cliente(api, admin, clave, "98000102", limite="300")
            api.aceptar_credito(api.iniciar_sesion(cliente["usuario"], clave, "CLIENTE"))
            unidad = api.llamar("GET", "/unidades-medida", token=admin)[0]
            producto = api.llamar("POST", "/productos", 201, token=admin, datos={
                "codigo": "GRACIA300", "nombre": "Caso con gracia", "unidad_id": unidad["id_unidad"],
                "precio_contado": "300", "precio_lista": "300", "permite_fin_de_mes": True, "permite_cuotas": True,
            })
            _comparar_escenarios(api, admin, _datos_de_compra(cliente, producto))
            _probar_cobro(api, admin, clave, cliente, producto)
            _probar_parcial_sin_interes(api, admin, clave, producto)
            _probar_capitalizacion_fuera_de_rango(api, admin, clave, unidad["id_unidad"])
    finally:
        SesionLocal.configure(bind=enlace_previo)
        configuracion.admin_sistema_usuario, configuracion.admin_sistema_password = admin_previo
        temporal.dispose()
        try:
            with compartido.begin() as conexion:
                conexion.execute(DropSchema(esquema, cascade=True))
            assert not inspect(compartido).has_schema(esquema) and inventario(compartido) == antes
        finally:
            compartido.dispose()
    print(f"RESULTADO: {api.comprobaciones} comprobaciones HTTP y de datos del Bloque F.")


if __name__ == "__main__":
    main()
