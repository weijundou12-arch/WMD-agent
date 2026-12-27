---
name: citation-verification
description: Verify that important answer claims are supported by traceable evidence.
allowed-tools: citation-checker,evidence-gate
---

# Citation Verification

1. Identify every medically important, current, numeric, legal, price, or policy claim.
2. Resolve each numbered citation against the shared source dictionary. Require at least one source that directly supports each important claim.
3. Reject citations that merely mention the topic without supporting the statement.
4. Confirm that citation metadata resolves to the same article or page used as evidence.
5. Downgrade confidence when evidence is indirect, contradictory, or unavailable.
6. Remove unsupported claims or rewrite them as uncertainty.
7. Fail closed when citations are required and no verifiable evidence remains.

Return coverage status, unsupported claims, and the final citation set.
