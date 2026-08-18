---
name: project-control
description: Control long-running coding work with repository-native intent, plans, Git reconciliation, verification evidence, architecture constraints, and completion gates. Use when a repository already contains `.project/`, when the user explicitly asks to initialize or resume project control, or when multi-file bugs, features, refactors, public API/schema/auth/security changes, scope changes, milestone handoffs, or completion claims need durable cross-session control. Do not initialize project control implicitly for simple questions or trivial edits in an uninitialized repository.
---

# Project Control

Keep coding work aligned, verifiable, and resumable. Let the coding agent explore and implement; use this skill to preserve intent, reconcile reality, control drift, and decide state transitions.

## Preserve These Invariants

1. Treat Git, code, tests, builds, and runtime observations as observed reality; never replace them with conversation memory.
2. Treat `PROJECT.md` and an approved `SPEC.md` as desired intent; never let existing code silently redefine them.
3. Make scope expansion explicit before implementing it.
4. Never weaken acceptance criteria merely because implementation is difficult.
5. Keep `PLAN.md` as living cross-session state, not a one-time chat artifact.
6. Distinguish Milestone DONE from Work DONE and preserve all remaining milestones.
7. Require current evidence, alignment, and continuity before declaring DONE.
8. Never promote an observed repository pattern directly into an architecture invariant.
9. Mechanically enforce only Enforced invariants; require judgment for Confirmed invariants.
10. Use the lightest route that remains safe and keep context itself within budget.

Do not commit, push, merge, delete user work, or rewrite unrelated dirty changes unless the user separately authorizes that action.

## Resolve Skill Resources

Resolve every bundled path relative to the directory containing this `SKILL.md`; do not assume the current working directory is the skill directory. In commands below, replace `<skill-dir>` with that directory.

Use Python 3.9 or newer. The scripts require only Git and the Python standard library.

## Run the Control Kernel

Follow this order:

`TRIAGE -> CONTEXT SELECT -> RECONCILE -> CHANGE INTAKE -> DURABLE WORK -> EXECUTE/VERIFY -> GATE -> PERSIST`

### 1. Triage

Classify the request as Question, Fast, Standard, or Full.

| Route | Use when | Durable assets |
|---|---|---|
| Question | The user asks for explanation, review, or diagnosis without a change | None |
| Fast | The change is local, reversible, clear, and does not alter a public contract or boundary | Usually none |
| Standard | Work spans files, has uncertainty, or belongs to an active Work | `PLAN.md` |
| Full | Work affects API, schema, data migration, auth, security, architecture, or a major refactor | `SPEC.md` and `PLAN.md` |

Escalate as soon as a higher-risk signal appears. Do not downgrade merely to avoid process.

For Standard or Full work, read [references/protocol.md](references/protocol.md). Read it again when a new request arrives during active work.

### 2. Select Context

Load only what the task needs:

- HOT: current mission, active milestone, relevant constraints, verification commands, remaining milestones.
- WARM: active PLAN/SPEC plus relevant PROJECT and ARCHITECTURE sections.
- COLD: archive and old baselines only when tracing history.

Treat `STATUS.md` as a disposable index. Do not use it as proof.

### 3. Reconcile Reality

Run:

```bash
python3 <skill-dir>/scripts/inspect_project.py --repo . --format json
```

Before editing:

- identify HEAD, staged, unstaged, and untracked files;
- preserve user-owned dirty changes;
- identify the sole active or blocked Work;
- compare active milestone and generated STATUS with PLAN and Git;
- report invalid or conflicting state instead of silently overwriting it.

If `.project/` is absent, do not initialize it unless the user explicitly requested Project Control. For explicit initialization, read [references/bootstrap.md](references/bootstrap.md), then run:

```bash
python3 <skill-dir>/scripts/bootstrap_project.py --repo . --project-name "<name>"
```

Replace high-impact `UNKNOWN` values using repository evidence or explicit user direction. Never invent project intent.

### 4. Intake Change

Classify a new request during active work as exactly one of:

- `FIX_NOW`: necessary for current acceptance;
- `INTEGRATE`: belongs in the current approved outcome;
- `DEFER`: useful but outside the current delivery;
- `NEW_WORK`: independent proposed Work;
- `SPEC_CHANGE`: changes behavior or acceptance;
- `PROJECT_CHANGE`: changes the project North Star, scope, or non-goals.

Update durable intent before implementing `INTEGRATE`, `SPEC_CHANGE`, or `PROJECT_CHANGE`. Ask for a decision when the new classification materially changes intent and the user has not already authorized it.

When approved SPEC behavior changes, set SPEC back to `draft`, update affected acceptance and verification definitions, and discard the now-stale evidence and gate record before implementation.

### 5. Establish Durable Work

For Standard or Full work:

1. Read [references/state-schema.md](references/state-schema.md).
2. Copy [assets/templates/PLAN.md](assets/templates/PLAN.md) to `.project/work/<work-id>/PLAN.md`.
3. Replace every placeholder and keep the JSON valid.
4. Record the current Git commit as `base_ref`.
5. Define explicit include/exclude scope, observable acceptance criteria, milestones, verification commands, blockers, and one next action.
6. For Full work, also copy and complete [assets/templates/SPEC.md](assets/templates/SPEC.md).
7. Keep SPEC `draft` until its behavior is authorized by the user's unambiguous request or explicit confirmation; then mark it `approved` before the Work transition.
8. Keep exactly one active or blocked Work in the worktree.

Use rolling-wave planning: make the active milestone precise, the next milestone moderately detailed, and later milestones outcome-oriented. Expand a milestone when it becomes active.

If unrelated dirty files already exist, do not attribute them to the Work. Resolve their ownership, isolate the Work in a clean worktree, or request a scope decision before relying on drift results.

### 6. Execute and Verify

Use specialized skills and repository tools for implementation. Keep Project Control focused on intent, state, evidence, and gates.

Implement the smallest verifiable behavior slice. After implementation, run PLAN-declared verification:

```bash
python3 <skill-dir>/scripts/verify_work.py --repo . --plan .project/work/<work-id>/PLAN.md --format json
```

By default the script runs only commands mapped to the active milestone. Use repeated `--verification <id>` for a narrower set, and use `--all` only for an intentional Work-wide or final regression run.

The script never edits PLAN. Copy its compact `evidence` entries into the PLAN JSON and summarize only the observed result in the Markdown Evidence section. Do not paste full logs.

Evidence records the verification definition, acceptance contract, Git revision, and impact-scope content fingerprint. Verification commands must be read-only with respect to tracked and untracked repository state; mutation makes the run fail. Replace older evidence for the same verification ID; Git already preserves history. Rerun verification after any of these change.

### 7. Gate State Transitions

Before marking a milestone done, read [references/gate.md](references/gate.md), then run:

```bash
python3 <skill-dir>/scripts/check_drift.py --repo . --plan .project/work/<work-id>/PLAN.md --transition milestone --format json
```

After the last milestone passes, persist every milestone as `done`, set `active_milestone` and `next` to null, keep Work `active`, then run the pre-transition Work gate:

```bash
python3 <skill-dir>/scripts/check_drift.py --repo . --plan .project/work/<work-id>/PLAN.md --transition work --format json
```

Apply all relevant dimensions:

- Functional
- Regression
- Scope
- Architecture
- Evidence
- Continuity

Treat outcomes as:

- `PASS`: the requested transition is supported;
- `FAIL`: deterministic evidence contradicts it;
- `NEEDS_DECISION`: scope, specification, project intent, or Confirmed architecture needs judgment.

Only after the Work transition returns `PASS` may status become `done`. Never mark Work done while required acceptance lacks current evidence, blockers remain, a milestone remains, `active_milestone` is non-null, or `next` still names work.

After every gate run, copy the emitted `gate_record` into PLAN `last_gate`. The record is a compact derived result; `inspect_project.py` marks it stale when HEAD or Work-scope content changes.

### 8. Persist the Minimum

After meaningful progress:

- update PLAN progress, discoveries, decisions, evidence, blockers, and next action;
- update SPEC only when behavior changes;
- update PROJECT only when project intent changes;
- update ARCHITECTURE only with supported facts and the correct invariant level;
- rebuild STATUS explicitly:

```bash
python3 <skill-dir>/scripts/inspect_project.py --repo . --write-status
```

When the Work gate passes, move the completed Work directory into `.project/archive/`. Preserve final PLAN/SPEC and compact rationale. Do not archive a failed or undecided Work.

## Keep User Updates Compact

Report:

1. current route and Work/milestone;
2. material drift, blockers, or decisions;
3. verification evidence and gate outcome;
4. the concrete next action.

Do not reproduce the whole control state in chat. The repository is the durable record.
