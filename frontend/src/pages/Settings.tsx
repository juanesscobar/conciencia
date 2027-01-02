import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { settingsApi, whatsappApi, emailApi, mcpApi, leadsApi, agentsApi } from '../services/api'
import { useState, useEffect } from 'react'
import { useAuth } from '../contexts/AuthContext'

const PROVIDERS = [
  { id: 'deepseek', label: 'DeepSeek', defaultModel: 'deepseek-chat', defaultBase: 'https://api.deepseek.com', envKey: 'DEEPSEEK_API_KEY' },
  { id: 'openai', label: 'OpenAI', defaultModel: 'gpt-4o-mini', defaultBase: 'https://api.openai.com/v1', envKey: 'OPENAI_API_KEY' },
  { id: 'anthropic', label: 'Anthropic', defaultModel: 'claude-sonnet-4-20250514', defaultBase: '', envKey: 'ANTHROPIC_API_KEY' },
  { id: 'google', label: 'Google', defaultModel: 'gemini-2.0-flash', defaultBase: 'https://generativelanguage.googleapis.com/v1beta/openai', envKey: 'GOOGLE_API_KEY' },
  { id: 'openrouter', label: 'OpenRouter', defaultModel: 'deepseek/deepseek-chat', defaultBase: 'https://openrouter.ai/api/v1', envKey: 'OPENROUTER_API_KEY' },
  { id: 'nebius', label: 'Nebius Token Factory', defaultModel: 'nvidia/Nemotron-3_5-Lightning', defaultBase: 'https://api.tokenfactory.nebius.com/v1', envKey: 'NEBIUS_API_KEY' },
  { id: 'ollama', label: 'Ollama (local)', defaultModel: 'llama3.2', defaultBase: 'http://localhost:11434/v1', envKey: '' },
]

function Card({ title, subtitle, children }: { title: string; subtitle?: string; children: React.ReactNode }) {
  return (
    <div className="bg-bg-900 border border-bg-700 rounded-lg p-5">
      <h2 className="text-sm font-bold text-primary-400 tracking-wider">// {title}</h2>
      {subtitle && <p className="text-xs text-gray-500 mt-1 mb-4">{subtitle}</p>}
      {!subtitle && <div className="mb-4" />}
      {children}
    </div>
  )
}

function StatusBadge({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span className={`inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded border ${ok ? 'text-primary-400 border-primary-500/40 bg-primary-500/10' : 'text-yellow-400 border-yellow-500/40 bg-yellow-500/10'}`}>
      <span className={`w-1.5 h-1.5 rounded-full ${ok ? 'bg-primary-400' : 'bg-yellow-400'} animate-blink`}></span>
      {label}
    </span>
  )
}

export default function Settings() {
  const queryClient = useQueryClient()
  const { user } = useAuth()
  const isAdmin = user?.role === 'admin' || user?.role === 'ceo' || user?.role === 'owner'

  const { data: integrations } = useQuery({
    queryKey: ['integrations'],
    queryFn: () => settingsApi.integrations().then(res => res.data),
  })

  // ---- GitHub ----
  const [ghToken, setGhToken] = useState('')
  const [ghMsg, setGhMsg] = useState('')
  const saveGh = useMutation({
    mutationFn: () => settingsApi.set('GITHUB_TOKEN', ghToken),
    onSuccess: () => { setGhToken(''); setGhMsg('Token GitHub guardado'); queryClient.invalidateQueries({ queryKey: ['integrations'] }); setTimeout(() => setGhMsg(''), 4000) },
    onError: (e: any) => { setGhMsg(e.response?.data?.detail || 'Error al guardar'); setTimeout(() => setGhMsg(''), 5000) },
  })
  const testGh = useMutation({
    mutationFn: () => settingsApi.githubTest(),
    onSuccess: (r: any) => setGhMsg(r.data.ok ? `GitHub OK: @${r.data.login}` : `GitHub: ${r.data.error}`),
  })

  // ---- LLM Harness (multi-provider) ----
  const { data: providersStatus } = useQuery({
    queryKey: ['providers-status'],
    queryFn: () => settingsApi.getProviders().then(res => res.data),
  })

  const [providerKeys, setProviderKeys] = useState<Record<string, string>>({})
  const [preferredProvider, setPreferredProvider] = useState('deepseek')
  const [fallbackProviders, setFallbackProviders] = useState<string[]>([])
  const [llmMsg, setLlmMsg] = useState('')
  const [llmTestResult, setLlmTestResult] = useState<any>(null)

  const saveProviderKey = useMutation({
    mutationFn: async ({ provider, key }: { provider: string; key: string }) => {
      const p = PROVIDERS.find(x => x.id === provider)!
      await settingsApi.set(p.envKey, key.trim())
    },
    onSuccess: (_, vars) => {
      setProviderKeys(prev => ({ ...prev, [vars.provider]: '' }))
      setLlmMsg(`API key de ${vars.provider} guardada`)
      queryClient.invalidateQueries({ queryKey: ['providers-status'] })
      queryClient.invalidateQueries({ queryKey: ['integrations'] })
      setTimeout(() => setLlmMsg(''), 4000)
    },
    onError: (e: any) => {
      setLlmMsg(e.response?.data?.detail || 'Error al guardar')
      setTimeout(() => setLlmMsg(''), 5000)
    },
  })

  const saveHarnessConfig = useMutation({
    mutationFn: async () => {
      await settingsApi.set('LLM_PROVIDER', preferredProvider)
      await settingsApi.set('LLM_FALLBACK_PROVIDERS', JSON.stringify(fallbackProviders))
    },
    onSuccess: () => {
      setLlmMsg('Configuración del harness guardada')
      queryClient.invalidateQueries({ queryKey: ['integrations'] })
      setTimeout(() => setLlmMsg(''), 4000)
    },
    onError: (e: any) => {
      setLlmMsg(e.response?.data?.detail || 'Error al guardar')
      setTimeout(() => setLlmMsg(''), 5000)
    },
  })

  const testLlm = useMutation({
    mutationFn: ({ provider, key }: { provider: string; key?: string }) => {
      const p = PROVIDERS.find(x => x.id === provider)!
      return settingsApi.llmTest({
        provider,
        api_key: key?.trim() || undefined,
        model: p.defaultModel,
        base_url: p.defaultBase || undefined,
      })
    },
    onSuccess: (r: any) => setLlmTestResult(r.data),
    onError: (e: any) => setLlmTestResult({ ok: false, error: e.response?.data?.detail || 'Error de conexión' }),
  })

  const toggleFallback = (providerId: string) => {
    setFallbackProviders(prev =>
      prev.includes(providerId)
        ? prev.filter(p => p !== providerId)
        : [...prev, providerId]
    )
  }

  // ---- Lead Hunter ----
  const [lhCron, setLhCron] = useState('')
  const [lhBbox, setLhBbox] = useState('')
  const [lhScope, setLhScope] = useState('bbox')
  // Search Geography (spec §7-9): país default PY, allowlist, scope explícito
  const [geoCountry, setGeoCountry] = useState('')
  const [geoAllowed, setGeoAllowed] = useState('')
  const [geoRegion, setGeoRegion] = useState('')
  const [geocity, setGeocity] = useState('')
  const [geoSearchScope, setGeoSearchScope] = useState('')
  const [lhMsg, setLhMsg] = useState('')
  // ---- Ranking & Scoring (Fase 4, spec §15/§16) ----
  const [rankWeights, setRankWeights] = useState('')
  const [rankMsg, setRankMsg] = useState('')
  const { data: rankData } = useQuery({
    queryKey: ['ranking-weights'],
    queryFn: () => leadsApi.rankingWeights().then(res => res.data),
  })
  useEffect(() => {
    if (rankData && !rankWeights) setRankWeights(JSON.stringify(rankData, null, 2))
  }, [rankData, rankWeights])
  const saveRank = useMutation({
    mutationFn: () => {
      let parsed: any
      try { parsed = JSON.parse(rankWeights) } catch { throw new Error('JSON inválido') }
      return leadsApi.rankingWeightsSave(parsed)
    },
    onSuccess: () => { setRankMsg('Pesos guardados — aplican a búsquedas y detalles'); queryClient.invalidateQueries({ queryKey: ['ranking-weights'] }); setTimeout(() => setRankMsg(''), 5000) },
    onError: (e: any) => { setRankMsg(e.response?.data?.detail || e.message || 'Error al guardar'); setTimeout(() => setRankMsg(''), 6000) },
  })
  // ---- Semantic Search (Fase 5, spec §14) ----
  const [embEnabled, setEmbEnabled] = useState('')
  const [embModel, setEmbModel] = useState('')
  const [embProvider, setEmbProvider] = useState('')
  const [embBackend, setEmbBackend] = useState('')
  const [embBaseUrl, setEmbBaseUrl] = useState('')
  const { data: semStatus } = useQuery({
    queryKey: ['semantic-status'],
    queryFn: () => leadsApi.semanticStatus().then(res => res.data),
  })
  const saveLh = useMutation({
    mutationFn: () => Promise.all([
      settingsApi.set('LEADHUNTER_CRON', lhCron.trim()),
      settingsApi.set('LEADHUNTER_BBOX', lhBbox.trim()),
      settingsApi.set('LEADHUNTER_SCOPE', lhScope),
      ...(geoCountry.trim() ? [settingsApi.set('SEARCH_DEFAULT_COUNTRY', geoCountry.trim().toUpperCase())] : []),
      ...(geoAllowed.trim() ? [settingsApi.set('SEARCH_ALLOWED_COUNTRIES', geoAllowed.trim().toUpperCase())] : []),
      ...(geoRegion.trim() ? [settingsApi.set('SEARCH_DEFAULT_REGION', geoRegion.trim())] : []),
      ...(geocity.trim() ? [settingsApi.set('SEARCH_DEFAULT_CITY', geocity.trim())] : []),
      ...(geoSearchScope ? [settingsApi.set('SEARCH_SCOPE', geoSearchScope)] : []),
      ...(embEnabled ? [settingsApi.set('EMBEDDING_ENABLED', embEnabled)] : []),
      ...(embModel.trim() ? [settingsApi.set('EMBEDDING_MODEL', embModel.trim())] : []),
      ...(embProvider ? [settingsApi.set('EMBEDDING_PROVIDER', embProvider)] : []),
      ...(embBackend ? [settingsApi.set('EMBEDDING_BACKEND', embBackend)] : []),
      ...(embBaseUrl.trim() ? [settingsApi.set('EMBEDDING_BASE_URL', embBaseUrl.trim())] : []),
    ]),
    onSuccess: () => { setLhMsg('Config de Lead Hunter guardada'); queryClient.invalidateQueries({ queryKey: ['integrations'] }); queryClient.invalidateQueries({ queryKey: ['semantic-status'] }); setTimeout(() => setLhMsg(''), 4000) },
    onError: (e: any) => { setLhMsg(e.response?.data?.detail || 'Error al guardar'); setTimeout(() => setLhMsg(''), 5000) },
  })

  // ---- Agent Runtimes (Fase 9: multi-runtime CLI) ----
  const { data: rtConfigs, refetch: rtRefetch } = useQuery({
    queryKey: ['agent-runtimes-config'],
    queryFn: () => agentsApi.runtimeConfigs().then(res => res.data),
  })
  const [rtEdit, setRtEdit] = useState<Record<string, any>>({})
  const [rtMsg, setRtMsg] = useState('')
  const saveRuntimes = useMutation({
    mutationFn: () => agentsApi.runtimeConfigsSave(
      (rtConfigs || []).map((c: any) => ({
        name: c.name,
        enabled: (rtEdit[c.name]?.enabled ?? c.enabled),
        command: (rtEdit[c.name]?.command ?? c.command),
        cwd: (rtEdit[c.name]?.cwd ?? c.cwd),
        timeout_s: Number(rtEdit[c.name]?.timeout_s ?? c.timeout_s),
      })),
    ),
    onSuccess: () => { setRtMsg('Runtimes guardados — los CLI externos solo corren si están habilitados'); rtRefetch(); setRtEdit({}); setTimeout(() => setRtMsg(''), 5000) },
    onError: (e: any) => { setRtMsg(e.response?.data?.detail || e.message || 'Error al guardar'); setTimeout(() => setRtMsg(''), 6000) },
  })

  // ---- Email (SMTP) ----
  const [smtpHost, setSmtpHost] = useState('')
  const [smtpPort, setSmtpPort] = useState('')
  const [smtpUser, setSmtpUser] = useState('')
  const [smtpPass, setSmtpPass] = useState('')
  const [smtpFrom, setSmtpFrom] = useState('')
  const [smtpMsg, setSmtpMsg] = useState('')
  const [smtpTestResult, setSmtpTestResult] = useState<any>(null)

  const saveSmtp = useMutation({
    mutationFn: () => Promise.all([
      settingsApi.set('SMTP_HOST', smtpHost.trim()),
      settingsApi.set('SMTP_PORT', smtpPort.trim() || '587'),
      settingsApi.set('SMTP_USER', smtpUser.trim()),
      settingsApi.set('SMTP_FROM', smtpFrom.trim()),
      ...(smtpPass.trim() ? [settingsApi.set('SMTP_PASS', smtpPass.trim())] : []),
    ]),
    onSuccess: () => { setSmtpPass(''); setSmtpMsg('Configuración de email guardada'); queryClient.invalidateQueries({ queryKey: ['integrations'] }); setTimeout(() => setSmtpMsg(''), 4000) },
    onError: (e: any) => { setSmtpMsg(e.response?.data?.detail || 'Error al guardar'); setTimeout(() => setSmtpMsg(''), 5000) },
  })

  const testSmtp = useMutation({
    mutationFn: () => settingsApi.emailTest({ to_email: smtpFrom.trim() || undefined }),
    onSuccess: (r: any) => setSmtpTestResult(r.data),
    onError: (e: any) => setSmtpTestResult({ sent: false, error: e.response?.data?.detail || 'Error al probar' }),
  })

  // ---- Email multi-proveedor (MCP) ----
  const { data: emailAccounts, refetch: emailRefetch } = useQuery({
    queryKey: ['email-accounts'],
    queryFn: () => emailApi.accounts().then(res => res.data),
  })
  const { data: emailProviders } = useQuery({
    queryKey: ['email-providers'],
    queryFn: () => emailApi.providers().then(res => res.data),
  })
  const [accForm, setAccForm] = useState({ name: '', provider: 'gmail', email: '', password: '', from_name: '' })
  const [accMsg, setAccMsg] = useState('')
  const [inboxFor, setInboxFor] = useState<string | null>(null)
  const [testResults, setTestResults] = useState<Record<string, any>>({})

  const createAcc = useMutation({
    mutationFn: () => emailApi.create(accForm),
    onSuccess: () => { setAccForm({ name: '', provider: 'gmail', email: '', password: '', from_name: '' }); setAccMsg('Cuenta creada'); emailRefetch(); setTimeout(() => setAccMsg(''), 4000) },
    onError: (e: any) => { setAccMsg(e.response?.data?.detail || 'Error al crear cuenta'); setTimeout(() => setAccMsg(''), 5000) },
  })
  const deleteAcc = useMutation({
    mutationFn: (id: string) => emailApi.delete(id),
    onSuccess: () => emailRefetch(),
  })
  const testAcc = useMutation({
    mutationFn: (id: string) => emailApi.test(id),
    onSuccess: (r: any, id: string) => setTestResults(prev => ({ ...prev, [id]: r.data })),
    onError: (e: any, id: string) => setTestResults(prev => ({ ...prev, [id]: { imap: false, smtp: false, error: e.response?.data?.detail || 'Error' } })),
  })

  const { data: inboxData } = useQuery({
    queryKey: ['email-inbox', inboxFor],
    queryFn: () => emailApi.inbox(inboxFor!).then(res => res.data),
    enabled: !!inboxFor,
  })

  // ---- MCP / Tool Registry ----
  const { data: mcpServers } = useQuery({
    queryKey: ['mcp-servers'],
    queryFn: () => mcpApi.servers().then(res => res.data),
  })
  const [mcpToolsFor, setMcpToolsFor] = useState<string | null>(null)
  const { data: mcpTools } = useQuery({
    queryKey: ['mcp-tools', mcpToolsFor],
    queryFn: () => mcpApi.tools(mcpToolsFor!).then(res => res.data),
    enabled: !!mcpToolsFor,
  })

  // ---- WhatsApp Business ----
  const [waModal, setWaModal] = useState(false)
  const [waMsg, setWaMsg] = useState('')
  const { data: wa, refetch: waRefetch } = useQuery({
    queryKey: ['wa-status'],
    queryFn: () => whatsappApi.status().then(res => res.data),
    refetchInterval: waModal ? 2500 : 8000,
  })

  const waConnect = useMutation({
    mutationFn: () => whatsappApi.connect(),
    onSuccess: (r: any) => {
      if (r.data?.ok) { setWaModal(true); waRefetch() }
      else setWaMsg(r.data?.error || 'Error al conectar')
    },
  })

  const waDisconnect = useMutation({
    mutationFn: () => whatsappApi.disconnect(),
    onSuccess: () => { setWaModal(false); waRefetch() },
  })

  const gh = integrations?.github
  const llm = integrations?.llm
  const lh = integrations?.leadhunter
  const email = integrations?.email

  return (
    <div>
      <div className="mb-6">
        <h1 className="text-2xl font-bold text-primary-400 tracking-wider">// CONFIGURACIÓN · INTEGRACIONES</h1>
        <p className="text-sm text-gray-500 mt-1">Conexiones por API agrupadas: GitHub, proveedor IA y Lead Hunter</p>
      </div>

      {!isAdmin && (
        <div className="bg-yellow-500/10 border border-yellow-500/40 text-yellow-400 text-sm rounded-lg p-4 mb-6">
          ⚠️ Solo el admin (Iron Toto) puede modificar integraciones.
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* GitHub */}
        <Card title="GITHUB" subtitle="Sincronización de repos, commits y PRs">
          <div className="flex items-center justify-between mb-4">
            <StatusBadge ok={!!gh?.configured} label={gh?.configured ? `Conectado · @${gh?.username}` : 'Sin token'} />
            <button
              onClick={() => testGh.mutate()}
              disabled={!gh?.configured || testGh.isPending}
              className="text-xs px-3 py-1.5 rounded border border-bg-600 text-primary-400 hover:border-primary-500/50 transition-colors disabled:opacity-40"
            >
              {testGh.isPending ? 'Probando...' : 'Probar conexión'}
            </button>
          </div>
          <label className="text-xs text-gray-500 uppercase tracking-wider">Token (PAT)</label>
          <input
            type="password"
            value={ghToken}
            onChange={e => setGhToken(e.target.value)}
            placeholder="ghp_..."
            className="w-full mt-1 px-3 py-2 bg-bg-950 border border-bg-700 rounded text-sm text-gray-200 focus:outline-none focus:border-primary-500/50"
          />
          <div className="flex justify-end mt-3">
            <button
              onClick={() => saveGh.mutate()}
              disabled={!ghToken.trim() || saveGh.isPending || !isAdmin}
              className="px-4 py-2 text-sm bg-primary-500/10 text-primary-400 border border-primary-500/40 rounded-lg hover:bg-primary-500/20 transition-all disabled:opacity-40"
            >
              Guardar token
            </button>
          </div>
          {ghMsg && <p className="text-xs text-gray-400 mt-2">{ghMsg}</p>}
        </Card>

        {/* LLM Harness (multi-provider) */}
        <Card title="LLM HARNESS" subtitle="Motor multimodal con fallback, cost tracking y routing inteligente">
          <div className="flex items-center gap-2 mb-4">
            <StatusBadge ok={!!llm?.configured} label={llm?.configured ? `Activo · ${llm?.provider} · ${llm?.model}` : 'Modo simulado'} />
          </div>

          <div className="mb-4">
            <label className="text-xs text-gray-500 uppercase tracking-wider">Provider preferido</label>
            <select
              value={preferredProvider}
              onChange={e => setPreferredProvider(e.target.value)}
              className="w-full mt-1 px-3 py-2 bg-bg-950 border border-bg-700 rounded text-sm text-gray-200 focus:outline-none focus:border-primary-500/50"
            >
              {PROVIDERS.map(p => (
                <option key={p.id} value={p.id}>
                  {p.label} {providersStatus?.[p.id]?.configured ? '✓' : ''}
                </option>
              ))}
            </select>
          </div>

          <div className="mb-4">
            <label className="text-xs text-gray-500 uppercase tracking-wider mb-2 block">Fallback providers (orden de prioridad)</label>
            <div className="flex flex-wrap gap-2">
              {PROVIDERS.filter(p => p.id !== preferredProvider).map(p => (
                <button
                  key={p.id}
                  onClick={() => toggleFallback(p.id)}
                  disabled={!isAdmin}
                  className={`px-3 py-1.5 text-xs rounded-lg border transition-all disabled:opacity-40 ${
                    fallbackProviders.includes(p.id)
                      ? 'bg-primary-500/20 text-primary-400 border-primary-500/50'
                      : 'border-bg-600 text-gray-500 hover:border-primary-500/30'
                  }`}
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>

          <div className="flex justify-end mb-4">
            <button
              onClick={() => saveHarnessConfig.mutate()}
              disabled={saveHarnessConfig.isPending || !isAdmin}
              className="px-4 py-2 text-sm bg-primary-500/10 text-primary-400 border border-primary-500/40 rounded-lg hover:bg-primary-500/20 transition-all disabled:opacity-40"
            >
              Guardar configuración
            </button>
          </div>

          <div className="space-y-3">
            {PROVIDERS.map(p => {
              const status = providersStatus?.[p.id]
              const isConfigured = status?.configured || false
              return (
                <div key={p.id} className="bg-bg-950/60 border border-bg-800 rounded-lg p-3">
                  <div className="flex items-center justify-between mb-2">
                    <div className="flex items-center gap-2">
                      <StatusBadge ok={isConfigured} label={isConfigured ? 'Configurado' : 'Sin key'} />
                      <span className="text-sm text-gray-300 font-medium">{p.label}</span>
                    </div>
                    <button
                      onClick={() => testLlm.mutate({ provider: p.id, key: providerKeys[p.id] })}
                      disabled={testLlm.isPending || !isAdmin}
                      className="text-xs px-2 py-1 rounded border border-bg-600 text-primary-400 hover:border-primary-500/50 transition-colors disabled:opacity-40"
                    >
                      Test
                    </button>
                  </div>
                  {p.envKey && (
                    <div className="flex gap-2">
                      <input
                        type="password"
                        value={providerKeys[p.id] || ''}
                        onChange={e => setProviderKeys(prev => ({ ...prev, [p.id]: e.target.value }))}
                        placeholder={isConfigured ? '•••••••• (configurada)' : 'sk-...'}
                        className="flex-1 px-3 py-1.5 bg-bg-950 border border-bg-700 rounded text-xs text-gray-200 focus:outline-none focus:border-primary-500/50"
                      />
                      <button
                        onClick={() => saveProviderKey.mutate({ provider: p.id, key: providerKeys[p.id] || '' })}
                        disabled={!providerKeys[p.id]?.trim() || saveProviderKey.isPending || !isAdmin}
                        className="px-3 py-1.5 text-xs bg-primary-500/10 text-primary-400 border border-primary-500/40 rounded hover:bg-primary-500/20 transition-all disabled:opacity-40"
                      >
                        Guardar
                      </button>
                    </div>
                  )}
                  {p.id === 'ollama' && (
                    <p className="text-xs text-gray-600 mt-1">Ollama es local, no requiere API key</p>
                  )}
                </div>
              )
            })}
          </div>

          {llmTestResult && (
            <div className={`mt-3 p-3 rounded-lg border text-xs font-mono ${llmTestResult.ok ? 'text-primary-400 border-primary-500/40 bg-primary-500/5' : 'text-alert-400 border-alert-500/40 bg-alert-500/5'}`}>
              {llmTestResult.ok
                ? `✓ ${llmTestResult.provider} · modelo ${llmTestResult.model} · ${llmTestResult.latency_ms}ms · "${llmTestResult.reply}"`
                : `✗ ${llmTestResult.provider}: ${llmTestResult.error}`}
            </div>
          )}
          {llmMsg && <p className="text-xs text-gray-400 mt-2">{llmMsg}</p>}
        </Card>

        {/* Email (SMTP) */}
        <Card title="EMAIL (SMTP)" subtitle="Envía propuestas por correo real desde tu cuenta">
          <div className="flex items-center justify-between mb-4">
            <StatusBadge ok={!!email?.smtp_configured} label={email?.smtp_configured ? `Conectado · ${email?.host}` : 'Sin configurar'} />
            <button
              onClick={() => testSmtp.mutate()}
              disabled={testSmtp.isPending || !isAdmin}
              className="text-xs px-3 py-1.5 rounded border border-bg-600 text-primary-400 hover:border-primary-500/50 transition-colors disabled:opacity-40"
            >
              {testSmtp.isPending ? 'Enviando test...' : 'Enviar email de prueba'}
            </button>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div className="md:col-span-2">
              <label className="text-xs text-gray-500 uppercase tracking-wider">Host SMTP</label>
              <input value={smtpHost} onChange={e => setSmtpHost(e.target.value)} placeholder={email?.host || 'smtp.gmail.com'} className="w-full mt-1 px-3 py-2 bg-bg-950 border border-bg-700 rounded text-sm text-gray-200 focus:outline-none focus:border-primary-500/50" />
            </div>
            <div>
              <label className="text-xs text-gray-500 uppercase tracking-wider">Puerto</label>
              <input value={smtpPort} onChange={e => setSmtpPort(e.target.value)} placeholder="587" className="w-full mt-1 px-3 py-2 bg-bg-950 border border-bg-700 rounded text-sm text-gray-200 focus:outline-none focus:border-primary-500/50" />
            </div>
            <div className="md:col-span-2">
              <label className="text-xs text-gray-500 uppercase tracking-wider">Usuario</label>
              <input value={smtpUser} onChange={e => setSmtpUser(e.target.value)} placeholder="tu@email.com" className="w-full mt-1 px-3 py-2 bg-bg-950 border border-bg-700 rounded text-sm text-gray-200 focus:outline-none focus:border-primary-500/50" />
            </div>
            <div>
              <label className="text-xs text-gray-500 uppercase tracking-wider">Contraseña / App password</label>
              <input type="password" value={smtpPass} onChange={e => setSmtpPass(e.target.value)} placeholder="••••••••" className="w-full mt-1 px-3 py-2 bg-bg-950 border border-bg-700 rounded text-sm text-gray-200 focus:outline-none focus:border-primary-500/50" />
            </div>
            <div className="md:col-span-3">
              <label className="text-xs text-gray-500 uppercase tracking-wider">Remitente (From)</label>
              <input value={smtpFrom} onChange={e => setSmtpFrom(e.target.value)} placeholder={email?.from || 'tu@email.com'} className="w-full mt-1 px-3 py-2 bg-bg-950 border border-bg-700 rounded text-sm text-gray-200 focus:outline-none focus:border-primary-500/50" />
            </div>
          </div>
          <div className="flex justify-end mt-3">
            <button
              onClick={() => saveSmtp.mutate()}
              disabled={!smtpHost.trim() || saveSmtp.isPending || !isAdmin}
              className="px-4 py-2 text-sm bg-primary-500/10 text-primary-400 border border-primary-500/40 rounded-lg hover:bg-primary-500/20 transition-all disabled:opacity-40"
            >
              Guardar
            </button>
          </div>
          {smtpTestResult && (
            <div className={`mt-3 p-3 rounded-lg border text-xs font-mono ${smtpTestResult.sent ? 'text-primary-400 border-primary-500/40 bg-primary-500/5' : 'text-alert-400 border-alert-500/40 bg-alert-500/5'}`}>
              {smtpTestResult.sent
                ? `✓ Email enviado por SMTP a ${smtpTestResult.to}`
                : `✗ ${smtpTestResult.error || 'SMTP no configurado — revisá host/usuario/contraseña'}`}
            </div>
          )}
          {smtpMsg && <p className="text-xs text-gray-400 mt-2">{smtpMsg}</p>}
          <p className="text-xs text-gray-600 mt-3">
            💡 Gmail: usá una <span className="text-gray-400">App password</span> (2FA activado). Cuando no hay SMTP, las propuestas se envían vía mailto.
          </p>
        </Card>

        {/* Email multi-proveedor (MCP) */}
        <Card title="EMAIL · MULTI-PROVEEDOR (MCP)" subtitle="Cuentas IMAP/SMTP — Gmail, Outlook o genérico. Exponidas como MCP tools para los agentes">
          <div className="mb-4">
            <div className="grid grid-cols-2 md:grid-cols-6 gap-2">
              <select value={accForm.provider} onChange={e => setAccForm({ ...accForm, provider: e.target.value })} className="px-2 py-1.5 bg-bg-950 border border-bg-700 rounded text-xs text-gray-200 focus:outline-none">
                {(emailProviders || []).map((p: any) => <option key={p.id} value={p.id}>{p.label}</option>)}
              </select>
              <input value={accForm.name} onChange={e => setAccForm({ ...accForm, name: e.target.value })} placeholder="Nombre (ej. Personal)" className="px-2 py-1.5 bg-bg-950 border border-bg-700 rounded text-xs text-gray-200 focus:outline-none" />
              <input value={accForm.email} onChange={e => setAccForm({ ...accForm, email: e.target.value })} placeholder="tu@gmail.com" className="col-span-2 px-2 py-1.5 bg-bg-950 border border-bg-700 rounded text-xs text-gray-200 focus:outline-none" />
              <input type="password" value={accForm.password} onChange={e => setAccForm({ ...accForm, password: e.target.value })} placeholder="App password" className="col-span-2 px-2 py-1.5 bg-bg-950 border border-bg-700 rounded text-xs text-gray-200 focus:outline-none" />
            </div>
            <button
              onClick={() => createAcc.mutate()}
              disabled={!accForm.email.trim() || !accForm.password.trim() || createAcc.isPending || !isAdmin}
              className="mt-2 px-3 py-1.5 text-xs bg-primary-500/10 text-primary-400 border border-primary-500/40 rounded hover:bg-primary-500/20 transition-all disabled:opacity-40"
            >
              + Agregar cuenta
            </button>
            {accMsg && <p className="text-xs text-gray-400 mt-1">{accMsg}</p>}
          </div>

          {(emailAccounts || []).length === 0 ? (
            <p className="text-xs text-gray-600">Sin cuentas. Agregá tu Gmail con una App password (2FA activado).</p>
          ) : (
            <div className="space-y-2">
              {(emailAccounts as any[]).map((acc: any) => (
                <div key={acc.id} className="bg-bg-950/60 border border-bg-800 rounded-lg p-3">
                  <div className="flex items-center justify-between">
                    <div>
                      <p className="text-sm text-gray-200 font-medium">{acc.name} <span className="text-gray-600">· {acc.provider}</span></p>
                      <p className="text-xs text-gray-500">{acc.email}</p>
                    </div>
                    <div className="flex gap-2">
                      <button onClick={() => testAcc.mutate(acc.id)} disabled={testAcc.isPending} className="text-xs px-2 py-1 rounded border border-bg-600 text-primary-400 hover:border-primary-500/50">Test</button>
                      <button onClick={() => setInboxFor(inboxFor === acc.id ? null : acc.id)} className="text-xs px-2 py-1 rounded border border-bg-600 text-primary-400 hover:border-primary-500/50">Inbox</button>
                      <button onClick={() => { if (confirm('¿Eliminar cuenta?')) deleteAcc.mutate(acc.id) }} className="text-xs px-2 py-1 rounded border border-alert-500/40 text-alert-400 hover:bg-alert-500/10">✕</button>
                    </div>
                  </div>
                  {testResults[acc.id] && (
                    <div className={`mt-2 text-xs font-mono ${testResults[acc.id].imap && testResults[acc.id].smtp ? 'text-primary-400' : 'text-alert-400'}`}>
                      {testResults[acc.id].imap && testResults[acc.id].smtp ? '✓ IMAP + SMTP OK' : `✗ ${testResults[acc.id].error || 'falló'}`}
                    </div>
                  )}
                  {inboxFor === acc.id && (
                    <div className="mt-2 border-t border-bg-800 pt-2 max-h-40 overflow-auto">
                      {inboxData?.messages?.length ? (inboxData.messages as any[]).map((m, i) => (
                        <div key={i} className="text-xs py-1 border-b border-bg-800/50 last:border-0">
                          <span className="text-gray-400">{String(m.from || '').split('<')[0].trim()}</span> — <span className="text-gray-300">{m.subject}</span>
                        </div>
                      )) : <p className="text-xs text-gray-600">Inbox vacío o sin acceso</p>}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
          <p className="text-xs text-gray-600 mt-3">
            💡 Gmail: App password (2FA). Outlook/Office365: similar con MFA. Los agentes acceden vía MCP tools desde el Tool Registry.
          </p>
        </Card>

        {/* WhatsApp Business */}
        <Card title="WHATSAPP" subtitle="Conectá tu número escaneando un QR y enviá propuestas por chat">
          <div className="flex items-center justify-between mb-4">
            <StatusBadge ok={wa?.state === 'connected'} label={
              wa?.state === 'connected' ? `Conectado · ${wa?.phone ? `+${wa.phone}` : 'WhatsApp'}`
                : wa?.state === 'qr' ? 'Escaneá el QR para conectar'
                : wa?.state === 'error' ? 'Error de conexión'
                : 'Desconectado'
            } />
            <div className="flex gap-2">
              {wa?.state === 'connected' ? (
                <button
                  onClick={() => { if (confirm('¿Cerrar sesión de WhatsApp?')) waDisconnect.mutate() }}
                  disabled={waDisconnect.isPending || !isAdmin}
                  className="text-xs px-3 py-1.5 rounded border border-alert-500/40 text-alert-400 hover:bg-alert-500/10 transition-colors disabled:opacity-40"
                >
                  Desconectar
                </button>
              ) : (
                <button
                  onClick={() => waConnect.mutate()}
                  disabled={waConnect.isPending || !isAdmin}
                  className="text-xs px-3 py-1.5 rounded border border-primary-500/40 text-primary-400 hover:bg-primary-500/10 transition-colors disabled:opacity-40"
                >
                  {waConnect.isPending ? 'Conectando...' : wa?.state === 'qr' ? 'Ver QR' : 'Conectar con QR'}
                </button>
              )}
            </div>
          </div>
          {wa?.state === 'error' && wa?.error && (
            <p className="text-xs text-alert-400 mb-3">⚠️ {wa.error}</p>
          )}
          {waMsg && <p className="text-xs text-gray-400 mb-2">{waMsg}</p>}
          <p className="text-xs text-gray-600">
            💡 Se conecta a <span className="text-gray-400">WhatsApp Web</span> (multi-dispositivo) con whatsapp-web.js. La sesión queda guardada localmente.
          </p>
        </Card>

        {/* MCP / Tool Registry */}
        <Card title="MCP · TOOL REGISTRY" subtitle="Servidores MCP adjuntados al Control Plane">
          <div className="space-y-3">
            {(mcpServers || []).map((s: any) => (
              <div key={s.name} className="bg-bg-950/60 border border-bg-800 rounded-lg p-3">
                <div className="flex items-center justify-between">
                  <div>
                    <p className="text-sm text-gray-200 font-medium">{s.label || s.name} {s.builtin && <span className="text-[10px] text-primary-500 border border-primary-500/40 rounded px-1 ml-1">BUILT-IN</span>}</p>
                    <p className="text-xs text-gray-600 font-mono">{s.command} {s.args?.join(' ')}</p>
                  </div>
                  <button onClick={() => setMcpToolsFor(mcpToolsFor === s.name ? null : s.name)} className="text-xs px-2 py-1 rounded border border-bg-600 text-primary-400 hover:border-primary-500/50">
                    {mcpToolsFor === s.name ? 'Ocultar' : 'Tools'}
                  </button>
                </div>
                {mcpToolsFor === s.name && mcpTools && (
                  <div className="mt-2 border-t border-bg-800 pt-2 space-y-1">
                    {(mcpTools.tools || []).map((t: any) => (
                      <div key={t.name} className="text-xs">
                        <span className="text-primary-400 font-mono">{t.name}</span>
                        <p className="text-gray-600">{t.description}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
            {(mcpServers || []).length === 0 && <p className="text-xs text-gray-600">Sin servidores MCP registrados.</p>}
          </div>
        </Card>

        {/* Agent Runtimes (Fase 9: multi-runtime CLI) */}
        <Card title="AGENT RUNTIMES" subtitle="Multi-runtime: corré agentes en Claude Code, Codex, OpenCode u OpenClaw desde la plataforma (solo si el dueño los habilita)">
          <div className="space-y-2">
            {(rtConfigs || []).map((cfg: any) => (
              <div key={cfg.name} className="bg-bg-950 border border-bg-700 rounded-lg p-3 grid grid-cols-1 md:grid-cols-12 gap-2 items-center">
                <div className="md:col-span-3">
                  <div className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={rtEdit[cfg.name]?.enabled ?? cfg.enabled}
                      onChange={e => setRtEdit(prev => ({ ...prev, [cfg.name]: { ...(prev[cfg.name] || {}), enabled: e.target.checked } }))}
                      disabled={!isAdmin}
                      className="accent-primary-500"
                    />
                    <div>
                      <p className="text-xs font-bold text-gray-200 font-mono">{cfg.name}</p>
                      <p className="text-[10px] text-gray-600">{cfg.label}</p>
                    </div>
                  </div>
                </div>
                <div className="md:col-span-2">
                  <StatusBadge ok={cfg.online} label={cfg.online ? 'online' : 'no instalado'} />
                </div>
                <div className="md:col-span-3">
                  <input
                    value={rtEdit[cfg.name]?.command ?? cfg.command}
                    onChange={e => setRtEdit(prev => ({ ...prev, [cfg.name]: { ...(prev[cfg.name] || {}), command: e.target.value } }))}
                    disabled={!isAdmin || cfg.type === 'internal' || cfg.type === 'mcp'}
                    placeholder="comando"
                    className="w-full px-2 py-1.5 bg-bg-900 border border-bg-700 rounded text-xs text-gray-200 focus:outline-none focus:border-primary-500/50 font-mono"
                  />
                </div>
                <div className="md:col-span-3">
                  <input
                    value={rtEdit[cfg.name]?.cwd ?? cfg.cwd}
                    onChange={e => setRtEdit(prev => ({ ...prev, [cfg.name]: { ...(prev[cfg.name] || {}), cwd: e.target.value } }))}
                    disabled={!isAdmin || cfg.type === 'internal' || cfg.type === 'mcp'}
                    placeholder="cwd (vacío = home)"
                    className="w-full px-2 py-1.5 bg-bg-900 border border-bg-700 rounded text-xs text-gray-200 focus:outline-none focus:border-primary-500/50 font-mono"
                  />
                </div>
                <div className="md:col-span-1">
                  <input
                    type="number"
                    value={rtEdit[cfg.name]?.timeout_s ?? cfg.timeout_s}
                    onChange={e => setRtEdit(prev => ({ ...prev, [cfg.name]: { ...(prev[cfg.name] || {}), timeout_s: e.target.value } }))}
                    disabled={!isAdmin}
                    title="Timeout en segundos"
                    className="w-full px-2 py-1.5 bg-bg-900 border border-bg-700 rounded text-xs text-gray-200 focus:outline-none focus:border-primary-500/50 font-mono"
                  />
                </div>
              </div>
            ))}
          </div>
          <div className="flex justify-end mt-3">
            <button
              onClick={() => saveRuntimes.mutate()}
              disabled={saveRuntimes.isPending || !isAdmin}
              className="px-4 py-2 text-sm bg-primary-500/10 text-primary-400 border border-primary-500/40 rounded-lg hover:bg-primary-500/20 transition-all disabled:opacity-40"
            >
              {saveRuntimes.isPending ? 'Guardando...' : 'Guardar runtimes'}
            </button>
          </div>
          {rtMsg && <p className="text-xs text-gray-400 mt-2">{rtMsg}</p>}
          <p className="text-[11px] text-gray-600 mt-2">
            🔒 Seguridad: los CLIs corren en subproceso con timeout y sin shell; la tarea se pasa como
            argumento y el cwd debe existir. Ningún runtime externo corre si no está habilitado acá.
          </p>
        </Card>

        {/* Lead Hunter */}
        <Card title="LEAD HUNTER" subtitle="Configuración del descubrimiento automático de leads">
          <div className="flex items-center gap-2 mb-4">
            <StatusBadge ok={!!lh?.cron} label={`Cron: ${lh?.cron || 'deshabilitado'}`} />
            <StatusBadge ok={lh?.scope === 'country'} label={`Scope legacy: ${lh?.scope}`} />
            <StatusBadge ok label={`País default: ${lh?.geo?.default_country || 'PY'}`} />
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label className="text-xs text-gray-500 uppercase tracking-wider">Cron (5 campos)</label>
              <input value={lhCron} onChange={e => setLhCron(e.target.value)} placeholder={lh?.cron || '0 9 * * 1'} className="w-full mt-1 px-3 py-2 bg-bg-950 border border-bg-700 rounded text-sm text-gray-200 focus:outline-none focus:border-primary-500/50 font-mono" />
            </div>
            <div>
              <label className="text-xs text-gray-500 uppercase tracking-wider">Scope de búsqueda</label>
              <select value={lhScope} onChange={e => setLhScope(e.target.value)} className="w-full mt-1 px-3 py-2 bg-bg-950 border border-bg-700 rounded text-sm text-gray-200 focus:outline-none focus:border-primary-500/50">
                <option value="bbox">Gran Asunción (bbox)</option>
                <option value="country">Todo Paraguay</option>
              </select>
            </div>
            <div className="md:col-span-2">
              <label className="text-xs text-gray-500 uppercase tracking-wider">Bounding box (sur,oeste,norte,este)</label>
              <input value={lhBbox} onChange={e => setLhBbox(e.target.value)} placeholder={lh?.bbox} className="w-full mt-1 px-3 py-2 bg-bg-950 border border-bg-700 rounded text-sm text-gray-200 focus:outline-none focus:border-primary-500/50 font-mono" />
            </div>
          </div>

          {/* Search Geography (spec §7-9) */}
          <div className="mt-4 pt-4 border-t border-bg-700">
            <p className="text-xs text-gray-500 uppercase tracking-wider mb-2">Search Geography — país default, allowlist y scope explícito</p>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div>
                <label className="text-xs text-gray-500 uppercase tracking-wider">País default</label>
                <input value={geoCountry} onChange={e => setGeoCountry(e.target.value)} placeholder={lh?.geo?.default_country || 'PY'} className="w-full mt-1 px-3 py-2 bg-bg-950 border border-bg-700 rounded text-sm text-gray-200 focus:outline-none focus:border-primary-500/50 font-mono uppercase" />
              </div>
              <div>
                <label className="text-xs text-gray-500 uppercase tracking-wider">Países permitidos (CSV)</label>
                <input value={geoAllowed} onChange={e => setGeoAllowed(e.target.value)} placeholder={lh?.geo?.allowed_countries || 'PY,BR,AR,UY'} className="w-full mt-1 px-3 py-2 bg-bg-950 border border-bg-700 rounded text-sm text-gray-200 focus:outline-none focus:border-primary-500/50 font-mono uppercase" />
              </div>
              <div>
                <label className="text-xs text-gray-500 uppercase tracking-wider">Región default</label>
                <input value={geoRegion} onChange={e => setGeoRegion(e.target.value)} placeholder={lh?.geo?.default_region || 'vacío'} className="w-full mt-1 px-3 py-2 bg-bg-950 border border-bg-700 rounded text-sm text-gray-200 focus:outline-none focus:border-primary-500/50" />
              </div>
              <div>
                <label className="text-xs text-gray-500 uppercase tracking-wider">Ciudad default</label>
                <input value={geocity} onChange={e => setGeocity(e.target.value)} placeholder={lh?.geo?.default_city || 'vacío'} className="w-full mt-1 px-3 py-2 bg-bg-950 border border-bg-700 rounded text-sm text-gray-200 focus:outline-none focus:border-primary-500/50" />
              </div>
              <div className="md:col-span-2">
                <label className="text-xs text-gray-500 uppercase tracking-wider">Scope de búsqueda (SEARCH_SCOPE)</label>
                <select value={geoSearchScope} onChange={e => setGeoSearchScope(e.target.value)} className="w-full mt-1 px-3 py-2 bg-bg-950 border border-bg-700 rounded text-sm text-gray-200 focus:outline-none focus:border-primary-500/50">
                  <option value="">Default (env / legacy)</option>
                  <option value="city">Ciudad</option>
                  <option value="region">Región</option>
                  <option value="country">País</option>
                  <option value="multi">Múltiples países</option>
                  <option value="global">Global (requiere confirmación en cada caza)</option>
                </select>
              </div>
            </div>
          </div>

          {/* Ranking & Scoring (spec §15/§16) */}
          <div className="mt-4 pt-4 border-t border-bg-700">
            <p className="text-xs text-gray-500 uppercase tracking-wider mb-2">Ranking & Scoring — relevancia ≠ lead score ≠ oportunidad (pesos configurables)</p>
            <textarea
              value={rankWeights}
              onChange={e => setRankWeights(e.target.value)}
              rows={9}
              spellCheck={false}
              className="w-full px-3 py-2 bg-bg-950 border border-bg-700 rounded text-xs text-gray-300 focus:outline-none focus:border-primary-500/50 font-mono"
              placeholder='{"relevance": {...}, "lead": {...}, "opportunity": {...}}'
            />
            <div className="flex justify-end mt-2">
              <button
                onClick={() => saveRank.mutate()}
                disabled={saveRank.isPending || !isAdmin}
                className="px-3 py-1.5 text-xs bg-purple-500/10 text-purple-400 border border-purple-500/40 rounded-lg hover:bg-purple-500/20 transition-all disabled:opacity-40"
              >
                {saveRank.isPending ? 'Guardando...' : 'Guardar pesos'}
              </button>
            </div>
            {rankMsg && <p className="text-xs text-gray-400 mt-2">{rankMsg}</p>}
          </div>

          {/* Semantic Search (spec §14) */}
          <div className="mt-4 pt-4 border-t border-bg-700">
            <div className="flex items-center justify-between mb-2">
              <p className="text-xs text-gray-500 uppercase tracking-wider">Semantic Search — embeddings (spec §14)</p>
              <StatusBadge
                ok={!!semStatus?.enabled}
                label={semStatus?.enabled
                  ? `Indexados: ${semStatus?.indexed ?? 0} · ${semStatus?.backend}${semStatus?.simulated ? ' (simulado)' : ''}`
                  : 'Deshabilitado (501)'}
              />
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div>
                <label className="text-xs text-gray-500 uppercase tracking-wider">Habilitado</label>
                <select value={embEnabled} onChange={e => setEmbEnabled(e.target.value)} className="w-full mt-1 px-3 py-2 bg-bg-950 border border-bg-700 rounded text-sm text-gray-200 focus:outline-none focus:border-primary-500/50">
                  <option value="">Default (env)</option>
                  <option value="1">Sí — EMBEDDING_ENABLED=1</option>
                  <option value="0">No</option>
                </select>
              </div>
              <div>
                <label className="text-xs text-gray-500 uppercase tracking-wider">Backend vectorial</label>
                <select value={embBackend} onChange={e => setEmbBackend(e.target.value)} className="w-full mt-1 px-3 py-2 bg-bg-950 border border-bg-700 rounded text-sm text-gray-200 focus:outline-none focus:border-primary-500/50">
                  <option value="">Default (memory)</option>
                  <option value="memory">InMemory (numpy — dev/SQLite)</option>
                  <option value="pgvector">pgvector (Postgres + extensión)</option>
                </select>
              </div>
              <div>
                <label className="text-xs text-gray-500 uppercase tracking-wider">Modelo</label>
                <input value={embModel} onChange={e => setEmbModel(e.target.value)} placeholder={semStatus?.model || 'text-embedding-3-small'} className="w-full mt-1 px-3 py-2 bg-bg-950 border border-bg-700 rounded text-sm text-gray-200 focus:outline-none focus:border-primary-500/50 font-mono" />
              </div>
              <div>
                <label className="text-xs text-gray-500 uppercase tracking-wider">Provider</label>
                <select value={embProvider} onChange={e => setEmbProvider(e.target.value)} className="w-full mt-1 px-3 py-2 bg-bg-950 border border-bg-700 rounded text-sm text-gray-200 focus:outline-none focus:border-primary-500/50">
                  <option value="">Default (openai)</option>
                  <option value="openai">OpenAI</option>
                  <option value="deepseek">DeepSeek</option>
                  <option value="ollama">Ollama (local)</option>
                </select>
              </div>
              <div className="md:col-span-2">
                <label className="text-xs text-gray-500 uppercase tracking-wider">Base URL (opcional, OpenAI-compatible)</label>
                <input value={embBaseUrl} onChange={e => setEmbBaseUrl(e.target.value)} placeholder="https://... (vacío = default del provider)" className="w-full mt-1 px-3 py-2 bg-bg-950 border border-bg-700 rounded text-sm text-gray-200 focus:outline-none focus:border-primary-500/50 font-mono" />
              </div>
            </div>
            <p className="text-[11px] text-gray-600 mt-2">
              Sin API key de embeddings corre en modo simulado (determinístico, útil para demo).
              Con OPENAI_API_KEY (u otro provider) usa embeddings reales. El botón 🧬 Semántica en Leads indexa y busca automáticamente.
            </p>
          </div>

          <div className="flex justify-end mt-3">
            <button
              onClick={() => saveLh.mutate()}
              disabled={saveLh.isPending || !isAdmin}
              className="px-4 py-2 text-sm bg-primary-500/10 text-primary-400 border border-primary-500/40 rounded-lg hover:bg-primary-500/20 transition-all disabled:opacity-40"
            >
              Guardar
            </button>
          </div>
          {lhMsg && <p className="text-xs text-gray-400 mt-2">{lhMsg}</p>}
          <p className="text-xs text-gray-600 mt-3">
            💡 Scope «Todo Paraguay» busca en todo el país sin restricción geográfica local.
            El cron vacío deshabilita la caza automática. El país default (PY) y los países
            permitidos evitan consultas al mundo por accidente (spec §9).
          </p>
        </Card>

        {/* Pipeline */}
        <Card title="PIPELINE END-TO-END" subtitle="De lead a propuesta validada">
          <ol className="text-sm text-gray-300 space-y-2 list-none">
            {[
              ['🔎', 'Cazar', 'Overpass/OSM o import CSV — dedupe automático'],
              ['🛰️', 'Enriquecer', 'Website (email/tel) y IA (score, sector, preguntas)'],
              ['📞', 'Contactar', 'Primer acercamiento con nota en timeline'],
              ['✔️', 'Calificar', 'Lead validado como prospecto real'],
              ['📄', 'Propuesta', 'Generada con IA o manual — se marca enviada'],
              ['🤝', 'Ganar / Perder', 'Cierre con motivo registrado'],
            ].map(([icon, step, desc]) => (
              <li key={step} className="flex items-start gap-3">
                <span className="text-base">{icon}</span>
                <span><span className="text-primary-400 font-medium">{step}</span> — <span className="text-gray-500">{desc}</span></span>
              </li>
            ))}
          </ol>
        </Card>
      </div>

      {/* Modal QR WhatsApp */}
      {waModal && (
        <div className="fixed inset-0 bg-black/70 z-50 flex items-center justify-center p-4" onClick={() => setWaModal(false)}>
          <div className="bg-bg-900 border border-bg-700 rounded-lg p-6 w-full max-w-sm text-center shadow-neon" onClick={e => e.stopPropagation()}>
            <h3 className="text-sm font-bold text-primary-400 tracking-wider mb-1">// CONECTAR WHATSAPP</h3>
            <p className="text-xs text-gray-500 mb-4">Escaneá el QR con WhatsApp → Dispositivos vinculados → Vincular dispositivo</p>
            <div className="flex justify-center mb-4">
              {wa?.state === 'qr' && wa?.qr ? (
                <img src={wa.qr} alt="QR WhatsApp" className="w-56 h-56 rounded-lg bg-white p-2" />
              ) : wa?.state === 'connected' ? (
                <div className="text-primary-400 text-5xl py-10">✓</div>
              ) : wa?.state === 'error' ? (
                <div className="text-alert-400 text-sm py-10 px-6">{wa?.error || 'Error de conexión'}</div>
              ) : (
                <div className="text-gray-500 text-sm py-10 animate-blink">Conectando…</div>
              )}
            </div>
            <p className="text-xs text-gray-600 mb-4">
              {wa?.state === 'qr' && 'El QR se actualiza solo. Esperá a que diga «Conectado».'}
              {wa?.state === 'connected' && `Listo ✅ Número conectado: +${wa?.phone || ''}`}
              {wa?.state === 'starting' && 'Iniciando el cliente de WhatsApp…'}
            </p>
            <button onClick={() => setWaModal(false)} className="px-4 py-2 text-xs rounded-lg border border-bg-600 text-gray-300 hover:text-primary-300 transition-colors">
              Cerrar
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
