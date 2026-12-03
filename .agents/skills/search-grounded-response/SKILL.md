---
name: search-grounded-response
description: "Must load before stating any fact, whether from the web, files, code, or tool output. Do not state facts without this skill."
user-invocable: false
---

# Search-Grounded Response

A run turns a question into a response in which each fact traces to a source retrieved for it and is cited where it stands, so the reader can check every fact at its source. The agent drives each step in order, and every source is retrieved before the response is written; searches, file reads and commands return what the steps read.

1. **Date.** Take the current date from the context. It bounds the searches of step 3, and each source's age is judged against it.
2. **Claims.** List every factual claim the response would make: each statement whose truth depends on the world, such as a value, version, name, date, behaviour, count, quotation, what a file contains or what a command outputs. A conclusion or recommendation enters the list through the facts it rests on. Each entry is one statement a single source can confirm or refute.
3. **Sources.** For each claim, retrieve the primary source that settles it: the source the fact originates from or the party responsible for it, such as the specification, the vendor's documentation and release notes for the version in question, the dataset, or the code itself. Secondary sources (articles, forums, summaries) lead to it.
   - An external fact is settled by a live source that holds at the current date. Searches carry the date (the year or a date range in the query, or the search tool's date filter) so the newest material surfaces. Each source's own date is read against the current date: a fact that changes over time, such as a version, price, status or office-holder, is settled by the newest source on it, and an older source settles it while nothing newer supersedes it.
   - A workspace fact is settled by the file as read, or the command as run, after its last change.

   What the agent already believes about a claim, however confident, is a prior: it chooses where to look, and the retrieved source decides, overturning the prior where they differ. A result that does not settle the claim leads to the next search. The step is done when each claim has a source that settles it or is marked as having none.
4. **Synthesis.** Build the response from the retrieved sources alone. Where sources disagree, the response states each version beside its source and date, and the ground for preferring one where there is one.
5. **Citation.** Cite each fact, statistic and technical specification inline, where it stands:

   | Source | Inline citation |
   | --- | --- |
   | location in a file | the form `references/source-links.md` of skill `semantic-writing` gives for the response's destination |
   | web page | `[n]`, numbered in order of first citation, with `[n] <Title> — <URL>` listed at the end of the response |
   | command output | the command, in code form |

6. **Assumptions and gaps.** An assumption mixed into retrieved evidence is labelled as an assumption where it stands, with what would confirm it. A claim with no source that settles it leaves the response, and in its place the response states the gap: what stays unsettled, where it was searched, and what was found short of settling it.

The response is ready when each fact in it carries a citation, each assumption its label, and each unsettled claim its stated gap.
