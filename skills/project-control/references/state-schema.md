# State Schema

## Contents

1. General contract
2. Project state
3. Architecture state
4. Work plan state
5. Work specification state
6. Status state
7. Verification commands
8. Script output and exit codes

## General contract

Machine-sensitive Markdown contains exactly one JSON block between:

~~~~text
<!-- project-control:begin -->
```json
{ ... }
```
<!-- project-control:end -->
~~~~

The fenced JSON is canonical machine state. Markdown outside the block holds rationale, summaries, progress narratives, and compact evidence.

Rules:

- Set `schema_version` to `1`.
- Reject unknown schema versions.
- Keep exactly one control block per file.
- Use repository-relative POSIX paths and globs.
- Do not duplicate competing machine state elsewhere in the same file.
- Do not hand-edit `STATUS.md`; it is generated.

## Project state

`PROJECT.md` uses:

```json
{
  "schema_version": 1,
  "kind": "project",
  "project_id": "example",
  "status": "active"
}
```

Allowed status: `active`, `paused`, `completed`.

## Architecture state

`ARCHITECTURE.md` contains `invariants`:

```json
{
  "schema_version": 1,
  "kind": "architecture",
  "invariants": [
    {
      "id": "ARCH-001",
      "level": "enforced",
      "description": "Domain packages may not import UI packages",
      "scope": ["src/domain/**"],
      "check": {
        "argv": ["python3", "scripts/check_dependencies.py"],
        "cwd": ".",
        "timeout_sec": 120
      }
    }
  ]
}
```

Allowed levels: `observed`, `candidate`, `confirmed`, `enforced`. Enforced invariants require a `check`.

## Work plan state

Required PLAN fields:

| Field | Meaning |
|---|---|
| `work_id` | Stable kebab-case identifier matching the work directory |
| `status` | `proposed`, `active`, `blocked`, or `done` |
| `rigor` | `standard` or `full`; Fast work does not create PLAN |
| `base_ref` | Git commit at Work start |
| `goal` | Observable Work outcome |
| `scope.include/exclude` | Implementation paths the Work may change |
| `acceptance` | Stable criteria with IDs and observable text |
| `active_milestone` | Current milestone ID or null |
| `milestones` | Outcome, status, and acceptance mapping |
| `verification` | Safe command definitions mapped to acceptance IDs |
| `evidence` | Compact prior verification results |
| `last_gate` | Latest `check_drift.py` gate record or null |
| `blockers` | Current blocking facts |
| `next` | One concrete next action or null |

An active Work normally has exactly one active or blocked milestone. After its final milestone passes, it may remain `active` with every milestone `done` and `active_milestone=null` while awaiting the Work transition gate. No other active Work may omit its active milestone.

Required acceptance entries use `{id, text, required}`. Required milestone entries use `{id, status, outcome, acceptance}`.

Evidence entries use:

```json
{
  "id": "E-20260817T091500Z-V-01",
  "verification_id": "V-01",
  "acceptance": ["AC-01"],
  "result": "pass",
  "head": "abc123...",
  "recorded_at": "2026-08-17T09:15:00+00:00",
  "impact_scope": ["src/auth/**"],
  "impact_exclude": [".project/**"],
  "verification_hash": "sha256...",
  "acceptance_hash": "sha256...",
  "impact_fingerprint": "sha256...",
  "observed": "Focused token refresh tests passed"
}
```

Keep only the newest reviewed evidence for each verification ID in machine state. Git history is the evidence history; stale duplicates must not accumulate in PLAN.

After a drift or transition gate, copy its emitted `gate_record` into `last_gate`. It contains the result and transition, revision and time, Work base, implementation change-set hash, gate-definition hash, Work-scope fingerprint, and four mechanical gate dimensions. It is a cache, not proof; inspection invalidates it when relevant definitions or implementation reality change.

## Work specification state

`SPEC.md` uses `kind=work-spec`, the matching `work_id`, and status `draft`, `approved`, or `superseded`. Keep detailed behavior and edge cases in Markdown. Full Work requires SPEC; its Work transition requires status `approved`.

## Status state

`STATUS.md` contains:

- generation time;
- current Git HEAD;
- active Work and milestone;
- last recorded gate summary.

Everything else is generated human-readable output. Deleting STATUS must not destroy unique facts.

## Verification commands

Represent commands as an argv array:

```json
{
  "argv": ["npm", "test", "--", "token-refresh"],
  "cwd": ".",
  "timeout_sec": 300
}
```

Requirements:

- Never store shell pipelines, redirections, `&&`, or command substitution; shell `-c`/`/c` command strings are rejected.
- Run commands with `shell=False`.
- Keep verification and invariant commands read-only with respect to repository state; mutation invalidates the run.
- Keep `cwd` inside the repository.
- Set timeouts from 1 to 3600 seconds.
- Treat missing executables and timeouts as failed verification evidence.

## Script output and exit codes

Every script supports `--format text|json` and emits an object with:

```json
{
  "schema_version": 1,
  "tool": "inspect-project",
  "result": "pass",
  "head": "abc123",
  "findings": []
}
```

Exit codes:

| Code | Meaning |
|---|---|
| `0` | Operation or gate passed |
| `1` | Expected gate failure, stale state, or failed verification |
| `2` | Invalid arguments or invalid project-control schema |
| `3` | Git or another required environment capability is unavailable |
