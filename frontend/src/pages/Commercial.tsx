import { useEffect, useState, FormEvent } from 'react'
import { api } from '../services/api'

const STAGES = ['NEW_INQUIRY', 'CONTACTED', 'QUALIFIED', 'PROPOSAL', 'NEGOTIATION', 'RESERVED', 'WON', 'LOST']
const UNITS = ['MARKET_PERSONALIZADOS', 'MARKET_IMPRESIONES', 'CONCIENCIA', 'UNKNOWN']
const RECORD_TYPES = ['sales_opportunity', 'provisional_inquiry', 'historical_client', 'supplier', 'market_opportunity']

function errMsg(e: any): string {
  return e?.response?.data?.detail || e?.message || 'Error desconocido'
}

export default function Commercial() {
  const [items, setItems] = useState<any[]>([])
  const [summary, setSummary] = useState<any>(null)
  const [funnel, setFunnel] = useState<any>(null)
  const [filterType, setFilterType] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [ok, setOk] = useState('')
  const [form, setForm] = useState({
    client_ref: '',
    business_unit: 'MARKET_IMPRESIONES',
    product_service: '',
    source: 'owner_declared',
    record_type: 'sales_opportunity',
    phone: '',
    email: '',
    next_action: '',
    tracking_ref: '',
    verification_level: 'OWNER_DECLARED',
  })

  const load = async () => {
    try {
      const [lst, sum, fn] = await Promise.all([
        api.get('/api/v1/commercial/opportunities'),
        api.get('/api/v1/commercial/pipeline/summary'),
        api.get('/api/v1/tracking/funnel').catch(() => ({ data: null })),
      ])
      setItems(lst.data.items || [])
      setSummary(sum.data)
      setFunnel(fn.data)
    } catch (e) { setError(errMsg(e)) } finally { setLoading(false) }
  }

  useEffect(() => { load() }, [])

  const create = async (e: FormEvent) => {
    e.preventDefault()
    setError(''); setOk('')
    try {
      const payload: any = { ...form }
      if (!payload.client_ref && !payload.product_service) { setError('Indicá al menos referencia o producto/servicio.'); return }
      Object.keys(payload).forEach((k) => { if (payload[k] === '') payload[k] = null })
      payload.stage = 'NEW_INQUIRY'
      const res = await api.post('/api/v1/commercial/opportunities', payload)
      setOk(`Oportunidad ${res.data.internal_code} registrada.`)
      setForm({ client_ref: '', business_unit: form.business_unit, product_service: '', source: 'owner_declared', record_type: 'sales_opportunity', phone: '', email: '', next_action: '', tracking_ref: '', verification_level: 'OWNER_DECLARED' })
      await load()
    } catch (e) { setError(errMsg(e)) }
  }

  const changeStage = async (id: string, stage: string) => {
    setError(''); setOk('')
    try {
      await api.patch(`/api/v1/commercial/opportunities/${id}`, { stage })
      setOk(`Etapa actualizada a ${stage}.`)
      await load()
    } catch (e) { setError(errMsg(e)) }
  }

  if (loading) return <div className="text-sm text-gray-400">Cargando pipeline comercial...</div>
  const shownItems = filterType ? items.filter((o) => (o.record_type || 'sales_opportunity') === filterType) : items

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-primary-400">// PIPELINE COMERCIAL</h1>
        <p className="text-[11px] font-mono text-gray-600 mt-1">
          owned &amp; declared opportunities — contact data optional — declared ≠ advertising-attributed conversion
        </p>
      </div>

      {error && <div role="alert" className="p-3 border border-red-700 text-red-300 text-sm">{error}</div>}
      {ok && <div className="p-3 border border-green-700 text-green-300 text-sm">{ok}</div>}

      <form onSubmit={create} className="hack-card p-4 space-y-3">
        <h2 className="text-sm font-semibold text-gray-300">Registrar consulta (menos de 60 s)</h2>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
          <label className="text-xs text-gray-400">Cliente / referencia
            <input className="mt-1 w-full bg-bg-900 border border-bg-700 px-2 py-1 text-sm" value={form.client_ref}
              onChange={(e) => setForm({ ...form, client_ref: e.target.value })} placeholder="Ej. Ramón, WhatsApp..." />
          </label>
          <label className="text-xs text-gray-400">Unidad comercial
            <select className="mt-1 w-full bg-bg-900 border border-bg-700 px-2 py-1 text-sm" value={form.business_unit}
              onChange={(e) => setForm({ ...form, business_unit: e.target.value })}>
              {UNITS.map((u) => <option key={u} value={u}>{u}</option>)}
            </select>
          </label>
          <label className="text-xs text-gray-400">Producto / servicio
            <input className="mt-1 w-full bg-bg-900 border border-bg-700 px-2 py-1 text-sm" value={form.product_service}
              onChange={(e) => setForm({ ...form, product_service: e.target.value })} placeholder="Ej. kit i3200/XP600" />
          </label>
          <label className="text-xs text-gray-400">Fuente
            <input className="mt-1 w-full bg-bg-900 border border-bg-700 px-2 py-1 text-sm" value={form.source}
              onChange={(e) => setForm({ ...form, source: e.target.value })} />
          </label>
          <label className="text-xs text-gray-400">Tipo de registro
            <select className="mt-1 w-full bg-bg-900 border border-bg-700 px-2 py-1 text-sm" value={form.record_type}
              onChange={(e) => setForm({ ...form, record_type: e.target.value })}>
              {RECORD_TYPES.map((r) => <option key={r} value={r}>{r}</option>)}
            </select>
          </label>
          <label className="text-xs text-gray-400">Teléfono (opcional)
            <input className="mt-1 w-full bg-bg-900 border border-bg-700 px-2 py-1 text-sm" value={form.phone}
              onChange={(e) => setForm({ ...form, phone: e.target.value })} />
          </label>
          <label className="text-xs text-gray-400">Email (opcional)
            <input className="mt-1 w-full bg-bg-900 border border-bg-700 px-2 py-1 text-sm" value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })} />
          </label>
          <label className="text-xs text-gray-400">Próxima acción
            <input className="mt-1 w-full bg-bg-900 border border-bg-700 px-2 py-1 text-sm" value={form.next_action}
              onChange={(e) => setForm({ ...form, next_action: e.target.value })} placeholder="Ej. pedir datos" />
          </label>
          <label className="text-xs text-gray-400">Ref. tracking (opcional)
            <input className="mt-1 w-full bg-bg-900 border border-bg-700 px-2 py-1 text-sm" value={form.tracking_ref}
              onChange={(e) => setForm({ ...form, tracking_ref: e.target.value })} placeholder="Ej. MC-ABC123-XY9Z" />
          </label>
          <label className="text-xs text-gray-400">Verificación
            <select className="mt-1 w-full bg-bg-900 border border-bg-700 px-2 py-1 text-sm" value={form.verification_level}
              onChange={(e) => setForm({ ...form, verification_level: e.target.value })}>
              <option value="OWNER_DECLARED">OWNER_DECLARED</option>
              <option value="PARTIAL">PARTIAL</option>
              <option value="VERIFIED">VERIFIED</option>
            </select>
          </label>
        </div>
        <button type="submit" className="px-3 py-1.5 bg-primary-600 text-black text-sm font-semibold rounded">Registrar oportunidad</button>
      </form>

      {summary && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          {STAGES.map((s) => (
            <div key={s} className="hack-card p-3">
              <p className="text-[10px] font-mono text-gray-500">{s}</p>
              <p className="text-xl font-bold text-primary-400">{summary.by_stage?.[s] ?? 0}</p>
              <p className="text-[10px] text-gray-600 font-mono">ventas: {summary.sales_by_stage?.[s] ?? 0}</p>
            </div>
          ))}
        </div>
      )}

      {funnel && (
        <div className="hack-card p-4">
          <h2 className="text-sm font-semibold text-gray-300">Funnel comercial (eventos verificados · excluye TEST)</h2>
          <div className="mt-2 flex flex-wrap gap-2">
            {(funnel.chain || []).map((c: any) => (
              <div key={c.event} className="px-2 py-1 border border-bg-700 rounded text-[11px] font-mono">
                {c.label}: <span className="text-primary-400">{c.count}</span>
              </div>
            ))}
          </div>
          <p className="mt-2 text-[10px] text-gray-600 font-mono">
            test excluidos: {funnel.test_events_excluded} · oportunidades vinculadas a ref: {funnel.opportunities_linked_to_ref}
          </p>
        </div>
      )}

      <div className="hack-card p-4 overflow-x-auto">
        <div className="flex items-center justify-between mb-2">
          <h2 className="text-sm font-semibold text-gray-300">Oportunidades ({shownItems.length})</h2>
          <select className="bg-bg-900 border border-bg-700 px-2 py-1 text-[11px]" value={filterType} onChange={(e) => setFilterType(e.target.value)}>
            <option value="">Todos los tipos</option>
            {RECORD_TYPES.map((r) => <option key={r} value={r}>{r}</option>)}
          </select>
        </div>
        {items.length === 0 ? <p className="text-xs text-gray-500">Sin oportunidades registradas.</p> : (
          <table className="w-full text-xs">
            <thead>
              <tr className="text-left text-gray-500 border-b border-bg-700">
                <th className="py-1 pr-2">Código</th><th className="pr-2">Cliente / ref</th><th className="pr-2">Unidad</th>
                <th className="pr-2">Producto</th><th className="pr-2">Tipo</th><th className="pr-2">Fuente</th><th className="pr-2">Verificación</th><th className="pr-2">Etapa</th><th className="pr-2">Próxima acción</th><th className="pr-2">Ref. tracking</th><th className="pr-2">Actualizado</th>
              </tr>
            </thead>
            <tbody>
              {shownItems.map((o) => (
                <tr key={o.id} className="border-b border-bg-800 align-top">
                  <td className="py-1.5 pr-2 font-mono text-gray-400">{o.internal_code}</td>
                  <td className="pr-2">{o.client_ref || 'UNKNOWN'}</td>
                  <td className="pr-2 font-mono text-[10px]">{o.business_unit || 'UNKNOWN'}</td>
                  <td className="pr-2">{o.product_service || 'UNKNOWN'}</td>
                  <td className="pr-2 font-mono text-[10px]">{o.record_type || 'sales_opportunity'}</td>
                  <td className="pr-2">{o.source}</td>
                  <td className="pr-2 font-mono text-[10px]">{o.verification_level}</td>
                  <td className="pr-2">
                    <select className="bg-bg-900 border border-bg-700 px-1 py-0.5 text-[11px]" value={o.stage}
                      onChange={(e) => changeStage(o.id, e.target.value)}>
                      {STAGES.map((s) => <option key={s} value={s}>{s}</option>)}
                    </select>
                  </td>
                  <td className="pr-2">{o.next_action || '—'}</td>
                  <td className="pr-2 font-mono text-[10px]">{o.tracking_ref || '—'}</td>
                  <td className="pr-2 font-mono text-[10px]">{o.updated_at || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}
