---
name: data-structure-design
description: "Must load before designing data structures, modeling state, or choosing how data is represented. Do not shape data representations without this skill."
---

# Data Structure Design

Code over a representation does the work the representation leaves undone: each branch handles a case the representation lets arise, each re-check asks again what it did not record, each scan searches for what it did not index. A representation (in-memory types and structures, a database schema, a file or message format) is therefore chosen so that it admits only the problem's legal states, reaches every case by the same path as its neighbours, and makes the dominant operation a direct step; the code over it is then short, because little is left for it to do.

This skill applies the sections Shape before processing, One home per fact and Cost of access of skill `design-principles` to the choice of representation. It starts once the problem is decomposed, and runs its steps in order; the representation it accepts is what skill `algorithm-selector` and the logic are written against.

## 1. Model

Lay out the entities, what identifies each, and the relationships between them as tables, before any flow is drawn:

| Entity | Identity | Invariants |
| --- | --- | --- |
| Order | order id | at least one line; total is the sum of line amounts |

| Relationship | Kind |
| --- | --- |
| Order → Line | 1:N, ordered |

Identity is what makes two records the same entity, and it becomes the key of every map and reference to that entity. The kind (1:1, 1:N, N:M, order, hierarchy, graph) decides the container: a field, a child sequence or parent key, a set of pairs, a sequence, a tree, an adjacency list. Then list the operations, each with how often it runs or how much its speed matters, and what it reads and writes. A table shows every entity and link at once, where a flow shows the order of steps and hides the data each step reaches; the flows are read off the tables.

## 2. Constrain

Write each invariant into the type or schema, so that a value breaking it cannot be built: a required element is a plain field, a choice among shapes is a sum type, a bounded value is a newtype whose only constructor checks the bound. Loose input (text, JSON, rows, arguments) is parsed once, where it enters, by a function whose result is the refined type (`NonEmpty<Line>`, `Port`, `Email`): what the parse established travels with the value, and code past the boundary takes the refined type and checks nothing again.

## 3. Make the dominant operation cheap

From the operations list, take the operation that runs most or whose speed matters most, and choose the structure in which it is a direct step: a lookup by key is a map on that key, taking the next item by priority is a heap. Write the trade beside the choice: the operations it makes slower, and any second copy it adds, with the owner step 5 gives it. The shape is chosen for correctness and for the number of steps each operation takes; arranging the data in memory for the hardware waits until a measurement places a bottleneck in data access, and then follows [layout.md](references/layout.md).

## 4. Dissolve branches

Sketch each operation over the representation. Wherever the sketch tests a boundary case (empty, head, null, first, last) or re-checks what a caller already established, change the representation to one in which that case is ordinary, then delete the branch. When a branch is about to be written, read [moves.md](references/moves.md) for the known moves. Each move changes the operations, so after each one sketch every operation again, and repeat until no sketch holds such a branch.

## 5. One home per fact

Each fact recorded in step 1 has one authoritative home, and each operation lives with the data it reads and writes. A view derivable from the home (a count, a total, a reverse link, an index) is generated from it. A copy kept for speed has one small owner: the code through which every write to the home passes, which updates the copy in the same operation.

## 6. Accept

Sketch the core operation in full against the representation. When the sketch is short and obvious, the representation is accepted, and skill `algorithm-selector` chooses the algorithms over it. When it is long, branchy, or re-checks an invariant, the representation still admits cases the problem lacks, and the work returns to step 1: an algorithm walks the representation, so every case the representation admits reaches any algorithm over it as a branch.

| Read | When |
| --- | --- |
| [lineage.md](references/lineage.md) | Rationale or a citation for these steps is needed |
