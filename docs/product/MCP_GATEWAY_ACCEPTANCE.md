# MCP GATEWAY ACCEPTANCE — Update 3.8 (P4)

Estado: **implementado localmente (Streamable HTTP, read-only, bearer token)** y verificado con tests reales sobre HTTP. **No desplegado** (staging bloqueado por P1).

## Implementación

- Módulo: `backend/app/services/mcp_http.py` (stdlib `http.server.ThreadingHTTPServer`, sin dependencias nuevas).
- Transporte: **MCP Streamable HTTP** en `POST /mcp` (request/response JSON; `202` para notificaciones), `GET /mcp` → `405` (no hay stream SSE iniciado por servidor), `DELETE /mcp` → `204`, `GET /health` sin auth (solo metadatos).
- Cabeceras: responde `MCP-Protocol-Version: 2025-06-18`; `WWW-Authenticate: Bearer` en 401.
- Auth: **bearer token** desde `CONCIENCIA_MCP_TOKEN` o archivo `$CONCIENCIA_HOME/mcp_gateway_token` (chmod 600, creado con `secrets.token_urlsafe(32)`), comparación en tiempo constante (`hmac.compare_digest`). El token nunca se imprime en CLI ni en logs (se muestra la *ruta* del archivo).
- Bind por defecto **127.0.0.1:8765**; bind no-loopback exige `--host` explícito y muestra warning.
- CLI: `conciencia mcp serve-http --host 127.0.0.1 --port 8765`.

## Herramientas expuestas (allowlist, read-only)

`workspace_list`, `workspace_summary`, `workspace_search`, `daily_brief`, `context_get`, `mission_list`, `mission_inspect`, `device_status`.

- `tools/list` sobre HTTP devuelve **solo** esa allowlist (el resto de las herramientas STDIO —`workspace_doctor`, `project_inventory`, `runtime_status`, `connection_status`— no se exponen).
- `tools/call` con una herramienta fuera de la allowlist ⇒ error JSON-RPC `-32602` (`Tool not allowed over HTTP`).
- Sin shell, sin lectura arbitraria de archivos, sin comandos externos: todas las herramientas mapean a lecturas acotadas de la DB local y roots autorizados.
- Nuevas herramientas read-only añadidas también al servidor STDIO: `daily_brief`, `device_status`.

## Verificación ejecutada (tests reales por HTTP)

`backend/tests/test_update38_mcp.py` (5 tests, servidor real en puerto efímero):

1. `POST /mcp` sin token ⇒ **401**; token incorrecto ⇒ **401**; token correcto + `ping` ⇒ 200 `{}`.
2. `tools/list` ⇒ exactamente la allowlist (8); `workspace_doctor` bloqueado con `-32602`.
3. Flujo end-to-end: `initialize` (protocolVersion 2025-06-18), `tools/call workspace_list`, `tools/call device_status` (`count=0` en DB limpia), notificación `notifications/initialized` ⇒ **202** sin cuerpo.
4. `GET /health` ⇒ `ok=true, tools=8`; `GET /mcp` ⇒ 405.
5. Token: creación de archivo 0600, reutilización y override por variable de entorno.

Resultado: **5 passed**.

## Clientes — configuración preparada (no conectados a un gateway público)

```jsonc
// Claude Code / Codex (config MCP con transporte HTTP)
{ "mcpServers": { "conciencia": {
    "type": "http", "url": "https://<staging>/mcp",
    "headers": { "Authorization": "Bearer ${CONCIENCIA_MCP_TOKEN}" } } } }
```

- **OpenClaw**: plugin MCP con URL `http(s)://…/mcp` + header `Authorization: Bearer <token>` (token por SecretRef).
- **Claude web / ChatGPT**: requieren endpoint HTTPS público; sólo se habilitan después del despliegue staging (y su modelo de conector/desarrollador). No hay handshake confirmado contra esos servicios: no se declara compatibilidad verificada.
- **Claude Code / Codex / SDK `mcp`**: el servidor STDIO ya fue validado en Update 3.6 con el SDK oficial; el camino HTTP nuevo se validó con cliente HTTP propio (JSON-RPC) y tests. Falta un handshake real con cliente oficial sobre HTTP ⇒ **pendiente** hasta tener endpoint.
