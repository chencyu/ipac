# Audit

Run the steps in order on the drafted text; whatever a step changes passes the steps again.

1. **Weigh.** For each piece, name the arrival it serves and the act it changes there. A piece that names none is removed; a piece whose act falls at another moment moves to that moment's container.
2. **Resolve against the tree.** Open every path and link, and find every heading anchor it names; look up every quoted command, flag, symbol, setting and number in its source. Each that does not resolve now is corrected, or replaced by a pointer to its source.
3. **Find the other statements.** For each fact the text states or changes, search the repository for other places that state it; they converge on one home, and every other place links to it.
4. **Render.** View the text through its destination (Markdown preview, `git log`, the hover or listing that shows a comment) and confirm each structure displays as written.
5. **Read blind.** Have each arrival read by an agent that holds only what its reader holds: read and run [references/blind-audit.md](references/blind-audit.md).
