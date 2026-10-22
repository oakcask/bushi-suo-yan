---
name: repo-guardrails
description: Add, revise, or review repository rules for this historical novel. Use when changing AGENTS.md, project-local skills, or validation scripts; documentation placement and routes use docs-progressive-disclosure.
---

# Repository Guardrails

Add the smallest rule that prevents a concrete mix-up or loss of writing material in this historical novel project.

## Inspect Before Changing Rules

Read `AGENTS.md`, the root `README.md`, and the index or skill for the affected area. Identify the problem to prevent and the tasks that need the rule. Choose placement from the current project and request rather than a fixed template.

## Place Rules by Trigger

- Put broadly applicable principles and short routing instructions in `AGENTS.md`.
- Put task-specific procedures in the skill for that task.
- Keep writing-input classification, placement, and ownership in the [documentation authoring policy](../../../docs/reference/documentation-authoring.md). Use [docs-progressive-disclosure](../docs-progressive-disclosure/SKILL.md) for structural changes.
- Keep indexes focused on discovery instead of duplicating detailed rules.
- Extend an existing check when a concrete need justifies mechanical validation. Use `scripts/check-doc-links.py` for local Markdown links.

## Implement and Verify

Do not change the novel's plans, manuscript, or historical interpretations merely to improve repository rules. Preserve user instructions. Avoid environment-specific absolute paths and unnecessary dependencies.

Keep `AGENTS.md` limited to concise, broadly applicable principles and routes. Put detailed procedures in the owning skill or policy. Check nearby rules for duplication, contradictions, and references to nonexistent locations.

When adding or changing a checker, demonstrate that valid material passes and the intended violation is detected. Report the problem addressed, the authority for the rule, the validation performed, and any judgment that cannot be automated.
