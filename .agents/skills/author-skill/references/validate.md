# Validating a Skill

After every edit to a skill, before the next, and whenever validating one:

1. Run the validator with the skill's absolute path: `scripts/validate-cli.ps1 <path>` on Windows, `scripts/validate-cli.sh <path>` elsewhere. It installs `skills-ref` from `references/agentskills/skills-ref/` and runs `skills-ref validate`, which checks the frontmatter against the spec, `name` against the directory included.
2. Read each line it reports. A skill carrying `user-invocable` fails with the line `Unexpected fields in frontmatter: user-invocable. …`: the spec omits a field ipac sets on purpose ([frontmatter.md](references/frontmatter.md)), so that line and the failure it causes stand. Every other line is fixed, and the validator run again.
3. Read VS Code's diagnostics for each edited file, and fix each.
4. Open every relative path and link in each edited file joined to the skill root, and find each heading anchor it names; each that does not resolve is fixed in the form [Paths](references/write.md#paths) gives.
5. Count each edited file's lines against [Length](references/shape.md#length).
