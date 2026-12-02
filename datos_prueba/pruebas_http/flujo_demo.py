"""Flujo de demostración: de la condición de crédito al pago con mora.

La tasa compensatoria es una efectiva bimestral (TEB) de 1.6 % y la moratoria una TNA de 10 % con
capitalización diaria. Cada cifra que devuelve la API se compara con la fórmula del curso calculada
aquí mismo, por separado del motor del sistema.

Desde la raíz del repositorio: python -m datos_prueba.pruebas_http.flujo_demo
Usa un esquema PostgreSQL temporal que se borra al terminar.
"""
from decimal import ROUND_HALF_UP, Decimal, localcontext
from uuid import uuid4

from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from app.core.configuracion import configuracion
from app.db.seeds import cargar_seeds
from app.db.sesion import SesionLocal
from datos_prueba.pruebas_http.flujo_completo import (
    alta_tienda, aplicar_migraciones, inventario, servidor_local,
)

D = Decimal
CENTIMO = D("0.01")
TEB = D("0.016")            # compensatoria: TEB 1.6 %
TNA_MORA = D("0.10")        # moratoria: TNA 10 % con capitalización diaria
CAPITAL = D("1000.00")


def centimos(valor):
    return valor.quantize(CENTIMO, rounding=ROUND_HALF_UP)


def dias_360(desde, hasta):
    """30/360 europeo, como el curso: el día 31 cuenta como 30."""
    from datetime import date
    a, b = date.fromisoformat(desde), date.fromisoformat(hasta)
    return (b.year - a.year) * 360 + (b.month - a.month) * 30 + (min(b.day, 30) - min(a.day, 30))


def tea_de_la_teb():
    """TEA = (1 + TEB)^(360/60) - 1, en porcentaje."""
    with localcontext() as ctx:
        ctx.prec = 40
        return ((1 + TEB) ** 6 - 1) * 100


def esperado_compra():
    """Fórmulas del curso, sin pasar por el motor: TEP, C', cuota y cronograma redondeado a céntimos."""
    with localcontext() as ctx:
        ctx.prec = 40
        tep = (1 + TEB) ** (D(30) / D(60)) - 1                       # TEM equivalente a la TEB
        capital_gracia = CAPITAL * (1 + tep) ** (D(11) / D(30))       # 11 días de gracia del ciclo
        c = centimos(capital_gracia)
        factor = (1 + tep) ** 3
        cuota = centimos(c * tep * factor / (factor - 1))
        filas, saldo = [], c
        for numero in range(1, 4):
            interes = centimos(saldo * tep)
            amortizacion = saldo if numero == 3 else cuota - interes
            filas.append({"interes": interes, "amortizacion": amortizacion, "cuota": interes + amortizacion,
                          "saldo_final": saldo - amortizacion})
            saldo -= amortizacion
        return {"tep_pct": tep * 100, "capital_capitalizado": c, "cuota": cuota, "filas": filas}


def esperado_atraso(monto, dias):
    """Mora y compensatorio por los días de atraso, sobre el monto vencido."""
    with localcontext() as ctx:
        ctx.prec = 40
        mora = centimos(monto * ((1 + TNA_MORA / 360) ** dias - 1))
        compensatorio = centimos(monto * ((1 + TEB) ** (D(dias) / D(60)) - 1))
        return mora, compensatorio


class Guion:
    """Va anotando cada paso con el valor del sistema y el de la fórmula, para leerlo en la exposición."""

    def __init__(self, api):
        self.api = api
        self.filas = []

    def igual(self, paso, sistema, formula, tol=D("0")):
        sistema, formula = D(str(sistema)), D(str(formula))
        if formula.as_tuple().exponent < -7:
            formula = formula.quantize(D("0.0000001"), rounding=ROUND_HALF_UP)
        ok = abs(sistema - formula) <= tol
        self.filas.append((paso, sistema, formula, ok))
        self.api.comprobar(ok, f"{paso}: sistema {sistema} y fórmula {formula}")

    def imprimir(self):
        ancho = max(len(paso) for paso, *_ in self.filas)
        print(f"\n{'Paso':<{ancho}}  {'Sistema':>14}  {'Fórmula':>14}")
        for paso, sistema, formula, ok in self.filas:
            print(f"{paso:<{ancho}}  {sistema:>14}  {formula:>14}  {'OK' if ok else 'DIFERENTE'}")


def probar(api, clave):
    g = Guion(api)
    sistema = api.iniciar_sesion(configuracion.admin_sistema_usuario, clave, "ADMIN_SIS")
    alta_tienda(api, sistema, "20600000001", "Bodega Santa Rosa", "demo.bodega", clave)
    admin = api.iniciar_sesion("demo.bodega", clave, "ADMIN_NEG")

    unidad = next(u for u in api.llamar("GET", "/unidades-medida", token=admin) if u["codigo"] == "UND")
    marca = api.llamar("POST", "/marcas", 201, token=admin, datos={"nombre": "Frío Hogar"})
    proveedor = api.llamar("POST", "/proveedores", 201, token=admin, datos={"razon_social": "Distribuidora Santa Rosa"})
    producto = api.llamar("POST", "/productos", 201, token=admin, datos={
        "codigo": "DEM-01", "nombre": "Congeladora pequeña", "unidad_id": unidad["id_unidad"],
        "marca_id": marca["id_marca"], "proveedor_id": proveedor["id_proveedor"],
        "precio_contado": "950.00", "precio_lista": "1000.00", "permite_cuotas": True, "permite_fin_de_mes": True,
    })

    # 1. Condición de crédito: TEB 1.6 % compensatoria y TNA 10 % cap. diaria moratoria.
    cliente = api.llamar("POST", "/clientes", 201, token=admin, datos={
        "tipo_documento": "DNI", "numero_documento": "70000001", "nombres": "Carmen", "apellidos": "Ríos",
        "password": clave, "condicion": {
            "moneda": "PEN", "limite_credito": "2000.00", "max_meses": 3,
            "dia_corte": 20, "hora_corte": "18:00", "dia_pago": 26, "vigente_desde": "2026-09-01",
            "tasa_compensatoria": {"tipo": "EFECTIVA", "tasa_pct": "1.6", "plazo_tasa": 60},
            "tasa_moratoria": {"tipo": "NOMINAL", "tasa_pct": "10", "plazo_tasa": 360, "capitalizacion": 1},
        },
    })
    titular = api.iniciar_sesion(cliente["usuario"], clave, "CLIENTE")
    api.aceptar_credito(titular)
    conversion = api.llamar("POST", "/finanzas/conversion-tasas", datos={
        "tipo_origen": "EFECTIVA", "tasa_pct": "1.6", "plazo_origen": "BIMESTRAL", "tipo_destino": "EFECTIVA", "plazo_destino": "ANUAL"})
    tea = tea_de_la_teb()
    g.igual("TEB 1.6 % a TEA", conversion["tasa_resultado_pct"], tea, D("0.0000001"))

    # 2. Compra de S/ 1,000 el 15 de setiembre, en 3 cuotas: 11 días de gracia hasta el 26.
    compra = {"cliente_id": cliente["id_cliente"], "fecha_hora_compra": "2026-09-15T10:00:00", "modalidad": "CUOTAS",
              "num_cuotas": 3, "items": [{"producto_id": producto["id_producto"], "cantidad": "1"}]}
    previa = api.llamar("POST", "/compras/simular", token=admin, datos=compra)
    esperado = esperado_compra()
    g.igual("Días de gracia (15 al 26 de setiembre)", previa["dias_gracia"], 11)
    g.igual("TEM equivalente a la TEB (%)", previa["tep_aplicada"], esperado["tep_pct"], D("0.0000001"))
    g.igual("Capital capitalizado C'", previa["capital_capitalizado"], esperado["capital_capitalizado"])
    g.igual("Cuota francesa R", previa["cuota"], esperado["cuota"])
    for numero, (fila, esp) in enumerate(zip(previa["cronograma"], esperado["filas"]), 1):
        g.igual(f"Cuota {numero}: interés", fila["interes"], esp["interes"])
        g.igual(f"Cuota {numero}: amortización", fila["amortizacion"], esp["amortizacion"])
        g.igual(f"Cuota {numero}: saldo final", fila["saldo_final"], esp["saldo_final"])
    api.comprobar([c["fecha_vencimiento"] for c in previa["cronograma"]] == ["2026-10-26", "2026-11-26", "2026-12-26"],
                  "Las cuotas vencen el 26 de octubre, noviembre y diciembre")
    # Sin comisiones ni seguros, la TCEA es la TEA de la tasa pactada; solo la mueven los céntimos de redondeo.
    g.igual("TCEA frente a la TEA pactada (%)", previa["tcea_pct"], tea, D("0.01"))
    registrada = api.llamar("POST", "/compras", 201, token=admin, datos=compra)
    api.comprobar(registrada["cronograma"] == previa["cronograma"], "La compra registrada conserva la simulación")

    # 3. Estado de cuenta de octubre: la primera cuota.
    setiembre = api.llamar("POST", "/estados-cuenta/generar", token=admin, datos={"anio": 2026, "mes": 9})
    api.comprobar(setiembre == [], "Setiembre no emite nada: la primera cuota vence en octubre")
    octubre = api.llamar("POST", "/estados-cuenta/generar", token=admin, datos={"anio": 2026, "mes": 10})
    api.comprobar(len(octubre) == 1 and octubre[0]["fecha_pago"] == "2026-10-26", "Estado de octubre con vencimiento el 26")
    cuota_1 = D(previa["cronograma"][0]["monto_cuota"])
    g.igual("Total del estado de octubre", octubre[0]["total_pagar"], cuota_1)

    # 4. Pago con 6 días de atraso: mora y compensatorio por los días, y prelación del pago.
    ruta = f"/pagos/estados-cuenta/{octubre[0]['id_estado_cuenta']}"
    exigible = api.llamar("GET", ruta + "/exigible?fecha_pago=2026-11-02", token=admin)
    dias = dias_360("2026-10-26", "2026-11-02")
    mora, compensatorio = esperado_atraso(cuota_1, dias)
    g.igual("Días de mora 30/360 (26/10 al 02/11)", exigible["dias_mora"], dias)
    g.igual("Interés moratorio", exigible["interes_mora"], mora)
    g.igual("Compensatorio por los días de atraso", exigible["interes_comp_atraso"], compensatorio)
    total = cuota_1 + mora + compensatorio
    g.igual("Total exigible el 2 de noviembre", exigible["total_exigible"], total)
    api.llamar("POST", ruta, 400, token=admin, datos={"monto_pagado": str(total - CENTIMO), "fecha_pago": "2026-11-02"})
    pago = api.llamar("POST", ruta, 201, token=admin, datos={"monto_pagado": str(total + 10), "fecha_pago": "2026-11-02"})
    g.igual("Se aplica primero a la mora", pago["aplicado_mora"], mora)
    g.igual("Excedente devuelto", pago["excedente_devuelto"], D("10.00"))
    api.comprobar(pago["estado_cuenta"] == "PAGADO", "El estado de octubre queda pagado")

    # 5. Noviembre se paga a tiempo: sin mora.
    noviembre = api.llamar("POST", "/estados-cuenta/generar", token=admin, datos={"anio": 2026, "mes": 11})
    puntual = api.llamar("GET", f"/pagos/estados-cuenta/{noviembre[0]['id_estado_cuenta']}/exigible?fecha_pago=2026-11-26", token=admin)
    g.igual("Mora si paga el mismo 26 de noviembre", puntual["interes_mora"], D("0"))
    api.llamar("POST", f"/pagos/estados-cuenta/{noviembre[0]['id_estado_cuenta']}", 201, token=admin,
               datos={"monto_pagado": puntual["total_exigible"], "fecha_pago": "2026-11-26"})

    # 6. Lo que ve la clienta.
    compras = api.llamar("GET", "/mi-cuenta/compras", token=titular)
    api.comprobar([c["estado"] for c in compras[0]["cronograma"]] == ["PAGADA", "PAGADA", "PENDIENTE"],
                  "La clienta ve dos cuotas pagadas y la de diciembre pendiente")
    resumen = api.llamar("GET", "/mi-cuenta/resumen", token=titular)
    g.igual("Saldo de capital tras dos cuotas", resumen["posicion"]["saldo_capital"], esperado["filas"][1]["saldo_final"])
    return g


def main():
    esquema = "bizon_demo_" + uuid4().hex
    url = make_url(configuracion.url_base_datos)
    compartido = create_engine(url)
    temporal = create_engine(url.update_query_dict({"options": f"-csearch_path={esquema}"}))
    antes = inventario(compartido)
    with compartido.begin() as conexion:
        conexion.execute(CreateSchema(esquema))
    try:
        aplicar_migraciones(temporal.url)
        SesionLocal.configure(bind=temporal)
        clave = uuid4().hex
        configuracion.admin_sistema_usuario = "demo.sistema"
        configuracion.admin_sistema_password = clave
        cargar_seeds()
        with servidor_local() as api:
            guion = probar(api, clave)
    finally:
        temporal.dispose()
        with compartido.begin() as conexion:
            conexion.execute(DropSchema(esquema, cascade=True))
        try:
            if inspect(compartido).has_schema(esquema) or inventario(compartido) != antes:
                raise AssertionError("La base compartida debe conservar el inventario original.")
        finally:
            compartido.dispose()
    guion.imprimir()
    print(f"\nRESULTADO: {api.comprobaciones} comprobaciones del flujo de demostración, y limpieza verificada.")


if __name__ == "__main__":
    main()
