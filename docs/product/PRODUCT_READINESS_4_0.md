# PRODUCT & DISTRIBUTION READINESS — Update 4.0 (I) · propuestas, sin publicar

Estado: **borradores listos para revisión del owner**. Nada publicado; sin cambios de DNS/nginx; sin PyPI; sin paywalls/telemetría.

## 1. README EN/ES — cambios propuestos

- Nuevo bloque "Workspace Hub (preview privado)": captura + 3 pasos con túnel SSH al staging, aclarando que es **read-only** y que el acceso es loopback + túnel.
- Tabla "Local Free" actualizada: `setup --local`, `workspace audit` determinista (costo 0), `backup create --portable --include-reports --encrypt`, `restore apply`.
- Sección "MCP" con dos modos: STDIO (Claude Code/Codex/OpenClaw) y HTTP local (`mcp token-create`, `mcp serve-http`), más nota explícita de que los conectores web (ChatGPT/Claude web) requieren HTTPS público (no habilitado).
- Seguridad: enlace a `SECURITY_CLOSURE_REPORT.md` y `BACKUP_SECURITY_ACCEPTANCE.md`.

## 2. Quickstart Windows / Linux / macOS — esqueleto

```powershell
# Windows
py -3.12 -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -e ".[recovery]"
conciencia setup --local; conciencia demo; conciencia home
```
```bash
# Linux / macOS
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[recovery]"
conciencia setup --local && conciencia demo && conciencia home
```
Nota: la instalación por PyPI (`pip install conciencia-platform`) queda **pendiente de publicación verificada**; no anunciarla aún.

## 3. Guía para principiantes — índice propuesto

1. Qué es Conciencia en 3 frases · 2. Primer workspace local · 3. Tu primer audit determinista (gratis, sin LLM) ·
4. Backup y recuperación portables · 5. Conectar por MCP a tu editor · 6. (cuando exista) Workspace Hub y sync.

## 4. conciencia.software — propuesta de actualización

- Hero: "Tu trabajo digital, portable y verificable. Local primero."
- 3 bloques: Local Free (sin registro) · Connected Free (hipótesis, preview privado) · Professional/Teams (hipótesis, sin cobro).
- CTA único: `pip install`/quickstart (deshabilitado hasta PyPI) + "Solicitar acceso a preview".

## 5. ai.conciencia.software — propuesta de actualización

- Sección "Workspace Hub (preview)": descripción de las 10 vistas y evidencia de staging (sin exponer URL pública).
- Aviso visual: "Acceso por invitación · solo lectura".

## 6. Demo de 90 segundos (storyboard)

| Tiempo | Escena | Comando/gesto |
|--------|--------|---------------|
| 0-10 s | Notebook, proyecto real | `conciencia workspace add` + `scan` |
| 10-25 s | Audit determinista sin LLM | `conciencia workspace audit` → misión + deliverable + reporte |
| 25-45 s | Backup cifrado portable | `conciencia backup create --portable --include-reports --encrypt` (prompt oculto) |
| 45-65 s | PC nueva recupera | `setup --local` → `restore apply` (passphrase) |
| 65-80 s | Home muestra continuidad | `conciencia home` (misiones, deliverables, backup, sync) |
| 80-90 s | Hub (preview privado) | túnel SSH + navegador en `127.0.0.1:8791` |

## 7. Material para GitHub / AI Lounge / Show HN

- GitHub topic suggestion: `release notes` con el bloque de seguridad (HMAC de manifest, safety backup cifrado, lock de restore) y el bench de recuperación (11.7 s / 36.5 KB / LLM 0.0).
- AI Lounge (post corto): "Recuperé un workspace entre dos máquinas sin servidor: manifest de 7.9 KB + bundle cifrado de 27 KB".
- Show HN (título propuesto): "Show HN: Local-first workspace continuity with deterministic audits (no LLM required)" — cuerpo con 3 comandos y el modelo de amenazas.

## 8. Flujo PyPI (pendiente de publicación verificada)

- Trusted Publishing ya documentado (guía en el repo); sigue **sin ejecutar**. Antes de publicar: validar CI de release, versión coherente y `python -m build` limpio.

## Estrategia de planes (sin implementar)

Local Free · Connected Free · Professional · Teams · Specialized Services — **hipótesis de producto** documentadas; sin cobros, paywalls, registro obligatorio ni telemetría en este sprint.
