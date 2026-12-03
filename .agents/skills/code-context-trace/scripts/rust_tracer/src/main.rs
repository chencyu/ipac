//! The Rust backend of the code-context-trace tracer.
//!
//! Usage: `rust_tracer <file> <start> <end> <root>`, absolute paths and
//! 1-based inclusive lines. Prints one JSON object, the contract stated at the
//! top of `scripts/ctt/model.py`, and exits 0; bad usage exits 2.

mod analyze;
mod cargo;
mod context;
mod local;
mod methods;
mod out;
mod resolve;
mod source;
mod tables;
mod toml;
mod types;
mod world;

use out::Analysis;
use source::SourceFile;
use std::path::Path;
use std::process::ExitCode;

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let [file, from, to, root] = args.as_slice() else {
        eprintln!("usage: rust_tracer <file> <start> <end> <root>");
        return ExitCode::from(2);
    };
    let (Ok(from), Ok(to)) = (from.parse::<usize>(), to.parse::<usize>()) else {
        eprintln!("rust_tracer: <start> and <end> must be line numbers, got `{from}` and `{to}`");
        return ExitCode::from(2);
    };
    let file = cargo::normalize(Path::new(file));
    let root = cargo::normalize(Path::new(root));
    let traced = match SourceFile::load(&file, world::rel_path(&root, &file)) {
        Ok(f) => f,
        Err(e) => {
            eprintln!("rust_tracer: cannot read {}: {e}", file.display());
            return ExitCode::from(2);
        }
    };
    println!("{}", trace(&root, traced, from, to).to_json());
    ExitCode::SUCCESS
}

fn trace(root: &Path, traced: &'static SourceFile, from: usize, to: usize) -> Analysis {
    if let Err(e) = &traced.ast {
        return Analysis { parse_error: Some(e.clone()), ..Analysis::default() };
    }
    let w = world::World::build(root, traced);
    let mut analysis = analyze::run(&w, from, to);
    let krate = &w.crates[w.traced_crate];
    let module = w.named_module(w.module_at(traced, (from, 0)));
    analysis.notes.push(format!("traced as module `{}` of crate `{}` (edition {})", w.mods[module].qual, krate.name, krate.edition.year()));
    analysis.notes.extend(w.notes.iter().cloned());
    analysis
}
