# Frontmatter

The frontmatter is what an agent holds of a skill before loading it: `name` and `description` sit beside every other skill's at every moment, and the agent loads the skill when its task matches the description. The spec's [Frontmatter](references/agentskills/docs/specification.mdx#frontmatter) gives each field's constraints.

| Field | Value in ipac |
| --- | --- |
| `name` | The skill directory's name, exactly. A loader discovers the skill only where the two match, and reports nothing where they differ. |
| `description` | `"Must load when/before [activity]. Do not [activity] without this skill."`, double-quoted, under about 150 characters where possible. |
| `user-invocable` | `true` where a user would call the skill onto their task by name; `false` keeps it out of the user's `/` menu, and the agent still loads it by its description. Claude Code and GitHub Copilot read the field; the spec does not list it. |
| `compatibility` | Only where the skill needs something of its environment, such as a program it runs. |

## Description

The activity is what the agent is doing at the moment the skill must be present, named in the words a task arrives in, and wide enough to cover every task the skill serves; the second sentence names it again, often by its wider class:

```yaml
description: "Must load before writing a git commit message, staging changes, or splitting commits. Do not write commit messages without this skill."
```

Whether the description triggers on the tasks it should is tested with the loop in [optimizing-descriptions.mdx](references/agentskills/docs/skill-creation/optimizing-descriptions.mdx).
