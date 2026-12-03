# Lineage

Where the ideas behind this skill come from, for a reader who needs the rationale or a citation; applying the skill needs none of it.

| Idea | Used in | Source |
| --- | --- | --- |
| Data over code: good programmers are told apart by their focus on data structures and their relationships | the opening of [SKILL.md](SKILL.md) | Torvalds [1] |
| Dissolve special cases: pointer-to-pointer list removal makes the head ordinary; bugs cluster in special-case code and its interactions | [step 4](SKILL.md#4-dissolve-branches), [moves.md](references/moves.md) | Torvalds [2]; Raymond [3] |
| Algorithms follow representation: with the right data structures the algorithms are self-evident; simple algorithms are less buggy and fit small n | [step 6](SKILL.md#6-accept) | Pike [3][4] |
| Tables before flows: tables reveal what flowcharts hide; a module is reorganized by its data first | [step 1](SKILL.md#1-model) | Brooks [5] |
| Fold knowledge into data (Rule of Representation) | [step 1](SKILL.md#1-model), [step 2](SKILL.md#2-constrain) | Raymond [3] |
| Make illegal states unrepresentable: precise types, parsing at the boundary that returns refined data, one source of truth; validation without refinement is "shotgun parsing" | [step 2](SKILL.md#2-constrain), [step 5](SKILL.md#5-one-home-per-fact) | King [6]; Bratus et al. [7]; the slogan popularized by Minsky [8] |
| Reality first, layout last: practice over theory; data-oriented design shapes measured hot data for the hardware; Knuth's warning against premature optimization | [step 3](SKILL.md#3-make-the-dominant-operation-cheap), [layout.md](references/layout.md) | Torvalds [9]; Acton [10]; Knuth, quoted in [3] |

## Sources

1. Linus Torvalds, linux-kernel / git mailing list, 2006-06-27. <https://lore.kernel.org/all/Pine.LNX.4.64.0607270936200.4168@g5.osdl.org/>
2. Linus Torvalds, "The mind behind Linux", TED 2016 (about 14:10). <https://www.ted.com/talks/linus_torvalds_the_mind_behind_linux>. Worked explanation: M. Kirchner, "Linked lists, pointer tricks and good taste". <https://github.com/mkirchner/linked-list-good-taste>
3. Eric S. Raymond, *The Art of Unix Programming* (2003), "Basics of the Unix Philosophy". <http://www.catb.org/~esr/writings/taoup/html/ch01s06.html>
4. Rob Pike, *Notes on Programming in C* (1989), Rules 1–6.
5. Fred Brooks, *The Mythical Man-Month* (1975; anniversary ed. 1995), pp. 102–3 and ch. 9. <https://en.wikiquote.org/wiki/Fred_Brooks>
6. Alexis King, "Parse, don't validate" (2019-11-05). <https://lexi-lambda.github.io/blog/2019/11/05/parse-don-t-validate/>
7. Bratus et al., "The Seven Turrets of Babel: A Taxonomy of LangSec Errors" (2016). <http://langsec.org/papers/langsec-cwes-secdev2016.pdf>
8. Yaron Minsky, "Effective ML"; *Real World OCaml*: "make illegal states unrepresentable".
9. Linus Torvalds, Linux 2.6.29 announcement, 2009-03-25. <https://lore.kernel.org/all/alpine.LFD.2.00.0903252017100.3032@localhost.localdomain/>
10. Mike Acton, "Data-Oriented Design and C++", CppCon 2014.
