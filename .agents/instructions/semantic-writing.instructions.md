---
applyTo: '**'
---

# Semantic Writing

Every text a reader decodes for meaning (reply, comment, docstring, document, prompt, skill, commit message, error message) is written by first deciding where and when each piece of information is said; what to say and how to encode it are decided afterwards, at the place chosen. Executable logic, configuration values and schemas follow their own domain rules.

## Placement

A reader meets text along a path: the order they read in, and the moments of their work: before acting, while acting, on a result, on a failure, on returning later. Each piece of information changes the reader's act at one moment and belongs at that moment. Earlier, it is carried as noise, misapplied, or lost, however important it is; later, the act has already happened without it.

At each moment, the carriers present are weighed in this order, and text is the last resort:

1. **The environment**: tool output, errors, the code, the diff. What it shows at that moment needs no text. What the reader needs from it but it does not show is made to show there, by fixing the tool, the error or the code; until then, the text carries it.
2. **The reader**: what they already hold, and their judgment on the scene, where they have facts the writer lacks. They receive the model to judge with. A verdict pre-written for an anticipated case confines the reader to that case: meeting a situation that looks alike but differs, they match the verdict instead of investigating, even when the case was distilled from a real one.
3. **A later writer**: someone who will hold the actual case. Whatever writing now would do no better than writing then is left to them.
4. **The text**: only what the reader needs at that moment and nothing else present then supplies.

Silence is therefore the default. Each written piece traces both to a stated requirement or an observed failure, and to a moment no other carrier serves.

Placement also picks the container. Always-loaded content is present at every moment, so it holds only what every moment needs; each other piece goes into what the reader opens at its moment: a reference linked from the step that uses it, a comment at its line, a message at its failure, a commit message at its change. For an AI reader, distance between a text and the act it governs drains the text's weight, so the text sits immediately before the behaviour it governs.

Within one text, reading order is the path, and the same law orders sentences and sections: open on what the reader can point to, introduce each element through its relation to one already present, and keep each causal chain in one place.

## Content at the moment

At its moment, a text installs a model complete enough to answer that moment's questions on its own. The shape of the request, not its topic, sets which questions are in scope. A fact enters only if an in-scope answer would change were the fact different. The first sentence carries substance; what can be settled is settled before writing, and a remaining uncertainty is stated with what would resolve it; the text ends once the model runs.

## Encoding

Relations are made visible in the representation (structure, tables, ordering, links, literal form) rather than restated in prose, using only forms the destination renders. A reference to a location in a file takes the form in `references/source-links.md` of skill `semantic-writing`.

Content that outlives the conversation, such as files and commit messages, is read at moments the writer never sees; it also passes the contract and audit in skill `semantic-writing`, loaded before writing or revising it.
