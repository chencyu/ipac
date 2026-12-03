# Root-Cause Analysis

A failure observed is one output of a mechanism, and its root is the point in the mechanism whose change stops it producing every failure of that class. The analysis follows the chain of causes from the symptom to that point, and confirms the point by the class.

1. **State the symptom.** Write what was observed, in terms that can be reproduced or measured: the conditions, the result required, the result produced. The chain starts from this statement, and the fix is checked against it at the end.
2. **Ask why, repeatedly.** For the symptom, find what produced it; then ask the same of that cause, and on down the chain. A cause enters the chain once it is shown to produce its effect: altering it in a reproduction alters the effect, or the mechanism, read at its source, forces the effect.
3. **Stop at an end.** The chain ends at the first link that is one of these:

   | End | The fix |
   | --- | --- |
   | a design decision that can be changed | change the decision |
   | an external constraint that cannot be changed | change the design that meets the constraint, so that it holds under it |
   | a missing invariant: a property the mechanism relies on that nothing guarantees | establish the invariant where the state it governs is created, so that every path passes through it |

4. **Confirm by the class.** Name the inputs analogous to the failing one: other values with the same property, other callers or actors, other timings, each reaching the same mechanism. The root is confirmed when the fix prevents the failure for every one of them. Where one can still fail the same way, the point reached is a symptom of a deeper link, and the chain continues from it at step 2.

A shipment leaves late because a clerk missed an email. The analogous inputs are any clerk and any missed email; while dispatch starts when someone reads an email, each of them still delays a shipment. The chain therefore continues to that design decision, and the fix starts dispatch from the order record itself.

The confirmed fix is a solution, built with [Inversion](SKILL.md#inversion) and [Second-order effects](SKILL.md#second-order-effects).
