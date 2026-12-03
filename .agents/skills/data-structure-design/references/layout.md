# Layout Moves

A layout move rearranges an accepted representation in memory for one access that a measurement (a profiler, a benchmark, cache-miss counters) shows to be the bottleneck. The facts and their homes stay as they are; only where the bytes sit changes. After the move, measure again both the path it targets and the paths its trade makes slower.

| Measured bottleneck | Move | Trade |
| --- | --- | --- |
| Cache misses while a loop reads one field, or a few, of many records | Struct-of-arrays: each field, or each group of fields read together, in its own contiguous array, records sharing an index | reading a whole record touches every array, and every insert or removal writes every array |
| Pointer-chasing through a hot collection | Contiguous array or arena, with indices in place of pointers; the indices double as stable handles | a removed element leaves a slot, reused through a free list, so that indices stay valid |
| The same expensive derivation repeated in a hot path | Precomputed or memoized view with one owner, as in [step 5](SKILL.md#5-one-home-per-fact); the view stays derived and the home stays authoritative | the owner updates or invalidates the view on every write to the home |
