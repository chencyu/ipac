# Writing a Part of a Skill

A skill's reader is an agent at moments its writer never sees: deciding from the description whether to load, reading `SKILL.md` on load, and reading each page at the moment its linking line names. These are the arrivals the contract of skill `semantic-writing` lists for a skill, and its blind audit reads each one.

## The correct move

A reader takes everything a sentence names as something to act on or match against. Each sentence therefore names the correct move and nothing besides, with the reason that lets the reader carry it to cases the writer never saw. A misreading the writer has seen or foresees is answered by stating the move more exactly at its moment, in words that hold the move alone: "approval is the user's reply to the draft they were shown" defines what a run waits for.

The reader holds all of ipac: its always-on instructions at every moment, and its other skills, which load by their descriptions. A skill states what its own subject adds, and names another skill where a moment needs it.

## Paths

The loader resolves every relative path in a skill's Markdown against the skill root, whichever file holds it. A path therefore names a file by its place in the skill and reads the same from every file: in `references/write/tool.md`, the link to this page is `[write.md](references/write.md)`, and a script is `scripts/sync-spec.ps1`. A file in another skill is named in prose by its path there and that skill's name: `references/audit.md` of skill `semantic-writing`.

## The part's subject

A skill's type is the subject it centres on, and each part, a page or a section, is written with the thinking of its own subject. A tool skill centres on its tool, and its playbooks, being workflows the agent drives, are written as SOPs. Before writing or reviewing a part, read the page for its subject:

| Read | When the part centres on |
| --- | --- |
| [concept.md](references/write/concept.md) | a way of judging, a theory or a method, that holds across domains |
| [sop.md](references/write/sop.md) | a workflow the agent is required to drive step by step |
| [tool.md](references/write/tool.md) | a specific tool, platform or environment |
