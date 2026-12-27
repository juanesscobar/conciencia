# ACTION_AUTHORIZATION_CONTRACT.md

Conciencia Governance Core — **G3 Action Authorization Binding** · 2026-12-26/27
Predecessor: G2 `d17d8c6` (implementation `58c2495`) · Branch: `governance/g3-action-authorization`
Scope: local implementation and isolated testing only. No deployment, remote push, external sharing or production migration.

## 1. Purpose

An `ActionAuthorization` binds ONE human approval decision to ONE canonical action so that:

- an approved action cannot be executed with different parameters, target or tool identity (S5);
- an approval expires, can be revoked and is consumed exactly once (S6);
- the execution boundary re-validates and consumes the authorization atomically before dispatch;
- audit and evidence reference the authorization by id and digest.

Reuses existing Mission / WorkflowRun / BudgetReservation / AuditEvent / User / ApprovalGate models.

## 2. Identity and schema

| Field | Type | Notes |
|---|---|---|
| `id` | UUID (String hex, PK) | unique authorization identifier |
| `schema_version` | String | `"1.0"` |
| `status` | String | `proposed \| waiting_approval \| approved \| consumed \| rejected \| revoked \| expired` |
| `action_type` | String | `agent_step_dispatch` \| `webmcp_action` |
| `tool_identity` | String | e.g. `runtime:<runtime>`, `agent:<id>:runtime:<r>`, `webmcp:<url>`, `parallel_block` |
| `target_resource` | String | `workflow:<workflow_id>:step:<bound_step_index>` |
| `action_payload` | JSON | canonical action descriptor (see §3) |
| `canonical_payload` | Text | RFC 8785 canonical JSON string of `action_payload` |
| `payload_digest` | String(64) | SHA-256 hex of `canonical_payload` UTF-8 bytes |
| `mission_id` | UUID FK missions, nullable | when the action belongs to a mission |
| `mission_run_id` | UUID, nullable | MissionRun linked to the workflow run |
| `workflow_id` / `workflow_run_id` | String, nullable | workflow context |
| `step_index` | Integer, nullable | approval **gate** step index (the bound target step is in `target_resource` / descriptor) |
| `requesting_actor_id` / `requesting_actor_username` | String | actor who proposed / started the run (or `system` for unauthenticated local calls) |
| `approving_actor_id` / `approving_actor_username` / `approving_authority` | String | approver identity + role (admin/owner/ceo, G1 RBAC) |
| `budget_reservation_id` | String, nullable | applicable BudgetReservation (active hold) |
| `spending_ceiling_micros` | BigInteger, nullable | approved spending ceiling (step `max_cost`, integer micro-USD) |
| `policy_version` | String | explicit policy snapshot version (`g3-default-v1` or policy-sourced) |
| `policy_snapshot` | JSON | snapshot: `source`, `gate_step_index`, `bound_step_index`, `require_approval`, `approvers` |
| `created_at` / `proposed_at` | DateTime | creation timestamps |
| `approved_at` / `expires_at` | DateTime | approval timestamp + expiration (default TTL 3600 s; setting `approval.authorization_ttl_seconds`) |
| `consumed_at` / `consumed_by` | DateTime / String | single-use consumption |
| `rejected_at` / `rejected_by` | DateTime / String | rejection |
| `revoked_at` / `revoked_by` / `revoke_reason` | DateTime / String | revocation |
| `expired_at` | DateTime | expiry materialized |
| `approval_idempotency_key` / `approval_request_hash` | String | approval idempotency bound to actor + operation + payload digest |
| `execution_state` | String | `not_attempted \| dispatched \| outcome_known \| outcome_unknown` |
| `dispatch_attempted_at`, `provider_idempotency_key` | DateTime / String | execution tracking; deterministic `authz-<sha256(id:digest)[:40]>` |
| `lease_owner`, `lease_expires_at`, `fencing_token` | G4 prep fields | written but no lease/fencing enforcement yet (G4) |
| `dispatch_outcome` | JSON | outcome when known (status, cost) |
| `evidence_ref` | String | `workflow_run:<run_id>:step:<bound_step_index>` |
| `correlation_id` | String | audit correlation |

## 3. Canonical action descriptor

Built by `authorization_service.build_action_descriptor()`:

```json
{
  "schema_version": "1.0",
  "action_type": "agent_step_dispatch",
  "tool_identity": "agent:<agent_id>:runtime:<runtime|auto>",
  "target_resource": "workflow:<workflow_id>:step:<bound_step_index>",
  "workflow_id": "<workflow_id>",
  "step_index": 1,
  "parameters": { "... deep copy of the bound workflow step definition ..." }
}
```

For a WebMCP step, `action_type = "webmcp_action"` and
`tool_identity = "webmcp:<url>"`.

`parameters` is the immutable snapshot of the step definition that follows the
approval gate (task, agent_id, runtime, harness_id, context, webmcp spec,
capabilities, max_cost, …). It is deep-copied before dispatch and never re-read
from the mutable workflow definition after verification.

## 4. Canonicalization and digest

`app/services/canonical_json.py` implements **RFC 8785 (JCS)**:

- object keys sorted by UTF-16 code units (`utf-16-be` bytes);
- strings escaped per ECMAScript `JSON.stringify` (`"` `\` and control chars
  `\b \f \n \r \t` / `\u00xx`; non-ASCII emitted as UTF-8; no `/` escaping);
- numbers per ECMAScript Number-to-string: shortest round-trip, plain decimal
  inside `[1e-6, 1e21)`, exponent form outside, `-0` → `0`;
- no whitespace; SHA-256 over the UTF-8 canonical bytes.

Test vectors verified (RFC 8785 Appendix vector):

```
input:  {"numbers":[333333333.33333329,1E30,4.50,2e-3,0.000000000000000000000000001],
         "string":"€$\u000f\nA'B\"\\\\\"/"}
output: {"numbers":[333333333.3333333,1e+30,4.5,0.002,1e-27],
         "string":"€$\u000f\nA'B\"\\\\\"/"}
```

Strict rejection (no silent coercion): non-finite numbers (NaN/Infinity),
unsupported types (bytes, sets, complex, `Decimal`), non-string object keys,
lone surrogates, duplicate JSON keys (`loads_strict`), invalid JSON,
`NaN`/`Infinity` JSON constants, trailing commas / non-JSON literals.

## 5. Creation, approval and idempotency

- `propose_authorization(...)`: called by the workflow engine when an
  `approval: true` gate pauses the run. Binds the next executable step
  (immediately after the gate) with status `waiting_approval`, TTL from setting
  (`approval.authorization_ttl_seconds`, default 3600 s), policy snapshot and
  the applicable budget reservation (mission hold) or the step `max_cost` as
  spending ceiling.
- `approve_authorization(auth_id, actor, idempotency_key, budget_reservation_id)`:
  requires approver role (same `APPROVER_ROLES` as G1: admin, owner, ceo), locks
  the row (`SELECT … FOR UPDATE` on PG), rejects expired/revoked/rejected/
  consumed states, checks optional `policy_snapshot.approvers`, writes the
  `authorization_approved` AuditEvent in the same transaction and commits.
  Idempotency: key bound to `sha256("approval"|auth_id|actor_id|role|decision|payload_digest)`.
  Replaying the same key + actor + payload returns the approved row; reusing a
  key with different actor/operation/payload fails closed.
- `reject_authorization(...)`: same authority + idempotency binding; status
  `rejected`.
- `policy_snapshot.approvers`, when non-empty, restricts approval to listed
  usernames/ids; another approver gets `AuthorizationAuthorityError` plus an
  `authorization_authority_failed` audit event.

## 6. Consumption at the execution boundary

`consume_authorization(auth_id, actor, dispatch_payload, action_type, tool_identity, target_resource)`
runs inside one short transaction, before any external call:

1. load the row with `SELECT … FOR UPDATE` (PG; process lock on SQLite/dev);
2. verify actor: requesting actor id OR approver role;
3. verify lifecycle status == `approved`; otherwise fail closed
   (consumed → `AuthorizationConsumed` replay; revoked/rejected/expired → specific error);
4. verify expiration (materializes `expired` + audit);
5. recompute the digest from the actual dispatch payload (fail closed on
   `CanonicalizationError`; audit `authorization_digest_mismatch`);
6. verify `action_type`, `tool_identity`, `target_resource` match the record;
7. verify budget: `budget_reservation_id` must exist and be `reserved` or
   `uncertain`; if no reservation, `spending_ceiling_micros` must be set.
   Otherwise `AuthorizationBudgetError` + `authorization_budget_invalid` audit;
8. atomically set `consumed` + `consumed_at`/`consumed_by`, assign deterministic
   `provider_idempotency_key`, audit `authorization_consumed`, commit;
9. return an immutable snapshot dict including a deep copy of `action_payload`.

Then the engine records `authorization_execution_attempted` (`execution_state =
dispatched`), dispatches exactly the snapshot parameters, and records
`authorization_execution_outcome` (`outcome_known` or `outcome_unknown`).
If the provider error is ambiguous the outcome is `outcome_unknown` and the
budget reservation is marked `uncertain` (never auto-released, never retried).

`APPROVED != EXECUTED`; `CONSUMED != VERIFIED`. Consumption happens before the
external call; dispatch success/failure is tracked in `execution_state` /
`dispatch_outcome`.

## 7. Revocation and expiry semantics

- **Expiry**: `expires_at` is set at proposal. Approval, consumption and
  revocation check it and materialize `expired` + `authorization_expired` audit.
  Fail closed.
- **Revocation**: `revoke_authorization(auth_id, actor, reason)` (approver role)
  allowed only from `proposed`/`waiting_approval`/`approved`. From `consumed` it
  raises `AuthorizationStateError` ("la revocación no puede impedir una acción
  externa ya despachada"). The exact point after which revocation cannot
  prevent an already-dispatched action is **the commit of `consume_authorization`
  and the subsequent dispatch attempt**; before that point revocation blocks
  consumption (single-winner row lock).
- `approval_service.revoke_gate(workflow_run_id, step_index, actor, reason)`
  revokes the gate authorization, marks the gate `revoked`, cancels the paused
  run and writes `approval_revoked` + `authorization_revoked` audits.

## 8. Evidence and audit events

AuditEvent rows written transactionally with state changes (no swallowing on the
state-change path):

- `authorization_proposed`
- `authorization_approved`
- `authorization_rejected`
- `authorization_revoked`
- `authorization_expired`
- `authorization_consumed`
- `authorization_digest_mismatch` (payload / target / tool identity / action type)
- `authorization_authority_failed`
- `authorization_budget_invalid`
- `authorization_execution_attempted`
- `authorization_execution_outcome`

Step results carry `authorization_id`, `authorization_digest`,
`authorization_execution_state`, `evidence_ref`; the authorization row carries
`evidence_ref` and `provider_idempotency_key`. The audit chain is **not**
tamper-evident (no hash chain/DB trigger) — that remains G4.

## 9. Storage & migration

- Table `action_authorizations` (47 columns, 4 indexes), additive migration
  `cp002g3a` (revises `cp002g2a`). Validated upgrade → downgrade → upgrade on
  disposable PostgreSQL (`mc_gov_g3mig`): 47 cols / 4 indexes at head, 0 cols
  after downgrade, re-upgrade restores 47/4.
- No existing table or row is modified by the migration.
- Rollback: downgrade drops the table (any in-flight authorizations are lost —
  do not downgrade while paused gates exist unless intentional; fail-closed
  behavior means a missing authorization record blocks bound steps).

## 10. Explicit non-goals / limitations (G3)

- No lease/fencing/outbox/crash-recovery engine (G4); lease columns are prepared only.
- No enforcement inside external agents/runtimes beyond the Conciencia dispatch boundary.
- Capability-matched steps bind the declared step parameters; the agent resolved
  at dispatch time from the current registry is not itself digest-bound.
- Direct `POST /api/v1/webmcp/run` and direct agent run (`POST /agents/{id}/run`)
  have no approval-gate authorization; their budget enforcement is G2, not G3.
  See `AUTHORIZATION_ENFORCEMENT_PATH_MATRIX.md`.
- Assistant/ask LLM path remains outside the budget/authorization claim (G2/G3 documented exclusion).
- Approval policy enforcement requires an explicit `approval: true` gate in the
  workflow; policy does not auto-insert gates.
