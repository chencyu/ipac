//! Name and path resolution: from a name at a position to what it denotes,
//! through local bindings, `use` declarations, re-exports and modules, with
//! the steps taken on the way.

use crate::cargo::Edition;
use crate::local::SelfOf;
use crate::out::{Candidate, Cause, End, Step};
use crate::source::Pos;
use crate::tables::{self, PreludeItem};
use crate::types::Ty;
use crate::world::{join_notes, DepTarget, Entry, Key, ModId, ModState, Node, Ns, TraitRef, UsePath, What, World};
use crate::world::{DefId, ImplId};

/// What a path denotes once resolution ends.
#[derive(Clone)]
pub enum To {
    Def(DefId),
    Mod(ModId),
    Local(usize),
    Generic(usize),
    SelfTy(SelfOf),
    Prim(String),
    Prelude(&'static PreludeItem, Edition),
    /// Provided by the language with no item behind it, such as a std macro.
    Builtin(String),
    /// A path outside the project, and what it is when known.
    External(String, String),
    Stop(Stop),
}

#[derive(Clone)]
pub struct Stop {
    pub cause: Cause,
    pub name: String,
    pub why: String,
    pub next: String,
}

/// One way a path can resolve: the steps taken and where they ended.
#[derive(Clone)]
pub struct Lead {
    pub steps: Vec<Step>,
    pub to: To,
    pub shadowed: String,
}

impl Lead {
    pub fn new(steps: Vec<Step>, to: To) -> Lead {
        Lead { steps, to, shadowed: String::new() }
    }

    pub fn stop(cause: Cause, name: impl Into<String>, why: impl Into<String>, next: impl Into<String>) -> Lead {
        Lead::new(Vec::new(), To::Stop(Stop { cause, name: name.into(), why: why.into(), next: next.into() }))
    }

    pub fn external(path: impl Into<String>, why: impl Into<String>) -> Lead {
        Lead::new(Vec::new(), To::External(path.into(), why.into()))
    }

    pub fn after(mut self, prefix: &[Step]) -> Lead {
        let mut steps = prefix.to_vec();
        steps.append(&mut self.steps);
        self.steps = steps;
        self
    }

    pub fn is_stop(&self) -> bool {
        matches!(self.to, To::Stop(_))
    }
}

/// The lead that applies, when exactly one is not shadowed.
pub fn applies(leads: &[Lead]) -> Option<&Lead> {
    let mut live = leads.iter().filter(|l| l.shadowed.is_empty());
    let first = live.next()?;
    live.next().is_none().then_some(first)
}

/// Where a name is looked up: a module, and for the traced file the
/// position, which brings local bindings, generics and `Self` into scope.
#[derive(Clone, Copy)]
pub struct Scope {
    pub module: ModId,
    pub at: Option<Pos>,
}

/// Use declarations entered on the current chain, to detect cycles.
pub type Seen = Vec<(ModId, usize, String)>;

const DEPTH: usize = 40;

const STD_CRATES: &[&str] = &["std", "core", "alloc", "proc_macro", "test"];

impl World {
    pub fn scope_at(&self, pos: Pos) -> Scope {
        Scope { module: self.module_at(self.traced, pos), at: Some(pos) }
    }

    pub fn resolve_path(&self, scope: Scope, path: &syn::Path, ns: Ns) -> Vec<Lead> {
        let segs: Vec<String> = path.segments.iter().map(|s| s.ident.to_string()).collect();
        self.resolve_segs(scope, path.leading_colon.is_some(), &segs, ns, false, &mut Vec::new())
    }

    /// Resolves a path; `in_use` applies the rules of a `use` path, which in
    /// Rust 2015 start at the crate root.
    pub fn resolve_segs(&self, scope: Scope, global: bool, segs: &[String], ns: Ns, in_use: bool, seen: &mut Seen) -> Vec<Lead> {
        let Some((first, rest)) = segs.split_first() else { return Vec::new() };
        let first_ns = if rest.is_empty() { ns } else { Ns::Type };
        let module = scope.module;
        let edition = self.edition(module);
        let crate_root = self.crates[self.mods[module].krate].root;
        let mut leads = if global {
            if edition == Edition::E2015 {
                self.lookup(Scope { module: crate_root, at: None }, first, first_ns, seen)
            } else {
                vec![self.extern_crate(module, first).unwrap_or_else(|| self.unresolved(scope, first, first_ns))]
            }
        } else {
            match first.as_str() {
                "crate" | "$crate" => vec![Lead::new(Vec::new(), To::Mod(crate_root))],
                "self" if in_use || !rest.is_empty() => vec![Lead::new(Vec::new(), To::Mod(self.named_module(module)))],
                "super" => vec![self.parent_of(self.named_module(module))],
                _ if in_use && edition == Edition::E2015 => self.lookup(Scope { module: crate_root, at: None }, first, first_ns, seen),
                _ => self.lookup(scope, first, first_ns, seen),
            }
        };
        for (k, seg) in rest.iter().enumerate() {
            let seg_ns = if k + 1 == rest.len() { ns } else { Ns::Type };
            leads = leads.into_iter().flat_map(|l| self.member(l, seg, seg_ns, seen)).collect();
        }
        leads
    }

    fn parent_of(&self, m: ModId) -> Lead {
        match self.mods[m].parent {
            Some(p) => Lead::new(Vec::new(), To::Mod(self.named_module(p))),
            None => Lead::stop(Cause::Missing, "super", format!("`super` in `{}`, a crate root, has no parent module", self.mods[m].qual), ""),
        }
    }

    /// A single name, as Rust looks it up at a position: locals, generics
    /// and `Self`; the items and imports of the module and its enclosing
    /// blocks; glob imports; crates; the prelude; primitive types.
    pub fn lookup(&self, scope: Scope, name: &str, ns: Ns, seen: &mut Seen) -> Vec<Lead> {
        if let Some(pos) = scope.at {
            if let Some(found) = self.frame_lookup(name, ns, pos) {
                return found;
            }
        }
        let mut ext_globs = Vec::new();
        let mut m = scope.module;
        loop {
            let (found, ext) = self.in_module(m, name, ns, seen);
            if !found.is_empty() {
                return found;
            }
            ext_globs.extend(ext);
            match self.mods[m].parent {
                Some(p) if self.mods[m].block => m = p,
                _ => break,
            }
        }
        if ns == Ns::Macro {
            let krate = self.mods[scope.module].krate;
            let defs: Vec<Lead> = (0..self.defs.len())
                .filter(|&d| {
                    let def = &self.defs[d];
                    matches!(def.node, Node::MacroRules) && def.name == name && self.mods[def.module].krate == krate
                })
                .map(|d| Lead::new(vec![self.def_step(d, "")], To::Def(d)))
                .collect();
            if !defs.is_empty() {
                return defs;
            }
            if tables::STD_MACROS.contains(&name) {
                return vec![Lead::new(Vec::new(), To::Builtin(format!("{name}! (standard library macro, in every crate's prelude; not expanded)")))];
            }
        }
        if ns != Ns::Macro {
            if let Some(l) = self.extern_crate(scope.module, name) {
                return vec![l];
            }
        }
        let edition = self.edition(scope.module);
        if ns != Ns::Macro {
            if let Some(item) = tables::prelude(name, edition, ns == Ns::Type) {
                return vec![Lead::new(Vec::new(), To::Prelude(item, edition))];
            }
        }
        if ns == Ns::Type && tables::PRIMITIVES.contains(&name) {
            return vec![Lead::new(Vec::new(), To::Prim(name.to_owned()))];
        }
        if !ext_globs.is_empty() {
            return ext_globs;
        }
        vec![self.unresolved(scope, name, ns)]
    }

    fn frame_lookup(&self, name: &str, ns: Ns, pos: Pos) -> Option<Vec<Lead>> {
        let f = &self.frame;
        match ns {
            Ns::Value => {
                let found = f.locals_at(name, pos);
                let (&first, rest) = found.split_first()?;
                let lead = |i: usize| {
                    let l = &f.locals[i];
                    Lead::new(vec![self.step(self.traced, l.line, l.note.clone())], To::Local(i))
                };
                let applied = &f.locals[first];
                let mut leads = vec![lead(first)];
                for &i in rest {
                    let mut l = lead(i);
                    l.shadowed = format!("shadowed by the binding of `{name}` at {}:L{}", self.traced.rel, applied.line);
                    leads.push(l);
                }
                Some(leads)
            }
            Ns::Type if name == "Self" => {
                let s = f.self_at(pos)?;
                Some(vec![self.self_lead(s.of)])
            }
            Ns::Type => {
                let g = f.generic_at(name, pos)?;
                let generic = &f.generics[g];
                let note = format!("generic parameter of {}", generic.owner);
                Some(vec![Lead::new(vec![self.step(self.traced, generic.line, note)], To::Generic(g))])
            }
            Ns::Macro => None,
        }
    }

    pub fn self_lead(&self, of: SelfOf) -> Lead {
        match of {
            SelfOf::Impl(i) => Lead::new(vec![self.impl_step(i, "`Self` is this impl's type")], To::SelfTy(of)),
            SelfOf::Trait(t) => Lead::new(vec![self.def_step(t, "`Self` is the implementing type")], To::SelfTy(of)),
        }
    }

    /// The module's own names, then what its glob imports bring; the second
    /// list holds globs of external modules, which may supply any name.
    fn in_module(&self, m: ModId, name: &str, ns: Ns, seen: &mut Seen) -> (Vec<Lead>, Vec<Lead>) {
        let mut found = Vec::new();
        if let Some(entries) = self.mods[m].names.get(name) {
            for e in entries {
                found.extend(self.entry_leads(m, name, e, ns, seen));
            }
        }
        let mut external = Vec::new();
        if found.is_empty() {
            for g in &self.mods[m].globs {
                let key = (g.module, g.line, format!("*{name}"));
                if seen.contains(&key) {
                    continue;
                }
                seen.push(key);
                let step = self.step(self.mods[m].file, g.line, "glob import");
                for target in self.resolve_use(g, Ns::Type, seen) {
                    match &target.to {
                        To::Mod(t) => {
                            let (inner, ext) = self.in_module(*t, name, ns, seen);
                            let prefix: Vec<Step> = std::iter::once(step.clone()).chain(target.steps.iter().cloned()).collect();
                            found.extend(inner.into_iter().map(|l| l.after(&prefix)));
                            external.extend(ext.into_iter().map(|l| l.after(&prefix)));
                        }
                        To::Def(d) => {
                            if let Some(v) = self.child(*d, name) {
                                found.push(Lead::new(vec![step.clone(), self.def_step(v, "")], To::Def(v)));
                            }
                        }
                        To::External(path, _) => {
                            let why = format!(
                                "assumed to come from the glob import of `{path}`: no project item, crate, prelude name or primitive is called `{name}`; external modules are not read"
                            );
                            external.push(Lead::new(vec![step.clone()], To::External(format!("{path}::{name}"), why)));
                        }
                        _ => {}
                    }
                }
                seen.pop();
            }
        }
        (found, external)
    }

    fn entry_leads(&self, m: ModId, name: &str, e: &Entry, ns: Ns, seen: &mut Seen) -> Vec<Lead> {
        let file = self.mods[m].file;
        let cfg_note = if e.cfg.is_empty() { String::new() } else { format!("only under {}", e.cfg) };
        match &e.what {
            What::Def(d) => {
                if !self.in_ns(*d, ns) {
                    return Vec::new();
                }
                match self.defs[*d].node {
                    Node::Mod(c) => {
                        let mut step = self.mod_step(c);
                        step.note = join_notes(&step.note, &cfg_note);
                        vec![Lead::new(vec![step], To::Mod(c))]
                    }
                    _ => vec![Lead::new(vec![self.def_step(*d, "")], To::Def(*d))],
                }
            }
            What::Use(u) => {
                let key = (m, u.line, name.to_owned());
                let note = join_notes(if u.public { "re-export" } else { "" }, &cfg_note);
                let step = self.step(file, u.line, note);
                if seen.contains(&key) {
                    let next = format!("rustc rejects an import cycle, so look for what else may supply `{name}` (a cfg or macro) or whether the code builds at all");
                    let why = format!("the `use` at {}:L{} leads back to itself", file.rel, u.line);
                    return vec![Lead::stop(Cause::Cycle, name, why, next).after(&[step])];
                }
                seen.push(key);
                let mut leads = self.resolve_use(u, ns, seen);
                if leads.iter().all(|l| matches!(&l.to, To::Stop(s) if s.cause == Cause::Missing || s.cause == Cause::Unbound)) {
                    let other = [Ns::Type, Ns::Value, Ns::Macro].into_iter().filter(|&o| o != ns);
                    let elsewhere = other.into_iter().any(|o| self.resolve_use(u, o, seen).iter().any(|l| !l.is_stop()));
                    if elsewhere {
                        leads.clear();
                    }
                }
                seen.pop();
                leads.into_iter().map(|l| l.after(std::slice::from_ref(&step))).collect()
            }
            What::Crate(c) => {
                let step = self.step(file, e.line, cfg_note);
                let to = if c == "self" {
                    Lead::new(Vec::new(), To::Mod(self.crates[self.mods[m].krate].root))
                } else {
                    self.extern_crate(m, c).unwrap_or_else(|| Lead::external(c.clone(), ""))
                };
                vec![to.after(&[step])]
            }
        }
    }

    fn resolve_use(&self, u: &UsePath, ns: Ns, seen: &mut Seen) -> Vec<Lead> {
        let scope = Scope { module: u.module, at: None };
        self.resolve_segs(scope, u.global, &u.segs, ns, true, seen)
    }

    fn in_ns(&self, d: DefId, ns: Ns) -> bool {
        match (self.defs[d].node, ns) {
            (Node::MacroRules, n) => n == Ns::Macro,
            (_, Ns::Macro) => false,
            (Node::Struct(s), Ns::Value) => !matches!(s.fields, syn::Fields::Named(_)),
            (Node::Variant(v), Ns::Value) => !matches!(v.fields, syn::Fields::Named(_)),
            (Node::Fn(_) | Node::Const(_) | Node::Static(_), n) => n == Ns::Value,
            (_, n) => n == Ns::Type,
        }
    }

    /// A crate named in the extern prelude: a dependency, a sibling crate of
    /// the project, or one of the standard crates.
    pub fn extern_crate(&self, m: ModId, name: &str) -> Option<Lead> {
        let c = &self.crates[self.mods[m].krate];
        if let Some((_, target)) = c.deps.iter().find(|(n, _)| n == name) {
            return Some(match target {
                DepTarget::Local(id) => Lead::new(Vec::new(), To::Mod(self.crates[*id].root)),
                DepTarget::External => Lead::external(name, ""),
            });
        }
        STD_CRATES.contains(&name).then(|| Lead::external(name, ""))
    }

    /// The next path segment, read inside what the path so far denotes.
    pub fn member(&self, lead: Lead, name: &str, ns: Ns, seen: &mut Seen) -> Vec<Lead> {
        if lead.steps.len() > DEPTH {
            let last = lead.steps.last().map(|s| format!("{}:L{}", s.path, s.line)).unwrap_or_default();
            let why = format!("the chain passed {DEPTH} steps");
            return vec![Lead::stop(Cause::Depth, name, why, format!("trace again at {last}")).after(&lead.steps)];
        }
        let Lead { steps, to, shadowed } = lead;
        let next: Vec<Lead> = match to {
            To::Mod(m) => match name {
                "super" => vec![self.parent_of(m)],
                "self" => vec![Lead::new(Vec::new(), To::Mod(m))],
                _ => {
                    let (found, ext) = self.in_module(m, name, ns, seen);
                    if !found.is_empty() {
                        found
                    } else if !ext.is_empty() {
                        ext
                    } else {
                        vec![self.module_stop(m, name)]
                    }
                }
            },
            To::Def(d) => self.def_member(d, name),
            To::Prim(p) => self.or_external(self.items_on(&Key::Prim(p.clone()), name, &p), format!("{p}::{name}"), "associated item of a primitive type; standard library, not traversed"),
            To::Prelude(item, _) => self.or_external(self.items_on(&Key::Ext(item.path.to_owned()), name, item.name), format!("{}::{name}", item.path), ""),
            To::External(p, _) => vec![Lead::external(format!("{p}::{name}"), "")],
            To::SelfTy(SelfOf::Impl(i)) => self.impl_member(i, name),
            To::SelfTy(SelfOf::Trait(t)) => self.def_member(t, name),
            To::Generic(g) => self.generic_member(g, name),
            To::Local(_) | To::Builtin(_) => {
                let why = "a value has no path members; `::` reads into modules and types only";
                vec![Lead::stop(Cause::Missing, name, why, "")]
            }
            To::Stop(s) => vec![Lead::new(Vec::new(), To::Stop(s))],
        };
        next.into_iter()
            .map(|l| {
                let mut l = l.after(&steps);
                if l.shadowed.is_empty() {
                    l.shadowed = shadowed.clone();
                }
                l
            })
            .collect()
    }

    fn or_external(&self, found: Vec<Lead>, path: String, why: &str) -> Vec<Lead> {
        if found.is_empty() {
            vec![Lead::external(path, why)]
        } else {
            found
        }
    }

    pub fn child(&self, d: DefId, name: &str) -> Option<DefId> {
        self.children.get(&d)?.iter().copied().find(|&c| self.defs[c].name == name)
    }

    fn def_member(&self, d: DefId, name: &str) -> Vec<Lead> {
        let def = &self.defs[d];
        match def.node {
            Node::Enum(_) => match self.child(d, name) {
                Some(v) => vec![Lead::new(vec![self.def_step(v, "")], To::Def(v))],
                None => self.type_member(d, name),
            },
            Node::Struct(_) | Node::Union(_) => self.type_member(d, name),
            Node::Trait(_) => match self.trait_item(d, name) {
                Some(leads) => leads,
                None => vec![self.no_member(d, name)],
            },
            Node::Alias(ty) | Node::AssocType(Some(ty)) => {
                let key = self.key_of_type(ty, Scope { module: def.module, at: None }, &[]);
                match key {
                    Key::Def(t) => self.def_member(t, name),
                    Key::Prim(p) | Key::Ext(p) => vec![Lead::external(format!("{p}::{name}"), "")],
                    _ => vec![self.no_member(d, name)],
                }
            }
            _ => vec![self.no_member(d, name)],
        }
    }

    fn no_member(&self, d: DefId, name: &str) -> Lead {
        let def = &self.defs[d];
        let why = format!("`{}` has no member `{name}` the tracer can see", def.qual);
        Lead::stop(Cause::Missing, name, why, format!("read {}:L{}", def.file.rel, def.line))
    }

    /// `Type::name` for a project type: impl items, derives, else a stop.
    fn type_member(&self, d: DefId, name: &str) -> Vec<Lead> {
        let def = &self.defs[d];
        let found = self.items_on(&Key::Def(d), name, &def.name);
        if !found.is_empty() {
            return found;
        }
        if let Some(l) = self.derived(d, name) {
            return vec![l];
        }
        vec![self.missing_on_type(d, name)]
    }

    fn impl_member(&self, i: ImplId, name: &str) -> Vec<Lead> {
        if let Some(&d) = self.impls[i].items.get(name) {
            return vec![Lead::new(vec![self.def_step(d, "")], To::Def(d))];
        }
        match self.impls[i].key.clone() {
            Key::Def(d) => self.def_member(d, name),
            Key::Prim(p) | Key::Ext(p) => vec![Lead::external(format!("{p}::{name}"), "")],
            _ => vec![Lead::stop(Cause::UnknownType, name, "the impl's self type is not a nominal type the tracer follows", "")],
        }
    }

    fn generic_member(&self, g: usize, name: &str) -> Vec<Lead> {
        match self.generic_ty(g) {
            Ty::Param(pname, bounds) => self.bound_item(&pname, &bounds, name),
            _ => Vec::new(),
        }
    }

    fn module_stop(&self, m: ModId, name: &str) -> Lead {
        let module = &self.mods[m];
        match &module.state {
            ModState::Unparsed => {
                let (line, column, message) = match &module.file.ast {
                    Err(e) => (e.line, e.column, e.message.clone()),
                    Ok(_) => (1, 1, String::new()),
                };
                let rel = &module.file.rel;
                let why = format!("{rel} does not parse ({rel}:L{line}:{column}: {message}), so the items of `{}` are unknown", module.qual);
                Lead::stop(Cause::Unparsed, name, why, format!("read {rel} around L{line} for `{name}`"))
            }
            ModState::Missing { why, next } => Lead::stop(Cause::Missing, name, why.clone(), next.clone()),
            ModState::Parsed => match module.macro_calls.first() {
                Some((line, mac)) => {
                    let why = format!("module `{}` declares no `{name}`, and the item macro `{mac}!` at {}:L{line} may generate it", module.qual, module.file.rel);
                    Lead::stop(Cause::Macro, name, why, format!("read the definition of `{mac}!` for the items it expands to"))
                }
                None => {
                    let why = format!("module `{}` declares no item `{name}`", module.qual);
                    Lead::stop(Cause::Missing, name, why, format!("read {} for what `{}` declares", module.file.rel, module.qual))
                }
            },
        }
    }

    fn unresolved(&self, scope: Scope, name: &str, ns: Ns) -> Lead {
        let mut m = Some(scope.module);
        while let Some(id) = m {
            let module = &self.mods[id];
            if let Some((line, mac)) = module.macro_calls.first() {
                let why = format!("no binding or item named `{name}` is visible here, and the item macro `{mac}!` at {}:L{line} may generate it", module.file.rel);
                return Lead::stop(Cause::Macro, name, why, format!("read the definition of `{mac}!` for the items it expands to"));
            }
            m = module.parent.filter(|_| module.block);
        }
        let kind = match ns {
            Ns::Type => "type, module or crate",
            Ns::Value => "binding, function or constant",
            Ns::Macro => "macro",
        };
        let why = format!("no {kind} named `{name}` is visible here, in the project, the dependencies or the prelude");
        let next = "if it is generated (a build script, `include!`, an attribute macro) read the generator; otherwise check the spelling";
        Lead::stop(Cause::Unbound, name, why, next)
    }

    /// What an impl's self type and trait resolve to.
    pub fn impl_target(&self, i: ImplId) -> (Key, Option<TraitRef>) {
        let im = &self.impls[i];
        let scope = Scope { module: im.module, at: None };
        let generics: Vec<String> = im
            .item
            .generics
            .params
            .iter()
            .filter_map(|p| match p {
                syn::GenericParam::Type(t) => Some(t.ident.to_string()),
                _ => None,
            })
            .collect();
        let key = self.key_of_type(&im.item.self_ty, scope, &generics);
        let trait_ = im.item.trait_.as_ref().map(|(_, path, _)| {
            let leads = self.resolve_path(scope, path, Ns::Type);
            match applies(&leads).map(|l| &l.to) {
                Some(To::Def(d)) if matches!(self.defs[*d].node, Node::Trait(_)) => TraitRef::Project(*d),
                Some(To::Prelude(item, _)) => TraitRef::External(item.path.to_owned()),
                Some(To::External(p, _)) => TraitRef::External(p.clone()),
                _ => TraitRef::External(crate::world::path_text(path)),
            }
        });
        (key, trait_)
    }

    pub fn key_of_type(&self, ty: &syn::Type, scope: Scope, generics: &[String]) -> Key {
        match ty {
            syn::Type::Reference(r) => self.key_of_type(&r.elem, scope, generics),
            syn::Type::Paren(p) => self.key_of_type(&p.elem, scope, generics),
            syn::Type::Group(g) => self.key_of_type(&g.elem, scope, generics),
            syn::Type::Slice(_) => Key::Prim("slice".into()),
            syn::Type::Array(_) => Key::Prim("array".into()),
            syn::Type::Path(p) if p.qself.is_none() => {
                if let Some(id) = p.path.get_ident() {
                    if generics.iter().any(|g| id == g) {
                        return Key::Blanket;
                    }
                }
                let leads = self.resolve_path(scope, &p.path, Ns::Type);
                match applies(&leads).map(|l| &l.to) {
                    Some(To::Def(d)) => match self.defs[*d].node {
                        Node::Struct(_) | Node::Enum(_) | Node::Union(_) | Node::Trait(_) => Key::Def(*d),
                        Node::Alias(t) => self.key_of_type(t, Scope { module: self.defs[*d].module, at: None }, &[]),
                        _ => Key::Other,
                    },
                    Some(To::Prim(p)) => Key::Prim(p.clone()),
                    Some(To::Prelude(item, _)) => Key::Ext(item.path.to_owned()),
                    Some(To::External(p, _)) => Key::Ext(p.clone()),
                    _ => Key::Other,
                }
            }
            _ => Key::Other,
        }
    }

    /// Turns a lead into the contract's candidate.
    pub fn candidate(&self, lead: Lead) -> Candidate {
        let Lead { mut steps, to, shadowed } = lead;
        let end = match to {
            To::Def(d) => End::Defined { name: self.defs[d].qual.clone() },
            To::Mod(m) => {
                if steps.is_empty() {
                    steps.push(self.mod_step(m));
                }
                End::Defined { name: self.mods[m].qual.clone() }
            }
            To::Local(i) => End::Defined { name: self.frame.locals[i].qual.clone() },
            To::Generic(g) => {
                let generic = &self.frame.generics[g];
                End::Defined { name: format!("{}::{}", generic.owner, generic.name) }
            }
            To::SelfTy(SelfOf::Impl(i)) => match self.impls[i].key.clone() {
                Key::Def(d) => {
                    steps.push(self.def_step(d, ""));
                    End::Defined { name: self.defs[d].qual.clone() }
                }
                Key::Prim(p) => End::Builtin { name: format!("{p} (primitive type)") },
                Key::Ext(p) => End::External { name: p.clone(), why: self.external_why(&p), next: String::new() },
                _ => End::Defined { name: format!("{}::{}", self.mods[self.impls[i].module].qual, crate::world::impl_name(self.impls[i].item)) },
            },
            To::SelfTy(SelfOf::Trait(t)) => End::Defined { name: self.defs[t].qual.clone() },
            To::Prim(p) => End::Builtin { name: format!("{p} (primitive type)") },
            To::Builtin(name) => End::Builtin { name },
            To::Prelude(item, edition) => {
                let since = match item.since {
                    Edition::E2015 => String::new(),
                    e => format!(" since Rust {}; this crate is {}", e.year(), edition.year()),
                };
                End::Builtin { name: format!("{} (std prelude{since}: {})", item.name, item.path) }
            }
            To::External(path, why) => {
                let why = if why.is_empty() { self.external_why(&path) } else { why };
                End::External { name: path, why, next: String::new() }
            }
            To::Stop(s) => End::Stopped { cause: s.cause, name: s.name, why: s.why, next: s.next },
        };
        Candidate { steps, end, shadowed }
    }

    pub fn external_why(&self, path: &str) -> String {
        let root = path.trim_start_matches("::").split("::").next().unwrap_or("");
        if STD_CRATES.contains(&root) {
            return "standard library; not traversed".into();
        }
        let krate = &self.crates[self.traced_crate];
        if krate.deps.iter().any(|(n, _)| n == root) {
            return format!("crate `{root}`, a dependency declared in Cargo.toml; not traversed");
        }
        "outside the project root; not traversed".into()
    }
}
