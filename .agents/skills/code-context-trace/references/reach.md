# Reach of a Trace

A chain stops at the first step the tracer cannot follow from the syntax tree, and that step shows why. Each output section appears only when the range holds something of its kind; a range beyond the file's last line prints the header alone.

## Root

Resolution stays inside the `Project root` printed in the header. For Python it is the nearest ancestor of the file that holds one of the markers in `PROJECT_MARKERS` of `scripts/python_tracer.py`; for Rust, the outermost ancestor that holds a `Cargo.toml`. Project code beyond that root ends a chain as `external` in Python and `unresolved` in Rust; `--project-root <dir>` moves the root to a directory holding both the traced file and that code.

## Python

Chains follow `import pkg.mod`; `from pkg.mod import X` through re-exports and import cycles; `from pkg import submod`; package-relative imports; a name assigned from a class call to that class; and a method to its definition in the class or, recursively, its bases.

| Chain ends at | Cause | Next move |
| --- | --- | --- |
| `external m` | `m` is not under the root: stdlib, third-party, or project code beyond the root | read `m`, or widen the root |
| `unresolved x` | no statement in scope binds `x`: a `from m import *` supplies it, or reflection does (`globals()`, `setattr`, `exec`), or nothing does | read the modules the file star-imports, then its reflection calls |
| `unresolved x in f`, `unresolved C.x in f` | `f` binds no top-level or class-level `x`: it comes from a star import there, a dynamic attribute or `getattr`, or a binding inside a function | read `f` |
| a `param` step, or an `assign` from anything but a class call | the receiver's class is not known statically: `self`, a parameter (its annotation is not read), a value a call returns | take the class from the enclosing class, the annotation, or the called function's return, and read the method there |
| `unresolved <computed-callee>` | the callee is an expression rather than a name or dotted path, as in `A().a()` or `handlers[k]()` | trace or read the expression's parts |
| `(cycle detected)` | an import cycle | the steps before it stand |
| `(max depth)` | the chain exceeds the depth limit | trace again at the last step's file and line |

Where the code admits several definitions, a chain names one:

- A name bound more than once follows its earliest binding in its scope, and the later ones are listed as `rebind:` lines: a variable rebound to an instance of another class keeps the first class, and of imports made under conditions the first wins.
- A method missing from its class is sought in the direct bases, recursively, and the first found is reported; under diamond inheritance that order can differ from the MRO, which `Class.__mro__` settles.
- `Side effects in range` lists calls whose names look like I/O and writes to attributes and subscripts, matched by name and AST shape, so `os.remove(path)` goes unlisted; the effects of other calls are read in their definitions.

## Rust

Chains follow `mod foo;` to `foo.rs` or `foo/mod.rs`; the lib and bin targets of each crate and workspace member; `use` with aliases and `pub use`; `crate::`, `self::`, `super::` and sibling-crate paths; associated functions; and inherent and trait impl methods. Prelude names end as `std-prelude`.

| Chain ends at | Cause | Next move |
| --- | --- | --- |
| `unresolved`, `external-or-unresolved` | the item lies beyond the workspace, as `std` and external crates do, which are marked and not traversed; or a macro generates it, and macros are not expanded; or it sits in an inline `mod x { … }`, indexed but not walked deeply; or in a workspace member matched by a glob other than `dir/*`, the one form expanded, to direct subfolders only | read the crate, macro or module directly |
| `unresolved-method` | the receiver's type cannot be read from its binding | find the type at the receiver's binding line, and read its impl |

A macro invoked as a statement of its own, as `panic!("…");` or `println!("…");`, is absent from the invariant sections; one inside an expression is reported.
