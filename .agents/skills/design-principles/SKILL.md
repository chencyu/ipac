---
name: design-principles
description: "Must load before designing any system, component, schema, or data model. Do not produce or evaluate designs without this skill."
user-invocable: true
---

# Design Principles

Choose structure and interfaces before logic.

## Single Source of Truth

Each data value, meaning, contract, and rationale has one authoritative home; every other occurrence is generated, referenced, or cached. Unify differently written copies of one fact, but keep identical text separate when the concepts evolve independently. Generate derivable representations; handwritten copies drift.

## Shape Before Processing

Choose data structures before algorithms: put behavior where its data lives and seek a representation that removes traversal complexity or branches. For research, shape the taxonomy or schema before analysis. Sketch components and communication before implementation so intent is expressed once by the architecture, not reinvented by each function.

## Boundaries

A boundary — function, type, module, interface, file — replaces what lies behind it with a name and a contract. What a user must hold to use it correctly crosses it and is its cost; what they no longer hold stays behind and is its value. Cut where the least crosses, and carry what crosses in signatures and types: a name only promises.

Read the use site with the inside closed. If correct use needs the inside, or the contract takes at least as much to hold as the body, the cut is misplaced: move it or remove it. Documenting a leak is mitigation: the cut stays misplaced.

## Cost

Shape representation and layout for the dominant access pattern while naming the redundancy-versus-access trade-off.

## Scope

Solve the requirement in front of you, not one development has not reached: an unreached requirement cannot be validated, and building for it fixes the design around a use that may never arrive. Generalize only when a second concrete use simplifies actual work, never for hypothetical reuse. Narrow the problem to what is being solved now, then solve that completely.

Restraint never licenses a worse solution: at every point a design owes the cleanest structure the observations in hand admit, and a branch those observations already let it dissolve is unfinished work, not economy. Where a requirement is in sight but not reached, leave the seam, never build the mechanism behind it.

## Convergence

A design is a claim about what its uses need, and only use tests it. Design first, expecting the design to be wrong wherever it has not been used, then build against it and re-extract it from what the work required, again each time use shows more. The design is provisional and the work is not: work done as a throwaway skips the constraints that would have shown a need. A contract shared between parties is tested only by each party's own work from its own position: one author working every side settles in imagination the conflicts that would have shown what each needs.

The clean structure and the right representation are where this converges, not what the first design must already be. A first design is rough from what is not yet known; a shortcut is rough against what is already known.
