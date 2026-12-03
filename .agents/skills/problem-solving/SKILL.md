---
name: problem-solving
description: "Must load when solving problems, debugging, diagnosing failures, or choosing between solution approaches. Do not solve problems without this skill."
user-invocable: true
---

# Problem Solving

A solution is a change to a mechanism (code, a process, a plan, an organisation), and the changed mechanism decides every case it produces, the case that brought the problem into view being one of them. A solution therefore holds when it is right across those cases: the conditions that would make it fail, the effects its own effects cause, and, for a failure, every input analogous to the one that failed. The moves below test a solution against each, once the problem is framed as skill `thinking-principles` frames it.

| Read | When |
| --- | --- |
| [root-cause.md](references/root-cause.md) | The problem is a failure: a result observed differs from the one required. The fix it locates is then built with the moves below. |

## Inversion

Before building a solution, or choosing among candidates, list for each candidate the conditions under which it is certain to fail: the inputs, states, orders of events and acts of the people or systems involved that leave it no way to succeed. For each, state the structural reason it cannot occur: a property of the mechanism itself under which the failing state cannot be represented, or the step that would reach it cannot proceed, whoever or whatever runs it. A deploy step that refuses to start against a schema older than the code expects is one; a diesel nozzle too wide to enter a petrol car's filler neck is another; a loan paid out only once a second officer's approval is on file is a third. A condition without such a reason changes the design until it has one; where no design within reach can supply one, the condition is named as an assumption the solution rests on.

Inversion is worth most where the forward path looks obvious, because an obvious path is taken on sight, before any of its failure conditions has been listed.

## Second-order effects

With inversion done for a candidate, take each of its direct effects and ask what that effect causes in turn. Follow each chain at most two levels deep, the direct effect being the first, and end it sooner at an effect outside the control of the agent and of those it acts for, or too small to change the decision; each further level multiplies the chains while resting each on fewer grounds. Caching a response makes reads fast; at the second level, the cache serves stale data after each write. A chain that ends on an uncertainty still able to change the decision leaves an assumption, named beside the conclusion as `references/check.md` of skill `thinking-principles` states.

Each traced effect weighs in the solution as a direct one does: one that works against a requirement changes the solution, and a choice between approaches is made on the effects at both levels.
