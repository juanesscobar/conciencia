# PUBLIC README UPDATE REPORT — Update 4.3 (P0)

## Qué se hizo

PR **documental** contra `v2-refactor`, independiente de PR #5:

- Rama: **`docs/readme-070-beta`** (creada desde `origin/v2-refactor` @ `1b4890c`, worktree separado `tmp/readme-v2r`).
- Commit: **`c7d527f`** — pusheada a origin.
- **PR #6**: https://github.com/juanesscobar/conciencia/pull/6 (base `v2-refactor` ← head `docs/readme-070-beta`). **No mergeado** (requiere aprobación del owner).

## Contenido del PR (solo documentación)

| Archivo | Cambio |
|---------|--------|
| `README.md` | Nueva sección **“Beta 0.7.0b1 — Intelligent Workspace (development branch)”** antes de Quick Start: qué agrega, quickstart desde la rama de desarrollo, capturas, tabla estable vs beta, guía de beta testers, estado PyPI |
| `README.es.md` | Misma sección en español |
| `docs/product/screenshots/*.png` | **11 capturas reales** del Workspace Hub (perfil sembrado con proyecto sintético; sin datos personales) |
| `docs/product/BETA_TESTERS_GUIDE.md` | Guía para beta testers (instalación, primer workspace, Hub, backup/restore, MCP, qué NO está, cómo reportar) |

Sin cambios de código, sin bump de versión (el paquete en `v2-refactor` sigue **0.6.1**), sin dependencias nuevas.
La sección aclara explícitamente que las capacidades descritas pertenecen a la rama beta y no se anuncian como estables.

## Descripción y topics sugeridos del repositorio (para aplicar por el owner)

**Description:** `Conciencia — Your Intelligent Workspace for the Agentic Era. Local-first. No AI required. Intelligence when you need it.`

**Topics:** `local-first`, `intelligent-workspace`, `workspace-hub`, `ai-control-plane`, `mcp`, `deterministic`, `sqlite`, `cli`, `privacy`, `agent-governance`.

**About / social preview:** captura `docs/product/screenshots/01-home-essential-dark.png`.

## Arquitectura conceptual del ecosistema (resumen para el README)

```
                    Conciencia Local (gratis, sin cuenta)
   CLI ── workspace add/scan/search/doctor/audit ── SQLite local
     │
     ├─ Workspace Hub  (read-only, 127.0.0.1:8791)   ← mismo contrato /api/hub/overview
     ├─ Backup & Restore portable (bundle cifrado + HMAC de manifest)
     └─ MCP (STDIO + gateway HTTP local con tokens por herramienta)
     │
     ▼  export/import manifest v2 (metadatos, sin secretos)
   Conciencia Connected (en progreso: Connect, sync selectivo, OAuth)
     └─ AI Control Plane (ai.conciencia.software) — identidad, sync autorizado, auditoría
```

Separación de datos: **local** (SQLite del usuario) · **exportado** (manifest v2) · **sincronizado**
(authorized, futuro) · **administrado por Control Plane**. Nada local viaja a la nube automáticamente.

## Estado de PyPI

**No publicado.** El README lo dice explícitamente y las instrucciones son desde GitHub
(estable: `v2-refactor`; beta: `feat/intelligent-workspace-p0`).

## Verificación

- `git log`: `docs/readme-070-beta` @ `c7d527f` (origin).
- PR #6 creado (HTTP 201) sobre `juanesscobar/conciencia`.
- `README.md`/`README.es.md` conservan intacta la línea estable 0.6.1 (solo inserción de la sección beta).
