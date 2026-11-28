# Spec Kit Integration (AI-Assisted Development)

This repository adopts [GitHub Spec Kit](https://github.com/github/spec-kit) to support
spec-driven development with Claude Code.

## Layout

| Path | Purpose |
|------|---------|
| `.specify/memory/constitution.md` | Project constitution (principles and quality gates) |
| `.specify/templates/` | Templates for specs, plans, tasks, and checklists |
| `.specify/scripts/powershell/` | Helper scripts used by the skills |
| `.specify/workflows/` | Workflow definitions |
| `.claude/skills/speckit-*` | Claude Code skills exposing the Spec Kit commands |

## Workflow

Run these skills in Claude Code, in order:

1. `/speckit-constitution` - define or update the project principles.
2. `/speckit-specify` - create a feature spec from a natural-language description.
3. `/speckit-clarify` - resolve underspecified areas in the spec.
4. `/speckit-plan` - generate the implementation plan and design artifacts.
5. `/speckit-tasks` - generate a dependency-ordered `tasks.md`.
6. `/speckit-analyze` - check consistency across spec, plan, and tasks.
7. `/speckit-implement` - execute the tasks.

Optional: `/speckit-checklist` generates a requirements-quality checklist, and
`/speckit-converge` appends any remaining unbuilt work to `tasks.md`.

## Notes

- The constitution is still the unfilled template; fill it in with `/speckit-constitution`
  before the first feature.
- Feature artifacts are created under `specs/<feature>/`.
- Spec Kit version: 1.4.5 (see `.specify/integration.json`).
