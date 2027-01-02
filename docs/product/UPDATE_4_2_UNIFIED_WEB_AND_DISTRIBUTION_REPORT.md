# UPDATE 4.2 — Unified Web Application, Release Reliability & Distribution

Base `65a25e2` → rama `feat/intelligent-workspace-p0`. Sin merge, sin publicación, sin cambios productivos.

## P0 — Release Reliability

### Fallo de CI investigado (run `53227621106`)
- Jobs: `frontend` ✅, `release-artifacts` ✅, `docker-quickstart-smoke` ✅, `cli-clean-install` (ubuntu/windows/macos) ✅ — **`backend` ❌** en el paso `Run tests` (exit 1). La descarga del log completo devolvió **403** (requiere admin), las anotaciones del check-run solo mostraban el final del tail (warnings de deprecación).
- **Reproducción local** (`ENVIRONMENT=testing SECRET_KEY=test-secret-key pytest tests/ -q`): **664 passed, 4 skipped, 2 failed** en 349.93 s. Los dos fallos:
  1. `tests/test_mcp_p0.py::test_tools_list_exposes_ten_read_only_tools` — esperaba exactamente las 10 herramientas originales; desde Update 3.8 el servidor expone **12** read-only (`daily_brief`, `device_status` añadidas).
  2. `tests/test_auth.py::test_me_without_token` — esperaba 403; con FastAPI más nuevo (0.141.1 local) `HTTPBearer(auto_error=True)` responde 401. En CI (pin 0.115.6) da 403.
- **Corrección (sin deshabilitar checks)**: la lista de herramientas ahora exige el conjunto exacto de 12 nombres; el test de auth acepta `401` o `403` y exige `!= 200`. Verificado: `test_mcp_p0.py` + `test_auth.py` → **22 passed**.
- **CI remota**: re-execución pendiente del push de esta rama (no se puede disparar ni ver logs completos desde aquí sin permisos de admin). Se documenta el SHA local.

### Hub validado con E2E de navegador real (Playwright)
`backend/tests/test_update42_hub_e2e.py` — usa Edge headless (o Chromium; skip limpio si no hay navegador): **3 passed**.
- Token inválido → error 401 inline, `#app` oculto.
- Token válido (`kind=hub`) → dashboard visible; token en **`sessionStorage`** (no `localStorage`).
- **Refresh** → la sesión se mantiene (sessionStorage).
- **Logout** → vuelve al login y limpia el token.
- **Revocación** server-side → la siguiente llamada a la API devuelve 401 y el refresh vuelve al login.
- **Estados vacíos** → `sin datos todavía` en Workspace/Connect sin roots/devices/backups.
- Essential vs Operator, `Ctrl+K` (abre, filtra, `Esc`), cambio a EN.
- **Error de red** (fetch abortado) → toast visible y la app oculta (no muestra datos viejos).

### Separación de permisos Hub y MCP (implementado)
- Tokens con `kind`: `mcp` (scopes por herramienta) y `hub` (solo dashboard). `authenticate(raw, kind=...)` filtra por tipo; el token legacy del gateway es **solo MCP**; el Gateway MCP rechaza tokens `hub`; el Hub rechaza tokens `mcp`. CLI: `conciencia mcp token-create --kind hub|mcp`, `token-list` muestra el kind.
- Test: `test_hub_and_mcp_tokens_are_separate_permissions` (en `tests/test_update40.py`) — 4 passed en el archivo.

### Token persistente y mecanismos demo (eliminados)
- `?demo` eliminado del flujo de producción.
- El bearer del Hub ya no se guarda en `localStorage`: solo `sessionStorage`, y se borra al cerrar sesión (`Salir`).
- Manejo de error de red en `api()` con toast y mensaje 401 diferenciado.

## P1 — AI Control Plane Integration (rama preview aislada)

- Rama **`preview/unified-dashboard`** creada en `conciencia-software` desde `controlplane-web` (commit `3049ede`, pusheada; landing intacta).
- `app/dashboard/page.tsx` + `lib/dashboard-demo.ts`:
  - 6 vistas (Home, Workspace, Context, Intelligence, Mission Control, Connect), Essential/Operator, `Ctrl+K`, `es/en/pt`, tema claro/oscuro.
  - Reutiliza los tokens de `controlplane-web` (`--brand-violet`, `--signal-cyan`, `--surface`, …) y el componente `Wordmark`.
  - Fuente de datos: **`NEXT_PUBLIC_HUB_API`** opcional (endpoint tipo `/api/hub/overview` con bearer) o **datos sintéticos de demo aislados** claramente rotulados ("Synthetic demo data / not real staging"). No simula conexión remota: `remote: not_available`.
  - Sin credenciales productivas, sin Vercel→loopback.
- `npm run build` (Next.js 16.2.10) → **OK**, ruta `○ /dashboard` estática.

## P2 — Conciencia Connect
**NO implementado en este ciclo.** Sigue el estado local (identidad de dispositivo, revocación, sync preview por manifest). Registro/login de usuario, enrollment remoto, push/pull selectivos quedan pendientes (fuera del alcance efectivo de esta iteración).

## P3 — Shared Frontend Architecture
- Tokens de diseño compartidos (mismos valores CSS en `hub_page.py` y `app/dashboard/page.tsx`); contrato `/api/hub/overview` documentado; estados vacío/error implementados en ambos.
- Duplicación conocida: la página local (vanilla JS) y la página Next.js replican la estructura de vistas. Próximo paso propuesto: exportar un JSON de tokens + componentes compartidos o una compilación estática reutilizable para el Hub local (sin Node en runtime).

## P4 — Distribution (borradores, sin publicar)
- `README.md` y `README.es.md`: nueva sección **E. Workspace Hub** (comandos `conciencia hub` + token `--kind hub`, vistas, read-only, sessionStorage, tokens separados, `remote: not_available` honesto).
- `docs/product/BETA_TESTERS_GUIDE.md` (instalación, primer workspace, Hub, backup/restore, MCP, qué NO está, cómo reportar).
- `docs/product/LAUNCH_CONTENT_4_2.md` (GitHub release highlights, post AI Lounge, draft Show HN, guion de demo 90 s, capturas a adjuntar).
- Instrucciones desde GitHub (PyPI sigue sin publicar).

## P5 — Owner Acceptance (checklist)

| Prueba | Estado |
|--------|--------|
| PC Windows original | ⏳ pendiente del owner (runbook 4.0) |
| Notebook | ⏳ pendiente del owner |
| Hub local | ✅ local + E2E automatizado |
| Preview web aislada (`/dashboard` en rama) | ✅ build OK; desplegar preview requiere Vercel (no ejecutado) |
| Recuperación entre perfiles | ✅ bench 3.9 (RTO ~11.7 s, 36.5 KB) |
| Staging privado | ✅ operativo (redesplegado con el Hub actualizado) |

## Pruebas ejecutadas (esta iteración)

- Full suite local: **664 passed, 4 skipped, 2 failed** → tras corregir los 2 tests: `test_mcp_p0` + `test_auth` **22 passed**.
- `test_update40.py` **4 passed** (incluye separación Hub/MCP), `test_update42_hub_e2e.py` **3 passed**.
- `npm run build` en `conciencia-software` (rama preview) **OK**.

## Problemas pendientes (sin ocultar)

1. CI remota del SHA actual sin re-ejecutar/verificar (permisos admin en GitHub API para logs).
2. `P2 Connect` sin implementar; `P3` con duplicación de página (sin export estático compartido).
3. La preview web no está desplegada (solo build local + rama).
4. El Hub local y `/dashboard` comparten contrato pero no componentes compilados.

## GO / NO-GO

- **GO**: corrección de CI (2 tests obsoletos), E2E de navegador del Hub, separación de permisos Hub/MCP, sesión no persistente + logout + sin demo, rama preview `/dashboard` con build OK, documentación P4.
- **NO-GO**: declarar CI verde en remoto hasta re-ejecutar el workflow; `Connected` completo (Connect/sync/OAuth); publicar PyPI/merge.
