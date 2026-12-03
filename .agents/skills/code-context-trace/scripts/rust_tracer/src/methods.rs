//! Which definition a method or associated item reaches on a type: inherent
//! impls, trait impls, trait defaults, derives, `Deref`, and the bounds of a
//! generic or `dyn` type.

use crate::out::Cause;
use crate::resolve::{applies, Lead, Scope, To};
use crate::tables;
use crate::types::{Bound, Ty};
use crate::world::{DefId, ImplId, Key, Node, Parent, TraitRef, World};

/// Derives whose traits `std` defines; any other derive is a procedural
/// macro that may add items.
const STD_DERIVES: &[&str] = &["Clone", "Copy", "Debug", "Default", "Eq", "Hash", "Ord", "PartialEq", "PartialOrd"];

impl World {
    /// Item `name` of the impls of `key`. Inherent items take precedence:
    /// a trait item of the same name is listed, shadowed. A trait impl that
    /// leaves out a method the trait provides runs the trait's default.
    pub fn items_on(&self, key: &Key, name: &str, ty_name: &str) -> Vec<Lead> {
        let mut inherent = Vec::new();
        let mut traits = Vec::new();
        for &i in self.impls_of.get(key).map(Vec::as_slice).unwrap_or(&[]) {
            match (&self.impls[i].trait_, self.impls[i].items.get(name)) {
                (None, Some(&d)) => inherent.push(Lead::new(vec![self.def_step(d, &self.impl_cfg(i))], To::Def(d))),
                (Some(_), _) => traits.extend(self.trait_impl_item(i, name, "")),
                (None, None) => {}
            }
        }
        if inherent.is_empty() && traits.is_empty() && *key != Key::Blanket {
            let note = format!("blanket impl: applies to `{ty_name}` only if it meets the impl's bounds");
            for &i in self.impls_of.get(&Key::Blanket).map(Vec::as_slice).unwrap_or(&[]) {
                traits.extend(self.trait_impl_item(i, name, &note));
            }
        }
        if !inherent.is_empty() {
            for t in &mut traits {
                t.shadowed = format!("the inherent `{ty_name}::{name}` takes precedence over trait methods of the same name");
            }
        }
        inherent.extend(traits);
        inherent
    }

    fn impl_cfg(&self, i: ImplId) -> String {
        let cfg = &self.impls[i].cfg;
        if cfg.is_empty() {
            String::new()
        } else {
            format!("impl only under {cfg}")
        }
    }

    /// `name` as trait impl `i` supplies it: its own item, or the default
    /// body of a project trait.
    fn trait_impl_item(&self, i: ImplId, name: &str, note: &str) -> Option<Lead> {
        let im = &self.impls[i];
        if let Some(&d) = im.items.get(name) {
            return Some(Lead::new(vec![self.impl_step(i, note), self.def_step(d, "")], To::Def(d)));
        }
        let Some(TraitRef::Project(t)) = &im.trait_ else { return None };
        let leads = self.trait_item(*t, name)?;
        let lead = applies(&leads)?.clone();
        let To::Def(d) = lead.to else { return None };
        if !self.defs[d].has_body {
            return None;
        }
        let note = crate::world::join_notes(note, &format!("this impl leaves out `{name}`, so the trait's default body runs"));
        Some(lead.after(&[self.impl_step(i, note)]))
    }

    /// Item `name` declared by project trait `t` or one of its supertraits.
    pub fn trait_item(&self, t: DefId, name: &str) -> Option<Vec<Lead>> {
        self.trait_item_from(t, name, &mut Vec::new())
    }

    fn trait_item_from(&self, t: DefId, name: &str, seen: &mut Vec<DefId>) -> Option<Vec<Lead>> {
        if seen.contains(&t) {
            return None;
        }
        seen.push(t);
        if let Some(c) = self.child(t, name) {
            return Some(vec![Lead::new(vec![self.def_step(c, "")], To::Def(c))]);
        }
        let Node::Trait(tr) = self.defs[t].node else { return None };
        let scope = Scope { module: self.defs[t].module, at: None };
        let mut external = Vec::new();
        for bound in self.bounds_of(tr.supertraits.iter(), scope) {
            match bound {
                Bound::Project(s) => {
                    if let Some(found) = self.trait_item_from(s, name, seen) {
                        let note = format!("supertrait of `{}`", self.defs[t].name);
                        return Some(found.into_iter().map(|l| l.after(&[self.def_step(s, &note)])).collect());
                    }
                }
                Bound::External(p) => external.push(p),
            }
        }
        match external.as_slice() {
            [p] => {
                let why = format!("assumed from the external supertrait `{p}` of `{}`; not traversed", self.defs[t].name);
                Some(vec![Lead::external(format!("{p}::{name}"), why)])
            }
            _ => None,
        }
    }

    /// Methods a derive attribute on project type `d` generates.
    pub fn derived(&self, d: DefId, name: &str) -> Option<Lead> {
        let def = &self.defs[d];
        for (path, line) in derives(def.attrs) {
            let trait_name = path.rsplit("::").next().unwrap_or(&path).to_owned();
            if let Some((_, trait_path, _)) = tables::DERIVED.iter().find(|(t, _, methods)| *t == trait_name && methods.contains(&name)) {
                let step = self.step(def.file, line, format!("derives `{trait_name}`"));
                let what = format!("{trait_path}::{name} (generated by `#[derive({trait_name})]`; not expanded)");
                return Some(Lead::new(vec![step], To::Builtin(what)));
            }
        }
        None
    }

    /// The end for an item no project impl gives type `d`.
    pub fn missing_on_type(&self, d: DefId, name: &str) -> Lead {
        let def = &self.defs[d];
        let custom = derives(def.attrs).into_iter().find(|(p, _)| !STD_DERIVES.contains(&p.rsplit("::").next().unwrap_or(p)));
        if let Some((path, line)) = custom {
            let why = format!(
                "no impl in the project gives `{}` an item `{name}`; `#[derive({path})]` at {}:L{line} is a procedural macro that may generate it",
                def.name, def.file.rel
            );
            return Lead::stop(Cause::Macro, name, why, format!("read the documentation of derive `{path}` for what it generates"));
        }
        let external: Vec<ImplId> = self
            .impls_of
            .get(&Key::Def(d))
            .map(Vec::as_slice)
            .unwrap_or(&[])
            .iter()
            .copied()
            .filter(|&i| matches!(self.impls[i].trait_, Some(TraitRef::External(_))))
            .collect();
        if !external.is_empty() {
            return self.external_trait_leads(&external, &def.name, name).swap_remove(0);
        }
        let why = format!("no impl in the project gives `{}` an item `{name}`, and it implements no external trait", def.name);
        let next = format!(
            "read the impls of `{}` (defined at {}:L{}); a trait brought in by `use` or a macro may supply `{name}`",
            def.name, def.file.rel, def.line
        );
        Lead::stop(Cause::Missing, name, why, next)
    }

    /// `name` assumed to be a provided method of one of the external traits
    /// implemented by impls `external`.
    fn external_trait_leads(&self, external: &[ImplId], ty_name: &str, name: &str) -> Vec<Lead> {
        let mut leads: Vec<Lead> = external
            .iter()
            .filter_map(|&i| match &self.impls[i].trait_ {
                Some(TraitRef::External(p)) => {
                    let why = format!(
                        "assumed to be a provided method of external trait `{p}`, which `{ty_name}` implements here; no project impl declares `{name}`; not traversed"
                    );
                    Some(Lead::new(vec![self.impl_step(i, "")], To::External(format!("{p}::{name}"), why)))
                }
                _ => None,
            })
            .collect();
        if leads.is_empty() {
            leads.push(Lead::stop(Cause::Missing, name, format!("`{ty_name}` has no item `{name}`"), ""));
        }
        leads
    }

    /// What `recv.name(...)` calls.
    pub fn method(&self, recv: &Ty, name: &str) -> Vec<Lead> {
        self.method_at(recv, name, 0)
    }

    fn method_at(&self, recv: &Ty, name: &str, depth: usize) -> Vec<Lead> {
        if depth > 4 {
            return vec![Lead::stop(Cause::Depth, name, "auto-deref went through more than four `Deref` impls", "")];
        }
        match recv {
            Ty::Adt(d, _) => {
                let found = self.items_on(&Key::Def(*d), name, &self.defs[*d].name);
                if !found.is_empty() {
                    return found;
                }
                if let Some(l) = self.derived(*d, name) {
                    return vec![l];
                }
                if let Some((i, target)) = self.deref_target(*d) {
                    let inner = self.method_at(&target, name, depth + 1);
                    if inner.iter().any(|l| !l.is_stop()) {
                        let note = format!("`{}` derefs to `{}`", self.defs[*d].name, target.display(self));
                        return inner.into_iter().map(|l| l.after(&[self.impl_step(i, note.clone())])).collect();
                    }
                }
                if let Some((_, path, why)) = tables::BLANKET.iter().find(|(m, _, _)| *m == name) {
                    return vec![Lead::external(*path, format!("std blanket impl {why}; not traversed"))];
                }
                vec![self.missing_on_type(*d, name)]
            }
            Ty::Prim(p) => {
                let found = self.items_on(&Key::Prim(p.clone()), name, p);
                if !found.is_empty() {
                    return found;
                }
                vec![Lead::external(format!("{p}::{name}"), "method of a primitive type; standard library, not traversed")]
            }
            Ty::Ext(path, args) => {
                let found = self.items_on(&Key::Ext(path.clone()), name, path);
                if !found.is_empty() {
                    return found;
                }
                if tables::POINTERS.contains(&path.as_str()) {
                    if let Some(inner) = args.first() {
                        let leads = self.method_at(inner, name, depth + 1);
                        if leads.iter().any(|l| !matches!(l.to, To::Stop(_) | To::External(..))) {
                            return leads;
                        }
                    }
                }
                if path == crate::types::SLICE {
                    return vec![Lead::external(format!("[T]::{name}"), "method of the slice type; standard library, not traversed")];
                }
                vec![Lead::external(format!("{path}::{name}"), "")]
            }
            Ty::Tuple(_) => vec![Lead::external(format!("tuple::{name}"), "method of a tuple type; standard library, not traversed")],
            Ty::Param(pname, bounds) => self.bound_item(pname, bounds, name),
            Ty::Unknown(why) => vec![Lead::stop(Cause::UnknownType, name, why.clone(), "")],
        }
    }

    /// The `Target` of a project `Deref` impl for type `d`.
    fn deref_target(&self, d: DefId) -> Option<(ImplId, Ty)> {
        self.impls_of.get(&Key::Def(d))?.iter().find_map(|&i| {
            let im = &self.impls[i];
            let is_deref = matches!(&im.trait_, Some(TraitRef::External(p)) if p == "Deref" || p.ends_with("::Deref"));
            let target = *im.items.get("Target")?;
            let Node::AssocType(Some(t)) = self.defs[target].node else { return None };
            is_deref.then(|| (i, self.ty_of(t, &self.env_of_def(target, None))))
        })
    }

    /// `name` on a type known only by its bounds: the declaration in each
    /// project trait bound, followed into every project impl of it, since
    /// any of them may be the type at run time.
    pub fn bound_item(&self, pname: &str, bounds: &[Bound], name: &str) -> Vec<Lead> {
        let mut out = Vec::new();
        let mut external = Vec::new();
        for b in bounds {
            match b {
                Bound::Project(t) => {
                    for decl in self.trait_item(*t, name).unwrap_or_default() {
                        out.extend(self.dispatch(pname, decl, name));
                    }
                }
                Bound::External(p) => external.push(p),
            }
        }
        if !out.is_empty() {
            return out;
        }
        if !external.is_empty() {
            return external
                .into_iter()
                .map(|p| {
                    let why = format!("`{pname}` is bounded by external trait `{p}`; its implementations are not traversed");
                    Lead::external(format!("{p}::{name}"), why)
                })
                .collect();
        }
        let why = if bounds.is_empty() {
            format!("`{pname}` is a generic type with no trait bounds, so no method `{name}` is known on it")
        } else {
            format!("no trait bounding `{pname}` declares `{name}`")
        };
        vec![Lead::stop(Cause::Missing, name, why, "")]
    }

    /// A trait item reached through a bound, and the implementations the
    /// call may run.
    fn dispatch(&self, pname: &str, decl: Lead, name: &str) -> Vec<Lead> {
        let owner = match &decl.to {
            To::Def(d) => match self.defs[*d].parent {
                Some(Parent::Def(t)) => t,
                _ => return vec![decl],
            },
            _ => return vec![decl],
        };
        let impls = self.impls_of_trait.get(&owner).map(Vec::as_slice).unwrap_or(&[]);
        if impls.is_empty() {
            let mut decl = decl;
            if let Some(last) = decl.steps.last_mut() {
                last.note = crate::world::join_notes(&last.note, "no impl of the trait in the project; the call runs an implementation elsewhere");
            }
            return vec![decl];
        }
        let mut via = decl.steps.clone();
        if let Some(last) = via.last_mut() {
            last.note = crate::world::join_notes(&last.note, &format!("declared by the trait bounding `{pname}`; the call runs the impl of the actual type"));
        }
        impls
            .iter()
            .filter_map(|&i| match self.impls[i].items.get(name) {
                Some(&d) => Some(Lead::new(vec![self.impl_step(i, ""), self.def_step(d, "")], To::Def(d))),
                None => self.trait_impl_item(i, name, ""),
            })
            .map(|l| l.after(&via))
            .collect()
    }
}

/// The paths named by `#[derive(...)]` attributes, with each one's line.
pub fn derives(attrs: &[syn::Attribute]) -> Vec<(String, usize)> {
    use syn::punctuated::Punctuated;
    use syn::spanned::Spanned;
    attrs
        .iter()
        .filter(|a| a.path().is_ident("derive"))
        .flat_map(|a| {
            let paths = a.parse_args_with(Punctuated::<syn::Path, syn::Token![,]>::parse_terminated).unwrap_or_default();
            paths.into_iter().map(|p| (crate::world::path_text(&p), p.span().start().line)).collect::<Vec<_>>()
        })
        .collect()
}
