---
name: evidence-reranking
description: Rerank evidence with relevance, quality, directness, recency, and study-design weights.
allowed-tools: hybrid-retriever,weighted-evidence-gate
---

# Evidence Reranking

1. Keep lexical and dense ranks separate until reciprocal rank fusion.
2. Cap the cross-encoder shortlist and include at most one passage per paper.
3. Treat model reranking as a relevance signal. Assess evidence strength independently using source quality, support, recency, and study design.
4. Verify a claim against the cited passage before attributing clinical support.
5. Preserve conflicting evidence and older, directly relevant studies.
6. Fall back to the available ranking when a provider fails. Record the stage that actually ran.

Return ranked evidence and the factors that materially changed the order.
