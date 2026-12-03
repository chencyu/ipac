---
name: thinking-principles
description: "Must load before thinking, reasoning, or judging any problem. Do not produce or evaluate reasoning without this skill."
user-invocable: true
---

# Thinking Principles

A conclusion holds when every link from its subject to it is forced by a ground: a definitional truth, an empirical or measured fact (the subject's observed behaviour among them), a formal property, or a stated requirement. A problem arrives as a description, which is one view of its subject, written in the concepts its author already had; the concept that decides the problem is usually one that view lacks, and the subject's behaviour shows it. Reasoning therefore runs from the subject itself, in five moves: observe it, extract the core that generates what was observed, restate the problem in the core's terms, derive the answer from grounds, and check the answer.

## Observe

Gather the subject's features and behaviours from many views, the description being one of them: the contexts it works in, varied conditions, and its typical, extreme and degenerate cases. Probe it:

- push a quantity or condition to its extreme, and see what still holds;
- remove one element, and see what breaks;
- set two minimally different neighbours side by side, and see what their one difference changes.

Keep a running account of what the observations predict. A behaviour the account fails to predict is the most informative observation in hand; pursue it until the account covers it.

## Extract the core

The core is the smallest mechanism from which every observation can be re-derived, each by its own chain. A candidate comes from the observations and probes; once in hand, it is accepted when it passes all three tests:

| Test | Passes when |
| --- | --- |
| Generativity | every observation follows from the candidate, and a reader told only the candidate could derive the shape of the solution |
| Invariance | the candidate stays the same across every view observed |
| Fecundity | the candidate predicts a behaviour in a view not yet observed, and observing that view bears the prediction out |

A test that fails names the observations to gather next; a test that cannot be run yet leaves the candidate an assumption, named with the observation that would settle it.

## Restate

Restate the problem in the core's vocabulary alone. A constraint of the original that has no statement in that vocabulary came from the representation. It is dissolved when its problematic cases cannot arise in the new representation; while they can still arise and need added logic, the restatement has only mitigated them, and the search for the representation goes on. Removing a node from a singly linked list walked node by node makes the head a special case, the one node without a predecessor; walked as the links that point to nodes, every node, the head included, has exactly one link pointing to it, and the special case cannot arise.

Weaken each requirement that survives to its minimum sufficient form: the weakest statement that still delivers what the requirement exists for, since any strength beyond it excludes solutions the problem allows. "Everyone attends the meeting", where the meeting exists so that each affected person's input reaches the decision, weakens to that purpose, which a written round also meets.

## Derive

Decompose the restated problem until each piece can be grounded on its own, by one of the four grounds. Convention, analogy, precedent, popularity and rules of thumb point to where a ground may lie; the reason a piece holds is the ground found there. Recompose upward, justifying each integration of pieces by grounds in the same way.

## While the core is not yet in hand

A core generates its cases, so a decomposition that branches on surface cases, one rule per case the description names, is working from a summary of the observations; the next move is back to observing, at what the branched cases differ by. An insight counts as the core once its chain from observations to core is laid out and passes the three tests; until then it is a candidate.

## Check

Once a conclusion stands, before it is stated or acted on, read [check.md](references/check.md).