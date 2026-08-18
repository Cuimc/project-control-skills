# Project Control Protocol

## Contents

1. Authority model
2. Task routes
3. Context selection
4. Reconciliation
5. Change intake
6. Work state
7. Persistence

## Authority model

Maintain separate kinds of truth:

| Truth | Authority | Meaning |
|---|---|---|
| Desired project intent | `.project/PROJECT.md` | Why the project exists and what is in or out of scope |
| Desired work behavior | active `SPEC.md`, then `PLAN.md` | What the current change must accomplish |
| Observed reality | Git, code, tests, build, runtime | What currently exists and what actually passes |
| Execution state | active `PLAN.md` reconciled with reality | What is done, active, blocked, and next |
| Dashboard | `.project/STATUS.md` | Disposable projection of the other sources |

Never let conversation memory silently replace any of these sources. Never let existing code silently redefine approved project intent.

## Task routes

Use the lightest route that remains safe.

### Question

Answer read-only questions without creating or changing project-control state.

### Fast

Use for a local, reversible change with a clear outcome that does not alter a public contract, schema, security boundary, data model, or architecture boundary.

- Inspect current Git state.
- Read only relevant project constraints when `.project/` exists.
- Make the focused change.
- Run focused verification.
- Do not create a Work directory.

### Standard

Use for multi-file work, non-local bugs, uncertain implementation, or any change associated with an existing active Work.

- Create or resume `.project/work/<id>/PLAN.md`.
- Define explicit scope and acceptance criteria.
- Use rolling-wave milestones.
- Apply all six gates to the affected surface.

### Full

Use for public API, schema, authentication, authorization, security, data migration, architecture changes, or major refactors.

- Create both `SPEC.md` and `PLAN.md`.
- Make behavior, edge cases, compatibility, and non-goals explicit.
- Use independently verifiable milestones.
- Prefer a fresh-context review when the host supports it and user authorization permits it.

Escalate immediately when execution reveals a higher-risk signal. Never weaken acceptance criteria to avoid escalation.

## Context selection

Load context by temperature:

- **HOT:** current mission, active milestone, relevant constraints, verification commands, remaining milestones.
- **WARM:** active PLAN/SPEC, relevant PROJECT sections, affected ARCHITECTURE sections.
- **COLD:** archived work, old baselines, and historical decisions.

Do not load all `.project/` documents by default. `STATUS.md` is an index, not evidence; verify it against `inspect_project.py` before relying on it.

## Reconciliation

Before editing:

1. Inspect Git HEAD, staged, unstaged, and untracked files.
2. Identify user-owned dirty changes and preserve them.
3. Parse active Work state.
4. Compare active milestone, scope, evidence HEAD, and remaining milestones with repository reality.
5. Classify contradictions instead of silently repairing them.

Use these finding classes:

- `state-invalid`: schema or state-machine violation.
- `status-stale`: generated STATUS disagrees with sources.
- `scope-drift`: changed implementation files fall outside PLAN scope.
- `evidence-stale`: code affecting a verification changed after evidence was recorded.
- `architecture-review`: a Confirmed constraint is affected.
- `architecture-fail`: an Enforced constraint check failed.
- `continuity-fail`: DONE conflicts with remaining milestones or acceptance criteria.

## Change intake

Classify every new request that arrives during active work:

| Class | Rule | State action |
|---|---|---|
| `FIX_NOW` | Necessary to satisfy current acceptance | Keep scope or explicitly refine it |
| `INTEGRATE` | Belongs to the current approved outcome | Update PLAN before implementation |
| `DEFER` | Useful but not required now | Add to Deferred; do not implement |
| `NEW_WORK` | Independent outcome | Create proposed Work; do not pollute active Work |
| `SPEC_CHANGE` | Changes behavior or acceptance | Update SPEC/PLAN and invalidate affected evidence |
| `PROJECT_CHANGE` | Changes North Star, project scope, or non-goals | Require explicit intent and update PROJECT |

If classification would materially change project or behavior intent and the user has not already requested that change, pause for a decision.

Changing an approved behavior contract returns SPEC to `draft`. Approve the revised contract only after the change is authorized, and rerun affected verification and gates.

## Work state

Allow these transitions:

```text
proposed -> active <-> blocked
active --all milestones done + Work gate PASS--> done -> archived
```

Within one worktree:

- Allow at most one active Work.
- Allow exactly one active or blocked milestone for active Work, except the final pre-DONE state where all milestones are done and `active_milestone` is null.
- Keep future milestones as outcomes and acceptance mappings; expand them only when activated.
- Treat Milestone DONE and Work DONE as different transitions.

## Persistence

Persist only durable facts:

- Update PLAN progress, decisions, discoveries, evidence, blockers, and next action.
- Update SPEC only when behavior changes.
- Update PROJECT only when project intent changes.
- Update ARCHITECTURE only with supported facts; never promote Observed or Candidate rules automatically.
- Rebuild STATUS rather than manually curating it.
- Archive only after the Work gate passes.

Use specialized skills for implementation details. Project Control wraps their work with state and gates; it does not replace code review, security, deployment, document, or framework-specific workflows.
