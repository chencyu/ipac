# Moves That Dissolve a Branch

Each row starts from a branch about to be written in an operation's sketch, and gives the representation in which the case it tests is ordinary or cannot arise. After a move, sketch every operation again, as step 4 of [SKILL.md](SKILL.md#4-dissolve-branches) runs: one move often exposes the next.

| Branch about to be written | Move | Branch it removes |
| --- | --- | --- |
| `if (node == head)` in a linked structure's insert or remove | Walk the links instead of the nodes: `T **p = &head; while (*p != target) p = &(*p)->next; *p = target->next;` reaches every node, the head included, through the one link that points to it | the head special case |
| Emptiness checks scattered through the operations | A sentinel (dummy) node that is always present, or a `NonEmpty` type built at the boundary | empty-collection checks |
| Off-by-one and inclusive/exclusive confusion at range edges | Half-open intervals `[lo, hi)`: the length is `hi - lo`, the empty range is `lo == hi`, and `[a, b)` and `[b, c)` meet without overlap | endpoint cases |
| Index wrap logic at the ends of a buffer | Ring buffer with a modular index, `(start + i) % capacity` | wrap branches |
| A flag plus fields meaningful only for some flag values | Sum type (tagged union): one variant per case, each holding only its own fields | illegal flag-field combinations |
| A nullable value checked again at each use | Option parsed once into a non-null type; code past that point takes the non-null type | downstream null checks |
| A range or validity check asked again wherever a value is used | Newtype whose smart constructor is the only way to build it | repeated validation |
| Several bools describing one thing | One enum of the legal states | impossible combinations |
| A scan over a list for membership or duplicates | Set, or Map keyed by identity | O(n) scans, duplicate-key bugs |
| A nested loop searching one collection for another's keys | Index or hash map on that key; for a graph, an adjacency list | the inner loop |
| Parent and child pointers chased by hand | Explicit tree or graph with typed edges | bespoke traversal cases |
| A state machine held as flags across the code | State enum plus a transition table from (state, event) to the next state | branchy transition code |
| Two copies of a fact kept in step by hand | One source of truth plus a view derived from it ([step 5](SKILL.md#5-one-home-per-fact)) | desync bugs |

A branch no row matches is dissolved by the same question: name the case it tests and what sets that case apart from its neighbours; the move is the representation in which that difference is absent.
