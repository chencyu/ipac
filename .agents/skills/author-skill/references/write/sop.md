# An SOP Part

An SOP part is read by an agent partway through a run of a workflow it is required to drive: at a step, on a step's result, on a failure, or on returning to a run in progress. Each piece sits at the step where it changes the act.

The part opens on what the run brings about and who moves each transition: the agent drives its own, the user decides at the points only they can, and automation does the rest while the agent waits on it.

Steps are numbered in the order they run. Each step states:

- the act, as prescriptive as its fragility needs: the exact command where any variation breaks the run, the purpose where several ways serve;
- where the state it reads is authoritative at that moment;
- the observable state that shows the step done, which also lets a reader returning later find where the run stands;
- the gate that must pass before the next step: the check to run, and the fix-and-rerun loop until it passes.

A point handed to the user is a step of its own: it states what the user decides or supplies, and the run waits there. What the agent does well by default is left to it.

A branch sits behind a link at the step it leaves from, on a `| Symptom | Read |` row naming what the reader observes there.

A step the agent would rebuild the same way on every run is a script in `scripts/`, named by the step; [using-scripts.mdx](references/agentskills/docs/skill-creation/using-scripts.mdx) covers designing one for an agent.
