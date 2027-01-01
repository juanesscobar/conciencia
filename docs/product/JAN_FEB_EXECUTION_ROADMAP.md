# January–February 2027 Execution Roadmap

Constraints: no merge/publish/deploy without owner approval; G1–G4 preserved; no real credentials.

## Week 1 (Jan 1–7) — closure & owner gates
- [x] v0.6.1 RC evidence pack (docs/releases/v0.6.1), CI green, PyPI guide prepared
- [x] v0.7.0 P0/P1 implementation + sprint fixes (IW-001..006, incremental scan, files.recent, audit fixture)
- [ ] **Owner**: open stacked Draft PR (API 401 blocked) · review/merge v0.6.1 PR #4 · PyPI trusted publishing config
- [ ] Re-run local/CI: full suite, PG G1–G4 (66), wheel+sdist audit on 7d12e0d+ CI run

## Week 2 (Jan 8–14) — MCP completion & performance
- [ ] 2nd live MCP client (Codex/OpenCode/OpenClaw) + in-client tool invocation; official `mcp` SDK client test
- [ ] Lazy CLI imports (target startup < 1.2 s) with before/after benchmark
- [ ] 10k initial scan: raw executemany inserts + deferred hashing (target ≤ 60 s) with comparative bench
- [ ] Progress + cancel for `workspace scan`

## Week 3 (Jan 15–21) — adaptive diagnostics & shell polish
- [ ] `workspace onboard`: env var NAMES, tool versions, 3-dimension matrix (requirements × machine × goal)
- [ ] shell: guided suggestions from ambiguous input; `workspace quickstart <path>` (explicit consent)
- [ ] Distribution: landing patch + ES README review (no deploy)

## Week 4 (Jan 22–31) — Workspace Hub design validation
- [ ] Audit `ai.conciencia.software` capabilities against code; finalize Hub entity contracts (ADR)
- [ ] Manifest/snapshot schema v1 + local export/import spike (no remote endpoint)
- [ ] Sync security model review (threat model + key ceremony)

## Weeks 5–8 (Feb) — beta and decision
- [ ] 8–10 external beta testers (local beta), collect timings/feedback
- [ ] Decide: build Hub sync phase · or stay local-first and polish CIW
- [ ] GO/NO-GO review with evidence pack; plan March

## Dependencies / risks
- GitHub API 401 (owner action) blocks Draft PR creation.
- PyPI names free but need owner account + trusted publisher.
- Windows host without virtualization limits Docker smoke locally → CI only.
- Risk: scope creep into Hub/sync before CIW beta stabilizes → keep Hub in design only.

## Owner approvals needed
merge PR #4 · PyPI publish · stacked Draft PR (manual until API fixed) · any Hub server work.

## Progressive experience (update3.3)

Local Free → Optional Account → Device Connect → Export/Import → Selective Sync → Scheduled Missions → AI Control Plane.

| Step | Status | Notes |
|---|---|---|
| Local Free | ✅ | no account/telemetry/API key |
| Optional Account | [D] | Hub identity phase (owner approval) |
| Device Connect | [D] | H1 enrollment design |
| Export/Import | ✅ **H0.1 implemented** | `workspace export` / `workspace import` (preview + `--apply`, secrets excluded) |
| Selective Sync | [D] | H4 protocol (local fake transport first) |
| Scheduled Missions | [D] | SCHEDULER_DESIGN.md slices S0–S2 |
| AI Control Plane | [D] | ai.conciencia.software integration |
