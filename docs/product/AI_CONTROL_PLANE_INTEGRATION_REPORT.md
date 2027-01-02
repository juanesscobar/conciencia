# AI CONTROL PLANE INTEGRATION REPORT — Update 4.1

## 1. Auditoría de `ai.conciencia.software` / repo `conciencia-software` (rama `controlplane-web`)

| Aspecto | Hallazgo |
|---------|----------|
| Framework | Next.js **16.2.10** (App Router), React **19.2.4**, build `next build --webpack` |
| Estilos | **Tailwind CSS v4** (`@import "tailwindcss"` + `@theme inline`), sin CSS-in-JS |
| Fuentes | `@fontsource-variable/geist` + `@fontsource-variable/jetbrains-mono` |
| Librerías UI | `framer-motion` 12, `lucide-react` 1.24 |
| Tokens | dos capas: *legacy* (ink/parchment/signal/ember/slate) + **tokens nuevos** (background-deep #080a12, surface #101426, brand-violet #7c6cff, signal-cyan #66d9e8, signal-lilac #c1b7ff, success/warning/danger) con contrastes WCAG anotados en el propio CSS |
| Estructura | `app/{layout,page,globals.css,api/status/route.ts}`, `components/site/*` (Header, Hero, Pillars, Reliability, Status, CLI showcase, CTA, previews de producto), `components/ui/{Button,SectionHeading}`, `components/Wordmark`, `lib/site.ts` (URLs, nav, servicios) |
| Auth | **no hay** sistema de auth en la landing (solo `app/api/status/route.ts` de estado); el Control Plane "app" apunta a `https://app.conciencia.software` |
| i18n | solo `es` (metadata `es_PY`); sin infraestructura i18n |
| Tema | solo oscuro (no hay switch de tema) |
| Deploy | Vercel desde la misma rama; `.vercel/project.json` existente |

Conclusión: la landing del Control Plane aporta **identidad visual, tokens y componentes de marketing**, no un dashboard. No existe aún una capa de "app" reutilizable, por lo que la integración propuesta define el contrato y el sistema visual compartido sin duplicar servicios.

## 2. Decisión de arquitectura (resumen de `UNIFIED_DASHBOARD_ARCHITECTURE.md`)

- **Una sola API versionada** (`/api/hub/v1/*`), consumida por: el Hub local embebido (Python, sin Node), el preview Next.js (rama aislada) y futuros clientes.
- **Tres capas de datos explícitas**: local (SQLite), exportado (manifest), sincronizado (autorizado vía Control Plane). El Hub no envía datos locales a la nube; cada push requiere consentimiento explícito.
- **Reutilización**: tokens y clases visuales de `controlplane-web` se replican como variables CSS en el Hub local y como import compartido en el frontend; componentes *marketing* no se reutilizan en dashboard (contexto distinto) salvo `Wordmark`, `Button` y `SectionHeading` adaptados.
- **Privacidad**: el Hub local corre en loopback con bearer token; nunca se conecta Vercel a un loopback (el preview usa datos sintéticos o un túnel autorizado).

## 3. Estado por objetivo del prompt

| Objetivo | Estado |
|----------|--------|
| 1. Auditar interfaz/arquitectura actual | ✅ este informe |
| 2. Sistema visual compartido | ✅ `CONCIENCIA_DESIGN_SYSTEM.md` + implementación en `hub_page.py` |
| 3. Evitar duplicación | ✅ una sola API/`build_overview()`, tokens compartidos, sin segundo backend |
| 4. Experiencia local completa sin cuenta/API keys | ✅ Hub local (loopback + token local), `setup --local`; sin Node en runtime |
| 5. Integración progresiva en dashboard existente vía rama preview | ⚠️ **parcial**: el Hub unificado se implementó en el app local (`hub_page.py`) y se documenta el plan de rama preview; la ruta Next.js en `conciencia-software` no se creó en este turno |
| 6. No sustituir Mission Control | ✅ Mission Control sigue en la IA (vista propia); G1–G4 intactos |

## 4. Qué falta para cerrar la integración en `ai.conciencia.software`

1. Crear rama preview aislada en `conciencia-software` (desde `controlplane-web`) y montar la ruta `/dashboard` consumiendo `/api/hub/v1/overview` (proxy o túnel).
2. Definir auth del Control Plane real (hoy solo existe token de staging local); el contrato se mantiene: bearer + scopes por herramienta.
3. Compartir tokens vía paquete (p. ej. `@conciencia/design-tokens`) o JSON generado para evitar duplicar variables CSS entre ambos repos.
4. Retirar gradualmente los tokens *legacy* de la landing cuando la migración de fases 3–5 esté completa.

## 5. Evidencia

- Capturas reales del Hub local: `docs/product/screenshots/01…11`.
- Tests: `backend/tests/test_update40.py` (3 passed) contra `/api/hub/overview` con datos reales de un perfil sembrado.
