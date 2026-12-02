---
name: evidence-reranking
description: Rerank evidence with relevance, quality, directness, recency, and study-design weights.
allowed-tools: hybrid-retriever,weighted-evidence-gate
---

# Evidence Reranking

1. Deduplicate records before scoring.
2. Combine retrieval similarity with reranker relevance.
3. Add source quality, evidence directness, recency, consistency, and study-design quality.
4. Keep a direct but older high-quality study above a recent, weakly related page.
5. Preserve conflicting evidence in the candidate set.
6. Select a small final set that covers the main claim, limitations, and disagreement.
7. Apply the configured evidence gate after reranking, not before.

Return ranked evidence and the factors that materially changed the order.
