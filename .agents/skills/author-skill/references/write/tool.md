# A Tool Part

A tool part is read by an agent at a tool's interface: about to type a command, reading what it printed, or choosing a value. It covers what the reader can type, will see, and must decide.

## The tree

The page tree follows the tool's own: below the directory that holds the tree, a page's path is its command, as `repo/clone.md` covers `tool repo clone`. A command without a page of its own is covered by its nearest ancestor, and behaviour several commands share sits in one shared page, linked from where it applies. A workflow over the tool, such as a playbook for a recurring goal, is an SOP part: [sop.md](references/write/sop.md).

## A page

A page runs in this order:

1. syntax;
2. the model of operation: what the tool acts on, as whom, and what persists where;
3. each parameter's effect on that model: given, omitted, combined with another, repeated;
4. results and failures, each with its condition;
5. behaviour the reader would not predict from the above;
6. neighbouring pages.

Mechanism is described to the depth the reader needs to predict a result or set a control; beyond it, the page states the guarantee. A simplification says so, and names what the reader cannot rely on. Machine behaviour is stated in the declarative; an imperative marks an act with risk, such as one that cannot be undone or that acts as the user toward others.

## What the tool shows

What the tool prints at the reader's moment, its output and an error naming its own fix, is left to it. What the reader needs and the tool does not show is fixed in the tool: an error that lists the valid choices, an output that says what was done. Until the fix lands, the page states the tool's current behaviour as a fact of the tool, the fix is recorded where the tool's owner works on it, and the sentence leaves with the fix.

Installing and upgrading the tool belong to its installer's documentation, read by whoever installs it.
