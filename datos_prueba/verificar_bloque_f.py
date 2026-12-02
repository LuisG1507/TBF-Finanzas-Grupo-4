"""Control independiente de cuotas con gracia y TCEA, sin importar Bizon."""
from decimal import Decimal, ROUND_HALF_UP, localcontext

D = Decimal

# Cifras de control del encargo. La última columna es la tasa anual sobre los pagos a céntimos.
CASOS = (
    (0, 0, 0, ("106.06", "106.06", "106.06"), "42.5833470"),
    (0, 0, 1, ("9.00", "156.78", "156.79"), "42.5833342"),
    (0, 1, 0, ("0.00", "161.49", "161.48"), "42.5689698"),
    (11, 0, 0, ("107.21", "107.21", "107.22"), "42.5650862"),
    (11, 0, 1, ("9.10", "158.49", "158.50"), "42.5916727"),
    (11, 1, 0, ("0.00", "163.25", "163.24"), "42.5708689"),
    (11, 1, 1, ("0.00", "9.37", "321.74"), "42.5771857"),
)


def centimos(valor: Decimal) -> Decimal:
    return valor.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def descuento(saldo: Decimal, tasa: Decimal, periodos: int) -> Decimal:
    """La cuota es el saldo dividido entre la suma de los factores de valor presente."""
    factores = sum((1 + tasa) ** -k for k in range(1, periodos + 1))
    return saldo / factores


def pagos_programados(dias, total, parcial):
    tasa = D("0.03")
    capital = 300 * (1 + tasa) ** (D(dias) / 30)
    saldo = centimos(capital)
    pagos = [D(0)] * total
    for _ in range(total):
        saldo += centimos(saldo * tasa)
    pagos.extend([centimos(saldo * tasa)] * parcial)
    cuota = centimos(descuento(saldo if total else capital, tasa, 3 - total - parcial))
    for _ in range(len(pagos), 2):
        pagos.append(cuota)
        saldo -= cuota - centimos(saldo * tasa)
    pagos.append(saldo + centimos(saldo * tasa))
    return pagos


def tasa_anual(dias, pagos):
    """Newton sobre el valor presente de los pagos con fechas 30E/360."""
    plazos = [D(dias + 30 * k) / 360 for k in range(1, len(pagos) + 1)]
    tasa = D("0.4")
    for _ in range(15):
        presentes = [monto / (1 + tasa) ** plazo for monto, plazo in zip(pagos, plazos, strict=True)]
        derivada = -sum(presente * plazo for presente, plazo in zip(presentes, plazos, strict=True)) / (1 + tasa)
        tasa -= (sum(presentes) - 300) / derivada
    return (100 * tasa).quantize(D("0.0000001"))


def comprobar():
    controles = 0
    with localcontext() as precision:
        precision.prec = 48
        for dias, total, parcial, esperados, tcea in CASOS:
            pagos = pagos_programados(dias, total, parcial)
            assert pagos == list(map(D, esperados)), (dias, total, parcial, pagos)
            assert tasa_anual(dias, pagos) == D(tcea), (dias, total, parcial, tcea)
            controles += 2

        # Unidad 3, ejemplo 4. El control termina donde la tasa deja de ser 9 %.
        semestral = D("1.09").sqrt() - 1
        interes_total = centimos(1_440_000 * semestral)
        saldo = 1_440_000 + interes_total
        parcial = centimos(saldo * semestral)
        primera_francesa = centimos(descuento(saldo, semestral, 5))
        amortizacion = primera_francesa - parcial
        curso = (interes_total, saldo, parcial, primera_francesa, amortizacion, saldo - amortizacion)
        for obtenido, esperado in zip(curso, map(D, (
            "63404.14", "1503404.14", "66195.86", "341538.35", "275342.49", "1228061.65",
        )), strict=True):
            assert abs(obtenido - esperado) <= D("0.05"), (obtenido, esperado)
            controles += 1
    print(f"RESULTADO: {controles} controles independientes de gracia, TCEA y ejemplo 4 del curso.")


if __name__ == "__main__":
    comprobar()
