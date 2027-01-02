# STAGING INFRASTRUCTURE REPORT — Update 3.8 (P1)

Fecha: 2027-01-01. Alcance: **auditoría read-only** ejecutada; **no se creó ni desplegó staging** (requiere decisiones de DNS/recursos del owner).

## 1. Auditoría read-only realizada

### Repositorio `conciencia-software` (clon local `~/.openclaw/workspace/conciencia-software`)
- Framework: **Next.js App Router** (`app/`), build `next build --webpack`, start `next start`.
- Rama observada `gtm/cap-gtm-001-control-plane-landing` @ `29bee45`.
- Ramas relevantes presentes: `main`, `controlplane-web`.
- `controlplane-web` (48 archivos): `app/page.tsx`, `app/layout.tsx`, `app/api/status/route.ts`, `app/robots.ts`, `app/sitemap.ts`, `components/site/*` (HeroControl, ReliabilityPanel, ApprovalGatePreview, EvidenceTracePreview, MissionPreview, ProductPillars, CliShowcase, ControlPlaneCTA, OperationalStatus, SiteHeader), `components/ui/*`.
- **No hay `vercel.json`**; la configuración es implícita por proyecto Vercel.
- `.vercel/project.json`: `projectId=prj_BCIVJWxKLgPfZ4JUL8mgKKQfo10n`, `orgId=team_nbAlthXag44E7Ad9Svq1WU2V` (proyecto de la landing; sirve también a `ai.conciencia.software` vía rama `controlplane-web`).
- No existe todavía ninguna ruta de dashboard tipo Hub (`/hub`, `/workspaces`) ni endpoints de devices/enrollment en las ramas inspeccionadas.

### Hetzner (lectura remota `mc-server`, <mc-server-ip>, solo comandos de inspección)
- Host `ubuntu-4gb-hel1-1`, uptime 154 días, load 0.01/0.03/0.00.
- Memoria: 3814 MB totales · 1656 usados · 1038 libres · 1463 en caché.
- Disco `/`: 38G totales · **22G usados · 15G libres (61%)**.
- Contenedores: `mission-control-backend-1`, `mission-control-frontend-1`, `mission-control-nginx-1`, `mission-control-db-1`, `mission-control-redis-1`, `mission-control-webmcp-demo-1`, `pilotcreative-pilotcreative-1`.
- Redes: `bridge`, `host`, `mission-control_default`, `mission-control_mc_network`, `none`.
- `nginx` de sistema (`systemctl is-active nginx`) = **failed**; el proxy real corre en contenedor (`mission-control-nginx-1`, nginx 1.28.3).

### Conclusión de viabilidad (sin ejecutar cambios)
- Capacidad: ~1 GB de RAM libre + 15 GB de disco. Un staging con un backend liviano + SQLite (sin Postgres) + un contenedor de gateway MCP cabe holgadamente; **Postgres/Redis nuevos no son necesarios** para el vertical slice.
- Aislamiento posible: contenedor(es) nuevos en una red propia; volumen propio; puerto solo en `127.0.0.1` (sin publicar) y proxy por subpath/subdominio.
- **Bloqueo 1 (DNS)**: `staging.ai.conciencia.software` es una propuesta. Crear el registro DNS y emitir certificado requiere acceso al proveedor DNS y al mecanismo de renovación del proxy → **requiere aprobación explícita del owner**.
- **Bloqueo 2 (auth de staging)**: el Hub necesita el login existente o una contraparte aislada; hoy el backend de `mission-control` usa su propio login con DB productiva. Reutilizar producción está prohibido por el prompt (`No se autoriza modificar producción`). Plan propuesto: backend de staging con DB SQLite propia y un usuario admin sintético.
- **Bloqueo 3 (Vercel preview)**: la rama `controlplane-web` sale a `ai.conciencia.software` (producción). Cualquier ruta del Hub debe ir en una **rama preview** (no mergeada), sin consumir el dominio productivo. Nada de esto se tocó.

## 2. Plan de staging preparado (para aprobación — NO ejecutado)

1. En `mc-server`, en `/opt/conciencia-staging/` (nuevo): `docker-compose.staging.yml` con servicio `conciencia-staging` (imagen desde el repo), volumen `staging_data`, red `conciencia-staging_net`, `CONCIENCIA_HOME=/data`, `DATABASE_URL=sqlite:////data/conciencia.db`, sin puertos publicados (`127.0.0.1:8790:8000` opcional).
2. Proxy: bloque subpath o `staging.ai.conciencia.software` en el nginx existente, con letencrypt y resolver dinámico. Cambio **compartido con producción** ⇒ necesita aprobación.
3. Frontend Hub: rama `feat/workspace-hub-preview` en `conciencia-software` con preview de Vercel; API apunta a `https://staging.ai.conciencia.software` (o al subpath) con token de sesión de staging.
4. Datos: seed sintético (2 dispositivos, 2 workspaces, 1 context pack, 1 misión, 1 deliverable) — nunca datos privados reales.
5. Secretos: generados en el host (chmod 600), nunca en git ni en logs.

Requisitos de aprobación del owner:
- [ ] Permitir creación de `/opt/conciencia-staging` y contenedor/red/volumen nuevos en `mc-server`
- [ ] Autorizar cambio de nginx (bloque nuevo) y registro DNS staging (o aceptar subpath sin DNS)
- [ ] Autorizar rama preview en `conciencia-software` (sin merge a main/controlplane-web)
