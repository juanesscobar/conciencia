import { useQuery } from '@tanstack/react-query'
import { LoadingState, ErrorState, EmptyState } from '../components/StateViews'
import { actionCenterApi } from '../services/api'

export default function ActionCenter() {
  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['action-center'],
    queryFn: () => actionCenterApi.get().then(r => r.data),
    refetchInterval: 10000,
  })
  if (isLoading) return <LoadingState label="Loading Action Center..." />
  if (isError) return <ErrorState message="No se pudo cargar Action Center." onRetry={() => refetch()} />
  const items = data?.items || []
  return (
    <div>
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold text-primary-400 tracking-wider">// ACTION CENTER</h1>
          <p className="text-xs text-gray-600 font-mono mt-1">tareas + señales + approvals · fuente real, timestamp y verificación</p>
        </div>
        <span className="text-xs font-mono text-gray-500">{data?.verification || 'UNKNOWN'} · {data?.generated_at}</span>
      </div>
      {items.length === 0 ? (
        <EmptyState title="Sin acciones pendientes" message="No hay tareas abiertas, señales nuevas ni aprobaciones pendientes." />
      ) : (
        <div className="space-y-3">
          {items.map((item: any) => (
            <div key={item.kind + item.id} className="hack-card p-4">
              <div className="flex items-start justify-between gap-4">
                <div>
                  <span className="text-[10px] uppercase text-primary-400 font-mono">{item.kind} · {item.source}</span>
                  <h3 className="text-sm font-semibold text-gray-200 mt-1">{item.title}</h3>
                  {item.description && <p className="text-xs text-gray-500 mt-1">{item.description}</p>}
                  <p className="text-[10px] text-gray-600 font-mono mt-2">prio {item.priority} · status {item.status} · {item.timestamp}</p>
                </div>
                <span className="text-xs text-yellow-400 font-mono">{item.next_action}</span>
              </div>
            </div>
          ))}
        </div>
      )}
      <div className="mt-6 text-[10px] text-gray-600 font-mono">
        Indicadores: {data?.summary ? JSON.stringify(data.summary) : 'N/A'}
      </div>
    </div>
  )
}
