# Shape of a Skill

A skill is read in layers, each present from its own moment on:

| Layer | Present | Holds |
| --- | --- | --- |
| frontmatter | at every moment, beside every other skill's | when to load the skill: [frontmatter.md](references/frontmatter.md) |
| `SKILL.md` body | from the moment the skill loads | what every use needs, and the index to the rest |
| each further page | from the moment its linking line names | what that moment needs |

Each piece goes to the layer whose moment is the one where it changes the reader's act.

## Depth

Pages nest to any depth. The spec's [File references](references/agentskills/docs/specification.mdx#file-references) keeps references one level deep from `SKILL.md`; ipac overrides that on purpose, and its skills follow the override. Each page is read at its own moment, so a page indexes further pages for the moments inside its own, as `SKILL.md` indexes it. As a skill grows, `SKILL.md` and the pages above the leaves reduce to an index and a core statement, and the substance sits at the leaves. A skill whose content all serves the moment of loading stays whole in `SKILL.md`.

## Index

A link sits on the line that names what brings the reader to its target: a `| Read | When |` row, or the step that uses the page. Each target has one entry, at the place its reader starts from. Where the target's name already says what brings the reader to it, as a command's name does, the name stands alone; elsewhere the condition says what tells the entry apart from its neighbours.

The spec's [Directory structure](references/agentskills/docs/specification.mdx#directory-structure) gives the conventional directories: `scripts/`, `references/`, `assets/`.

## Length

`SKILL.md` stays under 500 lines, the spec's limit. ipac aims `SKILL.md` and every authored page reachable from it at under 50 lines. A file past 50 lines is a cue to re-check its split: a part read at a moment the rest is not moves to a page of its own, and a file whose lines all serve one moment stays whole.
