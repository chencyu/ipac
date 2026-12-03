---
name: code-context-trace
description: "Must load before tracing variable origins, callee definitions, or implicit invariants over a Python or Rust code range. Do not perform such tracing without this skill."
---

# Code Context Trace

`scripts/trace.py`, in this skill's directory, reads a range of lines in a Python or Rust file and answers three questions about it, each as chains of steps at a file and line: where each name used there is bound (Origins), which definition each call reaches (Callees), and what holds around the range without being written in it (Context), such as enclosing blocks, decorators, asserts, resources, `unsafe`, panics and side effects.

## When to trace

The tracer is the first lookup for a range, ahead of searching or opening files by hand:

- when the task asks where the range's names are bound, which definitions its calls reach, or what holds implicitly around it;
- before editing a range whose names or calls are defined in code not yet read;
- before judging the correctness of code under a decorator, `with` or `try` (in Rust, an attribute, an `unsafe` block or a `?`) whose definition has not been read.

A range whose names are all defined inside it is read as it stands.

## Running

```
python scripts/trace.py <file> <range> [--project-root DIR] [--json]
```

It runs from any working directory, with `<file>` absolute or relative to that directory; `--help` gives the range forms and every option. Python 3.8 or later runs it. A Rust file also needs `cargo` from Rust 1.70 or later: the first Rust trace builds the backend in `scripts/rust_tracer/` in release mode, downloading its crates, a one-time wait of minutes; give that run the time instead of stopping it. Later runs reuse the build, and the first run after the crate's sources change rebuilds it. Where cargo is missing, installing Rust is the user's decision; until then, read the Rust code directly.

## Choosing the range

Origins, Callees, and the lists of side effects and panics cover only the lines inside the range: a name or call on a line outside it is resolved only by a range that includes that line.

Context comes from the blocks that hold every line of the range: the enclosing function, class, `impl` or module, their decorators and attributes, `with`, `try` and `unsafe` blocks, `global` declarations, parameter annotations, asserts earlier in the function, and resources the function acquires. The trace adds these by itself, so the range need not reach back to their header lines. A block the range runs past no longer holds it: a range spanning two functions is held by neither, so their enclosing blocks, decorators and earlier asserts go unreported, and a range that runs past the end of a `with` body loses that `with`. To learn what holds around each of several pieces, trace each piece in its own range.

## Reading the report

Each fact drawn from the trace is cited in follow-up work by the file and line the trace prints for it, in the form its destination takes (`references/source-links.md` of skill `semantic-writing`), so the next reader opens the line the fact stands on: for the definition a chain reaches, its last step; for what a step adds on the way, such as an inheritance or a re-export, that step; for a context fact, its own line.

A name used only to make a call, such as `svc` in `svc.fetch(uid)`, is listed under Callees, not Origins; its binding is the first step of that chain.

A parse error stops the whole trace. When the file uses syntax newer than the Python version the error names, rerun under a Python at least that new; otherwise read the file directly.

Where a step's line does not say what the step claims, the line governs: rely on the code, and report the command and the step to the user as a tracer defect.