---
name: algorithm-selector
description: "Must load before attempting to solve a problem with an algorithm. Do not select or implement algorithmic solutions without this skill."
---

# Algorithm Selector

A run turns a problem into the algorithms that fit it: candidates drawn from the catalogue in `scripts/catalog.py`, each kept or rejected against the problem's own conditions. It starts once skill `thinking-principles` has exposed the problem's core and skill `data-structure-design` has accepted the representation, and it ends before any algorithm is designed or implemented. When the core operation is a direct step over that representation, no method is left to choose, and the run ends there. The agent drives every step; `scripts/matcher.py`, run with Python 3.8 or later, does the matching.

## 1. Extract

From the restated problem and the accepted representation, write three lists: its input shape, its required output, and its constraints. A constraint enters the list only when the requirements state it or a measurement of the data shows it (sizes, value ranges, memory limits, an order the input already has), since step 4 admits and rejects candidates by these constraints.

The step is done when the three lists are written; steps 2 and 4 read them.

## 2. Tag

In the skill's directory, the one holding this `SKILL.md`, run `python scripts/matcher.py --tags`, and take every tag that an item of the lists supports. Each tag describes the problem as given, never a solution under consideration: planning to sort first does not make `sorted-input` apply, and planning a binary search does not make the problem's condition `monotone`. Surfacing solutions is the catalogue's job, and a tag taken from one solution narrows the match to that solution.

The step is done when every selected tag points back to an item of the lists, and every item the vocabulary describes has its tag.

## 3. Match

Run `python scripts/matcher.py TAG [TAG ...]` with the selected tags, first without `-m`: the default minimum favours recall, and a higher `-m` narrows the list. When the output says to widen, narrow, or add a tag, do so and run again; a tag it asks for comes from step 1's lists or not at all.

The step is done on a run whose output leaves no instruction to follow.

## 4. Check

The candidates are:

- the listed entries;
- the entries the output names as sharing fewer tags under a paradigm already listed; running step 3 again with `-m` at an entry's shared count (the number beside its name) shows its needs and costs;
- the algorithms you know for this kind of problem that the catalogue lacks.

For each candidate, set its needs and its time and space costs against step 1's lists. Keep it only when every need holds for this problem and its costs fit the constraints; a rejected candidate is recorded with the condition it violates. A tag under `also built for` that the problem does have was missed at step 2: add it, and run step 3 again.

The step is done when every candidate is kept or rejected with its reason.

## 5. Report

Report, as the ground the algorithm's design starts from:

- the kept candidates, best fit first, each with its match reasons: the tags it shares and the needs this problem meets;
- the rejected candidates, each with the condition it violates;
- when no candidate is kept, that none fits and a novel approach may be needed.
