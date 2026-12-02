import type { FormEvent } from 'react'
import { pedir } from '../../api/cliente'
import { useAccion, useConsulta } from '../../api/consultas'
import { Aviso } from '../../components/ui/Aviso'
import { Boton } from '../../components/ui/Boton'
import { Campo } from '../../components/ui/Campo'
import { EstadoConsulta } from '../../components/ui/EstadoConsulta'
import { FilaDato, ListaDatos } from '../../components/ui/ListaDatos'
import { Modal } from '../../components/ui/Modal'
import type { CondicionCredito, TasaPactada } from '../../types/dominio'
import { TIPO_TASA, nombreDelPlazo } from '../../utils/etiquetas'
import { formatearFecha, formatearMonto, formatearTasa, plural } from '../../utils/formato'
import formulario from '../../styles/formulario.module.css'
import styles from './MiCuenta.module.css'

function describirTasa(tasa: TasaPactada) {
  const capitalizacion = tasa.capitalizacion_dias ? ', capitalización ' + nombreDelPlazo(tasa.capitalizacion_dias) : ''
  return formatearTasa(tasa.tasa_pct) + ' ' + TIPO_TASA[tasa.tipo].toLowerCase() + ' ' + nombreDelPlazo(tasa.plazo_dias)
    + capitalizacion + ' · TEA ' + formatearTasa(tasa.tea_pct)
}

interface ResumenCondicionesProps {
  onCerrar: () => void
  onAceptar: () => void
}

export function ResumenCondiciones({ onCerrar, onAceptar }: ResumenCondicionesProps) {
  const consulta = useConsulta<CondicionCredito>('/mi-cuenta/condiciones')
  const accion = useAccion()
  const condicion = consulta.datos

  function aceptar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault()
    if (!condicion) return
    const datos = new FormData(evento.currentTarget)
    void accion.ejecutar(async () => {
      await pedir('/mi-cuenta/condiciones/aceptar', {
        method: 'POST',
        cuerpo: {
          id_condicion: condicion.id_condicion,
          acepta_condiciones: datos.has('acepta_condiciones'),
          autoriza_datos: datos.has('autoriza_datos'),
        },
      })
      onAceptar()
    })
  }

  return (
    <Modal titulo="Resumen de condiciones del crédito" onCerrar={onCerrar} ancho={680}>
      <EstadoConsulta {...consulta} />
      {condicion && (
        <form className={formulario.formulario} onSubmit={aceptar}>
          <section className={formulario.seccion} aria-label="Tus condiciones">
            <h3 className={formulario.seccionTitulo}>Tus condiciones</h3>
            <ListaDatos>
              <FilaDato etiqueta="Moneda" valor={condicion.moneda.codigo_iso} />
              <FilaDato etiqueta="Límite de crédito" valor={formatearMonto(condicion.limite_credito, condicion.moneda.codigo_iso)} />
              <FilaDato etiqueta="Tasa compensatoria" valor={<span className={styles.tasaResumen}>{describirTasa(condicion.tasa_compensatoria)}</span>} />
              <FilaDato etiqueta="Tasa moratoria" valor={<span className={styles.tasaResumen}>{describirTasa(condicion.tasa_moratoria)}</span>} />
              <FilaDato etiqueta="Corte" valor={'Día ' + condicion.dia_corte + ' a las ' + condicion.hora_corte.slice(0, 5)} />
              <FilaDato etiqueta="Pago" valor={'Día ' + condicion.dia_pago + ' de cada mes'} />
              <FilaDato etiqueta="Máximo de cuotas" valor={plural(condicion.max_meses, 'cuota', 'cuotas')} />
            </ListaDatos>
          </section>
          <section className={formulario.seccion}>
            <h3 className={formulario.seccionTitulo}>Cómo funciona</h3>
            <p>Las compras desde la hora de corte pasan al ciclo siguiente. Si pagas tarde, se suma el interés moratorio y sigue corriendo el compensatorio.</p>
            <p>El pago cubre primero la mora, luego el interés compensatorio y al final el capital. El pago debe cubrir todo lo exigible. Si pagas de más, se te devuelve el excedente.</p>
            <p>En las compras en cuotas, los intereses de los días de gracia se suman al capital antes de calcular las cuotas. La TCEA de cada compra aparece en su detalle.</p>
            {condicion.version_texto !== '2026-11-v1' && (
              <p>Si la compra incluye meses de gracia total, esos meses no pagas y el interés se suma al saldo. En los meses de gracia parcial solo pagas los intereses. Ambos se cuentan dentro del total de cuotas.</p>
            )}
          </section>
          <section className={formulario.seccion}>
            <h3 className={formulario.seccionTitulo}>Base legal</h3>
            <p>El artículo 1242 del Código Civil distingue el interés compensatorio por usar el crédito del interés moratorio por pagar tarde.</p>
            <p>Las tasas no pueden exceder el máximo del BCRP. Puedes elegir que se te devuelva el exceso o que se descuente del capital, según el artículo 1243 del Código Civil, el artículo 51 del Decreto Ley 26123 y la Circular 0008-2021-BCRP.</p>
            <p>El artículo 1249 del Código Civil limita el pacto inicial de capitalización de intereses, con una excepción para cuentas mercantiles, bancarias o similares. Para este proyecto, la cuenta corriente de la bodega se modela bajo esa excepción.</p>
            <p>La Ley 29571 protege tu derecho a información clara y a un trato justo en la cobranza. El artículo 13.5 de la Ley 29733 regula el consentimiento para usar tus datos personales.</p>
          </section>
          <section className={formulario.seccion}>
            <h3 className={formulario.seccionTitulo}>Referencia de transparencia</h3>
            <p>Como buena práctica, tomamos de referencia las reglas del sistema financiero para informar tasas, cronogramas y TCEA de la Ley 28587 y la Resolución SBS 3274-2017, que reemplazó a la Resolución SBS 8181-2012. También tomamos como referencia la protección contra la usura de la Ley 31143.</p>
          </section>
          {condicion.condiciones_aceptadas_en ? (
            <Aviso tono="exito">Aceptaste estas condiciones el {formatearFecha(condicion.condiciones_aceptadas_en)}.</Aviso>
          ) : (
            <>
              <EstadoConsulta error={accion.error} />
              <Campo etiqueta="Tu aceptación" ayuda="Marca ambas casillas para registrar tu aceptación y autorización.">
                <label className={[formulario.opcion, styles.casillaResumen].join(' ')}>
                  <input type="checkbox" name="acepta_condiciones" required />
                  He leído y acepto las condiciones de mi crédito
                </label>
                <label className={[formulario.opcion, styles.casillaResumen].join(' ')}>
                  <input type="checkbox" name="autoriza_datos" required />
                  Autorizo el uso de mis datos personales para administrar mi cuenta
                </label>
              </Campo>
              <div className={formulario.acciones}>
                <Boton variante="secundario" onClick={onCerrar}>Cancelar</Boton>
                <Boton type="submit" disabled={accion.ocupado}>Aceptar condiciones</Boton>
              </div>
            </>
          )}
        </form>
      )}
    </Modal>
  )
}
