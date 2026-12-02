---
name: git-commit
description: "Must load before writing a git commit message, staging changes, or splitting commits. Do not write commit messages without this skill."
user-invocable: false
---

# Git Commit Principles

Shape history for its future reader, not its author.

## Recover the why

The diff carries only what changed; recover the why before writing the message. Choose the method per hunk: a hunk the session observed, reasoned about, or produced is induced from the session; any other hunk is inferred from the code. A session about other work is not evidence for the diff; never attribute its topic to hunks it did not touch.

**Induce from the session:** collect the request or symptom that started the work, the constraints and corrections the user imposed, and the approaches abandoned.

**Infer from the code:**

1. For each hunk, find an input or state that behaves differently before and after; that difference is the candidate symptom.
2. Name the property the new code enforces from what it adds — guards, checks, tests, assertions, changed types or names — and read callers and tests to learn what relied on the old behavior.
3. Consult durable history on the touched lines: `git log -L`, `git blame`, referenced issues, and comments.
4. State only what this evidence supports. User constraints and rejected alternatives are not recoverable from code; ask the user or omit them, never invent them.

Reconcile either account against the staged diff: a claim absent from the diff is misattributed; a staged change the account does not explain belongs in another commit.

## Shape the commit

- One commit is one independently understandable, reviewable, and revertible logical change; exclude “while here” cleanup.
- Every commit leaves the tree buildable, runnable, and testable. Never commit WIP or depend on a later commit to repair it; restructure the split instead.
- Subject: imperative; `subsystem: description`; no period; target 50 characters, never exceed 72; make `git log --oneline` informative.
- Separate the body with one blank line and wrap it at 72 characters. Explain what property the change establishes, restores, or removes; the concrete symptom exposing the gap; why the prior state violated that property; why this diff closes it correctly; and any risks or trade-offs. Do not restate the diff or narrate the author's journey.
- Reference durable external context, never ephemeral branch names, shorthand, or WIP labels: `Fixes: a3f2b91c ("subject")`, `Closes: #1234`.
- In kernel-style projects, add one `Signed-off-by: Name <email>` per author in the chain only with that author's explicit agreement; it certifies the DCO, not ceremony.
- Final test: the commit makes the project strictly better in one clear, self-contained way, is reviewable in about five minutes, and needs no explanation of why. Otherwise split or rethink it.
