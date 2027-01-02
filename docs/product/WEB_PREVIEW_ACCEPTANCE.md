# WEB PREVIEW ACCEPTANCE — Update 4.3 (P2)

## Estado

| Paso | Resultado |
|------|-----------|
| Rama preview aislada | ✅ `preview/unified-dashboard` en `conciencia-software` desde `controlplane-web` (commit `3049ede`, pusheada) |
| Página `/dashboard` (Next.js 16.2.10, App Router) | ✅ `app/dashboard/page.tsx` + `lib/dashboard-demo.ts` |
| Build local (`npm run build --webpack`) | ✅ `Compiled successfully`; ruta `○ /dashboard` (estática) |
| Datos | Demo sintética aislada (`DEMO_OVERVIEW`, rotulada “Synthetic demo data / not real staging”); opcional `NEXT_PUBLIC_HUB_API` |
| Landing intacta | ✅ no se tocó `app/page.tsx` ni `components/site/*` |
| **Despliegue Vercel (URL de preview)** | ❌ **bloqueado en este entorno** (sin URL) |

## Qué incluye la preview

- 6 vistas: Home, Workspace, Context, Intelligence, Mission Control, Connect.
- Essential / Operator (Operator muestra Security & Activity).
- `Ctrl+K` command palette, `es/en/pt`, tema claro/oscuro.
- Login con bearer token (o “Ver demo”), logout (limpia `sessionStorage`), estados vacíos, error de red.
- Reutiliza los tokens de `controlplane-web` (`--brand-violet`, `--signal-cyan`, `--surface`, …) y `Wordmark`.

## Por qué no se entregó URL de Vercel

- CLI Vercel 56.1.0 con `VERCEL_TOKEN` leído de `conciencia-software/.env.local` (token procesado sin comillas; longitud 60).
- `vercel whoami` → `TypeError: fetch failed`; `vercel deploy --yes` → mismo error en el paso de deploy.
  El entorno de ejecución no puede alcanzar la API de Vercel (egress/proxy del sandbox), por lo que no se generó deployment.
- Comprobación cruzada: check-runs del commit `3049ede` en GitHub no muestran deployment de Vercel asociado.
- No se tocaron dominios ni configuraciones de producción (`.vercel/project.json` intacto).

## Cómo obtener la URL (para el owner, desde una red sin restricción)

```powershell
cd C:\Users\juane\.openclaw\workspace\conciencia-software
git checkout preview/unified-dashboard
$env:VERCEL_TOKEN = "<token de .env.local>"
vercel deploy --yes                 # crea deployment preview (no production); imprime la URL
```

Alternativa: abrir un PR `preview/unified-dashboard` → `controlplane-web`; Vercel suele crear el preview automáticamente.

## Verificable localmente ahora

```powershell
cd backend
python -m pip install -e ".[recovery]"
conciencia setup --local
conciencia mcp token-create --label hub --kind hub
conciencia hub                      # http://127.0.0.1:8791/  (mismo dashboard, datos reales locales)
```

Evidencia de capturas: `docs/product/screenshots/01…11`.
