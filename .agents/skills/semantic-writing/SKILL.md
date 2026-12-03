---
name: semantic-writing
description: "Must load before writing or revising files or commit messages for human or AI readers. Do not write or revise such content without this skill."
user-invocable: false
---

# Semantic Writing

A file or commit message is read at moments its writer never sees, by readers who arrive without the conversation it was written in. Placement still decides each piece; the writer constructs the path it runs on.

## Contract

1. **Arrivals.** Before placing anything, list for each reader, human or AI, where they arrive from (a loaded instruction, a link from a step, a search hit, `git blame` on a line, `git log`, an error message), what they hold on arrival, and the act the text changes for them. These arrivals are the moments placement serves. A text entered at several points opens at each on what that arriving reader can point to.
2. **What the reader holds.** On arrival a reader holds the artifact, what it links, and the environment as it stands at their moment. Every term, reference and premise resolves from those; a name coined in the session is defined where the reader first meets it, or replaced by the name the environment uses.
3. **State in the file, story in the commit.** A file states what holds while it stands. How it came to hold (the request, the incident, the options weighed, the previous wording) is the story of the change, carried by the commit message that makes it. A fact bounded by a version or period names its bound.
4. **Point at the environment.** What the text would copy from the environment (signatures, file lists, counts, command output, line numbers) shows differently by the time it is read; the text points to it in the forms of [references/source-links.md](references/source-links.md) and adds only the relation the environment does not show. A fact with a home elsewhere is linked at that home.
5. **One text after revision.** A revised text reads as if written once from the current requirements: each new piece enters the existing path at its moment, and whatever the change makes untrue or redundant leaves in the same edit.

## Audit

Once the text is drafted, and before it is saved as final or committed, read and run [references/audit.md](references/audit.md).
