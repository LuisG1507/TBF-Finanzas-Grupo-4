import { useCallback, useState, type FormEvent } from 'react'
import { pedir } from '../../api/cliente'
import { useAccion, useConsulta } from '../../api/consultas'
import { Shell } from '../../components/layout/Shell'
import { Boton } from '../../components/ui/Boton'
import { Campo } from '../../components/ui/Campo'
import { EstadoConsulta } from '../../components/ui/EstadoConsulta'
import { FilaDato, ListaDatos } from '../../components/ui/ListaDatos'
import { Modal } from '../../components/ui/Modal'
import { Tarjeta, TarjetaEncabezado } from '../../components/ui/Tarjeta'
import type { Moneda, TasaTope } from '../../types/dominio'
import { formatearFecha, formatearTasa } from '../../utils/formato'
import tabla from '../../components/ui/Tabla.module.css'
import formulario from '../../styles/formulario.module.css'
import styles from './TasasTope.module.css'

export function TasasTope() {
  const topes = useConsulta<TasaTope[]>('/tasas-tope')
  const monedas = useConsulta<Moneda[]>('/monedas')
  const accion = useAccion()
  const [modalAbierto, setModalAbierto] = useState(false)
  const cerrar = useCallback(() => setModalAbierto(false), [])

  function registrar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault()
    const datos = new FormData(evento.currentTarget)
    void accion.ejecutar(async () => {
      await pedir('/tasas-tope', {
        method: 'POST',
        cuerpo: {
          moneda: datos.get('moneda'),
          vigente_desde: datos.get('vigente_desde'),
          vigente_hasta: datos.get('vigente_hasta') || null,
          compensatoria_max_pct: datos.get('compensatoria_max_pct'),
          fuente: datos.get('fuente'),
        },
      })
      topes.recargar()
      cerrar()
    })
  }

  return (
    <Shell
      titulo="Topes de interés"
      subtitulo="Tasas máximas del BCRP para créditos fuera del sistema financiero."
      acciones={<Boton icono="mas" onClick={() => { accion.limpiarError(); setModalAbierto(true) }}>Registrar nuevo tope</Boton>}
    >
      <EstadoConsulta {...topes} />
      <Tarjeta relleno="ninguno" className={styles.escritorio}>
        <div className={tabla.envoltura}>
          <table className={[tabla.tabla, tabla.amplia].join(' ')}>
            <colgroup>
              <col style={{ width: '9%' }} />
              <col style={{ width: '12%' }} />
              <col style={{ width: '15%' }} />
              <col style={{ width: '17%' }} />
              <col style={{ width: '16%' }} />
              <col style={{ width: '31%' }} />
            </colgroup>
            <thead>
              <tr>
                <th>Moneda</th>
                <th>Desde</th>
                <th>Hasta</th>
                <th className={tabla.numerica}>Compensatoria anual</th>
                <th className={tabla.numerica}>Moratoria anual</th>
                <th>Fuente</th>
              </tr>
            </thead>
            <tbody>
              {topes.datos?.map((tope) => (
                <tr key={tope.id_tasa_tope}>
                  <td className={tabla.fuerte}>{tope.moneda}</td>
                  <td className={tabla.sinCorte}>{formatearFecha(tope.vigente_desde)}</td>
                  <td className={tabla.sinCorte}>{tope.vigente_hasta ? formatearFecha(tope.vigente_hasta) : 'Sin fecha de fin'}</td>
                  <td className={tabla.numerica}>{formatearTasa(tope.compensatoria_max_pct)}</td>
                  <td className={tabla.numerica}>{formatearTasa(tope.moratoria_max_pct)}</td>
                  <td className={[tabla.celdaSecundaria, styles.fuente].join(' ')}>{tope.fuente}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Tarjeta>
      <div className={styles.movil}>
        {topes.datos?.map((tope) => (
          <Tarjeta key={tope.id_tasa_tope}>
            <TarjetaEncabezado titulo={tope.moneda}
              descripcion={formatearFecha(tope.vigente_desde) + (tope.vigente_hasta ? ' al ' + formatearFecha(tope.vigente_hasta) : ' · Sin fecha de fin')} />
            <ListaDatos>
              <FilaDato etiqueta="Compensatoria anual" valor={formatearTasa(tope.compensatoria_max_pct)} />
              <FilaDato etiqueta="Moratoria anual" valor={formatearTasa(tope.moratoria_max_pct)} />
            </ListaDatos>
            <p className={[formulario.seccionDescripcion, styles.fuente].join(' ')}>{tope.fuente}</p>
          </Tarjeta>
        ))}
      </div>
      {topes.datos?.length === 0 && <p className={tabla.vacio}>Todavía no hay topes registrados.</p>}

      {modalAbierto && (
        <Modal titulo="Registrar nuevo tope" descripcion="Completa los datos de la publicación del BCRP." onCerrar={cerrar} ancho={640}>
          <form className={formulario.formulario} onSubmit={registrar}>
            <EstadoConsulta error={accion.error} />
            <EstadoConsulta {...monedas} />
            <div className={formulario.rejilla2}>
              <Campo etiqueta="Moneda" ayuda="Moneda a la que se aplica el tope." obligatorio htmlFor="tope-moneda">
                <select id="tope-moneda" name="moneda" className="campo-entrada" required>
                  {monedas.datos?.map((moneda) => <option key={moneda.codigo_iso}>{moneda.codigo_iso}</option>)}
                </select>
              </Campo>
              <Campo etiqueta="Tope compensatorio (%)" ayuda="Tasa efectiva anual. La app obtiene el tope moratorio a partir de esta tasa." obligatorio htmlFor="tope-compensatorio">
                <input id="tope-compensatorio" name="compensatoria_max_pct" type="number" min="0.0000001" max="999.9999999"
                  step="0.0000001" inputMode="decimal" className="campo-entrada" required />
              </Campo>
              <Campo etiqueta="Primer día de vigencia" ayuda="Si el tope anterior aún rige, su vigencia acaba el día anterior a esta fecha." obligatorio htmlFor="tope-desde">
                <input id="tope-desde" name="vigente_desde" type="date" className="campo-entrada" required />
              </Campo>
              <Campo etiqueta="Último día de vigencia" ayuda="Opcional. Ingresa el último día cubierto por la publicación." htmlFor="tope-hasta">
                <input id="tope-hasta" name="vigente_hasta" type="date" className="campo-entrada" />
              </Campo>
            </div>
            <Campo etiqueta="Fuente" ayuda="Identifica la publicación o indica su enlace." obligatorio htmlFor="tope-fuente">
              <input id="tope-fuente" name="fuente" className="campo-entrada" maxLength={500} required />
            </Campo>
            <div className={formulario.acciones}>
              <Boton variante="secundario" onClick={cerrar}>Cancelar</Boton>
              <Boton type="submit" disabled={accion.ocupado || !monedas.datos?.length}>Guardar tope</Boton>
            </div>
          </form>
        </Modal>
      )}
    </Shell>
  )
}
