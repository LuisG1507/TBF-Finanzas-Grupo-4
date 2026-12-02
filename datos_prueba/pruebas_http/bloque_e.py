"""Verifica topes, aceptación y demo del Bloque E en PostgreSQL temporal."""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import MetaData, create_engine, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from app.core.configuracion import configuracion
from app.db.demo import CLAVE_DEMO, TIENDA_DEMO, operar_demo
from app.db.seeds import cargar_seeds
from app.db.sesion import SesionLocal
from app.models import Bitacora, Compra, Cuota, EstadoCuenta, Pago
from app.models.enumeraciones import EntidadBitacora, ModalidadCompra
from datos_prueba.pruebas_http.flujo_completo import alta_tienda, aplicar_migraciones, inventario, servidor_local
from datos_prueba.verificar_bloque_e import exigible_rosa, redondear, tea_efectiva, tea_nominal

D = Decimal
FECHA_CONTROL = date(2026, 11, 28)


def _migrar_con_datos(temporal):
    aplicar_migraciones(temporal.url, "cce6249bff1e")
    meta = MetaData()
    with temporal.begin() as conexion:
        meta.reflect(bind=conexion)

        def insertar(tabla, **datos):
            instruccion = meta.tables[tabla].insert().values(**datos)
            return conexion.execute(instruccion).inserted_primary_key[0]

        moneda = insertar("moneda", codigo_iso="PEN", nombre="Sol peruano", simbolo="S/")
        rol = insertar("rol", codigo="CLIENTE", nombre="Cliente")
        tienda = insertar("tienda", ruc="20222220001", razon_social="Legado", nombre_comercial="Legado", giro="Bodega", activo=True)
        usuario = insertar("usuario", rol_id=rol, tienda_id=tienda, username="legado", password_hash="fixture sin acceso", activo=True)
        cliente = insertar("cliente", tienda_id=tienda, usuario_id=usuario, tipo_documento="DNI",
                           numero_documento="99000000", nombres="Cliente", apellidos="Legado", activo=True)
        condicion = insertar(
            "condicion_credito", cliente_id=cliente, moneda_id=moneda, tasa_compensatoria=D(500), tipo_tasa_comp="EFECTIVA",
            plazo_tasa_comp_dias=360, tasa_moratoria=D(12), tipo_tasa_mora="NOMINAL", plazo_tasa_mora_dias=360,
            capitaliz_mora_dias=1, limite_credito=D(600), max_meses=3, dia_corte=20, dia_pago=26, vigente_desde=date(2026, 9, 1),
        )
        compra = insertar(
            "compra", cliente_id=cliente, condicion_id=condicion, modalidad="FIN_DE_MES", num_cuotas=1,
            monto_total=D(100), tep_aplicada=D("16.1036909"), fecha_corte_asignada=date(2026, 9, 20),
            fecha_primer_pago=date(2026, 9, 26), dias_gracia=11, capital_capitalizado=D("105.63"), estado="VIGENTE",
        )
        insertar("bitacora", usuario_id=usuario, entidad="COMPRA", entidad_id=compra, accion="ALTA", detalle={"origen": "legado"})
        tablas = [t for t in meta.sorted_tables if t.name != "alembic_version"]
        antes = {t.name: conexion.execute(select(t).order_by(*t.primary_key)).all() for t in tablas}

    aplicar_migraciones(temporal.url, "9bcd129ae37f")
    with temporal.connect() as conexion:
        despues = {t.name: conexion.execute(select(t).order_by(*t.primary_key)).all() for t in tablas}
        assert antes == despues, "La migración debe conservar todos los valores anteriores, no solo los conteos."
        condicion_actual = MetaData()
        condicion_actual.reflect(bind=conexion, only=["condicion_credito"])
        tabla = condicion_actual.tables["condicion_credito"]
        fila = conexion.execute(select(tabla).where(tabla.c.id_condicion == condicion)).one()
        assert (fila.condiciones_aceptadas_en, fila.datos_autorizados_en, fila.version_texto) == (None, None, None)
    print("RESULTADO: migración con datos de cce6249bff1e a 9bcd129ae37f y valores históricos conservados.")


def _tasa(valor, dias=360, capitalizacion=None):
    tasa = {"tipo": "NOMINAL" if capitalizacion else "EFECTIVA", "tasa_pct": valor, "plazo_tasa": dias}
    if capitalizacion:
        tasa["capitalizacion"] = capitalizacion
    return tasa


def _condicion(*, moneda="PEN", comp=None, mora=None, desde="2026-09-01"):
    return {
        "moneda": moneda, "vigente_desde": desde, "limite_credito": "400", "max_meses": 3,
        "dia_corte": 20, "hora_corte": "18:00", "dia_pago": 26,
        "tasa_compensatoria": comp or _tasa("3", 30), "tasa_moratoria": mora or _tasa("12", 360, 1),
    }


def _alta_cliente(api, admin, clave, indice, condicion, estado=201):
    return api.llamar("POST", "/clientes", estado, token=admin, datos={
        "tipo_documento": "DNI", "numero_documento": f"980000{indice:02}", "nombres": f"Prueba {indice}",
        "apellidos": "Bloque E", "password": clave, "condicion": condicion,
    })


def _probar_tasas(api, sistema, admin, clave):
    api.llamar("GET", "/tasas-tope/vigente?moneda=PEN", 401)
    api.llamar("GET", "/tasas-tope", 403, token=admin)
    api.llamar("GET", "/tasas-tope/vigente?moneda=EUR", 404, token=admin)
    topes = api.llamar("GET", "/tasas-tope", token=sistema)
    api.comprobar(len(topes) == 4, "Dos topes en cada una de las dos vigencias oficiales")
    for codigo, tasa in (("PEN", "114.68"), ("USD", "103.14")):
        vigente = api.llamar("GET", f"/tasas-tope/vigente?moneda={codigo}", token=admin)
        api.comprobar(D(vigente["compensatoria_max_pct"]) == D(tasa)
                      and D(vigente["moratoria_max_pct"]) == D(tasa) * 15 / 100, f"Topes oficiales de noviembre en {codigo}")
        api.comprobar((vigente["vigente_desde"], vigente["vigente_hasta"]) == ("2026-11-01", "2027-04-30"),
                      f"Fechas publicadas para {codigo}")

    siguiente = {"moneda": "PEN", "vigente_desde": "2027-01-01", "compensatoria_max_pct": "108.10", "fuente": "Fuente simulada"}
    api.llamar("POST", "/tasas-tope", 403, token=admin, datos=siguiente)
    api.llamar("POST", "/tasas-tope", 422, token=sistema, datos={**siguiente, "vigente_hasta": "2026-12-31"})
    alta = api.llamar("POST", "/tasas-tope", 201, token=sistema, datos=siguiente)
    api.llamar("POST", "/tasas-tope", 409, token=sistema, datos=siguiente)
    topes = api.llamar("GET", "/tasas-tope", token=sistema)
    anterior = next(t for t in topes if t["moneda"] == "PEN" and t["vigente_desde"] == "2026-11-01")
    api.comprobar(anterior["vigente_hasta"] == "2026-12-31", "La nueva tasa cierra la anterior el día anterior")
    with SesionLocal() as db:
        auditoria = db.scalars(select(Bitacora).where(Bitacora.entidad == EntidadBitacora.TASA_TOPE)).all()
        api.comprobar(len(auditoria) == 1 and auditoria[0].entidad_id == alta["id_tasa_tope"]
                      and auditoria[0].detalle["cerrado"]["id_tasa_tope"] == anterior["id_tasa_tope"], "Publicación y cierre quedan auditados")
    api.comprobar(cargar_seeds()["tasas_tope"] == 0 and api.llamar("GET", "/tasas-tope", token=sistema) == topes,
                  "Repetir los seeds conserva los registros manuales y las vigencias")

    cliente = _alta_cliente(api, admin, clave, 1, _condicion())
    tasas = cliente["condicion"]
    api.comprobar(D(tasas["tasa_compensatoria"]["tea_pct"]) == redondear(tea_efectiva("3", 30), "0.0000001")
                  and D(tasas["tasa_moratoria"]["tea_pct"]) == redondear(tea_nominal("12", 360, 1), "0.0000001"),
                  "TEM 3 % y TNA 12 % diaria pasan y devuelven la TEA independiente")
    casos = (
        (_condicion(comp=_tasa("114.13"), mora=_tasa("15", 360, 1)), 201),
        (_condicion(comp=_tasa("114.14")), 422),
        (_condicion(comp=_tasa("500")), 422),
        (_condicion(mora=_tasa("16", 360, 1)), 422),
        (_condicion(moneda="USD", mora=_tasa("14.976")), 201),
        (_condicion(moneda="USD", mora=_tasa("14.9760001")), 422),
        (_condicion(comp=_tasa("10", 30, 1)), 422),
        (_condicion(comp=_tasa("114.68"), desde="2026-11-01"), 201),
        (_condicion(comp=_tasa("114.6800001"), desde="2026-11-01"), 422),
        (_condicion(desde="2026-04-30"), 422),
    )
    for indice, (datos, estado) in enumerate(casos, start=2):
        respuesta = _alta_cliente(api, admin, clave, indice, datos, estado)
        if datos["vigente_desde"] == "2026-04-30":
            api.comprobar("No hay un tope" in respuesta["detail"], "Mensaje claro para una fecha sin tope")
        elif estado == 422:
            api.comprobar(all(x in respuesta["detail"] for x in ("anual", "tope", "BCRPData")), "El rechazo cita la TEA, su tope y la fuente")

    sin_interes = _alta_cliente(api, admin, clave, 12, _condicion(comp=_tasa("0"), mora=_tasa("0")))
    unidad = api.llamar("GET", "/unidades-medida", token=admin)[0]
    producto = api.llamar("POST", "/productos", 201, token=admin, datos={
        "codigo": "TASA0", "nombre": "Caso sin interés", "unidad_id": unidad["id_unidad"],
        "precio_contado": "300", "precio_lista": "300", "permite_fin_de_mes": True, "permite_cuotas": True,
    })
    simulacion = api.llamar("POST", "/compras/simular", token=admin, datos={
        "cliente_id": sin_interes["id_cliente"], "modalidad": "CUOTAS", "num_cuotas": 3,
        "fecha_hora_compra": "2026-09-15T10:00:00", "items": [{"producto_id": producto["id_producto"], "cantidad": 1}],
    })
    api.comprobar(D(simulacion["tcea_pct"]) == 0 and D(simulacion["total_a_pagar"]) == 300,
                  "Una condición con tasa cero permite simular cuotas sin intereses")

    id_cliente = cliente["id_cliente"]
    ruta = f"/clientes/{id_cliente}/condicion"
    api.llamar("PUT", ruta, 422, token=admin, datos=_condicion(comp=_tasa("500")))
    api.comprobar(api.llamar("GET", f"/clientes/{id_cliente}", token=admin)["condicion"] == tasas,
                  "Un PUT rechazado deja intactas las condiciones originales")
    return cliente


def _probar_aceptacion(api, sistema, admin, otro_admin, clave, cliente):
    otro = _alta_cliente(api, admin, clave, 20, _condicion())
    ajeno = _alta_cliente(api, otro_admin, clave, 21, _condicion())
    token = api.iniciar_sesion(cliente["usuario"], clave, "CLIENTE")
    ruta = "/mi-cuenta/condiciones"
    api.llamar("GET", "/tasas-tope/vigente?moneda=PEN", token=token)
    api.llamar("GET", "/tasas-tope", 403, token=token)
    api.llamar("GET", ruta, 401)
    api.llamar("GET", ruta, 403, token=sistema)
    api.llamar("GET", ruta, 403, token=admin)
    condicion = api.llamar("GET", ruta, token=token)
    api.comprobar(condicion == cliente["condicion"] and condicion["condiciones_aceptadas_en"] is None, "El titular consulta su condición pendiente")
    aceptacion = {"id_condicion": condicion["id_condicion"], "acepta_condiciones": True, "autoriza_datos": True}
    ruta += "/aceptar"
    api.llamar("POST", ruta, 403, token=admin, datos=aceptacion)
    for ajeno_al_titular in (otro, ajeno):
        api.llamar("POST", ruta, 404, token=token, datos={**aceptacion, "id_condicion": ajeno_al_titular["condicion"]["id_condicion"]})
    for campo in ("acepta_condiciones", "autoriza_datos"):
        api.llamar("POST", ruta, 422, token=token, datos={k: v for k, v in aceptacion.items() if k != campo})
        api.llamar("POST", ruta, 422, token=token, datos={**aceptacion, campo: False})
    api.llamar("POST", ruta, 422, token=token, datos={**aceptacion, "autoriza_datos": 1})
    respuesta = api.llamar("POST", ruta, token=token, datos=aceptacion)
    fecha = respuesta["condiciones_aceptadas_en"]
    api.comprobar(bool(fecha) and respuesta["datos_autorizados_en"] == fecha
                  and respuesta["version_texto"] == "2026-12-v2", "Consentimientos con fecha y versión")
    api.comprobar(api.llamar("POST", ruta, token=token, datos=aceptacion) == respuesta, "Repetir conserva el consentimiento original")
    id_cliente = cliente["id_cliente"]
    api.comprobar(api.llamar("GET", f"/clientes/{id_cliente}", token=admin)["condicion"] == respuesta,
                  "El administrador ve la aceptación en su tienda")
    api.llamar("GET", f"/clientes/{id_cliente}", 404, token=otro_admin)
    api.llamar("PUT", f"/clientes/{id_cliente}/condicion", token=admin, datos={**_condicion(), "limite_credito": "390"})
    nueva = api.llamar("GET", "/mi-cuenta/condiciones", token=token)
    api.comprobar(nueva["id_condicion"] != condicion["id_condicion"]
                  and all(nueva[k] is None for k in ("condiciones_aceptadas_en", "datos_autorizados_en", "version_texto")),
                  "Una condición nueva está pendiente aunque la anterior fuese aceptada")
    api.llamar("POST", ruta, 409, token=token, datos=aceptacion)
    with SesionLocal() as db:
        entradas = db.scalars(select(Bitacora).where(Bitacora.entidad == EntidadBitacora.CLIENTE,
            Bitacora.entidad_id == id_cliente, Bitacora.detalle["operacion"].as_string() == "aceptacion_condiciones")).all()
        api.comprobar(len(entradas) == 1 and entradas[0].detalle["id_condicion"] == condicion["id_condicion"],
                      "Solo la primera aceptación genera bitácora")


def _probar_demo(api, sistema, clave, temporal):
    alta_tienda(api, sistema, "20880000101", TIENDA_DEMO, "demo.negocio.e", clave)
    antes = inventario(temporal)
    api.comprobar("9 clientes" in operar_demo(motor_db=temporal), "Carga inicial de la demo")
    admin = api.iniciar_sesion("demo.negocio.e", clave, "ADMIN_NEG")
    clientes = {c["usuario"]: c for c in api.llamar("GET", "/clientes", token=admin)}
    esperado = {
        "ana": 400, "jorge": 300, "rosa": 250, "mario": 350, "lucia": 250,
        "ines": 200, "diego": 550, "pilar": 250, "elena": 250,
    }
    por_id = {}
    for alias, limite in esperado.items():
        cliente = clientes[f"demo.{alias}"]
        condicion = cliente["condicion"]
        por_id[cliente["id_cliente"]] = D(limite)
        api.comprobar(D(condicion["limite_credito"]) == limite
                      and condicion["moneda"]["codigo_iso"] == ("USD" if alias == "elena" else "PEN"), f"Límite de {alias}")
        api.comprobar(bool(condicion["condiciones_aceptadas_en"]) == (alias != "diego"), f"Aceptación inicial de {alias}")

    acumulado = defaultdict(Decimal)
    with SesionLocal() as db:
        compras = db.scalars(select(Compra).where(Compra.cliente_id.in_(por_id)).order_by(Compra.fecha_hora_compra, Compra.id_compra)).all()
        for compra in compras:
            # Sin restar pagos, el saldo es una cota superior para cada punto de la historia.
            acumulado[compra.cliente_id] += compra.capital_capitalizado
            api.comprobar(acumulado[compra.cliente_id] <= por_id[compra.cliente_id], f"Compra {compra.id_compra} dentro del límite")
        vencidos = db.scalars(select(EstadoCuenta).where(EstadoCuenta.cliente_id.in_(por_id), EstadoCuenta.fecha_pago <= FECHA_CONTROL)).all()
        cobros = {p.estado_cuenta_id: p for p in db.scalars(select(Pago).where(Pago.cliente_id.in_(por_id)))}
        puntuales = sum(e.id_estado_cuenta in cobros and cobros[e.id_estado_cuenta].fecha_hora_pago.date() == e.fecha_pago for e in vencidos)
        api.comprobar(puntuales > len(vencidos) // 2, f"Pagados a tiempo: {puntuales} de {len(vencidos)} estados")
        cuotas_futuras = db.execute(select(Cuota.fecha_vencimiento, Compra.cliente_id).join(Compra).where(
            Compra.cliente_id.in_(por_id), Cuota.fecha_vencimiento > FECHA_CONTROL,
        )).all()
        fin_de_mes_futuras = [
            (c.fecha_primer_pago, c.cliente_id) for c in compras
            if c.modalidad == ModalidadCompra.FIN_DE_MES and c.fecha_primer_pago > FECHA_CONTROL
        ]
        vencimientos = sorted((*cuotas_futuras, *fin_de_mes_futuras))
    tablero = api.llamar("GET", "/dashboard", token=admin)
    en_mora = [p for p in tablero["posiciones"] if p["situacion"] == "EN_MORA"]
    rosa_id = clientes["demo.rosa"]["id_cliente"]
    api.comprobar(len(en_mora) <= 2 and {p["cliente_id"] for p in en_mora} == {rosa_id}, "Solo Rosa está en mora al 28 de noviembre")
    api.comprobar(any(D(s["cobrado"]) > 0 for s in tablero["cobranza_semanal"]), "El tablero muestra cobranza efectiva")
    rosa = api.llamar("GET", f"/estados-cuenta?cliente_id={rosa_id}&anio=2026&mes=9", token=admin)[0]
    ruta = f"/pagos/estados-cuenta/{rosa['id_estado_cuenta']}/exigible?fecha_pago={FECHA_CONTROL.isoformat()}"
    exigible = api.llamar("GET", ruta, token=admin)
    desglose = (exigible["dias_mora"], *(D(exigible[k]) for k in (
        "capital", "interes_comp", "interes_comp_atraso", "interes_mora", "total_exigible",
    )))
    api.comprobar(desglose == exigible_rosa(), "Rosa tiene 62 días de mora y S/ 109.36 según cálculo independiente")
    jorge = clientes["demo.jorge"]["id_cliente"]
    estado_jorge = api.llamar("GET", f"/estados-cuenta?cliente_id={jorge}&anio=2026&mes=9", token=admin)[0]
    api.comprobar(estado_jorge["estado"] == "PAGADO" and D(estado_jorge["total_interes_mora"]) > 0, "Se conserva el pago tardío de Jorge")
    diego = api.iniciar_sesion("demo.diego", CLAVE_DEMO, "CLIENTE")
    posicion = api.llamar("GET", "/mi-cuenta/resumen", token=diego)
    api.comprobar(D(posicion["credito_disponible"]) >= 300 and posicion["posicion"]["situacion"] != "EN_MORA", "Diego está al día y puede usar S/ 300")
    api.comprobar(bool(vencimientos) and vencimientos[0][0] == date(2026, 12, 26), "Ningún pago vence antes de la exposición")
    guardado = inventario(temporal)
    api.comprobar("ya están cargados" in operar_demo(motor_db=temporal) and inventario(temporal) == guardado,
                  "La segunda carga no agrega ni modifica datos")
    api.comprobar("retirados" in operar_demo(limpiar=True, motor_db=temporal) and inventario(temporal) == antes,
                  "La limpieza retira solo los datos de la demo")
    print(f"RESULTADO: demo con {len(vencidos)} estados vencidos al 28/11, {puntuales} pagados a tiempo, "
          f"{len(en_mora)} cliente en mora y próximo vencimiento el {vencimientos[0][0]}.")


def main():
    esquema = "bizon_bloque_e_" + uuid4().hex
    url = make_url(configuracion.url_base_datos)
    compartido = create_engine(url)
    temporal = create_engine(url.update_query_dict({"options": f"-csearch_path={esquema}"}))
    antes = inventario(compartido)
    enlace_previo = SesionLocal.kw["bind"]
    admin_previo = (configuracion.admin_sistema_usuario, configuracion.admin_sistema_password)
    with compartido.begin() as conexion:
        conexion.execute(CreateSchema(esquema))
    try:
        _migrar_con_datos(temporal)
        aplicar_migraciones(temporal.url)
        SesionLocal.configure(bind=temporal)
        clave = uuid4().hex
        configuracion.admin_sistema_usuario = "bloque.e.sistema"
        configuracion.admin_sistema_password = clave
        assert cargar_seeds()["tasas_tope"] == 4
        with (
            patch("app.services.servicio_tasas_tope.hoy_lima", return_value=FECHA_CONTROL),
            patch("app.services.servicio_resumen.hoy_lima", return_value=FECHA_CONTROL),
            servidor_local() as api,
        ):
            sistema = api.iniciar_sesion("bloque.e.sistema", clave, "ADMIN_SIS")
            alta_tienda(api, sistema, "20880000102", "Tienda E", "bloque.e.negocio", clave)
            alta_tienda(api, sistema, "20880000103", "Otra tienda E", "bloque.e.otro", clave)
            admin = api.iniciar_sesion("bloque.e.negocio", clave, "ADMIN_NEG")
            otro = api.iniciar_sesion("bloque.e.otro", clave, "ADMIN_NEG")
            cliente = _probar_tasas(api, sistema, admin, clave)
            _probar_aceptacion(api, sistema, admin, otro, clave, cliente)
            _probar_demo(api, sistema, clave, temporal)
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
    print(f"RESULTADO: {api.comprobaciones} comprobaciones HTTP y de datos del Bloque E.")


if __name__ == "__main__":
    main()
