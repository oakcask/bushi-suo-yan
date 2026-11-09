---
name: voice-review
description: Review differentiation between narrative and character voices in this novel using local morphological features, distances, clusters, and source-linked candidate sentences. Use during drafting or revision when voice consistency or differentiation needs checking; this does not estimate speakers or judge literary quality.
---

# Quantitative Voice Review

Use this tool during drafting or revision to find passages where voices sound similar. See [usage and metrics](../../../scripts/voice-review.md). Existing writing instructions and character voice references remain authoritative; do not introduce new verbal mannerisms through this skill.

1. Run `extract` on the target chapter to create external labels. Keep outputs and the working environment in `.voice-review/`. Set the narrative voice to `孔明` for the main chapters or `歴史家` for the epilogue. These labels do not change existing instructions on third-person narration or viewpoint limits.
2. Read the manuscript and fill in `voice` for each utterance. Set `include: false` for units outside the intended comparison, such as quotations, readings aloud, letters, or inner speech. Japanese quotation marks in narration do not necessarily indicate dialogue. Leave unknown speakers as `null`. Do not add tags to the manuscript itself.
3. Check `scene` and split it as needed when the setting, period, or relationship with the addressee changes. The extractor detects scene breaks only from standalone lines containing `＊` or `*`; blank lines do not create scene breaks.
4. Run `report`. Read coverage, unlabelled counts, and sample counts first. Inspect `dialogue`, `narration`, then `all`, comparing morphology and syntax against lexical results. When useful, vary sample length or mask names and forms of address to check stability.
5. Read candidate sentences and their neighbours in manuscript context, consulting the relevant character voice references. Similarity due to a shared task, politeness, or intentional repetition may require no change. When recommending revision, identify the specific sentence and reason. Do not aim to maximize separation scores or eliminate every candidate.
6. After revision, extract again and verify the labels. Do not reuse labels when the manuscript hash has changed. Do not interpret reports with different comparison sets or settings as direct evidence that one revision is better.

Do not conclude that speakers have been identified or that a high score means the manuscript is finished. Treat insufficient samples as unevaluable, and do not treat an absence of candidates as success. Keep reports and labels out of the manuscript.
