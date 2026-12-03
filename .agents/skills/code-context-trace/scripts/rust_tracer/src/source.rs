//! Source files, read and parsed once and kept for the whole run.

use crate::out::ParseError;
use proc_macro2::Span;
use std::path::{Path, PathBuf};

/// A position in a file: 1-based line, 0-based column in characters, as
/// `proc_macro2` reports it. Ordered, so containment is two comparisons.
pub type Pos = (usize, usize);

/// A stretch of one file, from its first character to its last.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Region {
    pub from: Pos,
    pub to: Pos,
}

impl Region {
    pub fn of(span: Span) -> Region {
        Region { from: start(span), to: end(span) }
    }

    pub fn holds(&self, p: Pos) -> bool {
        self.from <= p && p <= self.to
    }

    pub fn encloses(&self, other: Region) -> bool {
        self.from <= other.from && other.to <= self.to
    }
}

pub fn start(span: Span) -> Pos {
    let lc = span.start();
    (lc.line, lc.column)
}

pub fn end(span: Span) -> Pos {
    let lc = span.end();
    (lc.line, lc.column)
}

const CODE_WIDTH: usize = 120;

pub struct SourceFile {
    pub path: PathBuf,
    pub rel: String,
    /// The text the parser saw: the file without a BOM and with a shebang
    /// line blanked, so span byte offsets index it directly.
    body: String,
    lines: Vec<String>,
    pub ast: Result<syn::File, ParseError>,
}

impl SourceFile {
    /// Reads and parses `path`. The file lives until the process exits: every
    /// index built over it then holds plain `'static` references into its tree.
    pub fn load(path: &Path, rel: String) -> std::io::Result<&'static SourceFile> {
        let bytes = std::fs::read(path)?;
        let text = String::from_utf8_lossy(&bytes).into_owned();
        let text = text.strip_prefix('\u{feff}').map(str::to_owned).unwrap_or(text);
        let lines = text.lines().map(str::to_owned).collect();
        let body = blank_shebang(text);
        let ast = syn::parse_str::<syn::File>(&body).map_err(|e| {
            let at = e.span().start();
            ParseError { line: at.line, column: at.column + 1, message: e.to_string() }
        });
        Ok(Box::leak(Box::new(SourceFile { path: path.to_path_buf(), rel, body, lines, ast })))
    }

    /// Line `line`'s text, stripped and shortened, as the contract's `code`.
    pub fn code(&self, line: usize) -> String {
        let text = self.lines.get(line.wrapping_sub(1)).map(|l| l.trim()).unwrap_or("");
        shorten(text, CODE_WIDTH)
    }

    /// The first line with text on it: where a step to the whole file points,
    /// since a step's `code` may not be empty.
    pub fn first_line(&self) -> usize {
        self.lines.iter().position(|l| !l.trim().is_empty()).map_or(1, |i| i + 1)
    }

    pub fn raw_line(&self, line: usize) -> &str {
        self.lines.get(line.wrapping_sub(1)).map(|l| l.as_str()).unwrap_or("")
    }

    /// The source text a span covers, with runs of whitespace made one space.
    pub fn segment(&self, span: Span) -> String {
        let r = span.byte_range();
        let text = self.body.get(r).unwrap_or("");
        text.split_whitespace().collect::<Vec<_>>().join(" ")
    }
}

fn blank_shebang(text: String) -> String {
    if !text.starts_with("#!") || text[2..].trim_start().starts_with('[') {
        return text;
    }
    let first = text.find('\n').unwrap_or(text.len());
    format!("{}{}", " ".repeat(first), &text[first..])
}

pub fn shorten(text: &str, width: usize) -> String {
    if text.chars().count() <= width {
        return text.to_owned();
    }
    let cut: String = text.chars().take(width - 3).collect();
    format!("{cut}...")
}
