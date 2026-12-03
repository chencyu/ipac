---
name: author-skill
description: "Must load when creating, editing, reviewing, or validating any agent skill (SKILL.md). Do not author skills without this skill."
user-invocable: false
compatibility: "Requires git (for local spec sync). VS Code with GitHub Copilot. (Optional)"
---

# Author Skill

On load, before anything else, start the spec sync in the background and go on without reading its output or exit code: `scripts/sync-spec.ps1` on Windows, `scripts/sync-spec.sh` elsewhere. It refreshes the Agent Skills spec in `references/agentskills/`, which the pages below cite.

| Read | When |
| --- | --- |
| [shape.md](references/shape.md) | Before creating a skill, or adding, moving or splitting its files |
| [frontmatter.md](references/frontmatter.md) | Before writing or changing a skill's frontmatter |
| [write.md](references/write.md) | Before writing, revising or reviewing a page or section of a skill |
| [revise.md](references/revise.md) | When a skill's reader did something other than what the skill meant |
| [validate.md](references/validate.md) | After every edit to a skill, before the next, and whenever validating one |
