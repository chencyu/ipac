---
name: design-principles
description: "Must load before designing any system, component, schema, or data model. Do not produce or evaluate designs without this skill."
user-invocable: true
---

# Design Principles

A design decides where things live: each fact, behaviour and decision gets a place, and each boundary between places decides what one side must know of the other. Every use of the design pays for those placements in what it traverses to reach what it needs, what it holds in mind to act correctly, and what it keeps in agreement when something changes. A design is sound to the extent these costs are least across the uses it actually has, and those uses become known only through use. A design under evaluation is judged the same way: trace each of its actual uses through it and count what that use traverses, holds and keeps in agreement.

## Scope

The uses that count are those of the requirements development has reached. A requirement not yet reached cannot be validated, and building for it fixes the design around a use that may never come. The design therefore narrows the problem to what is solved now, and solves that completely. A requirement in sight but not reached gets a seam: a cut placed where its mechanism would attach, carrying only what the reached requirements use, so that the mechanism attaches once the requirement is reached without reworking what exists. A generalization is made when a second concrete use simplifies actual work.

Restraint bounds what the design takes on. Within that bound, at every point the design owes the cleanest structure the observations in hand admit, and a branch those observations already let it dissolve is unfinished work.

## Shape before processing

Processing walks a representation, so the representation decides how much walking and branching the processing needs. Data structures are therefore chosen before the algorithms that run on them, and the Restate move of skill `thinking-principles` becomes the search for a representation in which a traversal or a branch has nothing left to do: a map keyed by what lookups ask for leaves no scan, and a state held as one enumerated value leaves no combination of flags to check. Behaviour lives beside the data it reads and changes, so reaching that data takes no traversal of its own.

The order holds at every scale. In research, the taxonomy or schema the observations are filed under is shaped before the analysis that runs over them. In a system, the components and what passes between them are sketched before any of them is implemented, so the system's intent is stated once, by the architecture, and each function carries it out.

## One home per fact

Each fact (a data value, a meaning, a contract, a rationale) has one authoritative home. Every other place that needs it generates it from the home, refers to the home, or caches it with the home as its source. A representation derivable from another is generated, because a handwritten copy changes only when someone remembers to change it, and drifts.

Occurrences are one fact when one concept stands behind them. Differently worded copies of one fact are unified in one home; identical text stays in separate homes when the concepts behind it evolve independently, since a shared home would carry a change in one concept into the other: a session timeout and a page size that both read 30 stay two values.

## Boundaries

A boundary (a function, type, module, interface, file) replaces what lies behind it with a name and a contract. What a user must hold to use it correctly crosses it and is its cost; what the user no longer needs to hold is its value. A cut is placed where the least crosses. What crosses is carried in what every use is checked against, such as signatures and types; a name or a comment only promises it.

The test of a cut: read a use site with the inside closed. Where correct use needs the inside, or the contract takes as much to hold as the body, the cut is misplaced. The cut alone decides what crosses, so the cut itself is moved to where less crosses, or removed.

## Cost of access

A representation or layout makes some accesses cheap at the price of others, so it is shaped for the dominant access pattern: the accesses the uses make most, or whose speed matters most. Records read whole are stored together; one field aggregated across all records is stored contiguously. A second copy of a fact in the shape another access needs (an index, a cache, a denormalized field) buys access with agreement, and the design names that trade where the copy is made: the home the copy derives from, the access it serves, and what keeps it in agreement.

## Converging through use

A design is a claim about what its uses need, and only use tests the claim. The design comes first, expected to be wrong wherever it has not yet been used; work is built against it, and the design is re-extracted from what the work actually required, again each time use shows more. The design is provisional and the work is not: the work is built to the standard it will keep, since the constraints real work meets are what show the design's needs.

A contract shared between parties is settled by each party's own work from its own position: holding its own needs and the contract, and nothing of the other sides. The conflicts that show what each party needs arise only there, and each is resolved in the contract; until every party has worked against it, the contract is a claim.

The clean structure is where this converges. A first design is rough where something is not yet known.