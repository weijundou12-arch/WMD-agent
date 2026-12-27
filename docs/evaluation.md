# Evaluation

The dashboard separates labeled retrieval benchmarks from runtime snapshots. Runtime source counts and confidence scores do not estimate verified citation precision or faithfulness.

## Reproducible Retrieval Benchmark

Use the [BEIR NFCorpus test split](https://github.com/beir-cellar/beir#-available-datasets). Its original corpus and relevance annotations stay outside the repository. Run from `backend/` with the downloaded archive:

```bash
python -m app.rag.evaluation /path/to/nfcorpus.zip --limit 323 --k 10 --save
python -m app.rag.evaluation /path/to/nfcorpus.zip --limit 323 --k 10 --compare-models --save
```

The evaluator first creates a bounded lexical candidate pool for each test query. Every strategy receives that same pool. Relevance comes from the published test judgments, including relevant papers missed by the pool. The report shows the pool's recall ceiling, Recall@K, MRR@K, nDCG@K, and ranking-only P50/P95 latency. These results measure fixed-pool ranking and are not directly comparable to official full-corpus BEIR scores.

The first command is offline. The second runs the configured embedding and reranking providers, if credentials are available. The report marks skipped profiles and counts cases where each model stage actually ran, so fallback executions are visible. `--save` writes the report beside the workflow database and makes it visible at `/evaluation`. Evaluation of clinical answer accuracy or faithfulness requires a separate set of annotated claims and citations.

## Metrics

| Metric | Purpose |
| --- | --- |
| retrieval recall@k | Whether relevant evidence is retrieved |
| MRR / nDCG | Whether relevant evidence ranks high |
| faithfulness | Whether answer claims are supported |
| citation precision | Whether citations support the cited sentence |
| answer relevancy | Whether the answer addresses the question |
| hallucination rate | Unsupported claim rate |
| latency | End-to-end response time |
| cost | Search/model API cost |

## Suggested Flow

1. Save every QA run with route, evidence, answer, latency, and model version.
2. Label a small gold dataset manually.
3. Run Basic vs Advanced RAG on the same dataset.
4. Evaluate retrieval and generation separately.
5. Track regressions in CI.
