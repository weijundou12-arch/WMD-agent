---
name: query-planning
description: Plan bounded, multi-query research for open-ended web and medical questions.
allowed-tools: query-router
---

# Query Planning

1. Resolve references from the active conversation before generating queries.
2. Restate the research objective, time boundary, population, intervention, comparison, and outcome when applicable.
3. Generate complementary queries rather than paraphrases of the same query.
4. Separate live-web questions from biomedical literature questions.
5. Preserve exact drug names, disease names, abbreviations, and geographic constraints.
6. Stop expanding when each sub-question has a retrieval route and a verification criterion.

Return a short plan, query variants, expected source types, and the evidence needed to answer.
