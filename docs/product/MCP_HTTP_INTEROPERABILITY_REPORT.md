# MCP HTTP INTEROPERABILITY REPORT — Update 3.9 (P5)

Base: `ab2b412`. MCP STDIO se preserva intacto (10 herramientas read-only + 2 nuevas de 3.8: `daily_brief`, `device_status`).

## Evolución del gateway HTTP (implementada y testeada localmente)

- **Tokens individuales** (`mcp_tokens.json`, solo SHA-256 almacenado) con **alcance por herramienta**; el token legacy (env o archivo 0600) sigue funcionando con todas las read-only.
- **Revocación** inmediata por id/etiqueta (`conciencia mcp token-revoke`), verificada por test (401 tras revocar).
- **Auditoría por herramienta** (`mcp_audit.jsonl`: ts, token label/id, tool, status, duración; nunca el token).
- **Protección Host/Origin** (DNS rebinding/cross-origin) + límites de tamaño (200 KB → 413), timeout 20 s, concurrencia máxima 8 (503).
- CLI: `conciencia mcp token-create|token-list|token-revoke|audit`, `conciencia mcp serve-http [--host 127.0.0.1 --port 8765]`.

## Capacidades locales vs. requieren endpoint HTTPS público

| Capacidad | Local (loopback + túnel SSH) | Requiere HTTPS público |
|-----------|------------------------------|------------------------|
| `initialize` / `ping` / `tools/list` / `tools/call` | ✅ probado por HTTP real | ✅ mismo protocolo |
| MCP STDIO (Claude Code, Codex CLI local, SDK oficial) | ✅ validado en 3.6 con SDK oficial (STDIO) | — |
| Gateway Streamable HTTP (POST /mcp, GET 405, DELETE 204, `/health`) | ✅ probado (`test_update39.py`, `test_update38_mcp.py`) | 〰 mismo contrato |
| OAuth interactivo (authorization code + PKCE, metadata `/.well-known/oauth-protected-resource`) | ❌ no implementado (bearer por token) | 〰 requiere endpoint + flujo OAuth |
| Conectores gestionados (**ChatGPT**, **Claude web**) | ❌ necesitan URL HTTPS pública y su modelo de conector | ✅ |
| **Claude Code / Codex / OpenClaw / OpenCode** con `type: http` | ✅ posible con `http://127.0.0.1:8765/mcp` + `Authorization: Bearer` (cliente oficial sobre HTTP **no probado aún**) | ✅ mismo contrato |
| Navegadores / apps compatibles MCP | ❌ (navegador bloquea loopback sin CORS/HTTPS en general) | ✅ |

## Validación con SDK oficial sobre HTTP

El SDK oficial `mcp` está instalado en el entorno de desarrollo, pero la validación de este sprint fue con cliente HTTP JSON-RPC propio (tests) — **no** se declara handshake exitoso con `streamablehttp_client` del SDK ni con clientes de terceros. Pendiente: prueba con SDK/cliente real sobre HTTP cuando exista staging o túnel acordado.

## Configuración preparada (no verificada contra servicios externos)

```jsonc
// Claude Code / Codex / OpenClaw / OpenCode (transporte HTTP local o túnel)
{ "mcpServers": { "conciencia": {
    "type": "http",
    "url": "http://127.0.0.1:8765/mcp",
    "headers": { "Authorization": "Bearer <token individual con alcance minimo>" } } } }
```

Variables y archivos: `CONCIENCIA_MCP_TOKEN` (legacy), `$CONCIENCIA_HOME/mcp_tokens.json`, `$CONCIENCIA_HOME/mcp_audit.jsonl`.
