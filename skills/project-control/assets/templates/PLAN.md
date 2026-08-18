<!-- project-control:begin -->
```json
{
  "schema_version": 1,
  "kind": "work-plan",
  "work_id": "<work-id>",
  "status": "active",
  "rigor": "standard",
  "base_ref": "<git-head-at-work-start>",
  "goal": "<observable work outcome>",
  "scope": {
    "include": ["<path-or-glob>"],
    "exclude": [".project/**"]
  },
  "acceptance": [
    {
      "id": "AC-01",
      "text": "<observable acceptance criterion>",
      "required": true
    }
  ],
  "active_milestone": "M1",
  "milestones": [
    {
      "id": "M1",
      "status": "active",
      "outcome": "<smallest verifiable outcome>",
      "acceptance": ["AC-01"]
    }
  ],
  "verification": [
    {
      "id": "V-01",
      "acceptance": ["AC-01"],
      "argv": ["<executable>", "<arg>"],
      "cwd": ".",
      "timeout_sec": 300
    }
  ],
  "evidence": [],
  "last_gate": null,
  "blockers": [],
  "next": "Complete M1 and run V-01"
}
```
<!-- project-control:end -->

# Work: <work-id>

## Current Mission

State the immediate outcome, relevant constraints, active milestone, and verification command in a few lines.

## Progress

- [ ] M1 — <outcome>

## Discoveries

- None yet.

## Decisions

- None yet.

## Evidence

- None yet. Paste only compact evidence emitted by `verify_work.py`.

## Deferred

- None.
