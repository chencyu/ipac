---
name: semantic-distillation
description: "Must load before distilling or consolidating content, whether memories, rules, docs, or sessions. Do not distill content without this skill."
user-invocable: true
---

# Semantic Distillation

A body of content, such as memories, rules, docs or sessions, is a set of statements each written locally: for one moment, one incident, one reader. Behind them stands a smaller model that generates them. Distilling extracts that model and converges the body onto it, so that what the model generates is said once, by the model, where its reader meets it.

The extraction is the method of skill `thinking-principles`, with the statements as the observation set. Statements differ from phenomena in what they record, in how much each one tells, and in being read again after the distillation; the sections below add what those differences require.

## Sort the statements

For each statement, recover the moment it was written for: the incident or request behind it, the reader it addressed, and what that reader was doing. The moment decides its kind:

| Kind | The statement is | In the distillation |
| --- | --- | --- |
| Ground | a stated requirement, a measured fact, or a decision made outside the body | cannot be derived; passes into the result unchanged, and the core agrees with it |
| Anticipation | a provision for a case the record never shows occurring | records nothing, and drops out; a ground that requires it, or a recorded occurrence of its case, makes it that kind instead |
| Observation | any other: what happened, and what was done about it | the core regenerates it |

The record is the body together with every history of the domain the agent can reach, such as logs, sessions, commits and incident reports. A provision whose case the record can neither show nor rule out is held as an assumption, reported to the user with what would settle it.

## Weight the observations

- A **correction**, one behaviour replaced by another, shows where a default diverged from what the domain requires. The divergence points at the concept the default lacked, and the core produces the corrected behaviour where the default produced the replaced one.
- An **abandoned approach** shows what the core excludes. The core's representation offers no path to it, so the result needs no statement about it.
- A **repeat** shows that its moment recurs, and adds no constraint beyond its first occurrence.

A candidate core is therefore judged by corrections and abandoned approaches first: one that regenerates every repeat and misses a single correction has not yet found the concept that correction shows.

## Pitch the core

The core sits at the highest level of abstraction at which it still forces specific behaviour: lifted until it yields an act for cases in the domain that the source never raised, and no further than the level at which a reader holding it still arrives at each corrected act. Each of its statements then says what holds in the domain, in the domain's terms, and fixes an act there.

Three corrections in a data pipeline's sessions (zero-pad the run number in output filenames, write dates in log names as YYYY-MM-DD, prefix migration files with a timestamp) distill to: a file the pipeline writes is named so that sorting the names as text orders the files as they were produced. The core forces all three, and gives the act for a case none of them raised: a file named by version pads each version component.

## Strip the origin

Each detail from a source episode—a specific repository, file, ticket, run, tool setup, or real payload—enters the distilled result only to the degree it changes the act:

1. **Omit** episode details that carry no causal weight for the core.
2. **Generalize** a causal condition to the invariant property of the domain that still forces the act.
3. **Synthesize** a minimal, self-contained example or typed placeholder whenever concrete structure is needed to make the core's reach visible.

Every statement and example then holds in a clean domain context: an independent reader holding no part of the originating episode derives and applies the same act.

## Place and converge

| Read | When |
| --- | --- |
| [place.md](references/place.md) | Once the core is in hand, before writing it into the body |
| [converge.md](references/converge.md) | Once the result is written at its homes, before any source statement is removed |
