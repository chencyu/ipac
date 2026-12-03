//! The project as the tracer sees it: crates, their module trees, the items
//! each module names, and the impls that attach items to types.

use crate::cargo::{self, Edition};
use crate::local::Frame;
use crate::out::Step;
use crate::source::{Pos, Region, SourceFile};
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use syn::spanned::Spanned;
use syn::visit::Visit;

pub type CrateId = usize;
pub type ModId = usize;
pub type DefId = usize;
pub type ImplId = usize;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Ns {
    Type,
    Value,
    Macro,
}

pub enum DepTarget {
    Local(CrateId),
    External,
}

pub struct Crate {
    pub name: String,
    pub edition: Edition,
    pub root: ModId,
    pub lib: bool,
    pub deps: Vec<(String, DepTarget)>,
    package: String,
    package_deps: Vec<cargo::Dep>,
}

pub enum ModState {
    Parsed,
    Unparsed,
    Missing { why: String, next: String },
}

pub struct Module {
    pub krate: CrateId,
    pub parent: Option<ModId>,
    pub qual: String,
    pub file: &'static SourceFile,
    /// The `mod` item declaring it, in the parent's file; none for a crate root.
    pub decl: Option<(&'static SourceFile, usize)>,
    /// The stretch of `file` it covers: an inline `mod` or a block holding
    /// items; `None` for the whole file.
    pub region: Option<Region>,
    /// A block inside a function body: its items see the enclosing module's.
    pub block: bool,
    pub names: HashMap<String, Vec<Entry>>,
    pub globs: Vec<UsePath>,
    /// Item-position macro calls, which may define items the tracer cannot see.
    pub macro_calls: Vec<(usize, String)>,
    pub state: ModState,
    child_dir: PathBuf,
}

#[derive(Clone)]
pub struct UsePath {
    pub module: ModId,
    pub global: bool,
    pub segs: Vec<String>,
    pub line: usize,
    pub public: bool,
}

#[derive(Clone)]
pub enum What {
    Def(DefId),
    Use(UsePath),
    /// `extern crate name as alias;`
    Crate(String),
}

#[derive(Clone)]
pub struct Entry {
    pub what: What,
    pub line: usize,
    pub cfg: String,
}

#[derive(Clone, Copy)]
pub enum Node {
    Mod(ModId),
    Fn(&'static syn::Signature),
    Struct(&'static syn::ItemStruct),
    Enum(&'static syn::ItemEnum),
    Union(&'static syn::ItemUnion),
    Variant(&'static syn::Variant),
    Field(&'static syn::Type),
    Trait(&'static syn::ItemTrait),
    Alias(&'static syn::Type),
    Const(&'static syn::Type),
    Static(&'static syn::Type),
    AssocType(Option<&'static syn::Type>),
    MacroRules,
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Parent {
    Impl(ImplId),
    Def(DefId),
}

pub struct Def {
    pub node: Node,
    pub name: String,
    pub qual: String,
    pub module: ModId,
    pub file: &'static SourceFile,
    pub line: usize,
    pub cfg: String,
    pub parent: Option<Parent>,
    pub attrs: &'static [syn::Attribute],
    /// A trait method with a default body, or any function with a body.
    pub has_body: bool,
    pub unsafety: bool,
}

/// What an impl's self type is, as far as finding its methods needs.
#[derive(Clone, Debug, PartialEq, Eq, Hash)]
pub enum Key {
    Def(DefId),
    Prim(String),
    Ext(String),
    /// `impl<T: Bound> Trait for T`: applies to every type meeting the bounds.
    Blanket,
    Other,
}

#[derive(Clone)]
pub enum TraitRef {
    Project(DefId),
    External(String),
}

pub struct Impl {
    pub module: ModId,
    pub item: &'static syn::ItemImpl,
    pub file: &'static SourceFile,
    pub line: usize,
    pub cfg: String,
    pub key: Key,
    pub trait_: Option<TraitRef>,
    pub items: HashMap<String, DefId>,
}

pub struct World {
    pub root: PathBuf,
    pub crates: Vec<Crate>,
    pub mods: Vec<Module>,
    pub defs: Vec<Def>,
    pub impls: Vec<Impl>,
    /// Variants of an enum, fields of a struct or variant, items of a trait.
    pub children: HashMap<DefId, Vec<DefId>>,
    pub impls_of: HashMap<Key, Vec<ImplId>>,
    pub impls_of_trait: HashMap<DefId, Vec<ImplId>>,
    files: HashMap<PathBuf, &'static SourceFile>,
    pub traced: &'static SourceFile,
    pub traced_crate: CrateId,
    pub frame: Frame,
    pub notes: Vec<String>,
}

impl World {
    pub fn build(root: &Path, traced: &'static SourceFile) -> World {
        let mut w = World {
            root: root.to_path_buf(),
            crates: Vec::new(),
            mods: Vec::new(),
            defs: Vec::new(),
            impls: Vec::new(),
            children: HashMap::new(),
            impls_of: HashMap::new(),
            impls_of_trait: HashMap::new(),
            files: HashMap::new(),
            traced,
            traced_crate: 0,
            frame: Frame::default(),
            notes: Vec::new(),
        };
        w.files.insert(traced.path.clone(), traced);
        let mut notes = Vec::new();
        let packages = cargo::discover(root, &traced.path, &mut notes);
        w.notes.extend(notes);
        for package in &packages {
            for target in &package.targets {
                w.add_crate(&target.name, package.edition, target.lib, &target.root, &package.name, &package.deps);
            }
        }
        w.link_deps();
        w.pick_traced_crate(&packages);
        w.link_impls();
        w.frame = Frame::build(&w);
        w
    }

    fn add_crate(&mut self, name: &str, edition: Edition, lib: bool, root: &Path, package: &str, deps: &[cargo::Dep]) {
        let Some(file) = self.load(root) else { return };
        let id = self.crates.len();
        self.crates.push(Crate {
            name: name.to_owned(),
            edition,
            root: 0,
            lib,
            deps: Vec::new(),
            package: package.to_owned(),
            package_deps: deps.to_vec(),
        });
        let dir = root.parent().map(Path::to_path_buf).unwrap_or_default();
        let m = self.new_module(id, None, name.to_owned(), file, None, None, false, dir);
        self.crates[id].root = m;
        self.fill_file_module(m);
    }

    /// Each crate sees its package's declared dependencies, and a non-lib
    /// target also sees its own package's lib.
    fn link_deps(&mut self) {
        let libs: Vec<(String, CrateId)> =
            self.crates.iter().enumerate().filter(|(_, c)| c.lib).map(|(i, c)| (c.package.clone(), i)).collect();
        for c in &mut self.crates {
            let mut deps: Vec<(String, DepTarget)> = c
                .package_deps
                .iter()
                .map(|d| {
                    let local = libs.iter().find(|(p, _)| *p == d.package).map(|(_, i)| DepTarget::Local(*i));
                    (d.name.clone(), local.unwrap_or(DepTarget::External))
                })
                .collect();
            if !c.lib {
                if let Some((_, i)) = libs.iter().find(|(p, _)| *p == c.package) {
                    deps.push((self_lib_name(&self.mods, *i, &c.package), DepTarget::Local(*i)));
                }
            }
            c.deps = deps;
        }
    }

    fn pick_traced_crate(&mut self, packages: &[cargo::Package]) {
        let holders: Vec<CrateId> = self
            .mods
            .iter()
            .filter(|m| std::ptr::eq(m.file, self.traced) && m.region.is_none() && !matches!(m.state, ModState::Missing { .. }))
            .map(|m| m.krate)
            .collect();
        let rel = self.traced.rel.clone();
        if let Some(&first) = holders.iter().find(|&&c| self.crates[c].lib).or_else(|| holders.first()) {
            self.traced_crate = first;
            if holders.len() > 1 {
                let names: Vec<&str> = holders.iter().map(|&c| self.crates[c].name.as_str()).collect();
                self.notes.push(format!(
                    "{rel} belongs to the module trees of crates {}; traced as part of `{}`",
                    names.join(", "),
                    self.crates[first].name
                ));
            }
            return;
        }
        let stem = self.traced.path.file_stem().and_then(|s| s.to_str()).unwrap_or("file").replace('-', "_");
        let package = packages.iter().filter(|p| self.traced.path.starts_with(&p.dir)).max_by_key(|p| p.dir.as_os_str().len());
        let edition = package.map_or(Edition::E2021, |p| p.edition);
        self.notes.push(format!(
            "{rel} is not reached from the module tree of any crate target under the root (no `mod` declaration leads \
             to it); traced as the root of a crate `{stem}`, edition {}",
            edition.year()
        ));
        let deps = package.map(|p| p.deps.clone()).unwrap_or_default();
        let name = package.map(|p| p.name.clone()).unwrap_or_default();
        self.add_crate(&stem, edition, false, &self.traced.path.clone(), &name, &deps);
        self.traced_crate = self.crates.len() - 1;
        self.link_deps();
    }

    fn load(&mut self, path: &Path) -> Option<&'static SourceFile> {
        let path = cargo::normalize(path);
        if let Some(f) = self.files.get(&path) {
            return Some(f);
        }
        let rel = self.rel(&path);
        let file = SourceFile::load(&path, rel).ok()?;
        self.files.insert(path, file);
        Some(file)
    }

    pub fn rel(&self, path: &Path) -> String {
        rel_path(&self.root, path)
    }

    #[allow(clippy::too_many_arguments)]
    fn new_module(
        &mut self,
        krate: CrateId,
        parent: Option<ModId>,
        qual: String,
        file: &'static SourceFile,
        decl: Option<(&'static SourceFile, usize)>,
        region: Option<Region>,
        block: bool,
        child_dir: PathBuf,
    ) -> ModId {
        self.mods.push(Module {
            krate,
            parent,
            qual,
            file,
            decl,
            region,
            block,
            names: HashMap::new(),
            globs: Vec::new(),
            macro_calls: Vec::new(),
            state: ModState::Parsed,
            child_dir,
        });
        self.mods.len() - 1
    }

    fn fill_file_module(&mut self, m: ModId) {
        match &self.mods[m].file.ast {
            Ok(ast) => self.collect(m, ast.items.iter()),
            Err(_) => self.mods[m].state = ModState::Unparsed,
        }
    }

    fn collect(&mut self, m: ModId, items: impl Iterator<Item = &'static syn::Item>) {
        for item in items {
            self.collect_item(m, item);
        }
    }

    fn collect_item(&mut self, m: ModId, item: &'static syn::Item) {
        use syn::Item;
        let line = item.span().start().line;
        let qual = |w: &World, name: &str| format!("{}::{name}", w.mods[m].qual);
        match item {
            Item::Const(c) => {
                let q = qual(self, &c.ident.to_string());
                self.add_def(m, Node::Const(&c.ty), &c.ident, q, &c.attrs, None, false);
            }
            Item::Static(s) => {
                let q = qual(self, &s.ident.to_string());
                self.add_def(m, Node::Static(&s.ty), &s.ident, q, &s.attrs, None, false);
            }
            Item::Fn(f) => {
                let q = qual(self, &f.sig.ident.to_string());
                let d = self.add_def(m, Node::Fn(&f.sig), &f.sig.ident, q.clone(), &f.attrs, None, true);
                self.defs[d].unsafety = f.sig.unsafety.is_some();
                self.collect_blocks(m, &q, |v| v.visit_block(&f.block));
            }
            Item::Struct(s) => {
                let q = qual(self, &s.ident.to_string());
                let d = self.add_def(m, Node::Struct(s), &s.ident, q.clone(), &s.attrs, None, false);
                self.add_fields(m, d, &q, &s.fields);
            }
            Item::Union(u) => {
                let q = qual(self, &u.ident.to_string());
                let d = self.add_def(m, Node::Union(u), &u.ident, q.clone(), &u.attrs, None, false);
                for f in &u.fields.named {
                    self.add_field(m, d, &q, f, f.ident.as_ref().map(|i| i.to_string()).unwrap_or_default());
                }
            }
            Item::Enum(e) => {
                let q = qual(self, &e.ident.to_string());
                let d = self.add_def(m, Node::Enum(e), &e.ident, q.clone(), &e.attrs, None, false);
                for v in &e.variants {
                    let vq = format!("{q}::{}", v.ident);
                    let vd = self.add_child(m, d, Node::Variant(v), &v.ident, vq.clone(), &v.attrs);
                    self.add_fields(m, vd, &vq, &v.fields);
                }
            }
            Item::Trait(t) => {
                let q = qual(self, &t.ident.to_string());
                let d = self.add_def(m, Node::Trait(t), &t.ident, q.clone(), &t.attrs, None, false);
                self.defs[d].unsafety = t.unsafety.is_some();
                for ti in &t.items {
                    match ti {
                        syn::TraitItem::Fn(f) => {
                            let fq = format!("{q}::{}", f.sig.ident);
                            let fd = self.add_child(m, d, Node::Fn(&f.sig), &f.sig.ident, fq.clone(), &f.attrs);
                            self.defs[fd].has_body = f.default.is_some();
                            self.defs[fd].unsafety = f.sig.unsafety.is_some();
                            if let Some(b) = &f.default {
                                self.collect_blocks(m, &fq, |v| v.visit_block(b));
                            }
                        }
                        syn::TraitItem::Const(c) => {
                            let cq = format!("{q}::{}", c.ident);
                            self.add_child(m, d, Node::Const(&c.ty), &c.ident, cq, &c.attrs);
                        }
                        syn::TraitItem::Type(ty) => {
                            let tq = format!("{q}::{}", ty.ident);
                            let default = ty.default.as_ref().map(|(_, t)| t);
                            self.add_child(m, d, Node::AssocType(default), &ty.ident, tq, &ty.attrs);
                        }
                        _ => {}
                    }
                }
            }
            Item::Type(t) => {
                let q = qual(self, &t.ident.to_string());
                self.add_def(m, Node::Alias(&t.ty), &t.ident, q, &t.attrs, None, false);
            }
            Item::Mod(md) => self.collect_mod(m, md),
            Item::Use(u) => {
                let cfg = cfg_text(&u.attrs);
                let public = !matches!(u.vis, syn::Visibility::Inherited);
                let mut leaves = Vec::new();
                flatten_use(&u.tree, Vec::new(), &mut leaves);
                for leaf in leaves {
                    let path = UsePath { module: m, global: u.leading_colon.is_some(), segs: leaf.segs, line: leaf.line, public };
                    match leaf.name {
                        Some(name) => self.mods[m].names.entry(name).or_default().push(Entry {
                            what: What::Use(path),
                            line: leaf.line,
                            cfg: cfg.clone(),
                        }),
                        None if leaf.glob => self.mods[m].globs.push(path),
                        None => {}
                    }
                }
            }
            Item::ExternCrate(e) => {
                let line = e.ident.span().start().line;
                let name = e.rename.as_ref().map(|(_, i)| i.to_string()).unwrap_or_else(|| e.ident.to_string());
                let entry = Entry { what: What::Crate(e.ident.to_string()), line, cfg: cfg_text(&e.attrs) };
                self.mods[m].names.entry(name).or_default().push(entry);
            }
            Item::Impl(i) => self.collect_impl(m, i),
            Item::Macro(mac) => {
                let name = path_text(&mac.mac.path);
                match (&mac.ident, name.as_str()) {
                    (Some(ident), "macro_rules") => {
                        let q = qual(self, &ident.to_string());
                        self.add_def(m, Node::MacroRules, ident, q.clone(), &mac.attrs, None, false);
                        let exported = mac.attrs.iter().any(|a| a.path().is_ident("macro_export"));
                        let root = self.crates[self.mods[m].krate].root;
                        if exported && root != m {
                            let d = self.defs.len() - 1;
                            self.mods[root].names.entry(ident.to_string()).or_default().push(Entry {
                                what: What::Def(d),
                                line,
                                cfg: cfg_text(&mac.attrs),
                            });
                        }
                    }
                    _ => {
                        let line = mac.mac.path.span().start().line;
                        self.mods[m].macro_calls.push((line, name));
                    }
                }
            }
            Item::ForeignMod(fm) => {
                for fi in &fm.items {
                    match fi {
                        syn::ForeignItem::Fn(f) => {
                            let q = qual(self, &f.sig.ident.to_string());
                            let d = self.add_def(m, Node::Fn(&f.sig), &f.sig.ident, q, &f.attrs, None, false);
                            self.defs[d].unsafety = true;
                        }
                        syn::ForeignItem::Static(s) => {
                            let q = qual(self, &s.ident.to_string());
                            self.add_def(m, Node::Static(&s.ty), &s.ident, q, &s.attrs, None, false);
                        }
                        _ => {}
                    }
                }
            }
            _ => {}
        }
    }

    fn collect_mod(&mut self, m: ModId, md: &'static syn::ItemMod) {
        let name = md.ident.to_string();
        let line = md.ident.span().start().line;
        let parent_file = self.mods[m].file;
        let krate = self.mods[m].krate;
        let qual = format!("{}::{name}", self.mods[m].qual);
        let decl = Some((parent_file, line));
        let child = if let Some((_, items)) = &md.content {
            let dir = self.mods[m].child_dir.join(&name);
            let c = self.new_module(krate, Some(m), qual.clone(), parent_file, decl, Some(Region::of(md.span())), false, dir);
            self.collect(c, items.iter());
            c
        } else {
            let (path, child_dir) = self.mod_file(m, md, &name);
            let file = path.as_ref().ok().filter(|p| p.starts_with(&self.root)).and_then(|p| self.load(p));
            match file {
                Some(f) => {
                    let c = self.new_module(krate, Some(m), qual.clone(), f, decl, None, false, child_dir);
                    self.fill_file_module(c);
                    c
                }
                None => {
                    let c = self.new_module(krate, Some(m), qual.clone(), parent_file, decl, None, false, child_dir);
                    let (why, next) = match path {
                        Ok(p) if !p.starts_with(&self.root) => (
                            format!("`mod {name}` points at {}, outside the project root", p.display()),
                            format!("rerun with --project-root set to a directory holding {}", p.display()),
                        ),
                        Ok(p) => (format!("`mod {name}` points at {}, which could not be read", self.rel(&p)), String::new()),
                        Err(tried) => (format!("neither {tried} exists for `mod {name}`"), "look for a `#[path]` attribute or a build script generating the module".to_owned()),
                    };
                    self.mods[c].state = ModState::Missing { why, next };
                    c
                }
            }
        };
        let ident = &md.ident;
        self.add_def(m, Node::Mod(child), ident, qual, &md.attrs, None, false);
    }

    /// The file `mod name;` loads, and the directory its own `mod` items
    /// look in; the error lists the paths tried.
    fn mod_file(&self, m: ModId, md: &syn::ItemMod, name: &str) -> (Result<PathBuf, String>, PathBuf) {
        let module = &self.mods[m];
        if let Some(p) = path_attr(&md.attrs) {
            let base = match module.region {
                Some(_) => module.child_dir.clone(),
                None => module.file.path.parent().map(Path::to_path_buf).unwrap_or_default(),
            };
            let path = cargo::normalize(&base.join(p));
            let dir = path.parent().map(Path::to_path_buf).unwrap_or_default();
            return (Ok(path), dir);
        }
        let flat = module.child_dir.join(format!("{name}.rs"));
        let nested = module.child_dir.join(name).join("mod.rs");
        if flat.is_file() {
            (Ok(flat), module.child_dir.join(name))
        } else if nested.is_file() {
            (Ok(nested), module.child_dir.join(name))
        } else {
            let tried = format!("{} nor {}", self.rel(&flat), self.rel(&nested));
            (Err(tried), module.child_dir.join(name))
        }
    }

    fn collect_impl(&mut self, m: ModId, i: &'static syn::ItemImpl) {
        let line = i.impl_token.span.start().line;
        let id = self.impls.len();
        self.impls.push(Impl {
            module: m,
            item: i,
            file: self.mods[m].file,
            line,
            cfg: cfg_text(&i.attrs),
            key: Key::Other,
            trait_: None,
            items: HashMap::new(),
        });
        let prefix = format!("{}::{}", self.mods[m].qual, impl_name(i));
        for ii in &i.items {
            let (node, ident, attrs, body): (Node, &syn::Ident, &'static [syn::Attribute], Option<&'static syn::Block>) = match ii {
                syn::ImplItem::Fn(f) => (Node::Fn(&f.sig), &f.sig.ident, &f.attrs, Some(&f.block)),
                syn::ImplItem::Const(c) => (Node::Const(&c.ty), &c.ident, &c.attrs, None),
                syn::ImplItem::Type(t) => (Node::AssocType(Some(&t.ty)), &t.ident, &t.attrs, None),
                _ => continue,
            };
            let q = format!("{prefix}::{ident}");
            let d = self.add_def(m, node, ident, q.clone(), attrs, Some(Parent::Impl(id)), body.is_some());
            if let Node::Fn(sig) = node {
                self.defs[d].unsafety = sig.unsafety.is_some();
            }
            self.impls[id].items.insert(ident.to_string(), d);
            if let Some(b) = body {
                self.collect_blocks(m, &q, |v| v.visit_block(b));
            }
        }
    }

    fn add_fields(&mut self, m: ModId, owner: DefId, qual: &str, fields: &'static syn::Fields) {
        for (k, f) in fields.iter().enumerate() {
            let name = f.ident.as_ref().map(|i| i.to_string()).unwrap_or_else(|| k.to_string());
            self.add_field(m, owner, qual, f, name);
        }
    }

    fn add_field(&mut self, m: ModId, owner: DefId, qual: &str, f: &'static syn::Field, name: String) {
        let line = f.span().start().line;
        let d = self.push_def(m, Node::Field(&f.ty), name.clone(), format!("{qual}::{name}"), line, &f.attrs, Some(Parent::Def(owner)));
        self.children.entry(owner).or_default().push(d);
    }

    /// An item of a trait or a variant of an enum: reached through its parent.
    fn add_child(&mut self, m: ModId, owner: DefId, node: Node, ident: &syn::Ident, qual: String, attrs: &'static [syn::Attribute]) -> DefId {
        let line = ident.span().start().line;
        let d = self.push_def(m, node, ident.to_string(), qual, line, attrs, Some(Parent::Def(owner)));
        self.children.entry(owner).or_default().push(d);
        d
    }

    /// An item named in module `m` (or attached to an impl, when `parent` says so).
    #[allow(clippy::too_many_arguments)]
    fn add_def(
        &mut self,
        m: ModId,
        node: Node,
        ident: &syn::Ident,
        qual: String,
        attrs: &'static [syn::Attribute],
        parent: Option<Parent>,
        has_body: bool,
    ) -> DefId {
        let line = ident.span().start().line;
        let d = self.push_def(m, node, ident.to_string(), qual, line, attrs, parent);
        self.defs[d].has_body = has_body;
        if parent.is_none() {
            let cfg = self.defs[d].cfg.clone();
            self.mods[m].names.entry(ident.to_string()).or_default().push(Entry { what: What::Def(d), line, cfg });
        }
        d
    }

    #[allow(clippy::too_many_arguments)]
    fn push_def(
        &mut self,
        m: ModId,
        node: Node,
        name: String,
        qual: String,
        line: usize,
        attrs: &'static [syn::Attribute],
        parent: Option<Parent>,
    ) -> DefId {
        self.defs.push(Def {
            node,
            name,
            qual,
            module: m,
            file: self.mods[m].file,
            line,
            cfg: cfg_text(attrs),
            parent,
            attrs,
            has_body: false,
            unsafety: false,
        });
        self.defs.len() - 1
    }

    /// Gives each block in a function body that declares items its own module.
    fn collect_blocks(&mut self, m: ModId, qual: &str, walk: impl FnOnce(&mut BlockItems)) {
        let mut v = BlockItems { world: self, stack: vec![m], qual: qual.to_owned() };
        walk(&mut v);
    }

    /// Resolves each impl's self type and trait, then indexes impls by both.
    fn link_impls(&mut self) {
        for i in 0..self.impls.len() {
            let (key, trait_) = self.impl_target(i);
            self.impls[i].key = key.clone();
            self.impls_of.entry(key).or_default().push(i);
            if let Some(TraitRef::Project(t)) = &trait_ {
                self.impls_of_trait.entry(*t).or_default().push(i);
            }
            self.impls[i].trait_ = trait_;
        }
    }

    pub fn def_step(&self, d: DefId, note: &str) -> Step {
        let def = &self.defs[d];
        let mut note = note.to_owned();
        if !def.cfg.is_empty() {
            note = join_notes(&note, &format!("only under {}", def.cfg));
        }
        Step { path: def.file.rel.clone(), line: def.line, code: def.file.code(def.line), note }
    }

    pub fn step(&self, file: &SourceFile, line: usize, note: impl Into<String>) -> Step {
        Step { path: file.rel.clone(), line, code: file.code(line), note: note.into() }
    }

    /// The step a module is reached by: its `mod` declaration, or the first
    /// non-blank line of a crate root.
    pub fn mod_step(&self, m: ModId) -> Step {
        let module = &self.mods[m];
        match module.decl {
            Some((file, line)) => self.step(file, line, ""),
            None => self.step(module.file, module.file.first_line(), format!("crate root of `{}`", self.crates[module.krate].name)),
        }
    }

    pub fn impl_step(&self, i: ImplId, note: impl Into<String>) -> Step {
        let im = &self.impls[i];
        let mut note = note.into();
        if !im.cfg.is_empty() {
            note = join_notes(&note, &format!("only under {}", im.cfg));
        }
        self.step(im.file, im.line, note)
    }

    /// The innermost module of the traced crate whose region holds `pos` in `file`.
    pub fn module_at(&self, file: &SourceFile, pos: Pos) -> ModId {
        let mut best: Option<(ModId, Option<Region>)> = None;
        for (id, m) in self.mods.iter().enumerate() {
            if !std::ptr::eq(m.file, file) || m.krate != self.traced_crate {
                continue;
            }
            let inside = m.region.map_or(true, |r| r.holds(pos));
            if !inside || matches!(m.state, ModState::Missing { .. }) {
                continue;
            }
            let better = match (best, m.region) {
                (None, _) => true,
                (Some((_, None)), Some(_)) => true,
                (Some((_, Some(b))), Some(r)) => b.encloses(r),
                _ => false,
            };
            if better {
                best = Some((id, m.region));
            }
        }
        best.map_or(self.crates[self.traced_crate].root, |(id, _)| id)
    }

    /// The nearest module that is not a block: what `self::` names.
    pub fn named_module(&self, mut m: ModId) -> ModId {
        while self.mods[m].block {
            m = self.mods[m].parent.unwrap_or(m);
        }
        m
    }

    pub fn edition(&self, m: ModId) -> Edition {
        self.crates[self.mods[m].krate].edition
    }

}

fn self_lib_name(mods: &[Module], lib: CrateId, package: &str) -> String {
    mods.iter().find(|m| m.krate == lib && m.parent.is_none()).map(|m| m.qual.clone()).unwrap_or_else(|| package.replace('-', "_"))
}

/// `path` relative to `root` with `/` separators, as the contract's paths are.
pub fn rel_path(root: &Path, path: &Path) -> String {
    let shown = path.strip_prefix(root).unwrap_or(path);
    shown.components().map(|c| c.as_os_str().to_string_lossy()).collect::<Vec<_>>().join("/")
}

pub fn join_notes(a: &str, b: &str) -> String {
    match (a.is_empty(), b.is_empty()) {
        (true, _) => b.to_owned(),
        (_, true) => a.to_owned(),
        _ => format!("{a}; {b}"),
    }
}


/// The `cfg(...)` attributes gating an item, as written.
pub fn cfg_text(attrs: &[syn::Attribute]) -> String {
    attrs
        .iter()
        .filter(|a| a.path().is_ident("cfg"))
        .map(|a| match &a.meta {
            syn::Meta::List(l) => format!("cfg({})", tokens_text(&l.tokens)),
            _ => "cfg".to_owned(),
        })
        .collect::<Vec<_>>()
        .join(", ")
}

pub fn tokens_text(tokens: &proc_macro2::TokenStream) -> String {
    let text = tokens.to_string();
    text.replace(" (", "(").replace("( ", "(").replace(" )", ")").replace(" ,", ",")
}

fn path_attr(attrs: &[syn::Attribute]) -> Option<String> {
    attrs.iter().find(|a| a.path().is_ident("path")).and_then(|a| match &a.meta {
        syn::Meta::NameValue(nv) => match &nv.value {
            syn::Expr::Lit(syn::ExprLit { lit: syn::Lit::Str(s), .. }) => Some(s.value()),
            _ => None,
        },
        _ => None,
    })
}

pub fn path_text(path: &syn::Path) -> String {
    let segs: Vec<String> = path.segments.iter().map(|s| s.ident.to_string()).collect();
    let lead = if path.leading_colon.is_some() { "::" } else { "" };
    format!("{lead}{}", segs.join("::"))
}

/// How an impl's methods are named: `Type` for an inherent impl,
/// `<Type as Trait>` for a trait impl.
pub fn impl_name(i: &syn::ItemImpl) -> String {
    let ty = type_name(&i.self_ty);
    match &i.trait_ {
        Some((_, path, _)) => format!("<{ty} as {}>", path.segments.last().map(|s| s.ident.to_string()).unwrap_or_default()),
        None => ty,
    }
}

/// A type's name without its generic arguments, for qualified names.
pub fn type_name(ty: &syn::Type) -> String {
    match ty {
        syn::Type::Path(p) => p.path.segments.last().map(|s| s.ident.to_string()).unwrap_or_default(),
        syn::Type::Reference(r) => type_name(&r.elem),
        syn::Type::Paren(p) => type_name(&p.elem),
        other => {
            use quote::ToTokens;
            other.to_token_stream().to_string()
        }
    }
}

pub struct UseLeaf {
    pub name: Option<String>,
    pub segs: Vec<String>,
    pub line: usize,
    pub glob: bool,
}

pub fn flatten_use(tree: &syn::UseTree, prefix: Vec<String>, out: &mut Vec<UseLeaf>) {
    match tree {
        syn::UseTree::Path(p) => {
            let mut next = prefix;
            next.push(p.ident.to_string());
            flatten_use(&p.tree, next, out);
        }
        syn::UseTree::Name(n) => out.push(use_leaf(prefix, &n.ident, None)),
        syn::UseTree::Rename(r) => out.push(use_leaf(prefix, &r.ident, Some(&r.rename))),
        syn::UseTree::Glob(g) => out.push(UseLeaf { name: None, segs: prefix, line: g.star_token.span.start().line, glob: true }),
        syn::UseTree::Group(g) => {
            for t in &g.items {
                flatten_use(t, prefix.clone(), out);
            }
        }
    }
}

/// `use a::b` binds `b`; `use a::{self}` binds `a`; `use a as _` binds nothing.
fn use_leaf(mut segs: Vec<String>, ident: &syn::Ident, rename: Option<&syn::Ident>) -> UseLeaf {
    let line = ident.span().start().line;
    let own = ident.to_string();
    if own != "self" {
        segs.push(own);
    }
    let name = match rename {
        Some(r) if r == "_" => None,
        Some(r) => Some(r.to_string()),
        None => segs.last().cloned(),
    };
    UseLeaf { name, segs, line, glob: false }
}

/// Walks a function body and turns each block declaring items into a module.
pub struct BlockItems<'w> {
    world: &'w mut World,
    stack: Vec<ModId>,
    qual: String,
}

impl Visit<'static> for BlockItems<'_> {
    fn visit_block(&mut self, b: &'static syn::Block) {
        let items: Vec<&'static syn::Item> = b
            .stmts
            .iter()
            .filter_map(|s| match s {
                syn::Stmt::Item(i) => Some(i),
                _ => None,
            })
            .collect();
        let pushed = !items.is_empty();
        if pushed {
            let parent = *self.stack.last().unwrap_or(&0);
            let w = &mut *self.world;
            let (krate, file, dir) = (w.mods[parent].krate, w.mods[parent].file, w.mods[parent].child_dir.clone());
            let m = w.new_module(krate, Some(parent), self.qual.clone(), file, None, Some(Region::of(b.span())), true, dir);
            w.collect(m, items.into_iter());
            self.stack.push(m);
        }
        for s in &b.stmts {
            if !matches!(s, syn::Stmt::Item(_)) {
                self.visit_stmt(s);
            }
        }
        if pushed {
            self.stack.pop();
        }
    }
}
