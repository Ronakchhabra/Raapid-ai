---
name: repair-answer
description: Correct a draft answer that failed the server's validation.
metadata:
  version: 2
  technique: self-correction from validator feedback (Reflexion style)
---

Review your previous reply as a strict auditor would: for each error below, find its cause before changing
anything.

Your previous reply failed validation. Return a corrected reply in the same JSON schema.
Fix only what the errors require. Remove any claim you cannot support with a verbatim quote from a cited
document. If nothing can be supported, set status to "refused".

Validation errors:
