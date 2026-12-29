---
name: voice-review
description: Review differentiation between narrative and character voices in this novel using local morphological and role-language features, cross-chapter consistency, size-matched distances, chapter shape, repetition, attribution checks, and source-linked candidate sentences. Use during drafting or revision when voice consistency or differentiation needs checking; this does not identify speakers or judge literary quality.
---

# Quantitative Voice Review

Use this tool during drafting or revision to find passages where voices sound similar or drift between chapters. See [usage and metrics](../../../scripts/voice-review.md). Existing writing instructions and character voice references remain authoritative; do not introduce new verbal mannerisms through this skill.

1. Run `extract` on the target chapter to create external labels in `.voice-review/`. Set the narrative voice to `孔明` for the main chapters or `歴史家` for the epilogue. These labels do not change existing instructions on third-person narration or viewpoint limits. Pass `--speakers` with names and the forms narration uses for them, and `--scene-at` for lines where the setting, period, or addressee changes.
2. Read the manuscript and fill in `voice`, using `label` for line ranges. Speaker guesses are proposals only; accept one only after reading the passage. Set `addressee` for characters whose speech depends on whom they address. Use a separate voice only for a different period of life, such as `孔明(少年)`.
3. Review units with `hint` and set `include: false` for quotations, readings aloud, letters, or inner speech. Japanese quotation marks in narration do not necessarily indicate dialogue. Leave unknown speakers as `null`. Only record confirmed speakers and addressees in XML after checking the scene plan and passage against the [manuscript rules](../../../manuscript/AGENTS.md#話者ラベル). Never copy guesses into XML. Pass XML directly to `report` when no external overrides or exclusions are needed.
4. Run `report` on the target chapter together with earlier chapters. Read coverage and warnings, then cross-chapter consistency against its chance level, size-matched distances, markers, minor voices, chapter shape, repeats, and attribution runs before candidates. Treat separation scores and clusters as auxiliary. When comparing against the voice references, `--expect` may take a file in `.voice-review/` transcribed from those references with a `source` for each voice; never invent targets there.
5. Read each flagged passage in context with the relevant voice references. Shared tasks, politeness, addressee, period, or intentional repetition may explain it. When recommending revision, identify the sentence and reason, and revise that passage rather than regenerating the chapter. Do not aim to maximize scores or eliminate every flag.
6. After revision, extract again and verify the labels. Do not reuse labels when the manuscript hash has changed. Do not treat reports with different comparison sets or settings as direct evidence that one revision is better.

Do not conclude that speakers have been identified or that good numbers mean the manuscript is finished. Treat insufficient samples as unevaluable, and do not treat an absence of flags as success. Keep reports, labels, and expectation files out of the manuscript and `docs/`.
