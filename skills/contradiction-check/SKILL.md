---
name: contradiction-check
description: Detect disagreement, scope mismatch, and uncertainty across retrieved sources.
allowed-tools: cross-source-verifier
---

# Contradiction Check

1. Compare sources at the claim level rather than by overall topic similarity.
2. Distinguish true contradiction from different populations, endpoints, dates, doses, or jurisdictions.
3. Keep minority or negative findings when their methods are credible.
4. Prefer higher-quality direct evidence when findings cannot be reconciled.
5. State what is agreed, what differs, and why the difference may exist.
6. Lower confidence when unresolved conflict changes the direct answer.

Return an agreement map and concise uncertainty notes for synthesis.
