# Devpost — Nebius × NVIDIA Global AI Hackathon 2026

**Estado:** preparación en curso · **Corte:** 2026-10-23 20:20 GMT-3 (23:20 UTC)
**Deadline:** viernes 2026-10-30, 10:00 PDT = **17:00 UTC = 14:00 Asunción**
**Restante al corte:** ~6 días 17 h 40 min

> Este documento es el paquete de submission y el plan de cierre. La copia en inglés
> está lista para pegar en Devpost, salvo los campos marcados `[COMPLETAR]`, que
> dependen de una corrida real que todavía no se ejecutó.

---

## 1. Decisión de proyecto y track

- **Proyecto:** **Conciencia AI Control Plane** — el control plane open source (MIT)
  para misiones de agentes con aprobación humana, evidencia, observabilidad y costos.
- **Track recomendado:** **Best Apps and Agents**.
  - Encaja con “useful applications, copilots, or autonomous workflows powered by
    Nemotron models”.
  - No forzamos “Coding and Agentic Engineering” porque el producto no es un coding
    agent ni usa Token Factory Sandboxes como eje.
  - “Personal AI” y “Physical AI” no corresponden.
- **Repositorio a presentar:** `juanesscobar/conciencia` (público, **MIT**, README y
  docs). El repo `conciencia-ai-labs` es público pero **no tiene LICENSE**; si se
  cita como evidencia, agregar licencia o presentarlo solo como anexo de research.
- **App live:** <https://app.conciencia.software> (200; requiere login).
- **Landing / research:** <https://labs.conciencia.software> (200).

### Regla de proyecto pre-existente

El proyecto existía antes del hackathon, pero la regla permite proyectos existentes
si fueron **actualizados significativamente después del 26/08/2026** y se explica
qué se hizo. La actualización de este período es:

1. **2026-09-30** — Control Plane v0.6 en el repo público (ramas y docs actuales).
2. **2026-10-19** — **EXP-003 REAL** en Nebius AI Cloud: H200, CUDA 13.0,
   PyTorch 2.13, DCGM 4.7.0, Docker, vLLM 0.32.0, benchmark secuencial y evidencia
   sanitizada.
3. **2026-10-23** — **Nuevo provider `nebius`** en el LLM Harness para
   **NVIDIA Nemotron** vía Token Factory (commit local `eca9784`, rama
   `feat/nebius-token-factory`, 4 tests nuevos; **sin push/deploy todavía**).
4. **Cierre pendiente** — corrida real Nemotron + evidencia + video + deploy.

> Sin el punto 3 desplegado y probado en vivo, el proyecto **no cumple** el requisito
> de “working application using Nebius Token Factory or Nebius AI Cloud + at least one
> NVIDIA open-source model”. EXP-003 usó **Qwen3-0.6B**, que **no es un modelo NVIDIA**.

---

## 2. Qué existe hoy (inventario verificado)

| Activo | Ubicación | Estado | Uso en la submission |
|---|---|---|---|
| Control Plane (código) | `C:\Users\<user>\.openclaw\workspace\mission-control` · `github.com/juanesscobar/conciencia` | Público, MIT, rama `v2-refactor`, HEAD `383ac44` | Repo principal |
| Provider Nebius/Nemotron | rama local `feat/nebius-token-factory`, commit `eca9784` | Código + 4 tests OK; **sin push** | Requisito NVIDIA/Nebius |
| Smoke Token Factory | `scripts/nebius_nemotron_smoke.py` | Escrito; **sin corrida real** (falta key) | Evidencia reproducible |
| EXP-003 H200 | `C:\Users\<user>\Projects\conciencia-ai-labs-gh\exp-003` | REAL, reportes + evidencia sanitizada, VM `STOPPED` | Prueba de infra Nebius |
| Repo AI Labs | `github.com/juanesscobar/conciencia-ai-labs` | Público, **sin LICENSE** | Anexo de research (no repo principal) |
| Landing Labs | <https://labs.conciencia.software> | 200 | Anexo visual |
| App Control Plane | <https://app.conciencia.software> | 200 (login) | “Try it out” |
| PilotCreative | <https://creative.conciencia.software> | 200 | Caso de uso real |
| Kit Devpost anterior (WebMCP) | `docs/DEVPOST_SUBMISSION.md`, `mission-control/devpost-media/` | Existente, de sep-2026 | Plantilla de estilo; **no es este hackathon** |

### Lo que busqué y no existe

- No hay un borrador previo de este hackathon en el workspace, el home, los repos
  ni las sesiones visibles. El único material “Devpost” es el kit de **WebMCP**
  (sep-2026), reutilizable como formato pero no como contenido.
- Por eso “nos quedamos en Elevator pitch” se interpreta como el formulario de
  Devpost, no un archivo local.

---

## 3. Brechas y bloqueadores

### P0 — sin esto no hay submission válida

1. **Corrida real con NVIDIA Nemotron vía Nebius Token Factory.**
   - Falta `NEBIUS_API_KEY`.
   - Falta ejecutar `scripts/nebius_nemotron_smoke.py` y guardar evidencia.
   - Falta una misión/agente real usando `provider=nebius` y captura visual.
2. **Publicar el código del provider.**
   - Push de `feat/nebius-token-factory` → merge a `v2-refactor` → deploy.
   - Sin esto, los jueces no ven la integración.
3. **Repo con licencia visible.**
   - `conciencia` ya tiene MIT. No presentar `conciencia-ai-labs` como repo
     principal hasta agregarle LICENSE.
4. **Demo público con acceso para jueces.**
   - `app.conciencia.software` requiere login. Crear una cuenta de juez y poner
     credenciales en el campo privado de Devpost; no en el repo ni en el video.
5. **Video público de YouTube ≤ 3 minutos.**
6. **Formulario Devpost completo**, incluido elevator pitch, track, feedback y
   explicación de la actualización significativa.

### P1 — mejora fuerte, no bloqueante

7. Repetir EXP-003 con un **modelo NVIDIA** en el H200 (Nemotron Nano/Lightning vía
   vLLM) para que la evidencia de AI Cloud también cumpla el requisito NVIDIA.
   - Costo observado previo: ~USD 1.70 por ~55 min (~USD 1.85/h aritmético).
   - Fijar techo escrito (p. ej. USD 3.00 y 75 min), apagar la VM y verificar que no
     queden recursos facturables.
   - Reconciliar la factura; el número de EXP-003 es **no reconciliado**.
8. Screenshots de la UI (misión, approval gate, evidencia, costos).
9. Agregar una sección “Nebius / NVIDIA” al README con modelos, servicios y comandos.
10. Reconciliar el gasto de EXP-003 y decidir si se conserva o borra el disco de la
    VM detenida (puede seguir facturando).

---

## 4. Copy para Devpost (inglés, listo para pegar)

### 4.1 Elevator pitch (máx. 200 caracteres)

**Recomendado (154 caracteres):**

> AI agents are easy to demo and hard to run. Conciencia adds missions, approvals,
> evidence and cost control, using NVIDIA Nemotron on Nebius Token Factory.

Alternativas:

- (148) Conciencia is the open control plane for AI agents: missions, human approval
  gates, evidence and cost control, powered by NVIDIA Nemotron on Nebius.
- (154) The missing control plane for AI agents: plan work, gate risky actions, prove
  what happened, and keep costs visible. Built with NVIDIA Nemotron on Nebius.

> Devpost suele permitir 200 caracteres; si el formulario muestra otro contador,
> respetar ese límite.

### 4.2 About the project

#### Inspiration

AI agents are easy to demo and hard to operate. A demo can call a model and look
smart; a real workflow needs state, retries, permissions, human approval, an audit
trail and a cost ceiling. We kept rebuilding those pieces around every agent, so we
built Conciencia: an open control plane that treats a mission—not a prompt—as the
unit of work. The hackathon update makes Nebius Token Factory and NVIDIA Nemotron a
first-class execution path instead of just another model behind a generic API.

#### What it does

Conciencia is the layer between models, agents and tools and real autonomous work:

- **Missions and workflows** with persistent state, retries and DAG dependencies.
- **Human approval gates** before risky actions; nothing executes silently.
- **Evidence and audit** attached to each step: inputs, outputs, decisions, provider,
  model, latency and cost.
- **LLM Harness** with provider fallback, token budgets, cost tracking and routing.
- **MCP/WebMCP tools**, an operator CLI and a web control plane.
- **Nebius Token Factory provider** for NVIDIA Nemotron models, added during the
  submission period.

A user can create a mission, let an agent do the work, review the risky step, approve
it, and then inspect exactly what happened and what it cost.

#### How we built it

The control plane is FastAPI + PostgreSQL + Redis + React/Vite + Docker. The LLM
Harness is provider-agnostic: each provider implements a small adapter with
`execute()` and `calculate_cost()`, while the harness handles fallback, retries,
token optimization and cost tracking.

For this hackathon we added a **Nebius Token Factory adapter**
(`provider="nebius"`) pointing at the OpenAI-compatible endpoint
`https://api.tokenfactory.nebius.com/v1` with
`nvidia/Nemotron-3_5-Lightning` as the default model. We also added Nemotron pricing
(Nano, Lightning, Super VL and Ultra), exposed the provider in Settings, and added
tests for registry, defaults, cost calculation and request shape. A standalone smoke
script captures the request, returned model, finish reason, token usage and latency
as JSON evidence.

On the infrastructure side, EXP-003 validated a real Nebius AI Cloud H200 instance:
Ubuntu 24.04, driver 580.173.02, CUDA 13.0, PyTorch 2.13.0+cu130, DCGM 4.7.0 (level-1
PASS), Docker GPU access and vLLM 0.32.0 serving an OpenAI-compatible endpoint bound
to loopback. That run produced 1,163 output tokens over 10 sequential requests, a
mean latency of 207.73 ms and 559.86 aggregate output tokens/s. It is a single-GPU
engineering validation, not a maximum-throughput benchmark.

#### Challenges

- Making a new provider feel native without forking the harness.
- Keeping evidence honest: a model response is not proof of a governed action, and a
  simulated fixture is not a real cloud run.
- Token and context budgeting when agents carry long histories.
- Designing approval gates that are usable, not just a modal dialog.
- Fitting a complete product story into a three-minute video without overclaiming.

#### Accomplishments

- A live, public, MIT-licensed control plane with missions, approvals, evidence and
  cost tracking.
- A real Nebius H200 validation with sanitized evidence and a stopped VM.
- A new Nebius Token Factory + NVIDIA Nemotron path in the same harness, with tests.
- A product that a non-technical operator can use, not only a developer demo.

#### What we learned

Governance is the product. The model is replaceable; the trust layer is not. The
hard parts are deciding which action needs approval, proving what happened after the
fact, and making cost visible before the invoice arrives. NVIDIA Nemotron on Nebius
gives us a strong, cost-efficient default without changing the control-plane
contract.

#### What's next

- Deploy the Nebius provider and make Nemotron the default for mission planning.
- Run the H200 path with an NVIDIA Nemotron model and compare Token Factory vs
  self-hosted vLLM.
- Add per-mission budgets and approval policies.
- Publish the evidence schema and a reproducible demo fixture.
- Bring the same control plane to more agent runtimes and tools.

### 4.3 Built with

`Python`, `FastAPI`, `PostgreSQL`, `Redis`, `React`, `Vite`, `Tailwind`, `Docker`,
`Nebius Token Factory`, `NVIDIA Nemotron`, `Nebius AI Cloud`, `NVIDIA H200`, `CUDA`,
`DCGM`, `vLLM`, `MCP`, `WebMCP`, `OpenAI-compatible API`.

### 4.4 Try it out

- **Live control plane:** <https://app.conciencia.software>
- **Research / evidence:** <https://labs.conciencia.software>
- **Source:** <https://github.com/juanesscobar/conciencia>
- **Judge access:** `[COMPLETAR: usuario y contraseña de la cuenta de juez, solo en el campo privado de Devpost]`

> Crear una cuenta de juez con permisos mínimos, sin acceso a datos reales, y
> mantenerla activa hasta el final del judging. No poner credenciales en el repo,
> el video ni la descripción pública.

### 4.5 Video demo (≤ 3:00)

Guion sugerido:

| Tiempo | Plano | Mensaje |
|---|---|---|
| 0:00–0:20 | UI de Conciencia / misión | “Agents are easy to demo. Production is the hard part.” |
| 0:20–0:45 | Arquitectura breve | Missions, approvals, evidence, cost; provider-agnostic harness. |
| 0:45–1:45 | Demo en vivo | Crear misión → agente usa Nemotron en Nebius → approval gate → ejecutar → evidencia y costo. |
| 1:45–2:20 | EXP-003 | H200 real, DCGM PASS, vLLM, métricas; aclarar que es single-GPU y no máximo throughput. |
| 2:20–2:50 | Impacto | Agencias/SMBs con workflows auditables; PilotCreative como caso real. |
| 2:50–3:00 | Cierre | Repo, licencia, URL. |

Reglas de grabación: nada de API keys en pantalla; usar cuenta demo; mostrar el modelo
`nvidia/Nemotron-3_5-Lightning` y el proveedor `nebius`; cerrar con la evidencia.

### 4.6 Feedback on Nebius / NVIDIA

**Hechos ya observados (EXP-003, H200):**

- Provisioning por consola claro; H200 reconocida con 143,771 MiB, driver 580.173.02
  y CUDA 13.0.
- DCGM 4.7.0 nivel 1: **PASS**.
- vLLM 0.32.0 sirvió un modelo pequeño con API OpenAI-compatible y binding a loopback.
- 10 requests secuenciales: 1,163 tokens de salida, 207.73 ms de latencia media,
  559.86 tokens/s agregados; 4 de 10 cortaron por `max_tokens=128`.
- Costo observado: ~USD 1.70 en ~55 min; **no reconciliado** con facturación; la VM
  quedó `STOPPED` y el disco puede seguir facturando.
- No se usó Terraform/cloud-init; el aprovisionamiento fue manual por consola.

**Pendiente de medir con Token Factory (completar después de la corrida):**

- `[COMPLETAR]` latencia y tokens de Nemotron-3.5-Lightning.
- `[COMPLETAR]` coste real por 1K tokens en la cuenta.
- `[COMPLETAR]` comportamiento de rate limits / errores.
- `[COMPLETAR]` calidad percibida en la tarea de planificación de la misión.

**Qué pediríamos como mejora:** ejemplos de `curl` y de SDK para Token Factory más
copiables, una tabla de precios por modelo con fecha de vigencia, y una guía de
migración vLLM self-hosted → Token Factory manteniendo el mismo contrato.

### 4.7 Significant updates during the submission period

> Pegar este bloque si Devpost lo pide. Ajustar fechas/commits si cambian.

- **2026-09-30** — Control Plane v0.6 published on the public MIT repository:
  missions, workflows, approvals, evidence, observability, economics and the CLI.
- **2026-10-19** — EXP-003: real Nebius AI Cloud H200 run with CUDA 13.0, DCGM 4.7.0,
  Docker GPU access, vLLM 0.32.0 and a sanitized evidence package. VM stopped.
- **2026-10-23** — New `nebius` provider in the LLM Harness for NVIDIA Nemotron via
  Token Factory, with pricing, Settings UI, tests and a reproducible smoke script
  (commit `eca9784`).
- **Before submission** — Live Nemotron run, evidence, deployment, demo video and
  judge account.

---

## 5. Plan de cierre (7 días)

### Viernes 23 / sábado 24 — cerrar la elegibilidad

- [ ] Cargar `NEBIUS_API_KEY` por el mecanismo de secretos enmascarados del host.
- [ ] Verificar el ID exacto del modelo contra el endpoint:
  ```powershell
  python scripts/nebius_nemotron_smoke.py --list-models
  ```
- [ ] Ejecutar:
  ```powershell
  cd C:\Users\<user>\.openclaw\workspace\mission-control
  python scripts/nebius_nemotron_smoke.py `
    --model nvidia/Nemotron-3_5-Lightning `
    --out evidence/nebius/nemotron-smoke.json
  ```
- [ ] Verificar que `model_returned` sea Nemotron y que el JSON no contenga la key.
- [ ] Elegir `provider=nebius` en Settings (o `LLM_PROVIDER=nebius`) y correr una
  misión/agente real. Guardar screenshot + evidencia.
- [ ] Correr tests: `pytest backend/tests/test_nebius_provider.py -q` (4/4).

### Domingo 25 — opcional H200 con NVIDIA

- [ ] Aprobar techo de costo y duración.
- [ ] Encender la H200; servir un Nemotron con vLLM; capturar `nvidia-smi`, DCGM y
  benchmark; apagar; verificar cero recursos facturables.
- [ ] Si no hay presupuesto/tiempo, **omitir** y usar solo Token Factory.

### Lunes 26 — publicar y grabar

- [ ] Push de `feat/nebius-token-factory`, merge a `v2-refactor`, deploy.
- [ ] Verificar `GET /api/v1/settings/providers` → `nebius.configured = true`.
- [ ] Grabar el video (≤ 3:00), editarlo y subirlo a YouTube público.
- [ ] Capturas: misión, approval, evidencia, costos, Settings con Nemotron.

### Martes 27 — formulario Devpost

- [ ] Crear/abrir el proyecto en Devpost; pegar elevator pitch y secciones.
- [ ] Elegir track **Best Apps and Agents**.
- [ ] Agregar repo, URL, video y credenciales de juez en el campo privado.
- [ ] Pegar feedback y explicación de actualización significativa.
- [ ] Guardar draft; revisar que no haya secretos en texto/imágenes.

### Miércoles 28 — submit temprano

- [ ] Revisar checklist de Devpost.
- [ ] **Submit** y verificar confirmación.
- [ ] Guardar captura de la confirmación y URL del proyecto.

### Jueves 29 / viernes 30 — buffer

- [ ] Solo corregir defectos; no rehacer el proyecto.
- [ ] **Hard stop: viernes 30 a las 12:00 Asunción** (2 h antes del cierre).

---

## 6. Mapa de judging

| Criterio | Evidencia que mostramos |
|---|---|
| Technological implementation | Control plane live; harness provider-agnostic; Nebius Nemotron adapter; tests; H200/DCGM/vLLM evidence |
| Design | Web UI + CLI; flujo crear → aprobar → verificar → auditar; docs |
| Potential impact | Agencias y SMBs que ya usan agentes pero no pueden auditarlos; PilotCreative como caso real |
| Quality of the idea | La unidad es la misión gobernada, no el prompt; aprobaciones y evidencia como ciudadanos de primera clase |

---

## 7. Checklist final

- [ ] `NEBIUS_API_KEY` cargada sin exponerla.
- [ ] Smoke Nemotron OK + JSON de evidencia.
- [ ] Misión real con `provider=nebius` + screenshot.
- [ ] Rama pusheada/mergeada/desplegada.
- [ ] `conciencia` repo público con LICENSE visible.
- [ ] `conciencia-ai-labs` con LICENSE o fuera del foco principal.
- [ ] Video YouTube público ≤ 3:00.
- [ ] Cuenta de juez creada y probada; credenciales solo en Devpost.
- [ ] Elevator pitch ≤ 200 caracteres.
- [ ] Track seleccionado.
- [ ] Feedback completo (sin inventar métricas).
- [ ] Explicación de actualización significativa.
- [ ] Submit verificado antes del 2026-10-30 14:00 Asunción.

---

## 8. Disciplina de claims

- **No** decir que Qwen3 es un modelo NVIDIA. EXP-003 usó Qwen3-0.6B; el requisito
  NVIDIA se cumple con **Nemotron**.
- **No** decir que la app “usa Nebius” hasta que la corrida real y el deploy estén
  hechos.
- **No** presentar `SIMULATED` como real ni una fixture como aprobación humana.
- **No** presentar 559.86 tokens/s como máximo del H200; es throughput agregado
  secuencial con un modelo 0.6B.
- **No** presentar USD 1.70 como tarifa; es gasto observado no reconciliado.
- **No** incluir claves, tokens, IPs privadas ni IDs de recursos en repo/video/form.
