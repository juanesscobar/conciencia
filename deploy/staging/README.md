# Private Staging — plan exacto, riesgos y rollback (para aprobación del owner)

Objetivo: staging aislado en Hetzner (`mc-server`, <mc-server-ip>) usando recursos existentes, **sin costo adicional** y **sin tocar** DNS, firewall, nginx compartido ni producción.

## Cambios exactos en el host (ninguno ejecutado aún)

| # | Cambio | Alcance |
|---|--------|---------|
| 1 | `mkdir -p /opt/conciencia-staging` y `git clone` (rama `feat/intelligent-workspace-p0`) en `/opt/conciencia-staging/repo` | directorio nuevo, nada existente se modifica |
| 2 | `docker compose -f docker-compose.staging.yml up -d --build` | crea 1 contenedor (`conciencia-staging`), 1 red (`conciencia-staging_net`), 1 volumen (`conciencia-staging_staging_data`) |
| 3 | Puerto publicado `127.0.0.1:8790:8790` | solo loopback del host; **sin** exposición pública, **sin** regla de firewall |
| 4 | Acceso de pruebas `ssh -L 8790:127.0.0.1:8790 mc-server` | túnel del operador |
| 5 | Límites: `mem_limit 512m`, `cpus 0.5`, healthcheck `/health` cada 30s, logs rotados 5m×2 | sobre el contenedor nuevo únicamente |

**No se toca**: `/opt/mission-control/*`, `nginx` (contenedor `mission-control-nginx-1` ni `/opt/mission-control/nginx/nginx.conf`), DNS, firewall, DB de producción, `.env` de producción. La DB de staging es SQLite en el volumen nuevo (`sqlite:////data/conciencia.db`).

## Capacidad medida (auditoría read-only previa)

- RAM: 3814 MB totales, ~1038 MB libres + 1463 MB caché → 512 MB para staging es seguro.
- Disco: 15 GB libres (61% usado) → contenedor + volumen de staging: pocos MB.

## Riesgos y mitigación

| Riesgo | Probabilidad | Mitigación |
|--------|--------------|-----------|
| Contenedor consume RAM y afecta producción | baja | `mem_limit 512m`, `cpus 0.5`, sin workers ni Postgres |
| Colisión de nombres de contenedor/red/volumen | baja | prefijo `conciencia-staging*` distinto de `mission-control*` |
| Exposición accidental | baja | bind `127.0.0.1`, sin tocar firewall/DNS |
| Uso de credenciales productivas | excluido | no se monta `.env` ni volúmenes productivos; `CONCIENCIA_HOME=/data` propio |
| Build falla por red (pip) | media | el build instala solo el core (deps livianas: pydantic, sqlalchemy, typer, rich); si falla, no queda nada activo (abortado en build) |
| Datos sensibles reales en staging | excluido | seed sintético, nunca datos reales |

## Procedimiento de rollback (completo)

```bash
cd /opt/conciencia-staging
docker compose -f docker-compose.staging.yml down       # detiene y borra contenedor + red
docker volume rm conciencia-staging_staging_data        # borra el volumen de staging (datos sinteticos)
rm -rf /opt/conciencia-staging                          # borra directorio y clon
# verificar produccion intacta:
docker ps --format '{{.Names}}' | sort
```

Rollback: < 30 segundos. Producción nunca se reinicia.

## Estado

- **Preparado**: `docker-compose.staging.yml`, comandos, riesgos, rollback.
- **Ejecutado en el host**: NO (pendiente de aprobación explícita del owner).
- **Pendiente de aprobación**: ejecutar los pasos 1-2 en `mc-server`; los pasos 3-5 son del operador.
