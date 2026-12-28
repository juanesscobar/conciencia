import { useEffect, useState } from 'react'
import { ciaApi } from '../services/api'

function fmt(v: any): string {
  if (v === null || v === undefined || v === '') return 'UNKNOWN'
  return String(v)
}

function errMsg(e: any): string {
  return e?.response?.data?.detail || e?.message || 'Error desconocido'
}

export default function Cia() {
  const [overview, setOverview] = useState<any>(null)
  const [prospects, setProspects] = useState<any[]>([])
  const [prospectTotal, setProspectTotal] = useState<number>(0)
  const [campaigns, setCampaigns] = useState<any>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    Promise.all([
      ciaApi.overview().then((r) => r.data),
      ciaApi.leadhunter({ limit: 25 }).then((r) => r.data).catch(() => null),
    ])
      .then(([ov, leads]) => {
        setOverview(ov)
        setCampaigns(ov?.meta ?? null)
        if (leads) {
          setProspects(Array.isArray(leads.items) ? leads.items : [])
          setProspectTotal(Number(leads.total ?? 0))
        }
      })
      .catch((e) => setError(errMsg(e)))
      .finally(() => setLoading(false))
  }, [])

  if (loading) return <div className="text-sm text-gray-400">Cargando CIA / LeadHunter (read-only)…</div>
  if (error) return <div role="alert" className="p-3 border border-red-700 text-red-300 text-sm">{error}</div>

  const lh = overview?.leadhunter ?? {}
  const meta = campaigns ?? {}
  const account = meta.account ?? {}
  const campaignRows = Array.isArray(meta.campaigns) ? meta.campaigns : []

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-primary-400">// CIA · COMMERCIAL INTELLIGENCE</h1>
        <p className="text-[11px] font-mono text-gray-600 mt-1">
          read-only · fuente /api/v1/cia/overview · generado {overview?.generated_at || 'UNKNOWN'} · sin envíos ni activaciones
        </p>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div className="hack-card p-4">
          <p className="text-[10px] font-mono tracking-widest text-gray-500">LEADHUNTER_TOTAL</p>
          <p className="mt-1 text-2xl font-bold text-primary-400">{fmt(lh.total)}</p>
          <p className="mt-1 text-[10px] text-gray-600 font-mono">leads brutos · no todos verificados</p>
        </div>
        <div className="hack-card p-4">
          <p className="text-[10px] font-mono tracking-widest text-gray-500">CON_CONTACTO</p>
          <p className="mt-1 text-2xl font-bold text-primary-400">{fmt(lh.with_contact)}</p>
          <p className="mt-1 text-[10px] text-gray-600 font-mono">cobertura {fmt(lh.contact_coverage_pct)}%</p>
        </div>
        <div className="hack-card p-4">
          <p className="text-[10px] font-mono tracking-widest text-gray-500">EMPRESAS_ÚNICAS</p>
          <p className="mt-1 text-2xl font-bold text-primary-400">{fmt(lh.unique_companies)}</p>
          <p className="mt-1 text-[10px] text-gray-600 font-mono">dedup por nombre</p>
        </div>
        <div className="hack-card p-4">
          <p className="text-[10px] font-mono tracking-widest text-gray-500">META_SNAPSHOT</p>
          <p className="mt-1 text-lg font-bold text-primary-400">{meta.available ? fmt(account.account_status) : 'UNKNOWN'}</p>
          <p className="mt-1 text-[10px] text-gray-600 font-mono break-all">
            {meta.available ? `${fmt(account.name)} · ${fmt(account.currency)}` : meta.error || 'snapshot no disponible'}
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="hack-card p-4">
          <h2 className="text-sm font-semibold text-primary-400 tracking-wider mb-2">// TOP_INDUSTRIAS</h2>
          {Object.keys(lh.top_industries || {}).length === 0 ? <p className="text-xs text-gray-500">UNKNOWN — sin datos de industria.</p> : (
            <ul className="space-y-1 text-xs">
              {Object.entries(lh.top_industries || {}).map(([k, v]) => (
                <li key={k} className="flex justify-between text-gray-400"><span>{k}</span><span className="font-mono text-gray-300">{String(v)}</span></li>
              ))}
            </ul>
          )}
        </div>
        <div className="hack-card p-4">
          <h2 className="text-sm font-semibold text-primary-400 tracking-wider mb-2">// TOP_REGIONES</h2>
          {Object.keys(lh.top_regions || {}).length === 0 ? <p className="text-xs text-gray-500">UNKNOWN — sin datos de región.</p> : (
            <ul className="space-y-1 text-xs">
              {Object.entries(lh.top_regions || {}).map(([k, v]) => (
                <li key={k} className="flex justify-between text-gray-400"><span>{k}</span><span className="font-mono text-gray-300">{String(v)}</span></li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <div className="hack-card p-4">
        <div className="flex items-center justify-between mb-2">
          <h2 className="text-sm font-semibold text-primary-400 tracking-wider">// CAMPAÑAS (SNAPSHOT READ-ONLY)</h2>
          <span className="text-[10px] font-mono text-gray-600">{campaignRows.length} campañas · {fmt(meta.paused_count)} pausadas</span>
        </div>
        {!meta.available ? (
          <p className="text-xs text-gray-500">Snapshot no disponible: {fmt(meta.error)}</p>
        ) : campaignRows.length === 0 ? (
          <p className="text-xs text-gray-500">Sin campañas en el snapshot.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead><tr className="text-left text-gray-500 border-b border-bg-700"><th className="py-1.5 pr-2">Campaña</th><th className="py-1.5 pr-2">Estado</th><th className="py-1.5 pr-2">Objetivo</th><th className="py-1.5 pr-2">Presupuesto</th><th className="py-1.5">Restante</th></tr></thead>
              <tbody>
                {campaignRows.map((c: any) => (
                  <tr key={String(c.id)} className="border-b border-bg-800 text-gray-400">
                    <td className="py-1.5 pr-2 text-gray-200">{fmt(c.name)}</td>
                    <td className="py-1.5 pr-2">{fmt(c.effective_status || c.status)}</td>
                    <td className="py-1.5 pr-2">{fmt(c.objective)}</td>
                    <td className="py-1.5 pr-2 font-mono">{fmt(c.lifetime_budget || c.daily_budget)}</td>
                    <td className="py-1.5 font-mono">{fmt(c.budget_remaining)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="mt-2 text-[10px] text-gray-600 font-mono">fuente /api/v1/cia/campaigns · snapshot v10 etiquetado</p>
      </div>

      <div className="hack-card p-4">
        <div className="flex items-center justify-between mb-2">
          <h2 className="text-sm font-semibold text-primary-400 tracking-wider">// PROSPECTOS (MUESTRA)</h2>
          <span className="text-[10px] font-mono text-gray-600">{prospects.length} de {prospectTotal} · orden por score</span>
        </div>
        {prospects.length === 0 ? (
          <p className="text-xs text-gray-500">UNKNOWN — sin prospectos disponibles.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead><tr className="text-left text-gray-500 border-b border-bg-700"><th className="py-1.5 pr-2">Empresa</th><th className="py-1.5 pr-2">Industria</th><th className="py-1.5 pr-2">Región</th><th className="py-1.5 pr-2">Estado</th><th className="py-1.5 pr-2">Score</th><th className="py-1.5">Contacto</th></tr></thead>
              <tbody>
                {prospects.map((lead: any) => (
                  <tr key={String(lead.id)} className="border-b border-bg-800 text-gray-400">
                    <td className="py-1.5 pr-2 text-gray-200">{fmt(lead.company)}</td>
                    <td className="py-1.5 pr-2">{fmt(lead.industry)}</td>
                    <td className="py-1.5 pr-2">{fmt(lead.region || lead.city)}</td>
                    <td className="py-1.5 pr-2">{fmt(lead.status)}</td>
                    <td className="py-1.5 pr-2 font-mono">{fmt(lead.score)}</td>
                    <td className="py-1.5 font-mono">{lead.email ? 'email' : ''}{lead.phone ? ' tel' : ''}{lead.website ? ' web' : ''}{!lead.email && !lead.phone && !lead.website ? '—' : ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="mt-2 text-[10px] text-gray-600 font-mono">fuente /api/v1/cia/leadhunter · lead bruto ≠ empresa verificada · sin envíos automáticos</p>
      </div>
    </div>
  )
}
