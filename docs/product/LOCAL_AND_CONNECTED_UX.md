# LOCAL AND CONNECTED UX — Update 4.1

Cómo la misma interfaz sirve al usuario **sin cuenta** (Conciencia Local) y al usuario **conectado** (Control Plane), sin degradar la experiencia local.

## Principio

> Local primero, conectado después. La app local funciona completa sin conexión, cuenta ni API keys; "Connect" añade sincronización y dispositivos cuando el usuario lo elige.

## Conciencia Local (sin cuenta)

- Instalación: `pip install -e ".[recovery]"` → `conciencia setup --local` → `conciencia hub` (o `conciencia home`).
- Interfaz: Hub embebido en `http://127.0.0.1:8791/` con token local; sin Node, sin internet, sin telemetría.
- Datos: SQLite en `$CONCIENCIA_HOME`; el Hub es **read-only** y no sale a la red.
- Badges: `Essential · local`, `sync never`, `backup N`.
- Secciones útiles sin conexión: Home (continuidad, quick actions, diagnósticos), Workspace, Context, Intelligence, Mission Control (local), Connect (devices local + backup local + scheduler).
- Estados vacíos honestos: `remote: not_available` en lugar de simular nube.

## Conciencia Connected (staging privado hoy, Control Plane mañana)

- Mismo Hub, apuntando al backend de staging por túnel SSH (`ssh -L 8790:127.0.0.1:8790 -L 8791:127.0.0.1:8791 mc-server`), o en el futuro al Control Plane con su auth.
- Badge cambia a `· connected` cuando `connect.remote` deja de ser `not_available`.
- `Connect` muestra: devices (con estado/revocación), backup & recovery, scheduler, connections, security & activity (auditoría por herramienta MCP).
- La nube **nunca** recibe datos locales automáticamente: el único camino es `manifest.json` (metadatos, `secrets_excluded`) y, cuando exista, `sync push` con consentimiento explícito.

## Matriz comparativa

| Capacidad | Local | Connected (staging) |
|-----------|-------|---------------------|
| Dashboard unificado (6 vistas) | ✅ | ✅ (mismo HTML) |
| Ctrl+K / temas / i18n es·en·pt / Essential·Operator | ✅ | ✅ |
| Backup & Recovery (ver/listar) | ✅ | ✅ |
| Context Vault | ✅ | ✅ |
| Devices | local (identidad) | sync con Control Plane: **pendiente (P3/E)** |
| Sync push/pull | export/import manifest | **pendiente (P4/F)** |
| MCP remoto | STDIO / HTTP local | **pendiente OAuth (P5/G)** |
| Login de usuario final | no requerido | **pendiente** (auth Control Plane) |

## Flujos clave

### 1. Primer contacto (local)
```
pip install -e ".[recovery]" → conciencia setup --local → conciencia workspace add <dir> → conciencia workspace scan
→ conciencia hub  → abrir http://127.0.0.1:8791/ → pegar token local → Home (continuidad + quick actions)
```

### 2. Continuidad diaria
- Home muestra: backup (último/cifrado/portable), sync (state), devices, artifacts, diagnósticos y actividad.
- Quick actions copiables: `workspace scan`, `workspace audit`, `backup create --portable --encrypt`, `home --json`, `sync preview`.
- `Essential` para uso normal; `Operator` para auditar (tablas, seguridad, scheduler).

### 3. Revisar antes de sincronizar
- `conciencia sync preview` / `workspace import manifest.json` (preview `{new, existing}`) → luego `--apply`.
- En el Hub, la vista `Connect` muestra el estado de sync; hoy `never` con honestidad.

### 4. Recuperar en otra máquina
- Transferir `manifest.json` + bundle cifrado → `restore apply` (passphrase por prompt oculto) → Hub muestra las misiones/completadas intactas y `devices_count = 0` (identidad no transferida).

## Mensajes y errores (copy)

| Situación | Copy mostrado |
|-----------|---------------|
| Sin token | "Ingresá un token de staging (o local). Se guarda solo en este navegador." |
| 401 | error `401` inline + vuelve al login |
| 403 | (servidor) `{"error":"host not allowed"}` |
| Sin datos | `sin datos todavía` |
| Servicio MCP remoto no disponible | badge `remote: not_available` |

## Qué falta para que "Connected" sea completo

1. Login de usuario final (auth del Control Plane) y flujo de enrollment con código temporal.
2. `sync push` / `sync pull` con cifrado por workspace, versionado y conflictos.
3. OAuth (Authorization Code + PKCE) para MCP con scopes granulares.
4. Rama preview de `conciencia-software` montando el Hub dentro de `ai.conciencia.software` con sesión real.

Estos puntos están fuera de este sprint; todo lo local está operativo y verificado con capturas.
