# INFORMATION ARCHITECTURE — Update 4.1

## Navegación primaria (6 destinos)

| Destino | Propósito | Contenido (datos reales del `overview`) | Essential | Operator (añade) |
|---------|-----------|------------------------------------------|-----------|------------------|
| **Home** | "¿Cómo está mi trabajo y qué hago ahora?" | Continuidad (backup, sync, devices, artifacts), Quick actions, Diagnósticos, Actividad reciente, resumen de misiones | ✅ | tablas crudas |
| **Workspace** | Proyectos y roots autorizados | Tarjetas de workspace (label, uid, artifacts, policy), actividad del workspace | ✅ | rutas/uid |
| **Context** | Context Vault visual | Context Packs como tarjetas (título, id, fecha), conteo | ✅ | ids completos |
| **Intelligence** | Lo que el sistema observó y recomienda | Auditorías recientes, Deliverables, recomendaciones | ✅ | recomendaciones completas |
| **Mission Control** | Misión → run → entregable | Misiones planeadas y completadas (con ref `M-xxxx`), deliverables | ✅ (resumen) | tablas completas |
| **Connect** | Dispositivos, sync, respaldo y seguridad | Dispositivos, Backup & Recovery, Scheduler, Connections, Security & Activity (auditoría MCP) | ✅ (dispositivos + backup) | security, scheduler, connections |

Regla: `Essential` y `Operator` consumen **el mismo endpoint**. No hay rutas ni APIs "de operador".

## Búsqueda universal (Ctrl+K)

- Abre una **command palette** con foco en el input.
- Índice: los 6 destinos + quick actions (comandos CLI, copiables) + workspaces + misiones (`ref name`) + deliverables.
- Filtro incremental por texto; `Enter`/click navega (para destinos) o copia el comando (para acciones); `Esc` cierra.

## Mapa de estados vacíos / error / desconexión

| Situación | Qué se muestra |
|-----------|----------------|
| Sin token | Pantalla de conexión (`login`), pide bearer token; error 401 inline |
| Token inválido/revocado | Vuelve a `login` con error 401 (el token no se queda en memoria) |
| `backups.count = 0` | Card "Backup 0" + texto `sin datos todavía` / `—` |
| `sync.state = never` | Badge `sync never`; Home muestra `remote: not_available` |
| `devices = []` | Card de devices vacía + hint `conciencia connect devices` |
| Sin workspaces | `sin datos todavía` en Workspace |
| Error de red/servidor | `toast` con el código HTTP; vista previa intacta |
| Host no permitido | HTTP 403 (guardia server-side) |

## Jerarquía visual

1. **Topbar** (chrome): marca, badges de estado (modo, sync, backup), búsqueda, idioma, modo, tema.
2. **Sidebar** (6 destinos, activo con acento violeta).
3. **Contenido**: `h1` + subtítulo con contexto → secciones `h2` en mayúsculas → cards/listas.
4. **Detalle** solo en Operator (tablas).

## Decisiones de contenido

- Nada de métricas decorativas: cada número proviene de `build_overview()`.
- Las misiones se separan **Planned / Completed** y usan `ref` estable (`M-<id[:8]>`) para desambiguar nombres repetidos.
- Las auditorías (`type=workspace-audit`) tienen su propia sección en Intelligence (no se mezclan con misiones genéricas).
- Los comandos se presentan como **quick actions copiables** (no botones que simulen ejecutar: el Hub es read-only).
- Los enlaces externos no existen en el Hub local (sin salida a la nube).

## Rutas/URLs

- Vista actual en el hash: `#home`, `#workspace`, `#context`, `#intelligence`, `#mission`, `#connect`.
- Parámetros no sensibles: `?demo=1` (solo para capturas, no autoriza nada).
- El token **nunca** va en la URL.

## Accesibilidad y teclado

`Ctrl/Cmd+K` palette · `Esc` cerrar · focus visible · skip visual mediante landmarks (`aside`, `main`, `h1` único por vista) · contraste WCAG AA/AAA según tokens.

## Verificación

Tests `backend/tests/test_update40.py`: el HTML contiene los 6 destinos + capacidades (Ctrl+K, temas, i18n, modos) y el endpoint `/api/hub/overview` exige token. Capturas: `docs/product/screenshots/01…11`.
