# Engineering Gate

Apply gates to the affected surface, not automatically to the entire repository.

## Six dimensions

| Gate | Question | Minimum evidence |
|---|---|---|
| Functional | Do the acceptance criteria hold? | Focused test, API/runtime observation, or equivalent artifact |
| Regression | Did the change break affected existing behavior? | Affected tests and comparison with bootstrap baseline |
| Scope | Did implementation silently expand beyond PLAN? | Git diff compared with include/exclude globs |
| Architecture | Did the change affect or violate a real invariant? | Confirmed review or Enforced command result |
| Evidence | Is every DONE claim supported at the relevant revision? | Verification ID, result, HEAD, impact scope, observed outcome |
| Continuity | Are there remaining milestones or required criteria? | Milestone and acceptance state from PLAN |

`verify_work.py` supplies Functional and Regression evidence through the PLAN-declared acceptance mappings and affected checks. `check_drift.py` deterministically reports the four mechanical dimensions—Scope, Architecture, Evidence, and Continuity—and gates the requested state transition. A complete engineering Gate combines both outputs; never reinterpret a mechanical PASS as proof that an omitted regression check ran.

Verification defaults to the active milestone. Use `verify_work.py --all` only when the intended gate requires Work-wide evidence, especially before the final Work transition.

## Rigor

- **Fast:** Functional, Regression, and Evidence; add other gates when a signal appears.
- **Standard:** Apply all six gates to the Work scope.
- **Full:** Apply all six gates, all relevant invariant checks, compatibility/migration checks, and preferably fresh-context review.

## Evidence validity

Evidence is current only when:

1. its verification command passed;
2. the repository HEAD did not change while the command ran;
3. the current impact-scope content fingerprint still matches;
4. the corresponding acceptance criterion hash still matches;
5. the verification definition hash still matches.

An unrelated documentation commit does not automatically invalidate code evidence. An unknown or missing evidence revision does.

## Completion rules

Milestone PASS requires:

- all acceptance assigned to that milestone has current passing evidence;
- no silent scope expansion;
- no affected Confirmed invariant awaiting review;
- no Enforced invariant failure.

Work PASS additionally requires:

- a Full Work has an approved, non-superseded SPEC;
- every required acceptance criterion has current passing evidence;
- every milestone is `done`;
- `active_milestone` is null;
- no blockers remain;
- no future implementation step remains in `next`.

Gate the intended transition explicitly before writing it:

```bash
python3 <skill-dir>/scripts/check_drift.py --repo . --plan .project/work/<work-id>/PLAN.md --transition milestone
python3 <skill-dir>/scripts/check_drift.py --repo . --plan .project/work/<work-id>/PLAN.md --transition work
```

For the Work transition, first persist the pre-DONE state: every milestone `done`, `active_milestone=null`, `next=null`, Work still `active`. Change Work to `done` only after the transition gate returns `PASS`.

Copy the command's `gate_record` into PLAN `last_gate` after every run, then rebuild STATUS. Never hand-author a passing gate record.

Never infer Work DONE from a green test suite alone.

## Gate outcomes

Use exactly one:

- `PASS`: the requested milestone or Work transition is supported.
- `FAIL`: deterministic evidence or state contradicts the transition.
- `NEEDS_DECISION`: scope, specification, project intent, or Confirmed architecture requires judgment.

Keep reports compact:

```text
GATE: PASS
Functional   PASS  AC-01..AC-03
Regression   PASS  affected tests
Scope        PASS  no expansion
Architecture PASS  enforced checks passed
Evidence     PASS  HEAD abc123
Continuity   PASS  M2 done; M3 remains

Work: ACTIVE
Next: M3 end-to-end verification
```

When a gate fails, report the failing claim, evidence, and smallest corrective action. Do not add generic fallback work.
