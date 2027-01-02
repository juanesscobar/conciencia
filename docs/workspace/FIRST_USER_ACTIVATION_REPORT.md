# First User Activation — validation report (update 3.4)

Validated end-to-end on Windows 11 (Python 3.11.x, local profile) **without Docker, API keys, account or subscription**:

| Step | Command | Measured | Result |
|---|---|---|---|
| Install / init | `conciencia setup --local` | 4.0–4.3 s | 42 tables, 11 agents, simulated runtime |
| Register folder | `conciencia workspace add "<path with spaces>"` | 2.7 s | root + project registered (uid + policy=local-only) |
| Scan | `conciencia workspace scan` | 6.7 s internal / 13.4 s wall (1 000 files); 606 files = 6.21 s (user machine) | index built, exclusions + secret counters |
| Search | `conciencia workspace search "needle"` | ~14 ms internal, 2.7 s wall (startup) | results with path/snippet/sha256 |
| Diagnose | `conciencia workspace doctor` | 3.2 s | READY / DEGRADED per check |
| Export | `conciencia workspace export --out manifest.json` | < 1 s | manifest v1, secrets_excluded=true, checksum |
| Import (other env) | `workspace import manifest.json --json` then `--apply` | preview < 1 s | preview applied=false → apply created projects 1, workspaces 1, context_packs 1 (round-trip verified; duplicate-project bug fixed) |
| Schedule local update | `schedule add --every 30` → `schedule run <ref>` → `history` | ~1 s | run completed, `modified_detected` reported, second run reused unchanged files, `external_calls: 0` |
| Pause / resume / remove | `schedule pause/resume/remove` | < 1 s | pause blocks run; resume re-enables; remove cancels |

**Errors in happy path:** 0. **Friction observed:** CLI startup ~2.4–3.4 s dominates every command (lazy imports pending);
paths with spaces and Unicode work; `workspace import` requires `--apply` explicitly (preview safe by default).

No telemetry: results are recorded manually by the user/tester.
