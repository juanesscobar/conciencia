# RELIABLE_EXECUTION_CONTRACT.md

Conciencia Governance Core — **G4 Reliable Execution & Recovery** · 2026-12-27
Branch: `governance/g4-reliable-execution` · Implementation commit `a43a540`
Predecessors: G0 `28242dc` · G1 `4516b91`/`4c98d11` · G2 `58c2495`/`d17d8c6` · G3 `a354d63`/`ae5a49c` · Production `1f4ebf8` (unchanged)
Scope: local implementation and isolated verification only. No remote push, deployment, production migration, publication or external sharing.

## 1. Purpose

Establish recoverable, auditable execution across worker interruptions and
ambiguous external outcomes, preserving G1 atomic authorization, G2 transactional
budget enforcement and G3 action binding.

No claim of universal exactly-once execution across independent external systems.
Local fencing/leases do not prevent external side effects unless the provider
also enforces fencing or idempotency.

## 2. Durable execution intent (outbox)

Table `execution_intents` (migration `cp002g4a`, additive; 35 columns, 4 indexes):

| Field | Notes |
|---|---|
| `id` | execution identifier (UUID hex PK) |
| `schema_version` | `1.0` |
| `authorization_id` | FK `action_authorizations.id` (ActionAuthorization reference) |
| `authorization_digest` | digest of the bound canonical action |
| `mission_id`, `mission_run_id`, `workflow_id`, `workflow_run_id`, `step_index` | mission/workflow/step references |
| `action_type`, `tool_identity`, `target_resource` | action identity |
| `action_payload` (JSON), `canonical_payload` (Text), `payload_digest` | immutable canonical action snapshot |
| `budget_reservation_id` | budget reservation reference |
| `provider_idempotency_key` | deterministic key reused from G3 (`authz-<sha256(id:digest)[:40]>`), unique |
| `provider_capability` | classification at intent creation |
| `state` | execution lifecycle state (see state machine doc) |
| `attempt_count` | number of claims/attempts |
| `lease_owner`, `lease_expires_at`, `fencing_token` | lease + monotonic fencing (per intent) |
| `created_at`, `claimed_at`, `dispatch_started_at`, `completed_at`, `updated_at` | timestamps |
| `result_payload` | generated output (not verification) |
| `error`, `outcome` | failure/unknown details and JSON outcome |
| `verification`, `verification_state` | reconciliation evidence (verified_by/at, evidence, reason) |
| `evidence_ref`, `correlation_id` | correlation and evidence references |

Table `execution_attempts` (12 columns): one row per claim/attempt —
`intent_id`, `attempt_no`, `worker_id`, `fencing_token`, `state`,
`provider_idempotency_key`, timestamps, `error`, `outcome`.

### Atomic consume + durable intent

`authorization_service.consume_authorization()` now creates the
`ExecutionIntent(state=queued)` in the **same transaction** as the authorization
consumption (both commit or neither). A crash/failure before the intent flush
rolls back the consumption (`test_03`, harness G4-3). No external provider call
occurs inside this transaction.

Consumers affected: workflow gate-bound step dispatch (mission/workflow paths)
and the governed direct APIs (`/webmcp/run`, `/agents/{id}/run`).

## 3. Claiming, leases and fencing (P2)

`execution_service`:

- `claim_intent(intent_id, worker_id, lease_seconds)` — row lock (`FOR UPDATE` on PG);
  only `queued` intents; increments `fencing_token` and `attempt_count`, sets lease,
  inserts an `ExecutionAttempt`, audits `execution_intent_claimed`.
- `claim_next_intent(worker_id, ...)` — PostgreSQL `SELECT ... FOR UPDATE SKIP LOCKED`
  over `state='queued'` ordered by `created_at`; single winner across processes.
- `mark_dispatching(intent_id, worker_id, token)` — conditional on state=`claimed`,
  lease_owner, fencing token, non-expired lease; sets `dispatching`, updates the
  authorization execution state (`execution_state=dispatched`, audit
  `authorization_execution_attempted`) and audit `execution_intent_dispatching`.
  Locks are released before the external call.
- `heartbeat(...)` — conditional lease extension; stale/expired workers rejected.
- `record_execution_outcome(...)` — conditional on state=`dispatching` (or
  `claimed` + `failed_confirmed` pre-dispatch), lease_owner and fencing token;
  stale workers receive `StaleFencingToken` and cannot overwrite state. Same-tx
  audit (`execution_intent_outcome`, `authorization_execution_outcome`).
  Duplicate outcome for the same worker/token is idempotent.
- `recover_expired_intents(now=...)` —
  - `claimed` + lease expired (crash after claim, before dispatch) → `queued`
    (safe requeue; fencing stays monotonic);
  - `dispatching` + lease expired (crash during dispatch) → `reconciling`
    (NEVER auto-redispatched), authorization `outcome_unknown`, budget reservation
    `uncertain` retained.
- `authorize_recovery_retry(intent_id, actor)` — explicit authorized retry for
  `uncertain`/`reconciling` intents only when provider capability permits
  idempotent redispatch (native idempotency / safe read-only retry); preserves
  the **same** `provider_idempotency_key`. Non-idempotent/unknown providers are
  refused (requires reconciliation).
- `reconcile_execution(intent_id, actor, resolution, ...)` — approver authority;
  resolution `verified` → state `verified`, settlement; `failed_confirmed` →
  release reservation (explicit operator decision, `allow_uncertain=True`),
  audit `execution_reconciled` with evidence.
- `reaper_release_idle_reservations(ttl_seconds, now=...)` — releases only idle
  `reserved` reservations older than TTL that are NOT linked to any execution
  intent or pending authorization (`waiting_approval`/`approved`); never releases
  `uncertain`.

## 4. Provider idempotency capability matrix (P3)

`provider_capabilities.py` classifies tool identity / action type into:
`native_idempotency`, `remote_status_lookup`, `safe_read_only_retry`,
`non_idempotent`, `unknown`. See `PROVIDER_IDEMPOTENCY_CAPABILITY_MATRIX.md`.

Rules:
- Native idempotency: recovery attempts preserve the same key; provider dedupes.
- Non-idempotent or unknown: an operation with unknown outcome is NOT repeated
  automatically (and `authorize_recovery_retry` refuses). It remains
  `uncertain`/`reconciling` until provider reconciliation or authorized human
  intervention.
- A new idempotency key never silently converts a retry into a new external
  operation (the key is fixed on the intent at creation).

## 5. States, outputs and verification

Execution states: `queued`, `claimed`, `dispatching`, `executed`,
`failed_confirmed`, `uncertain`, `reconciling`, `verified`
(see `EXECUTION_RECOVERY_STATE_MACHINE.md`).

Distinctions:
- **authorization** — human/policy approval state (G3), untouched.
- **dispatch** — `mark_dispatching` + external call attempted.
- **execution** — intent `executed` / `failed_confirmed` / `uncertain`.
- **generated output** — `result_payload` (not verification).
- **predicted output** — never presented as executed.
- **verified evidence** — `verification_state`/`verification` only after
  reconciliation with approver authority and evidence.
Never present uncertain execution as verified success.

## 6. Budget recovery (P5)

- Confirmed pre-dispatch failure (`failed_confirmed` from `claimed`/`dispatching`)
  → `budget_service.release` (idempotent).
- Unknown external outcome (`uncertain`/`reconciling`) → `mark_uncertain`;
  financial commitment retained; reaper never releases uncertain.
- Successful execution (`executed`, `verified`) → `budget_service.settle` with
  actual cost exactly once; duplicate settle/outcome calls do not duplicate
  accounting (idempotent settle; single `budget_reservation_settled` audit).
- Reservation recovery is linked to intent state (`budget_reservation_id` +
  `_settle_budget_for_intent` re-applied after state commit; `resync_budget_for_intent`
  is idempotent for crash-between-commit-and-settlement).
- Manual reconciliation requires approver authority and persists audit evidence.
- Multi-scope budget invariants (G2 advisory locks/micro-USD) unchanged.

## 7. Direct execution paths (P0)

- `POST /api/v1/webmcp/run` and `POST /api/v1/agents/{id}/run` are now governed:
  a policy-authorized `ActionAuthorization` (`status=approved`,
  `policy_snapshot={source: direct_api, mode: policy_authorized}`,
  `approving_authority="policy:g3-default-v1+direct"`, audit
  `authorization_approved` with `mode: policy_authorized, human_approval: false`)
  is created, consumed atomically with a durable intent, claimed/fenced and
  dispatched; outcome recorded. These are NOT human approvals and are audited as
  such. Budget: agent run uses its G2 `agent:<id>` reservation; WebMCP uses an
  explicit spending ceiling of 0 (no budget cost model).
- Setting `governance.direct_execution_policy=blocked` rejects both direct
  endpoints with 403 `direct_execution_blocked` (no dispatch).
- Remaining excluded path: `assistant`/`ask` LLM path; externally executed
  actions inside runtimes beyond the Conciencia dispatch boundary.

## 8. Audit and evidence (P6)

- Referential linkage: `ActionAuthorization → ExecutionIntent → ExecutionAttempt`
  and step results / authorization (`evidence_ref`, `provider_idempotency_key`,
  `dispatch_outcome`).
- State transitions + AuditEvents are written in the same transaction; rollback
  removes both (`test_15`, harness G4-15).
- **Tamper-evident audit chain: NOT implemented.** Append-only by convention,
  transactionally consistent; no hash chain/trusted anchor. Explicitly not
  claimed as tamper-proof/tamper-evident. See `AUDIT_EVIDENCE_INTEGRITY_REPORT.md`.

## 9. Migration and rollback

- Migration `cp002g4a` (revises `cp002g3a`): additive `execution_intents` +
  `execution_attempts` + 5 indexes. Validated upgrade → downgrade → upgrade
  (`MIGRATION_OK`: 35 + 12 columns, 5 indexes; downgrade removes both tables;
  re-upgrade restores).
- Rollback: downgrade drops both tables; in-flight intents/attempts are lost —
  do not downgrade while executions are un-reconciled (fail-closed dispatch means
  consumed authorizations already have intents; dropping them removes recovery
  state). No production schema change was applied.
- Code rollback: revert `a43a540` (+ docs commit); G1–G3 behavior remains.

## 10. Known limitations / non-claims

- Exactly-once across independent external systems is not claimed; provider-side
  dedupe/idempotency is required and only `mock_idempotent` is proven in tests.
- Local fencing prevents stale local workers from overwriting state; it does not
  stop an already-dispatched external side effect.
- Mission/workflow steps without an approval gate do not create intents (they
  use G2 budget only). S9 recovery is verified for outbox-backed (authorized)
  executions and governed direct paths.
- Crash during an OPEN synchronous `run_mission` (before any authorization/
  intent) leaves the mission `running` with a `reserved` idle reservation until
  the reaper TTL policy releases idle reservations; stale mission state is not
  auto-resumed.
- No lease/fencing enforcement by providers; no provider status lookup implemented.
- `assistant`/`ask` path excluded.
- Audit not tamper-evident (documented threat model).
