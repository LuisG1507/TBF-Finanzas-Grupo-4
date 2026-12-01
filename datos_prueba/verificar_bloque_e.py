"""Control independiente del Bloque E, sin importar el motor de Bizon."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

D = Decimal


def redondear(importe, unidad="0.01"):
    return importe.quantize(D(unidad), rounding=ROUND_HALF_UP)


def tea_efectiva(tasa_pct, dias):
    return ((1 + D(tasa_pct) / 100) ** (D(360) / dias) - 1) * 100


def tea_nominal(tasa_pct, dias, capitalizacion):
    tasa_periodica = D(tasa_pct) * capitalizacion / dias / 100
    return ((1 + tasa_periodica) ** (D(360) / capitalizacion) - 1) * 100


def cronograma_15_set():
    # Anexo A y punto 4 del enunciado. Valor presente de tres pagos iguales sobre el capitalizado.
    capital_exacto = D(300) * D("1.03") ** (D(11) / 30)
    descuento = sum(1 / D("1.03") ** mes for mes in (1, 2, 3))
    cuota = redondear(capital_exacto / descuento)
    saldo = redondear(capital_exacto)
    cuotas = []
    for mes in (1, 2, 3):
        interes = redondear(saldo * D("0.03"))
        monto = cuota if mes < 3 else saldo + interes
        cuotas.append(monto)
        saldo += interes - monto
    return redondear(capital_exacto), cuotas


def exigible_rosa():
    vencimiento, consulta = date(2026, 9, 26), date(2026, 11, 28)
    dias = (consulta.month - vencimiento.month) * 30 + consulta.day - vencimiento.day
    capital = D(100)
    interes_ciclo = redondear(capital * (D("1.03") ** (D(9) / 30) - 1))
    monto_vencido = capital + interes_ciclo
    mora = redondear(monto_vencido * ((1 + D("0.12") / 360) ** dias - 1))
    comp_atraso = redondear(monto_vencido * (D("1.03") ** (D(dias) / 30) - 1))
    return dias, capital, interes_ciclo, comp_atraso, mora, monto_vencido + comp_atraso + mora


def comprobar():
    # Series BCRPData PD38032DD y PD38033DD, Circular 0008-2021-BCRP.
    topes = [(D(tea) * 15 / 100, D(mora)) for tea, mora in (
        ("114.13", "17.1195"), ("99.84", "14.9760"), ("114.68", "17.2020"), ("103.14", "15.4710"),
    )]
    casos = topes + [
        (redondear(tea_efectiva("3", 30), "0.0000001"), D("42.5760887")),
        (redondear(tea_nominal("12", 360, 1), "0.0001"), D("12.7474")),
        (redondear(tea_nominal("15", 360, 1), "0.0001"), D("16.1798")),
        (redondear(tea_nominal("16", 360, 1), "0.0001"), D("17.3469")),
        (cronograma_15_set(), (D("303.27"), [D("107.21"), D("107.21"), D("107.22")])),
        (exigible_rosa(), (62, D("100"), D("0.89"), D("6.36"), D("2.11"), D("109.36"))),
    ]
    for obtenido, esperado in casos:
        if obtenido != esperado:
            raise AssertionError(f"Control independiente: se esperaba {esperado}, se obtuvo {obtenido}.")
    print(f"RESULTADO: {len(casos)} controles independientes de tasas, topes, cronograma y mora.")


if __name__ == "__main__":
    comprobar()
