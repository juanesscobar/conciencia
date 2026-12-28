import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { agentsApi, auditApi, contextPacksApi, costsApi, missionsApi, systemApi, workflowsApi } from '../services/api'
import { ErrorState, LoadingState } from '../components/StateViews'

interface Mission {
  id: string
  name: string
  description?: string
  objective?: string
  type: string
  status: string
  created_at?: string
  completed_at?: string
  evidence_ids?: string[]
  outcome?: Record<string, any>
}

interface CostsSummary {
  total_usd: number
  today_usd: number
  week_usd: number
  total_tokens: number
  records: number
  by_provider: { provider: string; cost_usd: number; calls: number }[]
}

function asList<T>(data: any): T[] {
  if (Array.isArray(data)) return data as T[]
  if (data && Array.isArray(data.items)) return data.items as T[]
  return []
}

function kort(iso: string | undefined | null): string {
  if (!iso) return 'UNKNOWN'
  return iso.replace('T', ' ').slice(0, 19) + ' UTC'
}

function daysAgo(iso: string | undefined | null): string {
  if (!iso) return 'UNKNOWN'
  const t = Date.parse(iso.endsWith('Z') || iso.includes('+') ? iso : iso + 'Z')
  if (Number.isNaN(t)) return 'UNKNOWN'
  const days = Math.max(0, Math.floor((Date.now() - t) / 86400000))
  return days === 0 ? 'hoy' : `hace ${days}d`
}

function sourceLabel(label: string, updatedAt?: number): string {
  return `fuente ${label} · actualizado ${updatedAt ? new Date(updatedAt).toISOString().slice(11, 19) + ' UTC' : 'UNKNOWN'}`
}

function Card({ label, value, detail }: { label: string; value: string; detail?: string }) {
  return (
    <div className="hack-card p-4">
      <p className="text-[10px] font-mono tracking-widest text-gray-500">{label}</p>
      <p className="mt-1 text-2xl font-bold text-primary-400 break-words">{value}</p>
      {detail && <p className="mt-1 text-[10px] text-gray-600 font-mono">{detail}</p>}
    </div>
  )
}

export default function Overview() {
  const missionsQuery = useQuery<any>({
    queryKey: ['overview-missions'],
    queryFn: () => missionsApi.getAll({ limit: 100 }).then((res) => res.data),
    refetchInterval: 30000,
  })
  const healthQuery = useQuery<any>({
    queryKey: ['overview-health'],
    queryFn: () => systemApi.health().then((res) => res.data),
    refetchInterval: 30000,
  })
  const approvalsQuery = useQuery<any>({
    queryKey: ['overview-approvals'],
    queryFn: () => workflowsApi.pendingApprovals().then((res) => res.data),
    refetchInterval: 30000,
  })
  const costsQuery = useQuery<CostsSummary>({
    queryKey: ['overview-costs'],
    queryFn: () => costsApi.summary().then((res) => res.data),
    refetchInterval: 30000,
  })
  const packsQuery = useQuery<any>({
    queryKey: ['overview-context-packs'],
    queryFn: () => contextPacksApi.getAll().then((res) => res.data),
  })
  const agentsQuery = useQuery<any>({
    queryKey: ['overview-agents'],
    queryFn: () => agentsApi.getAll().then((res) => res.data),
    refetchInterval: 30000,
  })
  const auditQuery = useQuery<any>({
    queryKey: ['overview-audit'],
    queryFn: () => auditApi.getAll({ limit: 8 }).then((res) => res.data),
  })

  if (missionsQuery.isLoading) return <LoadingState label="Loading operational overview..." />
  if (missionsQuery.isError) {
    return <ErrorState message="No se pudo consultar el registro de misiones." onRetry={() => missionsQuery.refetch()} />
  }

  const missions = asList<Mission>(missionsQuery.data)
  const approvals = asList<any>(approvalsQuery.data)
  const packs = asList<any>(packsQuery.data)
  const agents = asList<any>(agentsQuery.data)
  const audit = asList<any>(auditQuery.data)

  const activeStatuses = new Set(['running', 'waiting_approval', 'ready', 'planned'])
  const activeMissions = missions.filter((m) => activeStatuses.has(m.status))
  const failedMissions = missions.filter((m) => m.status === 'failed' || m.status === 'blocked')
  const blocked = missions.filter(
    (m) => m.status === 'blocked' || (Array.isArray(m.outcome?.blockers) && m.outcome!.blockers.length > 0),
  )
  const workingAgents = agents.filter((a) => ['working', 'running', 'busy'].includes(String(a.status)))
  const recentMissions = [...missions]
    .sort((a, b) => String(b.created_at ?? '').localeCompare(String(a.created_at ?? '')))
    .slice(0, 8)
  const latestPack = [...packs].sort((a, b) => String(b.created_at ?? '').localeCompare(String(a.created_at ?? '')))[0]
  const costs = costsQuery.data
  const health = healthQuery.data?.status ?? 'UNKNOWN'
  const missionUpdated = missionsQuery.dataUpdatedAt

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-primary-400 tracking-wider">// OVERVIEW</h1>
          <p className="text-xs text-gray-600 font-mono mt-1">
            {sourceLabel('/api/v1/missions + /health + /costs + /workflows', missionUpdated)}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => missionsQuery.refetch()}
            className="px-3 py-1 border border-bg-600 rounded text-xs font-mono text-gray-300 hover:border-primary-500/50"
          >
            REFRESH
          </button>
          <Link
            to="/missions"
            className="px-3 py-1 rounded text-xs font-mono bg-primary-500/15 border border-primary-500/40 text-primary-400"
          >
            ▶ Ejecutar misión
          </Link>
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
        <Card
          label="SERVICE_HEALTH"
          value={String(health).toUpperCase()}
          detail={sourceLabel('/health', healthQuery.dataUpdatedAt)}
        />
        <Card
          label="MISIONES_ACTIVAS"
          value={String(activeMissions.length)}
          detail={`${missions.length} totales · ${sourceLabel('/api/v1/missions', missionUpdated)}`}
        />
        <Card
          label="APPROVALS_PENDIENTES"
          value={approvalsQuery.isError ? 'UNKNOWN' : String(approvals.length)}
          detail={sourceLabel('/api/v1/workflows/runs/pending', approvalsQuery.dataUpdatedAt)}
        />
        <Card
          label="AGENTES_EJECUTANDO"
          value={agentsQuery.isError ? 'UNKNOWN' : String(workingAgents.length)}
          detail={sourceLabel('/api/v1/agents', agentsQuery.dataUpdatedAt)}
        />
        <Card
          label="FALLOS / BLOQUEOS"
          value={String(failedMissions.length)}
          detail="misiones failed o blocked"
        />
        <Card
          label="COSTO_TOTAL"
          value={costs ? `$${Number(costs.total_usd ?? 0).toFixed(4)}` : 'UNKNOWN'}
          detail={costs ? `7d $${Number(costs.week_usd ?? 0).toFixed(4)} · ${costs.records} records` : sourceLabel('/api/v1/costs/summary', costsQuery.dataUpdatedAt)}
        />
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <div className="xl:col-span-2 hack-card p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-semibold text-primary-400 tracking-wider">// MISIONES_RECIENTES</h2>
            <span className="text-[10px] text-gray-600 font-mono">
              {missions.length === 0 ? 'UNKNOWN: sin misiones registradas' : `${missions.length} misiones`}
            </span>
          </div>
          {recentMissions.length === 0 ? (
            <p className="text-xs text-gray-500">Sin misiones en el registro persistente.</p>
          ) : (
            <table className="w-full text-xs">
              <thead>
                <tr className="text-left text-gray-500 border-b border-bg-700">
                  <th className="py-1.5 pr-2">Misión</th>
                  <th className="py-1.5 pr-2">Tipo</th>
                  <th className="py-1.5 pr-2">Estado</th>
                  <th className="py-1.5 pr-2">Evidencia</th>
                  <th className="py-1.5">Creada</th>
                </tr>
              </thead>
              <tbody>
                {recentMissions.map((m) => (
                  <tr key={m.id} className="border-b border-bg-800 align-top">
                    <td className="py-2 pr-2 text-gray-200">{m.name}</td>
                    <td className="py-2 pr-2 text-gray-500">{m.type}</td>
                    <td className="py-2 pr-2">
                      <span className="px-1.5 py-0.5 rounded border border-bg-600 text-[10px] font-mono text-gray-300">
                        {m.status}
                      </span>
                    </td>
                    <td className="py-2 pr-2 text-gray-500">{(m.evidence_ids || []).length}</td>
                    <td className="py-2 text-gray-500 font-mono">{kort(m.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="mt-2 text-[10px] text-gray-600 font-mono">
            {sourceLabel('GET /api/v1/missions/', missionUpdated)} · sin datos DEMO
          </p>
        </div>

        <div className="space-y-4">
          <div className="hack-card p-4">
            <h2 className="text-sm font-semibold text-primary-400 tracking-wider mb-2">// APPROVALS</h2>
            {approvalsQuery.isError ? (
              <p className="text-xs text-gray-500">UNKNOWN — no se pudo consultar approvals.</p>
            ) : approvals.length === 0 ? (
              <p className="text-xs text-gray-500">Sin approvals pendientes.</p>
            ) : (
              <ul className="space-y-2">
                {approvals.slice(0, 5).map((run: any) => (
                  <li key={String(run.id)} className="text-xs border border-bg-700 rounded p-2">
                    <p className="text-gray-200">{run.workflow_name || run.workflow_id || 'workflow'}</p>
                    <p className="text-gray-500 font-mono mt-0.5">{String(run.id).slice(0, 12)} · {kort(run.started_at)}</p>
                  </li>
                ))}
              </ul>
            )}
            <p className="mt-2 text-[10px] text-gray-600 font-mono">
              {sourceLabel('/api/v1/workflows/runs/pending', approvalsQuery.dataUpdatedAt)}
            </p>
          </div>

          <div className="hack-card p-4">
            <h2 className="text-sm font-semibold text-primary-400 tracking-wider mb-2">// BLOCKERS</h2>
            {blocked.length === 0 ? (
              <p className="text-xs text-gray-500">Sin misiones bloqueadas.</p>
            ) : (
              <ul className="space-y-1.5">
                {blocked.slice(0, 5).map((m) => (
                  <li key={m.id} className="text-xs text-gray-300">
                    {m.name}{' '}
                    <span className="text-gray-500 font-mono">
                      {Array.isArray(m.outcome?.blockers) ? `· ${m.outcome!.blockers.length} blocker(s)` : ''}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="hack-card p-4">
          <h2 className="text-sm font-semibold text-primary-400 tracking-wider mb-2">// CONTEXT_PACKS</h2>
          <p className="text-xs text-gray-400">
            Paquetes: {packsQuery.isError ? 'UNKNOWN' : packs.length} · frescura:{' '}
            <span className="text-primary-400">{latestPack ? daysAgo(latestPack.created_at) : 'UNKNOWN'}</span>
          </p>
          {packs.length === 0 ? (
            <p className="mt-2 text-xs text-gray-500">Sin Context Packs registrados.</p>
          ) : (
            <ul className="mt-2 space-y-1.5">
              {[...packs]
                .sort((a, b) => String(b.created_at ?? '').localeCompare(String(a.created_at ?? '')))
                .slice(0, 4)
                .map((p: any) => (
                  <li key={String(p.id)} className="text-xs text-gray-300">
                    {p.title} <span className="text-gray-600 font-mono">· {daysAgo(p.created_at)}</span>
                  </li>
                ))}
            </ul>
          )}
          <p className="mt-2 text-[10px] text-gray-600 font-mono">
            {sourceLabel('/api/v1/context-packs/', packsQuery.dataUpdatedAt)}
          </p>
        </div>

        <div className="hack-card p-4">
          <h2 className="text-sm font-semibold text-primary-400 tracking-wider mb-2">// COSTS</h2>
          {!costs ? (
            <p className="text-xs text-gray-500">UNKNOWN — sin datos de costos.</p>
          ) : (
            <>
              <p className="text-xs text-gray-400">
                Total <span className="text-primary-400 font-mono">${Number(costs.total_usd).toFixed(4)}</span> ·
                7d <span className="text-gray-200 font-mono">${Number(costs.week_usd).toFixed(4)}</span>
              </p>
              <ul className="mt-2 space-y-1">
                {(costs.by_provider || []).slice(0, 4).map((p) => (
                  <li key={p.provider} className="flex justify-between text-xs text-gray-400">
                    <span>{p.provider}</span>
                    <span className="font-mono">${Number(p.cost_usd).toFixed(4)} · {p.calls}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
          <p className="mt-2 text-[10px] text-gray-600 font-mono">
            {sourceLabel('/api/v1/costs/summary', costsQuery.dataUpdatedAt)}
          </p>
        </div>

        <div className="hack-card p-4">
          <h2 className="text-sm font-semibold text-primary-400 tracking-wider mb-2">// ACTIVIDAD</h2>
          {auditQuery.isError || audit.length === 0 ? (
            <p className="text-xs text-gray-500">UNKNOWN — sin eventos de auditoría recientes.</p>
          ) : (
            <ul className="space-y-1.5">
              {audit.slice(0, 6).map((e: any) => (
                <li key={String(e.id)} className="text-xs text-gray-400">
                  <span className="text-gray-200">{e.event_type}</span>{' '}
                  <span className="font-mono text-gray-600">{kort(e.timestamp)}</span>
                </li>
              ))}
            </ul>
          )}
          <p className="mt-2 text-[10px] text-gray-600 font-mono">
            {sourceLabel('/api/v1/audit/', auditQuery.dataUpdatedAt)}
          </p>
        </div>
      </div>
    </div>
  )
}
