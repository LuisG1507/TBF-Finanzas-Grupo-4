const LOCAL = 'es-PE'
const ZONA_LIMA = 'America/Lima'

/*
  Las fechas del backend llegan como texto ISO. Una fecha sola ("2026-11-26") no lleva hora, y
  `new Date("2026-11-26")` la interpreta como medianoche UTC: en Perú (UTC−5) eso es el día 25 a las 7 p. m.
  Por eso las fechas sin hora se construyen a mano, en hora local.
*/
function aFecha(iso: string): Date {
  const soloFecha = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso)
  if (soloFecha) return new Date(Number(soloFecha[1]), Number(soloFecha[2]) - 1, Number(soloFecha[3]))
  return new Date(iso)
}

/** "15 nov." → "15 nov": el punto de la abreviatura estorba en tablas y gráficos. */
function sinPuntoDeAbreviatura(texto: string): string {
  return texto.replace(/\./g, '')
}

export function formatearMonto(valor: string | number, moneda: 'PEN' | 'USD' = 'PEN'): string {
  const numero = typeof valor === 'string' ? Number(valor) : valor
  return `${moneda === 'USD' ? 'US$' : 'S/'} ${numero.toLocaleString(LOCAL, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

export const formatearSoles = (valor: string | number) => formatearMonto(valor)

export function hoyLima(): string {
  return new Date().toLocaleDateString('sv-SE', { timeZone: ZONA_LIMA })
}

/** Soles sin céntimos, para los ejes de los gráficos: "S/ 800". */
export function formatearSolesEntero(valor: number): string {
  return `S/ ${valor.toLocaleString(LOCAL, { maximumFractionDigits: 0 })}`
}

/** "26 nov 2026" */
export function formatearFecha(iso: string): string {
  return sinPuntoDeAbreviatura(aFecha(iso).toLocaleDateString(LOCAL, {
    day: 'numeric', month: 'short', year: 'numeric', timeZone: iso.includes('T') ? ZONA_LIMA : undefined,
  }))
}

/** "26 nov" */
export function formatearFechaCorta(iso: string): string {
  return sinPuntoDeAbreviatura(aFecha(iso).toLocaleDateString(LOCAL, { day: 'numeric', month: 'short' }))
}

/** "15 de noviembre de 2026" */
export function formatearFechaLarga(iso: string): string {
  return aFecha(iso).toLocaleDateString(LOCAL, { day: 'numeric', month: 'long', year: 'numeric' })
}

/** "15 sep 2026, 6:30 p. m." */
export function formatearFechaHora(iso: string): string {
  const fecha = aFecha(iso)
  const hora = fecha.toLocaleTimeString(LOCAL, { hour: 'numeric', minute: '2-digit', timeZone: ZONA_LIMA })
  return `${formatearFecha(iso)}, ${hora}`
}

/** Nombre del mes en minúscula, como se escribe en español: "noviembre" (o "nov" con abreviado = true). */
export function nombreDelMes(iso: string, abreviado = false): string {
  const nombre = aFecha(iso).toLocaleDateString(LOCAL, { month: abreviado ? 'short' : 'long' })
  return sinPuntoDeAbreviatura(nombre).toLowerCase()
}

/** "Del 9 al 15 nov" o "Del 28 sep al 4 oct" si la semana cruza de mes. */
export function formatearRango(desdeIso: string, hastaIso: string): string {
  const desde = aFecha(desdeIso)
  const hasta = aFecha(hastaIso)
  const mismoMes = desde.getMonth() === hasta.getMonth() && desde.getFullYear() === hasta.getFullYear()
  const inicio = mismoMes ? String(desde.getDate()) : formatearFechaCorta(desdeIso)
  return `Del ${inicio} al ${formatearFechaCorta(hastaIso)}`
}

/** Las tasas se muestran con al menos 7 decimales (Anexo A del curso). */
export function formatearTasa(valor: string): string {
  const decimales = valor.split('.')[1]?.replace(/0+$/, '').length ?? 0
  return `${Number(valor).toFixed(Math.max(7, decimales))} %`
}

/** Fracción a porcentaje: 0.8217 → "82 %". */
export function formatearPorcentaje(fraccion: number, decimales = 0): string {
  return `${(fraccion * 100).toLocaleString(LOCAL, { minimumFractionDigits: decimales, maximumFractionDigits: decimales })} %`
}

/** Variación con signo: 0.046 → "+4.6 %", −0.158 → "−15.8 %". */
export function formatearVariacion(fraccion: number, decimales = 1): string {
  const signo = fraccion > 0 ? '+' : fraccion < 0 ? '−' : ''
  return `${signo}${formatearPorcentaje(Math.abs(fraccion), decimales)}`
}

/** "1 cliente" / "3 clientes" */
export function plural(cantidad: number, singular: string, pluralDe: string): string {
  return `${cantidad} ${cantidad === 1 ? singular : pluralDe}`
}

/*
  Sumar montos en la interfaz. Los montos llegan como texto ("349.28") porque el backend usa Decimal;
  para no arrastrar errores de punto flotante se suman en céntimos enteros.
  Solo se usa para totales de pantalla: los cálculos financieros los hace siempre el backend.
*/
export function sumarMontos(montos: (string | number)[]): number {
  const centimos = montos.reduce<number>((suma, monto) => suma + Math.round(Number(monto) * 100), 0)
  return centimos / 100
}
