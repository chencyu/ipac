//! The `Analysis` handed to `trace.py`, mirroring the backend contract in the
//! docstring of `scripts/ctt/model.py`, and its JSON form.

use std::fmt::Write;

/// Why a chain could not continue; the slugs are among the contract's `CAUSES`.
/// No Rust chain ends at `star-import`: a name a glob may supply is either found
/// through the glob or, for an external glob, ends as external and says so.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Cause {
    Unbound,
    Computed,
    UnknownType,
    Missing,
    Macro,
    Unparsed,
    Depth,
    Cycle,
}

impl Cause {
    fn slug(self) -> &'static str {
        match self {
            Cause::Unbound => "unbound",
            Cause::Computed => "computed",
            Cause::UnknownType => "unknown-type",
            Cause::Missing => "missing",
            Cause::Macro => "macro",
            Cause::Unparsed => "unparsed",
            Cause::Depth => "depth",
            Cause::Cycle => "cycle",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Step {
    pub path: String,
    pub line: usize,
    pub code: String,
    pub note: String,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum End {
    Defined { name: String },
    Builtin { name: String },
    External { name: String, why: String, next: String },
    Stopped { cause: Cause, name: String, why: String, next: String },
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Candidate {
    pub steps: Vec<Step>,
    pub end: End,
    pub shadowed: String,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Answer {
    pub subject: String,
    pub lines: Vec<usize>,
    pub candidates: Vec<Candidate>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Fact {
    pub path: String,
    pub line: usize,
    pub code: String,
    pub note: String,
    pub basis: String,
    pub answers: Vec<Answer>,
}

#[derive(Clone, Debug)]
pub struct Group {
    pub kind: &'static str,
    pub title: &'static str,
    pub limit: &'static str,
    pub facts: Vec<Fact>,
}

#[derive(Clone, Debug)]
pub struct ParseError {
    pub line: usize,
    pub column: usize,
    pub message: String,
}

#[derive(Default)]
pub struct Analysis {
    pub parse_error: Option<ParseError>,
    pub notes: Vec<String>,
    pub origins: Vec<Answer>,
    pub callees: Vec<Answer>,
    pub context: Vec<Group>,
}

// --- JSON ------------------------------------------------------------------

trait Json {
    fn write(&self, out: &mut String);
}

/// One JSON object being written; optional members are left out when empty.
struct Obj<'a> {
    out: &'a mut String,
    first: bool,
}

impl<'a> Obj<'a> {
    fn open(out: &'a mut String) -> Self {
        out.push('{');
        Obj { out, first: true }
    }

    fn key(&mut self, key: &str) {
        if !self.first {
            self.out.push(',');
        }
        self.first = false;
        string(self.out, key);
        self.out.push(':');
    }

    fn text(&mut self, key: &str, value: &str) -> &mut Self {
        self.key(key);
        string(self.out, value);
        self
    }

    fn opt_text(&mut self, key: &str, value: &str) -> &mut Self {
        if !value.is_empty() {
            self.text(key, value);
        }
        self
    }

    fn int(&mut self, key: &str, value: usize) -> &mut Self {
        self.key(key);
        let _ = write!(self.out, "{value}");
        self
    }

    fn list<T: Json>(&mut self, key: &str, items: &[T]) -> &mut Self {
        if !items.is_empty() {
            self.key(key);
            self.out.push('[');
            for (i, item) in items.iter().enumerate() {
                if i > 0 {
                    self.out.push(',');
                }
                item.write(self.out);
            }
            self.out.push(']');
        }
        self
    }

    fn child<T: Json>(&mut self, key: &str, value: &T) -> &mut Self {
        self.key(key);
        value.write(self.out);
        self
    }

    fn close(&mut self) {
        self.out.push('}');
    }
}

fn string(out: &mut String, s: &str) {
    out.push('"');
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => {
                let _ = write!(out, "\\u{:04x}", c as u32);
            }
            c => out.push(c),
        }
    }
    out.push('"');
}

impl Json for String {
    fn write(&self, out: &mut String) {
        string(out, self);
    }
}

impl Json for usize {
    fn write(&self, out: &mut String) {
        let _ = write!(out, "{self}");
    }
}

impl Json for Step {
    fn write(&self, out: &mut String) {
        Obj::open(out)
            .text("path", &self.path)
            .int("line", self.line)
            .text("code", &self.code)
            .opt_text("note", &self.note)
            .close();
    }
}

impl Json for End {
    fn write(&self, out: &mut String) {
        let mut o = Obj::open(out);
        match self {
            End::Defined { name } => o.text("kind", "defined").text("name", name),
            End::Builtin { name } => o.text("kind", "builtin").text("name", name),
            End::External { name, why, next } => {
                o.text("kind", "external").text("name", name).opt_text("why", why).opt_text("next", next)
            }
            End::Stopped { cause, name, why, next } => o
                .text("kind", "stopped")
                .text("name", name)
                .text("cause", cause.slug())
                .text("why", why)
                .opt_text("next", next),
        };
        o.close();
    }
}

impl Json for Candidate {
    fn write(&self, out: &mut String) {
        Obj::open(out)
            .list("steps", &self.steps)
            .child("end", &self.end)
            .opt_text("shadowed", &self.shadowed)
            .close();
    }
}

impl Json for Answer {
    fn write(&self, out: &mut String) {
        Obj::open(out)
            .text("subject", &self.subject)
            .list("lines", &self.lines)
            .list("candidates", &self.candidates)
            .close();
    }
}

impl Json for Fact {
    fn write(&self, out: &mut String) {
        Obj::open(out)
            .text("path", &self.path)
            .int("line", self.line)
            .text("code", &self.code)
            .opt_text("note", &self.note)
            .opt_text("basis", &self.basis)
            .list("answers", &self.answers)
            .close();
    }
}

impl Json for Group {
    fn write(&self, out: &mut String) {
        Obj::open(out)
            .text("kind", self.kind)
            .text("title", self.title)
            .opt_text("limit", self.limit)
            .list("facts", &self.facts)
            .close();
    }
}

impl Json for ParseError {
    fn write(&self, out: &mut String) {
        Obj::open(out)
            .int("line", self.line)
            .int("column", self.column)
            .text("message", &self.message)
            .close();
    }
}

impl Analysis {
    pub fn to_json(&self) -> String {
        let mut out = String::new();
        let mut o = Obj::open(&mut out);
        if let Some(e) = &self.parse_error {
            o.child("parse_error", e);
        }
        o.list("notes", &self.notes)
            .list("origins", &self.origins)
            .list("callees", &self.callees);
        let groups: Vec<&Group> = self.context.iter().filter(|g| !g.facts.is_empty()).collect();
        if !groups.is_empty() {
            o.key("context");
            o.out.push('[');
            for (i, g) in groups.iter().enumerate() {
                if i > 0 {
                    o.out.push(',');
                }
                g.write(o.out);
            }
            o.out.push(']');
        }
        o.close();
        out
    }
}
