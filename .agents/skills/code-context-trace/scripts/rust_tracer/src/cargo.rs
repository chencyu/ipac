//! The crates of the project: every package under the root reachable from its
//! `Cargo.toml` files, each package's targets, and the crates each depends on.

use crate::toml::{self, Value};
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Edition {
    E2015,
    E2018,
    E2021,
    E2024,
}

impl Edition {
    fn parse(text: &str) -> Edition {
        match text {
            "2018" => Edition::E2018,
            "2021" => Edition::E2021,
            "2024" => Edition::E2024,
            _ => Edition::E2015,
        }
    }

    pub fn year(self) -> &'static str {
        match self {
            Edition::E2015 => "2015",
            Edition::E2018 => "2018",
            Edition::E2021 => "2021",
            Edition::E2024 => "2024",
        }
    }
}

#[derive(Clone, Debug)]
pub struct Target {
    /// The name code uses for this crate: the target name with `-` as `_`.
    pub name: String,
    pub root: PathBuf,
    pub lib: bool,
}

#[derive(Clone, Debug)]
pub struct Dep {
    /// The name the dependent's code uses: the key, renamed by `package =`
    /// only in what it points at.
    pub name: String,
    pub package: String,
    pub path: Option<PathBuf>,
}

#[derive(Clone, Debug)]
pub struct Package {
    pub dir: PathBuf,
    pub name: String,
    pub edition: Edition,
    pub targets: Vec<Target>,
    pub deps: Vec<Dep>,
}

/// Packages found from the root manifest (its own package, workspace members,
/// path dependencies inside the root) and from the manifest nearest `file`.
pub fn discover(root: &Path, file: &Path, notes: &mut Vec<String>) -> Vec<Package> {
    let mut queue: Vec<PathBuf> = vec![root.to_path_buf()];
    let mut workspace = Value::Table(Default::default());
    if let Some(manifest) = read(&root.join("Cargo.toml"), notes) {
        if let Some(ws) = manifest.at(&["workspace"]) {
            workspace = ws.clone();
            let excluded: Vec<PathBuf> =
                ws.at(&["exclude"]).map(|e| e.arr().iter().filter_map(Value::str).map(|p| root.join(p)).collect()).unwrap_or_default();
            for pattern in ws.at(&["members"]).map(Value::arr).unwrap_or(&[]).iter().filter_map(Value::str) {
                for dir in glob(root, pattern) {
                    if !excluded.contains(&dir) && dir.join("Cargo.toml").is_file() {
                        queue.push(dir);
                    }
                }
            }
        }
    }
    if let Some(dir) = file.ancestors().skip(1).take_while(|d| d.starts_with(root)).find(|d| d.join("Cargo.toml").is_file()) {
        queue.push(dir.to_path_buf());
    }
    let mut packages: Vec<Package> = Vec::new();
    let mut seen: Vec<PathBuf> = Vec::new();
    while let Some(dir) = queue.pop() {
        let dir = normalize(&dir);
        if seen.contains(&dir) || !dir.starts_with(root) {
            continue;
        }
        seen.push(dir.clone());
        let Some(manifest) = read(&dir.join("Cargo.toml"), notes) else { continue };
        let Some(package) = package(root, &dir, &manifest, &workspace) else { continue };
        queue.extend(package.deps.iter().filter_map(|d| d.path.clone()));
        packages.push(package);
    }
    packages.sort_by(|a, b| a.dir.cmp(&b.dir));
    packages
}

fn read(path: &Path, notes: &mut Vec<String>) -> Option<Value> {
    let text = std::fs::read_to_string(path).ok()?;
    match toml::parse(&text) {
        Ok(v) => Some(v),
        Err(e) => {
            notes.push(format!("{} could not be read as TOML ({e}); its crates are not traced", path.display()));
            None
        }
    }
}

fn package(root: &Path, dir: &Path, manifest: &Value, workspace: &Value) -> Option<Package> {
    let pkg = manifest.at(&["package"])?;
    let name = pkg.at(&["name"])?.str()?.to_owned();
    let edition = inherited(pkg, "edition", workspace).and_then(Value::str).map(Edition::parse).unwrap_or(Edition::E2015);
    let mut deps = Vec::new();
    let mut add_deps = |table: Option<&Value>| {
        for (key, spec) in table.and_then(Value::table).into_iter().flatten() {
            // `workspace = true` takes the spec, and its relative path, from the root manifest.
            let (spec, base) = match (spec.at(&["workspace"]), workspace.at(&["dependencies", key])) {
                (Some(_), Some(shared)) => (shared, root),
                _ => (spec, dir),
            };
            deps.push(Dep {
                name: key.replace('-', "_"),
                package: spec.at(&["package"]).and_then(Value::str).unwrap_or(key).to_owned(),
                path: spec.at(&["path"]).and_then(Value::str).map(|p| base.join(p)),
            });
        }
    };
    for kind in ["dependencies", "dev-dependencies", "build-dependencies"] {
        add_deps(manifest.at(&[kind]));
        for target in manifest.at(&["target"]).and_then(Value::table).into_iter().flat_map(|t| t.values()) {
            add_deps(target.at(&[kind]));
        }
    }
    Some(Package { dir: dir.to_path_buf(), targets: targets(dir, &name, manifest), name, edition, deps })
}

/// A `[package]` key, or the `[workspace.package]` one when it says
/// `workspace = true`.
fn inherited<'a>(pkg: &'a Value, key: &str, workspace: &'a Value) -> Option<&'a Value> {
    let own = pkg.at(&[key])?;
    match own.at(&["workspace"]) {
        Some(_) => workspace.at(&["package", key]),
        None => Some(own),
    }
}


fn targets(dir: &Path, package: &str, manifest: &Value) -> Vec<Target> {
    let crate_name = |n: &str| n.replace('-', "_");
    let mut out = Vec::new();
    let lib = manifest.at(&["lib"]);
    let lib_path = lib.and_then(|l| l.at(&["path"])).and_then(Value::str).map(|p| dir.join(p)).unwrap_or_else(|| dir.join("src/lib.rs"));
    if lib_path.is_file() {
        let name = lib.and_then(|l| l.at(&["name"])).and_then(Value::str).unwrap_or(package);
        out.push(Target { name: crate_name(name), root: lib_path, lib: true });
    }
    let mut declared: BTreeMap<PathBuf, String> = BTreeMap::new();
    for (kind, auto_dir) in [("bin", "src/bin"), ("example", "examples"), ("test", "tests"), ("bench", "benches")] {
        for t in manifest.at(&[kind]).map(Value::arr).unwrap_or(&[]) {
            let Some(name) = t.at(&["name"]).and_then(Value::str) else { continue };
            let path = match t.at(&["path"]).and_then(Value::str) {
                Some(p) => dir.join(p),
                None if kind == "bin" && name == package => dir.join("src/main.rs"),
                None => dir.join(auto_dir).join(format!("{name}.rs")),
            };
            declared.insert(path, name.to_owned());
        }
        for path in auto_targets(&dir.join(auto_dir)) {
            let stem = path.file_stem().and_then(|s| s.to_str()).unwrap_or("").to_owned();
            let name = if stem == "main" {
                path.parent().and_then(|p| p.file_name()).and_then(|s| s.to_str()).unwrap_or("main").to_owned()
            } else {
                stem
            };
            declared.entry(path).or_insert(name);
        }
    }
    let main = dir.join("src/main.rs");
    if main.is_file() {
        declared.entry(main).or_insert_with(|| package.to_owned());
    }
    let build = dir.join("build.rs");
    if build.is_file() {
        declared.entry(build).or_insert_with(|| "build_script_build".to_owned());
    }
    for (path, name) in declared {
        if path.is_file() {
            out.push(Target { name: crate_name(&name), root: path, lib: false });
        }
    }
    out
}

/// `dir/*.rs` and `dir/*/main.rs`, as Cargo discovers bins, examples, tests
/// and benches.
fn auto_targets(dir: &Path) -> Vec<PathBuf> {
    let Ok(entries) = std::fs::read_dir(dir) else { return Vec::new() };
    let mut out: Vec<PathBuf> = entries
        .flatten()
        .map(|e| e.path())
        .filter_map(|p| {
            if p.is_dir() {
                Some(p.join("main.rs")).filter(|m| m.is_file())
            } else {
                Some(p).filter(|p| p.extension().is_some_and(|e| e == "rs"))
            }
        })
        .collect();
    out.sort();
    out
}

/// Directories under `root` matching a workspace member pattern, whose
/// components may hold `*`, `?` and `**`.
fn glob(root: &Path, pattern: &str) -> Vec<PathBuf> {
    let parts: Vec<&str> = pattern.split(['/', '\\']).filter(|p| !p.is_empty() && *p != ".").collect();
    let mut found = Vec::new();
    walk(root, &parts, &mut found);
    found
}

fn walk(dir: &Path, parts: &[&str], found: &mut Vec<PathBuf>) {
    let Some((first, rest)) = parts.split_first() else {
        found.push(dir.to_path_buf());
        return;
    };
    if *first == ".." {
        return walk(&dir.join(".."), rest, found);
    }
    if !first.contains(['*', '?']) {
        let next = dir.join(first);
        if next.is_dir() {
            walk(&next, rest, found);
        }
        return;
    }
    let Ok(entries) = std::fs::read_dir(dir) else { return };
    let mut subdirs: Vec<PathBuf> = entries.flatten().map(|e| e.path()).filter(|p| p.is_dir()).collect();
    subdirs.sort();
    if *first == "**" {
        walk(dir, rest, found);
        for sub in &subdirs {
            walk(sub, parts, found);
        }
        return;
    }
    for sub in subdirs {
        let name = sub.file_name().and_then(|n| n.to_str()).unwrap_or("");
        if wildcard(first, name) {
            walk(&sub, rest, found);
        }
    }
}

fn wildcard(pattern: &str, name: &str) -> bool {
    let p: Vec<char> = pattern.chars().collect();
    let n: Vec<char> = name.chars().collect();
    // matches[j]: whether the pattern so far matches the first j characters
    let mut matches = vec![false; n.len() + 1];
    matches[0] = true;
    for &pc in &p {
        let mut next = vec![false; n.len() + 1];
        for j in 0..=n.len() {
            next[j] = match pc {
                '*' => matches[j] || (j > 0 && next[j - 1]),
                '?' => j > 0 && matches[j - 1],
                c => j > 0 && matches[j - 1] && n[j - 1] == c,
            };
        }
        matches = next;
    }
    matches[n.len()]
}

/// `dir` with `.` and `..` components folded, without touching the disk.
pub fn normalize(path: &Path) -> PathBuf {
    let mut out = PathBuf::new();
    for c in path.components() {
        match c {
            std::path::Component::CurDir => {}
            std::path::Component::ParentDir => {
                out.pop();
            }
            c => out.push(c),
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::wildcard;

    #[test]
    fn wildcards() {
        assert!(wildcard("*", "abc"));
        assert!(wildcard("a?c", "abc"));
        assert!(wildcard("crate-*", "crate-x"));
        assert!(!wildcard("crate-*", "other"));
    }
}
