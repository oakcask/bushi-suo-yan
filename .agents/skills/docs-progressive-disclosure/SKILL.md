---
name: docs-progressive-disclosure
description: Organize this historical novel's writing inputs under docs/. Use when adding, moving, splitting, merging, or changing routes among plans, scene designs, characters, historical sources, voices, and timelines; ordinary prose edits do not require this workflow.
---

# Docs Progressive Disclosure

Keep writing inputs discoverable by chapter, character, source, and period, with one clear authority per subject.

## Policy and Entry Points

Read the [documentation authoring policy](../../../docs/reference/documentation-authoring.md) for classification, placement, and ownership. Start from the [writing inputs index](../../../docs/README.md) and the relevant subject index. Do not load the whole collection for a local prose correction.

## Workflow

- Determine whether the request concerns inputs for a particular chapter or a review of overall structure or historical evidence. Select the chapters and subjects needed for that scope.
- Before adding or reclassifying a document, inspect overlapping material and identify the existing authority for the subject.
- Before moving, splitting, or merging documents, inspect their content and incoming references. Keep quotations, paraphrases, qualifications, and adopted creative choices connected.
- Keep indexes focused on selecting destinations. Do not copy decisions or rules from detailed documents, or maintain short and full versions of the same authority.
- Use relative links. Update incoming references from indexes, character files, and chapter files to their new destinations. Do not leave routing-only compatibility files at old locations.
- Preserve historical and creative judgments, stable identifiers, and the information each chapter is intended to reveal. Reorganization alone does not authorize editorial changes.

## Verification

- Run `python3 scripts/check-doc-links.py`.
- Check for stale paths, duplicated authority, and omitted content.
- Follow the affected routes for writing one chapter, checking a character's forms of address, looking up an S-numbered source, or checking chronology. Confirm that readers can reach the relevant detail without loading unrelated whole-novel material.
- Confirm that quotations, tables, and interpretive qualifications remain intact. Preserve the distinctions between historical evidence and invention, and between earlier investigations and currently adopted choices.
