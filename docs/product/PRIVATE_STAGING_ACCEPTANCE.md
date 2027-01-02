# PRIVATE STAGING ACCEPTANCE — Update 3.9 (P1)

Estado: **preparado y documentado; NO ejecutado en el host** (pendiente de aprobación explícita del owner para crear recursos nuevos en `mc-server`).

## Entregado en el repo

- `deploy/staging/docker-compose.staging.yml` — contenedor `conciencia-staging`, red `conciencia-staging_net`, volumen `conciencia-staging_staging_data`, DB SQLite propia (`sqlite:////data/conciencia.db`), `CONCIENCIA_HOME=/data`, bind `127.0.0.1:8790` (solo loopback), `mem_limit 512m`, `cpus 0.5`, healthcheck `/health`, logs rotados.
- `deploy/staging/README.md` — diff exacto, riesgos con mitigación y **procedimiento de rollback completo** (< 30 s).

## Qué NO se toca (explícito)

- `/opt/mission-control/*` ni sus contenedores (`mission-control-*`).
- `nginx` compartido (`/opt/mission-control/nginx/nginx.conf`, contenedor `mission-control-nginx-1`), DNS, firewall.
- DB, `.env` y secretos de producción.
- Ningún dato real: el seed de staging es sintético.

## Capacidad verificada (auditoría read-only ya realizada en 3.8)

- Hetzner `ubuntu-4gb-hel1-1`: 3814 MB RAM (~1038 MB libres + 1463 MB caché), 15 GB de disco libres (61% usado), load 0.01.
- 512 MB / 0.5 CPU para staging cabe sin impacto esperado en producción.

## Aislamiento

| Aspecto | Staging | Producción |
|---------|---------|-----------|
| Red | `conciencia-staging_net` | `mission-control_default` / `mission-control_mc_network` |
| Datos | SQLite en volumen `conciencia-staging_staging_data` | Postgres `mission-control-db-1` |
| Secretos | propios (`CONCIENCIA_HOME/mcp_gateway_token` generado en el volumen) | `.env` productivo (no montado) |
| Acceso | loopback + túnel SSH (`ssh -L 8790:127.0.0.1:8790 mc-server`) | nginx HTTPS público |

## Aprobación solicitada al owner

1. Autorizar `mkdir -p /opt/conciencia-staging`, el clon de la rama y el `docker compose up -d --build` (pasos 1-2 de `deploy/staging/README.md`).
2. (Opcional) Autorizar la prueba de túnel SSH para validar `/health` y MCP HTTP desde tu máquina.

Con esa aprobación, los pasos son reversibles en < 30 s y no reinician producción. **No** se pidió ni se asumió cambio de DNS/nginx/firewall.
