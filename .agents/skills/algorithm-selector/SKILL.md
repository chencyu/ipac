---
name: algorithm-selector
description: "Must load before attempting to solve a problem with an algorithm. Do not select or implement algorithmic solutions without this skill."
---

# Algorithm Selector

A run turns a problem into a checked shortlist of algorithms, from which algorithm design starts. It begins once decomposition has exposed the problem's core (skill `thinking-principles`) and skill `data-structure-design` has accepted the representation, and it ends before any algorithm is designed or implemented. Its subject is a computation over that representation whose method is still open; a task whose core holds no such computation gives the run no input, and the run ends there. The agent drives every step; `scripts/matcher.py` matches tags against the catalogue in `scripts/catalog.py`.

## 1. Extract

Write down three lists, read from the problem's core and the accepted representation:

- **Input shape**: each structure the computation reads, its kind (sequence, graph, tree, grid, stream, ...) and its size.
- **Required output**: what the computation returns: a value, an order, a path, a partition, a label, a sample.
- **Constraints**: each with its ground, a statement of the problem or a measurement: bounds on sizes and values, the sign of weights, directedness, whether input arrives all at once or item by item, time and memory limits, whether an approximate answer is accepted.

A constraint without a ground is an assumption, written as one with the observation that would settle it. Every later step checks against these three lists.

## 2. Select tags

`python scripts/matcher.py --tags`, run like every command here from this skill's base directory, lists the vocabulary by category. Take every tag that describes the problem as step 1 wrote it, drawing the categories in this order:

| Category | Drawn from |
| --- | --- |
| Input Structure | the input shape |
| Output Goal | the required output |
| Problem Property, Scale | properties and constraints the problem states directly |
| Paradigm | a method or tolerance written in the problem statement itself, as "a tour within 5% of the shortest will do" writes `approximation` |

Each selected tag traces to a line of step 1. Every shared tag adds one to an entry's score, so a paradigm tag lifts its own family; described by its input, output and properties alone, the problem draws every family whose entries fit it, and the paradigms come back as results.

Tags are typed bare, `shortest-path`, without the `#` the listing prints; the enum name `SHORTEST_PATH` also resolves.

## 3. Match

`python scripts/matcher.py <tag> <tag> ...` lists every entry sharing at least two of the selected tags. That default keeps recall high; when the list is longer than can be examined entry by entry, `-m <n>` raises the minimum and narrows it, and when step 4 keeps nothing from it, `-m 1` widens it to every entry sharing any one tag.

The list is ordered by the count of shared tags, ties by name, and every tag counts the same. Some entries carry a tag for their method rather than their problem: `linear` marks linear time on `KMP` and a linear model on `Linear Regression (OLS)`. The order is therefore a set of leads, and step 4 decides the fit.

## 4. Examine

The catalogue holds names and tags only, so the examination runs on the agent's own knowledge of each algorithm. For each listed entry, write down its preconditions, its time and space complexity, and what it is used for; then check each precondition against step 1's constraints, and the complexity against its sizes and limits. Keep the entry when every assumption holds; otherwise reject it with the assumption it violates. A precondition step 1 cannot settle stays open, named with the observation that would settle it.

Then, for the paradigm of each examined entry, recall the algorithms that paradigm offers for this problem and the list lacks, and examine each the same way: `Bellman-Ford`'s dynamic programming, on an acyclic graph, offers relaxing edges in topological order in O(V + E).

## 5. Report

The run ends on a report that algorithm design starts from:

- **Candidates**, ranked by fit: how fully their assumptions hold and how far their complexity sits inside the limits. Each carries its match reason (the shared tags, or the entry and paradigm it was reached from), the preconditions checked, any left open, and its complexity.
- **Rejected**: each entry with the assumption it violates.
- When no candidate is kept: that none fits, with the assumption that ruled out each entry, as the ground a novel approach starts from.
