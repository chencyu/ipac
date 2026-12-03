//! The part of TOML that `Cargo.toml` files use: tables, arrays of tables,
//! dotted and quoted keys, strings of all four kinds, arrays, inline tables.
//! Numbers, booleans and dates are kept only as present.

use std::collections::BTreeMap;

pub type Table = BTreeMap<String, Value>;

#[derive(Clone, Debug)]
pub enum Value {
    Str(String),
    Arr(Vec<Value>),
    Table(Table),
    /// A boolean, number or date: the tracer needs only that the key is set.
    Raw,
}

impl Value {
    pub fn str(&self) -> Option<&str> {
        match self {
            Value::Str(s) => Some(s),
            _ => None,
        }
    }

    pub fn table(&self) -> Option<&Table> {
        match self {
            Value::Table(t) => Some(t),
            _ => None,
        }
    }

    pub fn arr(&self) -> &[Value] {
        match self {
            Value::Arr(a) => a,
            _ => &[],
        }
    }

    /// Follows `keys` through nested tables.
    pub fn at(&self, keys: &[&str]) -> Option<&Value> {
        keys.iter().try_fold(self, |v, k| v.table()?.get(*k))
    }
}

pub fn parse(text: &str) -> Result<Value, String> {
    let mut p = Parser { s: text.chars().collect(), i: 0 };
    let mut root = Table::new();
    let mut current: Vec<String> = Vec::new();
    loop {
        p.skip_blank();
        let Some(c) = p.peek() else { break };
        if c == '[' {
            p.i += 1;
            let array = p.peek() == Some('[');
            if array {
                p.i += 1;
            }
            p.skip_ws();
            let key = p.key()?;
            p.skip_ws();
            p.expect(']')?;
            if array {
                p.expect(']')?;
                let (last, parent) = key.split_last().ok_or("empty table header")?;
                let slot = table_at(&mut root, parent)?.entry(last.clone()).or_insert_with(|| Value::Arr(Vec::new()));
                match slot {
                    Value::Arr(items) => items.push(Value::Table(Table::new())),
                    _ => return Err(format!("`{}` is not an array of tables", key.join("."))),
                }
            } else {
                table_at(&mut root, &key)?;
            }
            current = key;
        } else {
            let key = p.key()?;
            p.skip_ws();
            p.expect('=')?;
            p.skip_ws();
            let value = p.value()?;
            let full: Vec<String> = current.iter().chain(&key).cloned().collect();
            insert(&mut root, &full, value)?;
        }
        p.skip_ws();
        p.skip_comment();
    }
    Ok(Value::Table(root))
}

/// The table at `path`, created where missing; an array of tables on the way
/// stands for its last element, as TOML headers mean.
fn table_at<'a>(mut table: &'a mut Table, path: &[String]) -> Result<&'a mut Table, String> {
    for key in path {
        let slot = table.entry(key.clone()).or_insert_with(|| Value::Table(Table::new()));
        table = match slot {
            Value::Table(t) => t,
            Value::Arr(items) => match items.last_mut() {
                Some(Value::Table(t)) => t,
                _ => return Err(format!("`{key}` is not a table")),
            },
            _ => return Err(format!("`{key}` is not a table")),
        };
    }
    Ok(table)
}

fn insert(root: &mut Table, path: &[String], value: Value) -> Result<(), String> {
    let (last, parent) = path.split_last().ok_or("empty key")?;
    table_at(root, parent)?.insert(last.clone(), value);
    Ok(())
}

struct Parser {
    s: Vec<char>,
    i: usize,
}

impl Parser {
    fn peek(&self) -> Option<char> {
        self.s.get(self.i).copied()
    }

    fn starts(&self, text: &str) -> bool {
        text.chars().enumerate().all(|(k, c)| self.s.get(self.i + k) == Some(&c))
    }

    fn expect(&mut self, c: char) -> Result<(), String> {
        if self.peek() == Some(c) {
            self.i += 1;
            Ok(())
        } else {
            Err(format!("expected `{c}` at character {}", self.i))
        }
    }

    fn skip_ws(&mut self) {
        while matches!(self.peek(), Some(' ' | '\t')) {
            self.i += 1;
        }
    }

    fn skip_comment(&mut self) {
        if self.peek() == Some('#') {
            while !matches!(self.peek(), None | Some('\n')) {
                self.i += 1;
            }
        }
    }

    fn skip_blank(&mut self) {
        loop {
            self.skip_ws();
            self.skip_comment();
            match self.peek() {
                Some('\n' | '\r') => self.i += 1,
                _ => break,
            }
        }
    }

    fn key(&mut self) -> Result<Vec<String>, String> {
        let mut parts = Vec::new();
        loop {
            self.skip_ws();
            let part = match self.peek() {
                Some('"') => self.basic_string()?,
                Some('\'') => self.literal_string()?,
                _ => {
                    let from = self.i;
                    while matches!(self.peek(), Some(c) if c.is_alphanumeric() || c == '_' || c == '-') {
                        self.i += 1;
                    }
                    if from == self.i {
                        return Err(format!("expected a key at character {from}"));
                    }
                    self.s[from..self.i].iter().collect()
                }
            };
            parts.push(part);
            self.skip_ws();
            if self.peek() != Some('.') {
                return Ok(parts);
            }
            self.i += 1;
        }
    }

    fn value(&mut self) -> Result<Value, String> {
        match self.peek() {
            Some('"') => self.basic_string().map(Value::Str),
            Some('\'') => self.literal_string().map(Value::Str),
            Some('[') => {
                self.i += 1;
                let mut items = Vec::new();
                loop {
                    self.skip_blank();
                    if self.peek() == Some(']') {
                        self.i += 1;
                        return Ok(Value::Arr(items));
                    }
                    items.push(self.value()?);
                    self.skip_blank();
                    if self.peek() == Some(',') {
                        self.i += 1;
                    }
                }
            }
            Some('{') => {
                self.i += 1;
                let mut table = Table::new();
                loop {
                    self.skip_ws();
                    match self.peek() {
                        Some('}') => {
                            self.i += 1;
                            return Ok(Value::Table(table));
                        }
                        Some(',') => self.i += 1,
                        None => return Err("unterminated inline table".into()),
                        _ => {
                            let key = self.key()?;
                            self.skip_ws();
                            self.expect('=')?;
                            self.skip_ws();
                            let value = self.value()?;
                            insert(&mut table, &key, value)?;
                        }
                    }
                }
            }
            _ => {
                while !matches!(self.peek(), None | Some(',' | ']' | '}' | '\n' | '\r' | '#')) {
                    self.i += 1;
                }
                Ok(Value::Raw)
            }
        }
    }

    fn basic_string(&mut self) -> Result<String, String> {
        let multiline = self.starts("\"\"\"");
        self.i += if multiline { 3 } else { 1 };
        if multiline {
            self.skip_newline();
        }
        let mut out = String::new();
        loop {
            let Some(c) = self.peek() else { return Err("unterminated string".into()) };
            if multiline && self.starts("\"\"\"") {
                self.i += 3;
                return Ok(out);
            }
            self.i += 1;
            match c {
                '"' if !multiline => return Ok(out),
                '\\' => {
                    let Some(e) = self.peek() else { return Err("unterminated escape".into()) };
                    self.i += 1;
                    match e {
                        'n' => out.push('\n'),
                        't' => out.push('\t'),
                        'r' => out.push('\r'),
                        'b' => out.push('\u{8}'),
                        'f' => out.push('\u{c}'),
                        'u' | 'U' => {
                            let width = if e == 'u' { 4 } else { 8 };
                            let hex: String = self.s.iter().skip(self.i).take(width).collect();
                            self.i += width;
                            let code = u32::from_str_radix(&hex, 16).map_err(|_| "bad unicode escape")?;
                            out.push(char::from_u32(code).unwrap_or('\u{fffd}'));
                        }
                        c if c.is_whitespace() && multiline => {
                            while matches!(self.peek(), Some(c) if c.is_whitespace()) {
                                self.i += 1;
                            }
                        }
                        c => out.push(c),
                    }
                }
                c => out.push(c),
            }
        }
    }

    fn literal_string(&mut self) -> Result<String, String> {
        let multiline = self.starts("'''");
        let close = if multiline { "'''" } else { "'" };
        self.i += close.len();
        if multiline {
            self.skip_newline();
        }
        let from = self.i;
        while !self.starts(close) {
            if self.peek().is_none() {
                return Err("unterminated string".into());
            }
            self.i += 1;
        }
        let out = self.s[from..self.i].iter().collect();
        self.i += close.len();
        Ok(out)
    }

    fn skip_newline(&mut self) {
        if self.starts("\r\n") {
            self.i += 2;
        } else if self.peek() == Some('\n') {
            self.i += 1;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_cargo_shapes() {
        let v = parse(
            "[package]\nname = \"a-b\" # c\nedition.workspace = true\n\n[[bin]]\nname = 'x'\n[[bin]]\nname = \"y\"\n\
             [dependencies]\nfoo = { path = \"../foo\", package = \"real\" }\nbar = \"1\"\n\
             [workspace]\nmembers = [\n  \"crates/*\", # all\n]\n[target.'cfg(unix)'.dependencies]\nlibc = \"0.2\"\n",
        )
        .unwrap();
        assert_eq!(v.at(&["package", "name"]).and_then(Value::str), Some("a-b"));
        assert_eq!(v.at(&["package", "edition", "workspace"]).map(|v| matches!(v, Value::Raw)), Some(true));
        assert_eq!(v.at(&["bin"]).map(|b| b.arr().len()), Some(2));
        assert_eq!(v.at(&["dependencies", "foo", "package"]).and_then(Value::str), Some("real"));
        assert_eq!(v.at(&["workspace", "members"]).map(|m| m.arr().len()), Some(1));
        assert!(v.at(&["target", "cfg(unix)", "dependencies", "libc"]).is_some());
    }
}
