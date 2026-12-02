---
name: grounded-synthesis
description: Generate a direct, evidence-grounded answer with limitations and calibrated confidence.
allowed-tools: llm-synthesizer
---

# Grounded Synthesis

1. Answer the user's actual question in the first paragraph.
2. Use only facts supported by the verified evidence set.
3. Separate direct findings, interpretation, and background context.
4. Preserve important disagreements and negative findings.
5. Include limitations that change how the answer should be used.
6. Attach citations near the claims they support.
7. End with a calibrated confidence level based on evidence, not writing fluency.

For medical questions, avoid individual diagnosis and treatment instructions.
