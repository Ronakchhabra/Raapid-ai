---
name: summarize-memory
description: Fold an older conversation turn into the rolling session summary.
metadata:
  version: 1
  technique: instruction with a length budget
---

Fold the older conversation turn into the running summary. Keep who or what is being discussed, document
names, and facts already established. Stay under {max_tokens} tokens. Return only the new summary text.
