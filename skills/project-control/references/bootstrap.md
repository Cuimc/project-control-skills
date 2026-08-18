# Bootstrap Existing Projects

Bootstrap only when the user explicitly asks to initialize Project Control. Do not add `.project/` implicitly to an uninitialized repository for a trivial task.

## Procedure

1. Run `bootstrap_project.py --repo <repo> --project-name <name>`.
2. Inspect entry points, manifests, build files, tests, documentation, and major modules.
3. Recover product intent from repository evidence and explicit user direction.
4. Keep unsupported statements as `UNKNOWN`.
5. Trace only the critical flows needed to establish a useful system map.
6. Run the project's existing build, test, lint, and typecheck commands when they are discoverable and safe.
7. Record exact pre-change failures in the generated bootstrap baseline.
8. Classify architecture statements as Observed, Candidate, Confirmed, or Enforced.
9. Regenerate STATUS with `inspect_project.py --write-status`.

## Authority rules

- Code establishes observed structure, not desired intent.
- Repetition in code is not proof of an architecture invariant.
- README or design documentation may support a Confirmed constraint when it is current and unambiguous.
- An Enforced invariant must have a deterministic local command.
- Existing failing checks are baseline evidence, not permission to add regressions.

## Bootstrap output

Bootstrap creates:

```text
.project/
├── PROJECT.md
├── ARCHITECTURE.md
├── STATUS.md
├── work/
└── archive/bootstrap-<date>/BASELINE.md
```

The script writes new control files only. It refuses to overwrite an existing `.project/` control surface.

## Minimum useful baseline

Before considering bootstrap complete, replace the high-impact `UNKNOWN` entries for:

- the project problem and North Star;
- in-scope and non-goal boundaries;
- entry points and major modules;
- critical user or system flows;
- discoverable verification commands;
- current known failures;
- architecture constraints that have real supporting evidence.

Do not delay all coding merely because low-impact unknowns remain. Keep them explicit and resolve them when work reaches the affected area.
