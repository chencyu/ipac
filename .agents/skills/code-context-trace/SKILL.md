---
name: code-context-trace
description: "Must load before tracing variable origins, callee definitions, or implicit invariants over a Python or Rust code range. Do not perform such tracing without this skill."
---

# Code Context Trace

`scripts/trace.py` reads the syntax tree of a Python or Rust file and reports, for a range of its lines, where each name used there is bound, which definition each call reaches, and the invariants around the range: in Python, enclosing `with` and `try` blocks, asserts, decorators, annotations, resource pairings, hazards and side effects; in Rust, `unsafe`, `?`, panic surfaces, mutable bindings, annotations, lifetimes, `cfg`, attribute macros, I/O macros and mutating methods. Each answer is a chain of steps through imports, re-exports and classes, each step at a file and line of the project, the last at the definition reached; an inherited method's is in the base that defines it.

## When to trace

The tracer is the first lookup for a range:

- when the task asks where its names come from, which functions its calls reach, or what holds around it implicitly;
- before the range is edited, when names or calls in it are defined in code not yet read;
- before the correctness of code under a decorator, `with` or `try` is judged, when that construct's definition has not been read.

A range whose names are all defined inside it is read as it stands.

## Run

```
python <base>/scripts/trace.py <file> <range>
```

`<base>` is this skill's base directory, and `--help` lists the range forms and options. Every run needs Python 3.8 or later. A Rust file also needs `cargo` from Rust 1.70 or later (tested through 1.94): a Rust trace that finds no binary in `scripts/rust_tracer/target/release/` first builds one with `cargo build --release`, downloading its crates, so that run gets the wait of a release build; later runs reuse the binary.

The range covers the lines in question, and the trace adds what encloses them: the scope chain and the enclosing function's parameters and annotations, and in Python also the enclosing `with` and `try` blocks, the function's asserts up to the range's end, and the decorators of enclosing functions and classes, resolved to their definitions. A call's chain is printed step by step only when the call's line is in the range; a variable assigned from a call outside it leads straight to the class that call instantiates. The range therefore includes the line of each call whose path is needed, a `with` line among them when its context manager's definition is.

## Read

Each fact drawn from a trace is cited in follow-ups by the `L<n>` reference the trace prints for it, as `pkg/service.py:L9`, so the next reader opens the line the fact stands on.

When a chain stops short of a definition, or a result looks incomplete or wrong, read [reach.md](references/reach.md).