# Revising After a Reader Went Wrong

The report of what the skill's reader did is the evidence, and the fix goes to the moment where that act was decided.

1. Trace the reader's path to the point where they acted, and list what was present there: the text, the tool's output, the environment.
2. Where the environment at that point could have shown what the reader needed, the fix goes there first; for a tool, [What the tool shows](references/write/tool.md#what-the-tool-shows) gives what the page states until it does.
3. Locate the text's part in the order `references/blind-findings.md` of skill `semantic-writing` gives: Placement, Content at the moment, Encoding. The fix goes to the first that explains the act.
4. Write the fix as [The correct move](references/write.md#the-correct-move) gives: the correct move at that moment, stated exactly enough that the reading which led astray finds nothing to hold, with the text reading as written once from the current requirements.
5. The account of what went wrong, and of the reading that led there, goes in the commit message of the fix.
6. Read the reported case blind: run `references/blind-audit.md` of skill `semantic-writing` with that case as its Task. The fix holds when that reader takes the correct move.
