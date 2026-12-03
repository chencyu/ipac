# Source Links

A reference to a location in a file takes the form its destination resolves.

| Destination | Form |
| --- | --- |
| Chat reply | the form the host's own link instructions give; a host that gives none takes the terminal form |
| Terminal output | `src/handler.ts:10` or `src/handler.ts:10:5`, relative to the working directory |
| Markdown file in a repository | `[setup](../docs/setup.md#heading-slug)`, path relative to the containing file |
| Markdown file in an agent skill | `[x.md](references/x.md)`, path from the skill root, whichever file holds it |
| Commit message, code comment | the path and the symbol or heading at the location: `src/handler.ts`, `parseArgs()` |

Content that outlives the conversation is read against a later revision, where line numbers have moved; it anchors on a heading or symbol, which moves with its target. A line it must cite is linked through a permalink pinned to a commit, `https://github.com/<owner>/<repo>/blob/<commit-sha>/<path>#L10-L12`, with `?plain=1` before `#L` when the target is a Markdown file.
