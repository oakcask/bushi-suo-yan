---
name: repo-guardrails
description: Add, revise, evaluate, or remove guardrails for this Japanese shared-world SF short-story repository. Use when changing AGENTS.md instructions, project-local skills, anthology structure rules, setting or glossary policy, manuscript safety, story-ID conventions, workflow checks, validation scripts, or any rule intended to prevent future agent or repository drift.
---

# Repository Guardrails

Add the smallest guardrail that meaningfully reduces a concrete risk. Put each rule where its trigger will cause agents or authors to read it.

## Inspect Before Changing Policy

1. State the failure mode to prevent.
2. Read `AGENTS.md`, the root `README.md`, and the README or skill that owns the affected area.
3. Classify the rule as always-on, task-specific, directory-specific, author-facing, mechanically enforceable, or a combination.
4. Choose the narrowest effective owner from the placement guide below.
5. Implement concise policy text or lightweight validation.
6. Check for duplicated or contradictory rules in nearby files.
7. Verify discoverability. If enforcement is mechanical, demonstrate that the check passes valid state and can report invalid state.

If the user is only discussing possible policy, explain placement and tradeoffs without editing files.

## Use the Existing Owners

- `AGENTS.md`: Keep always-on behavior and short routing lines that must affect most agent turns.
- `.agents/skills/repo-guardrails/`: Keep the decision process for designing and reviewing repository policy.
- `.agents/skills/organize-writing-project/`: Keep detailed rules for `settings/`, `glossary/`, `drafts/`, `manuscript/`, story workspaces, promotion to manuscript, and stable story IDs.
- `README.md`: Keep the human-facing project map and normal writing workflow.
- Directory README files: Keep local author guidance for the content owned by that directory.
- `settings/`: Keep shared-world canon and unresolved shared-setting questions, not agent policy.
- `glossary/`: Keep canonical terms and spelling policy, not general workflow instructions.
- `references/`: Keep the durable ledger of sources consulted for setting work and their end-matter selection; do not treat the retrieval cache as this authority.
- `drafts/000-collection-plan.md`: Keep collection order, story roles, and status.
- `drafts/stories/NNN-slug/`: Keep story-specific planning, uncertainty, and working prose.
- `manuscript/`: Keep adopted reader-facing stories only; never use it as a policy store.
- `.agents/skills/organize-writing-project/scripts/check_structure.py`: Extend the existing checker for deterministic layout, naming, story-ID, registration, stale-reference, or manuscript-TODO invariants.

Do not create generic `notes/`, `stories/`, or `lexicon/` directories from the upstream repository. This project deliberately uses `settings/`, `drafts/stories/`, `manuscript/`, and `glossary/`.

## Place Rules by Trigger

Use `AGENTS.md` when the rule must shape nearly every task, is judgment-based, or routes agents to a required skill. Keep the entry brief.

Use a project-local skill when a task needs a repeatable workflow, decision tree, checklist, or domain context. Make its frontmatter description name the triggering requests and files.

Use a directory README when the rule guides authors working in that directory and does not need to control unrelated agent turns.

Use `settings/04-open-questions.md` when the issue is an unresolved fictional-world choice rather than repository policy.

Use the existing structure checker when a violation can be detected deterministically. Prefer extending it over adding another validator or dependency.

## Protect Repository Boundaries

- Preserve prose while changing policy or file placement unless editorial changes are explicitly requested.
- Never promote a draft to `manuscript/`, resolve fictional ambiguity, or renumber an existing short story merely to satisfy a guardrail.
- Keep one long-form rule in one owning location. Add only concise pointers elsewhere when discoverability requires them.
- Keep environment-specific and absolute paths out of repository files, examples, comments, logs, and generated policy.
- Reuse current names, scripts, and directory boundaries.
- Avoid new dependencies and broad automation unless the failure risk justifies their maintenance cost.
- Keep checks read-only unless their command explicitly performs a requested repair.

## Audit AGENTS.md

Whenever editing `AGENTS.md`, remove task-specific recipes, long checklists, and duplicated rationale from the touched section. Move them to the owning skill or README, then leave a short always-on principle or routing line.

Do not weaken user-supplied operating constraints while shortening the file. Preserve rules about reasoning language, paths, command output, and Git write isolation unless the user explicitly changes them.

## Report the Result

Briefly state:

- the risk addressed;
- the chosen owner and why;
- any overlapping rule consolidated or intentionally retained;
- the validation performed and any remaining judgment that cannot be automated.
