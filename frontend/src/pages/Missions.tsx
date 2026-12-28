import { useCallback, useEffect, useState } from 'react'
import { api, contextPacksApi, projectsApi } from '../services/api'

interface Mission {
  id: string
  name: string
  description?: string
  objective: string
  type: string
  status: string
  project_id?: string | null
  context_pack_id?: string | null
  budget?: Record<string, unknown>
  approval_policy?: Record<string, unknown>
  evidence_ids?: string[]
  outcome?: Record<string, unknown>
  created_at?: string
  started_at?: string
  completed_at?: string
}

interface MissionRun {
  id: string
  mission_id: string
  status: string
  workflow_run_id?: string | null
  cost_usd?: Record<string, unknown>
  tokens?: Record<string, unknown>
  error?: string | null
  started_at?: string
  completed_at?: string
}

const MISSION_TYPES = [
  'research', 'software-development', 'code-review', 'debugging', 'architecture',
  'testing', 'devops', 'deployment', 'technical-audit', 'agent-design', 'workflow-design',
  'automation', 'integration', 'data-analysis', 'product-research', 'competitive-research',
  'technical-discovery', 'lead-research', 'technical-proposal',
]

function errMsg(e: any): string {
  return e?.response?.data?.detail || e?.message || 'Error desconocido'
}

export default function Missions() {
  const [items, setItems] = useState<Mission[]>([])
  const [selected, setSelected] = useState<Mission | null>(null)
  const [runs, setRuns] = useState<MissionRun[]>([])
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(false)
  const [showCreate, setShowCreate] = useState(false)
  const [filter, setFilter] = useState('')
  const [projects, setProjects] = useState<any[]>([])
  const [packs, setPacks] = useState<any[]>([])
  const [form, setForm] = useState({
    name: '', objective: '', description: '', type: 'research',
    project_id: '', context_pack_id: '', cost_limit: '',
  })

  const loadMissions = useCallback(async () => {
    try {
      const res = await api.get('/api/v1/missions/?limit=100')
      const data = Array.isArray(res.data) ? res.data : (res.data?.items ?? [])
      setItems(data)
      setSelected((cur) => (cur ? data.find((m: Mission) => m.id === cur.id) ?? cur : cur))
      setError('')
    } catch (e: any) {
      setError(errMsg(e))
    } finally {
      setLoading(false)
    }
  }, [])

  const loadRuns = useCallback(async (missionId: string) => {
    try {
      const res = await api.get(`/api/v1/missions/${missionId}/runs`)
      setRuns(Array.isArray(res.data) ? res.data : [])
    } catch {
      setRuns([])
    }
  }, [])

  useEffect(() => {
    void loadMissions()
    projectsApi.getAll().then((r) => setProjects(Array.isArray(r.data) ? r.data : [])).catch(() => setProjects([]))
    contextPacksApi.getAll().then((r) => setPacks(Array.isArray(r.data) ? r.data : [])).catch(() => setPacks([]))
  }, [loadMissions])

  useEffect(() => {
    if (selected) void loadRuns(selected.id)
  }, [selected, loadRuns])

  async function createMission(e: React.FormEvent) {
    e.preventDefault()
    setError('')
    setNotice('')
    try {
      const budget: Record<string, unknown> = {}
      if (form.cost_limit.trim() !== '') budget.cost_limit = Number(form.cost_limit)
      const body: Record<string, unknown> = {
        name: form.name,
        objective: form.objective,
        description: form.description || undefined,
        type: form.type,
        project_id: form.project_id || undefined,
        context_pack_id: form.context_pack_id || undefined,
      }
      if (Object.keys(budget).length > 0) body.budget = budget
      const res = await api.post('/api/v1/missions/', body)
      setNotice(`Misión creada: ${res.data.name}`)
      setShowCreate(false)
      setForm({ name: '', objective: '', description: '', type: 'research', project_id: '', context_pack_id: '', cost_limit: '' })
      await loadMissions()
      setSelected(res.data)
    } catch (e: any) {
      setError(errMsg(e))
    }
  }

  async function runMission(missionId: string) {
    setRunning(true)
    setError('')
    setNotice('')
    try {
      const res = await api.post(`/api/v1/missions/${missionId}/run`)
      setNotice(`Ejecución ${res.data.status}${res.data.error ? `: ${res.data.error}` : ''}`)
      await loadMissions()
      await loadRuns(missionId)
    } catch (e: any) {
      setError(errMsg(e))
    } finally {
      setRunning(false)
    }
  }

  const filtered = items.filter((m) => {
    const q = filter.trim().toLowerCase()
    if (!q) return true
    return `${m.name} ${m.type} ${m.status} ${m.objective ?? ''}`.toLowerCase().includes(q)
  })

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold text-primary-400">// MISSIONS_REGISTRY</h1>
          <p className="text-[11px] font-mono text-gray-600">fuente /api/v1/missions · {items.length} misiones persistentes</p>
        </div>
        <div className="flex items-center gap-2">
          <input
            aria-label="Buscar misiones"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Buscar por nombre, tipo o estado"
            className="px-2 py-1 text-xs bg-bg-950 border border-bg-700 rounded text-gray-200"
          />
          <button onClick={() => setShowCreate((v) => !v)} className="px-3 py-1 rounded text-xs font-mono border border-primary-500/40 text-primary-400">
            {showCreate ? 'CANCELAR' : '+ NUEVA MISIÓN'}
          </button>
          <button onClick={() => loadMissions()} className="px-3 py-1 border border-bg-600 rounded text-xs font-mono text-gray-300">REFRESH</button>
        </div>
      </div>

      {error && <div role="alert" className="p-3 border border-red-700 text-red-300 text-sm">{error}</div>}
      {notice && <div className="p-3 border border-primary-500/40 text-primary-300 text-xs font-mono">{notice}</div>}

      {showCreate && (
        <form onSubmit={createMission} className="hack-card p-4 grid grid-cols-1 md:grid-cols-2 gap-3">
          <label className="text-xs text-gray-400">Nombre
            <input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="mt-1 w-full px-2 py-1.5 text-sm bg-bg-950 border border-bg-700 rounded text-gray-200" />
          </label>
          <label className="text-xs text-gray-400">Tipo
            <select value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value })} className="mt-1 w-full px-2 py-1.5 text-sm bg-bg-950 border border-bg-700 rounded text-gray-200">
              {MISSION_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
          </label>
          <label className="text-xs text-gray-400 md:col-span-2">Objetivo
            <input required value={form.objective} onChange={(e) => setForm({ ...form, objective: e.target.value })} className="mt-1 w-full px-2 py-1.5 text-sm bg-bg-950 border border-bg-700 rounded text-gray-200" />
          </label>
          <label className="text-xs text-gray-400 md:col-span-2">Descripción
            <input value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} className="mt-1 w-full px-2 py-1.5 text-sm bg-bg-950 border border-bg-700 rounded text-gray-200" />
          </label>
          <label className="text-xs text-gray-400">Proyecto
            <select value={form.project_id} onChange={(e) => setForm({ ...form, project_id: e.target.value })} className="mt-1 w-full px-2 py-1.5 text-sm bg-bg-950 border border-bg-700 rounded text-gray-200">
              <option value="">— sin proyecto —</option>
              {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </label>
          <label className="text-xs text-gray-400">Context Pack
            <select value={form.context_pack_id} onChange={(e) => setForm({ ...form, context_pack_id: e.target.value })} className="mt-1 w-full px-2 py-1.5 text-sm bg-bg-950 border border-bg-700 rounded text-gray-200">
              <option value="">— sin Context Pack —</option>
              {packs.map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}
            </select>
          </label>
          <label className="text-xs text-gray-400">Budget cap USD (opcional)
            <input type="number" step="0.01" min="0" value={form.cost_limit} onChange={(e) => setForm({ ...form, cost_limit: e.target.value })} className="mt-1 w-full px-2 py-1.5 text-sm bg-bg-950 border border-bg-700 rounded text-gray-200" />
          </label>
          <div className="md:col-span-2 flex gap-2 pt-1">
            <button type="submit" className="px-4 py-1.5 rounded text-xs font-mono bg-primary-500/15 border border-primary-500/40 text-primary-400">CREAR MISIÓN</button>
          </div>
        </form>
      )}

      {loading ? <div className="text-gray-400 text-sm">Cargando misiones…</div> : (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="lg:col-span-2 border border-bg-700 rounded overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="text-left text-primary-400 border-b border-bg-700"><th className="p-2">Mission</th><th className="p-2">Type</th><th className="p-2">Status</th><th className="p-2">Evid.</th><th className="p-2">Created</th></tr></thead>
              <tbody>
                {filtered.map((m) => (
                  <tr key={m.id} onClick={() => setSelected(m)} className={`border-b border-bg-800 cursor-pointer hover:bg-bg-800/50 ${selected?.id === m.id ? 'bg-bg-800/60' : ''}`}>
                    <td className="p-2 text-gray-200">{m.name}</td>
                    <td className="p-2 text-gray-400">{m.type}</td>
                    <td className="p-2 text-gray-300">{m.status}</td>
                    <td className="p-2 text-gray-500">{(m.evidence_ids || []).length}</td>
                    <td className="p-2 text-gray-500 font-mono text-xs">{(m.created_at || '').slice(0, 10)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {filtered.length === 0 && !error && <div className="p-4 text-gray-400 text-sm">No missions found.</div>}
          </div>

          <div className="border border-bg-700 rounded p-4">
            {selected ? (
              <div className="space-y-3 text-sm">
                <div className="flex items-start justify-between gap-2">
                  <h2 className="text-primary-400 font-bold break-all">{selected.name}</h2>
                  <button onClick={() => runMission(selected.id)} disabled={running} className="shrink-0 px-2 py-1 rounded text-[11px] font-mono bg-primary-500/15 border border-primary-500/40 text-primary-400 disabled:opacity-50">
                    {running ? 'EJECUTANDO…' : '▶ EJECUTAR'}
                  </button>
                </div>
                <div className="text-xs text-gray-500 font-mono break-all">{selected.id}</div>
                <div><span className="text-gray-500">Status:</span> {selected.status} · {selected.type}</div>
                <div><span className="text-gray-500">Objetivo:</span><p className="text-gray-300">{selected.objective}</p></div>
                {selected.description && <div><span className="text-gray-500">Descripción:</span> <span className="text-gray-300">{selected.description}</span></div>}
                <div className="grid grid-cols-2 gap-1 text-xs text-gray-500">
                  <div>Creada: {selected.created_at || '—'}</div>
                  <div>Iniciada: {selected.started_at || '—'}</div>
                  <div>Completada: {selected.completed_at || '—'}</div>
                  <div>Context Pack: {selected.context_pack_id ? String(selected.context_pack_id).slice(0, 12) : '—'}</div>
                </div>
                <div><span className="text-gray-500 text-xs">Budget:</span><pre className="whitespace-pre-wrap text-xs bg-bg-950 p-2 rounded">{JSON.stringify(selected.budget || {}, null, 2)}</pre></div>
                <div><span className="text-gray-500 text-xs">Outcome:</span><pre className="whitespace-pre-wrap text-xs bg-bg-950 p-2 rounded max-h-56 overflow-auto">{JSON.stringify(selected.outcome || {}, null, 2)}</pre></div>
                <div><span className="text-gray-500 text-xs">Evidence:</span><pre className="whitespace-pre-wrap text-xs bg-bg-950 p-2 rounded max-h-32 overflow-auto">{JSON.stringify(selected.evidence_ids || [], null, 2)}</pre></div>
                <div>
                  <span className="text-gray-500 text-xs">Ejecuciones ({runs.length}):</span>
                  {runs.length === 0 ? <p className="text-xs text-gray-500 mt-1">Sin ejecuciones registradas.</p> : (
                    <ul className="mt-1 space-y-1.5">
                      {runs.map((r) => (
                        <li key={r.id} className="text-xs border border-bg-700 rounded p-2">
                          <div className="flex justify-between gap-2">
                            <span className="text-gray-300">{r.status}</span>
                            <span className="font-mono text-gray-500">{String(r.id).slice(0, 10)}</span>
                          </div>
                          <div className="text-gray-500 font-mono mt-0.5">
                            cost {JSON.stringify(r.cost_usd || {})} · tokens {JSON.stringify(r.tokens || {})}
                          </div>
                          {r.error && <div className="text-red-300 mt-0.5 break-all">{r.error}</div>}
                          <div className="text-gray-600 mt-0.5">{(r.started_at || '').slice(0, 19)} → {(r.completed_at || '…').slice(0, 19)}</div>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            ) : <p className="text-gray-400 text-sm">Seleccioná una misión para ver detalle, ejecuciones y evidencia.</p>}
          </div>
        </div>
      )}
    </div>
  )
}
