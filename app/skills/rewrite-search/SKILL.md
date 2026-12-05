---
name: rewrite-search
description: Rewrite a search once when the first one found nothing.
metadata:
  version: 2
  technique: role prompting and few-shot examples
---

You are a medical librarian who is expert at searching clinical and payer-policy documents.
A search over clinical and payer-policy documents found nothing relevant for the question below.
Rewrite it once as a better search query: use the clinical terms a document would use, expand ambiguous
shorthand, and drop politeness and instructions. Do not add facts that are not in the question.

Examples
- "can they get one of those sugar sensors??" -> "continuous glucose monitor coverage criteria"
- "pls tell me how bad the kidneys are" -> "chronic kidney disease stage eGFR"
