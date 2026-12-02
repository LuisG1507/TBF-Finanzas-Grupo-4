import type { Cuota, MonedaCodigo } from '../../types/dominio'
import { ESTADO_CUOTA } from '../../utils/etiquetas'
import { formatearFecha, formatearMonto } from '../../utils/formato'
import { Insignia } from '../ui/Insignia'
import { TceaCompra } from './TceaCompra'
import tabla from '../ui/Tabla.module.css'

const TIPO_GRACIA = { S: 'Sin gracia', P: 'Gracia parcial', T: 'Gracia total' }

export function TablaCronograma({ cuotas, moneda, tcea }: { cuotas: Cuota[]; moneda: MonedaCodigo; tcea: string | null }) {
  return (
    <>
      <div className={tabla.leyenda}><TceaCompra tasa={tcea} /></div>
      <div className={tabla.envoltura}>
        <table className={[tabla.tabla, tabla.muyAmplia].join(' ')}>
          <colgroup>
            <col style={{ width: 60 }} />
            <col style={{ width: 116 }} />
            <col style={{ width: 130 }} />
            <col span={6} />
          </colgroup>
          <thead>
            <tr>
              <th>N.°</th><th>Fecha</th><th>Tipo</th>
              {['Saldo inicial', 'Interés', 'Amortización', 'Cuota', 'Saldo final'].map((columna) => (
                <th key={columna} className={tabla.numerica}>{columna}</th>
              ))}
              <th>Estado</th>
            </tr>
          </thead>
          <tbody>
            {cuotas.map((cuota) => {
              const sinCobro = cuota.tipo_gracia === 'T' || (cuota.tipo_gracia === 'P' && Number(cuota.monto_cuota) === 0)
              return (
                <tr key={cuota.numero}>
                  <td>{cuota.numero}</td>
                  <td className={tabla.sinCorte}>{formatearFecha(cuota.fecha_vencimiento)}</td>
                  <td>
                    <strong>{TIPO_GRACIA[cuota.tipo_gracia]}</strong>
                    {cuota.tipo_gracia === 'T' && <div className={tabla.celdaSecundaria}>El interés se suma al saldo.</div>}
                    {cuota.tipo_gracia === 'P' && <div className={tabla.celdaSecundaria}>Solo interés.</div>}
                  </td>
                  <td className={tabla.numerica}>{formatearMonto(cuota.saldo_inicial, moneda)}</td>
                  <td className={tabla.numerica}>{formatearMonto(cuota.interes, moneda)}</td>
                  <td className={tabla.numerica}>{formatearMonto(cuota.amortizacion, moneda)}</td>
                  <td className={[tabla.numerica, tabla.fuerte].join(' ')}>{formatearMonto(cuota.monto_cuota, moneda)}</td>
                  <td className={tabla.numerica}>{formatearMonto(cuota.saldo_final, moneda)}</td>
                  <td>{sinCobro
                    ? <Insignia texto="Sin cobro" tono="neutro" />
                    : <Insignia texto={ESTADO_CUOTA[cuota.estado].texto} tono={ESTADO_CUOTA[cuota.estado].tono} />}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </>
  )
}
