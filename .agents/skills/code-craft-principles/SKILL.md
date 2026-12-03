---
name: code-craft-principles
description: "Must load before writing, reviewing, or refactoring any code. Do not produce or evaluate code without this skill."
user-invocable: false
---

# Code Craft Principles

Code is read by a maintainer who arrives at it without the session: an expert in its language and domain, holding the code, its tests and its history, and nothing said while it was written. To learn what a line does, they hold in mind every binding still live there, every case not yet ruled out, and every constraint the line relies on. Code is crafted so that this set stays small and each member of it shows in the code at the line where it applies.

## The code states what it does

The code is the authority on what it does: names, types and structure carry it. Where the code does not show what it does, it is rewritten until it does. A comment carries the why the code cannot show: an external constraint, such as an API that rejects batches over 100 items, or a choice whose obvious alternative fails for a reason the code does not hold. Names and comments are text the maintainer reads, and are written under skill `semantic-writing`.

## Constraints, failures, boundaries

A constraint carried by a type is checked at every use by the compiler or type checker, so no reader re-derives it: a value that must be non-empty, positive, or one of a fixed set takes a type that admits only those values.

Untrusted input (user input, files, network responses, environment) is validated once, at the boundary where it enters, and converted there into a type that holds only valid values; every function inside receives validity as a fact of its parameter's type.

Failure is part of what a function does, and shows where a caller looks: in a return type that carries the error, or in the exception type the signature or docstring names. Each failure is handled by the code that can act on it; code between them passes it on with the context it adds.

A unit is testable when its inputs arrive as parameters and its results leave as return values or through collaborators passed in. Computation is kept apart from I/O, so a test supplies values and checks results.

## Functions

Each function has one purpose, and its name summarizes that purpose, so a caller reads the name in place of the body. A name that needs "and" names two purposes: the function splits into one per purpose. A name that only restates its body saves the reader nothing: the body is inlined at its callers.

## Control flow

Every branch is a case the reader holds and a test covers, so cases are merged into one path where the domain allows:

- Inputs are normalized at entry so one general path handles them: a single item becomes a list of one, an absent collection becomes an empty one, a sentinel node gives the head of a linked list a predecessor like every other node.
- A choice among variants is dispatched through data, a map from each key to its handler or value, or through polymorphism, each variant a type implementing the operation. A new variant is a new entry or type, and the dispatching code stays as it is.
- Arithmetic replaces a branch where it states the rule directly: `(i + 1) % n` wraps an index, `max(0, balance)` floors a value.

A case that still ends early (an invalid argument, a missing record, a result already known) exits at the top through a guard clause. The reader drops that case before the main work begins, and the happy path runs at the least indentation.

## Bindings

A variable is declared at its first use, and its scope ends at its last, so each line holds only the bindings its work needs. A value fixed once computed is bound as immutable where the language provides it.