# BETA LAUNCH PACKAGE — Update 4.3 (P4)

## Posicionamiento

**Conciencia — Your Intelligent Workspace for the Agentic Era.**
*Local-first. No AI required. Intelligence when you need it.*

- Local es gratis y completo: sin cuenta, sin API keys, sin Docker, sin telemetría.
- La inteligencia es opcional y proporcional: primero determinismo (índice, auditorías, doctor, backup),
  después LLM/MCP cuando el usuario lo decide.
- Connected (sync entre dispositivos, Control Plane) es la siguiente etapa y no se anuncia como disponible.

## Lanzamiento por etapas

| Etapa | Qué se publica | Requisitos |
|-------|----------------|------------|
| **1. Beta local gratuita (ahora)** | README con sección beta (PR #6), guía de beta testers, capturas, paquete beta por GitHub | Aprobación del owner para mergear PR #6; CI verde |
| **2. Preview web** | URL de Vercel de `preview/unified-dashboard` (`/dashboard` con datos sintéticos) | Deploy desde red sin restricciones (ver `WEB_PREVIEW_ACCEPTANCE.md`) |
| **3. Connected beta** | Enrollment + sync selectivo + MCP OAuth | Implementar P3/P5 y probar entre dos dispositivos |
| **4. PyPI** | `pip install conciencia-platform` | Publicación verificada (Trusted Publishing) |

Sin cobros, sin registro obligatorio para funciones locales, sin telemetría automática.

## Paquete de mensajes por canal

### GitHub (PR #6 + release notes)
- Título: *Conciencia 0.7.0b1 — Intelligent Workspace: local-first workspace continuity + read-only Hub*.
- Bullets: índice offline, auditorías deterministas $0, backup portable cifrado con restore verificado,
  Workspace Hub local (Ctrl+K, 6 vistas, es/en/pt), MCP STDIO + HTTP local.
- Nota de honestidad: Connected/OAuth/PyPI “coming”, no incluidos.

### conciencia.software (propuesta)
- Hero: “Tu trabajo digital, portable y verificable. Local primero.”
- Bloque “Empieza local” con quickstart de 4 comandos y captura del Hub.
- Badge “Beta 0.7.0b1 disponible en GitHub”.

### ai.conciencia.software (propuesta)
- Sección “Workspace Hub (preview)”: descripción de las 6 vistas + captura + aviso “solo lectura · datos de demo”.
- Enlace al quickstart local; sin claims de sync ni de auth.

### AI Lounge (post corto)
> Recuperé mi workspace entre dos máquinas sin servidor: manifest de ~10 KB + bundle cifrado de ~26 KB.
> Conciencia es local-first: índice de carpetas autorizadas, auditorías deterministas sin LLM (costo $0),
> backup cifrado verificable y un Hub read-only con búsqueda Ctrl+K. Sin cuenta, sin API keys.

### Hacker News (Show HN)
- Título: *Show HN: Local-first workspace continuity with deterministic audits (no LLM required)*
- Cuerpo: los 4 comandos del quickstart, qué garantiza el backup (bundle cifrado + HMAC de manifest +
  restore atómico), qué NO está (sync/OAuth), y pedido de feedback sobre threat model y DX.
- CTA: repo GitHub (rama beta) + guía de beta testers.

## Assets listos

- 11 capturas reales: `docs/product/screenshots/01-home-essential-dark.png` … `11-home-mobile.png`.
- Guion de demo 90 s: `docs/product/LAUNCH_CONTENT_4_2.md` (se mantiene vigente).
- Guía de beta testers: `docs/product/BETA_TESTERS_GUIDE.md`.
- Storyboard de continuidad: Device A → bundle+manifest → Device B (RTO ~11.7 s local, costo LLM $0).

## Checklist previo a publicar (aprobación del owner)

- [ ] CI verde en `5fb3c60` (push ya disparó el workflow).
- [ ] Mergear PR #6 (documental, `v2-refactor`).
- [ ] Aplicar description/topics sugeridos en GitHub.
- [ ] Deploy preview de Vercel y revisar URL.
- [ ] Publicar posts (AI Lounge / HN) — etapa 1.
- [ ] No publicar PyPI hasta verificación del Trusted Publishing.
