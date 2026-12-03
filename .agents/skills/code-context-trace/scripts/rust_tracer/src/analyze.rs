//! The traced range: each name it uses followed to its origin, each call to
//! its callee, then the context groups around it.

use crate::context;
use crate::local::Root;
use crate::out::{Analysis, Answer, Candidate, Cause};
use crate::resolve::{Lead, Scope, To};
use crate::source::{start, Pos};
use crate::tables;
use crate::types::Ty;
use crate::world::{flatten_use, path_text, Ns, World};
use syn::punctuated::Punctuated;
use syn::spanned::Spanned;
use syn::visit::{self, Visit};

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum CallKind {
    Path,
    Method,
    Macro,
    Computed,
}

/// A call in the range and what it may reach.
pub struct Call {
    pub subject: String,
    pub line: usize,
    /// The function, method or macro name as written.
    pub name: String,
    pub kind: CallKind,
    pub leads: Vec<Lead>,
}

/// A name or path read in the range and what it may denote.
pub struct Use {
    pub subject: String,
    pub line: usize,
    pub leads: Vec<Lead>,
}

pub fn run(w: &World, from: usize, to: usize) -> Analysis {
    let mut c = Collector { w, from, to, uses: Vec::new(), calls: Vec::new(), receivers: Vec::new() };
    if let Ok(ast) = &w.traced.ast {
        c.visit_file(ast);
    }
    let Collector { uses, calls, receivers, .. } = c;
    let used_locals: Vec<usize> = uses
        .iter()
        .flat_map(|u| u.leads.iter())
        .chain(calls.iter().flat_map(|c| c.leads.iter()))
        .filter_map(|l| match l.to {
            To::Local(i) => Some(i),
            _ => None,
        })
        .chain(receivers)
        .collect();
    let context = context::groups(w, from, to, &calls, &used_locals);
    Analysis {
        parse_error: None,
        notes: Vec::new(),
        origins: merge(w, uses.into_iter().map(|u| (u.subject, u.line, u.leads))),
        callees: merge(w, calls.into_iter().map(|c| (c.subject, c.line, c.leads))),
        context,
    }
}

/// One answer per subject and set of candidates, listing every line it
/// occurs on; answers ordered by first line, then subject.
pub fn merge(w: &World, found: impl Iterator<Item = (String, usize, Vec<Lead>)>) -> Vec<Answer> {
    let mut answers: Vec<Answer> = Vec::new();
    for (subject, line, leads) in found {
        let candidates: Vec<Candidate> = leads.into_iter().map(|l| w.candidate(l)).collect();
        match answers.iter_mut().find(|a| a.subject == subject && a.candidates == candidates) {
            Some(a) => a.lines.push(line),
            None => answers.push(Answer { subject, lines: vec![line], candidates }),
        }
    }
    for a in &mut answers {
        a.lines.sort_unstable();
        a.lines.dedup();
    }
    answers.sort_by(|a, b| (a.lines[0], &a.subject).cmp(&(b.lines[0], &b.subject)));
    answers
}

struct Collector<'w> {
    w: &'w World,
    from: usize,
    to: usize,
    uses: Vec<Use>,
    calls: Vec<Call>,
    /// Locals read as method receivers, which are not origins of their own.
    receivers: Vec<usize>,
}

impl Collector<'_> {
    fn in_range(&self, line: usize) -> bool {
        self.from <= line && line <= self.to
    }

    fn overlaps(&self, span: proc_macro2::Span) -> bool {
        span.start().line <= self.to && span.end().line >= self.from
    }

    fn scope(&self, pos: Pos) -> Scope {
        self.w.scope_at(pos)
    }

    fn record(&mut self, subject: String, at: Pos, leads: Vec<Lead>) {
        if self.in_range(at.0) && !leads.is_empty() {
            self.uses.push(Use { subject, line: at.0, leads });
        }
    }

    fn record_path(&mut self, path: &syn::Path, ns: Ns) {
        let at = start(path.span());
        if self.in_range(at.0) {
            let leads = self.w.resolve_path(self.scope(at), path, ns);
            self.record(path_text(path), at, leads);
        }
    }

    fn call(&mut self, subject: String, at: Pos, name: String, kind: CallKind, leads: Vec<Lead>) {
        if self.in_range(at.0) {
            self.calls.push(Call { subject, line: at.0, name, kind, leads });
        }
    }

    fn text(&self, span: proc_macro2::Span) -> String {
        crate::source::shorten(&self.w.traced.segment(span), 60)
    }

    /// `a.b.c` whose root is a name: the field `c` through the type of `a.b`.
    fn field_leads(&self, f: &'static syn::ExprField) -> Vec<Lead> {
        let base = self.w.type_expr(&f.base, 0);
        let ty = self.w.deref(base.ty);
        let base_text = self.text(f.base.span());
        let name = match &f.member {
            syn::Member::Named(n) => n.to_string(),
            syn::Member::Unnamed(i) => i.index.to_string(),
        };
        let lead = match &ty {
            Ty::Adt(d, args) => match self.w.field_of(*d, &name, args) {
                Some((fd, _)) => Lead::new(vec![self.w.def_step(fd, "")], To::Def(fd)),
                None => {
                    let def = &self.w.defs[*d];
                    let why = format!("`{}` has no field `{name}`", def.name);
                    Lead::stop(Cause::Missing, name.clone(), why, format!("read {}:L{}", def.file.rel, def.line))
                }
            },
            Ty::Tuple(_) => Lead::new(Vec::new(), To::Builtin(format!("element {name} of a tuple"))),
            Ty::Ext(p, _) => Lead::external(format!("{p}.{name}"), ""),
            Ty::Prim(p) => Lead::external(format!("{p}.{name}"), ""),
            Ty::Param(p, _) => Lead::stop(Cause::UnknownType, name.clone(), format!("`{base_text}` has generic type `{p}`, whose fields are not known"), ""),
            Ty::Unknown(why) => Lead::stop(
                Cause::UnknownType,
                name.clone(),
                format!("the type of `{base_text}` is not determined statically: {why}"),
                format!("look at `{base_text}`"),
            ),
        };
        vec![lead.after(&base.steps)]
    }

    fn method_leads(&self, m: &'static syn::ExprMethodCall) -> Vec<Lead> {
        let recv = self.w.type_expr(&m.receiver, 0);
        let recv_text = self.text(m.receiver.span());
        self.w
            .method(&recv.ty, &m.method.to_string())
            .into_iter()
            .map(|mut l| {
                if let To::Stop(s) = &mut l.to {
                    if s.cause == Cause::UnknownType {
                        s.why = format!("the type of `{recv_text}` is not determined statically: {}", s.why);
                        s.next = format!("look at `{recv_text}`");
                    }
                }
                l.after(&recv.steps)
            })
            .collect()
    }

    /// What a call through a path reaches; a local binding called as a
    /// function is a closure the code shows, or a value it does not.
    fn path_call_leads(&self, path: &syn::Path, at: Pos) -> Vec<Lead> {
        let leads = self.w.resolve_path(self.scope(at), path, Ns::Value);
        leads
            .into_iter()
            .map(|l| {
                let To::Local(i) = l.to else { return l };
                let local = &self.w.frame.locals[i];
                let name = local.name.clone();
                let fn_name = local.owner.map(|f| self.w.frame.fns[f].name.clone()).unwrap_or_default();
                let stop = match local.source.root {
                    Root::Expr(syn::Expr::Closure(_)) if local.source.proj.is_empty() => return l,
                    _ if local.param => Lead::stop(
                        Cause::Computed,
                        name.clone(),
                        format!("`{name}` is a parameter of `{fn_name}`; the callee is whatever its callers pass"),
                        format!("look at the callers of `{fn_name}`"),
                    ),
                    Root::Expr(e) => Lead::stop(
                        Cause::Computed,
                        name.clone(),
                        format!("`{name}` holds a value computed at run time; the callee is that value"),
                        format!("look at `{}`", self.text(e.span())),
                    ),
                    _ => Lead::stop(Cause::Computed, name.clone(), format!("`{name}` holds a value computed at run time"), ""),
                };
                Lead { shadowed: l.shadowed.clone(), ..stop.after(&l.steps) }
            })
            .collect()
    }

    fn macro_call(&mut self, m: &'static syn::Macro) {
        let at = start(m.path.span());
        if self.in_range(at.0) {
            let leads = self.w.resolve_path(self.scope(at), &m.path, Ns::Macro);
            let name = m.path.segments.last().map(|s| s.ident.to_string()).unwrap_or_default();
            self.call(format!("{}!", path_text(&m.path)), at, name, CallKind::Macro, leads);
        }
    }

    /// The arguments of a function-like macro, parsed as comma-separated
    /// expressions where they are; the tracer does not expand macros.
    fn macro_args(&mut self, m: &'static syn::Macro) {
        let Ok(args) = m.parse_body_with(Punctuated::<syn::Expr, syn::Token![,]>::parse_terminated) else { return };
        let args: &'static Punctuated<syn::Expr, syn::Token![,]> = Box::leak(Box::new(args));
        let name = m.path.segments.last().map(|s| s.ident.to_string()).unwrap_or_default();
        if tables::FORMAT_MACROS.contains(&name.as_str()) {
            let fmt = args.iter().find_map(|a| match a {
                syn::Expr::Lit(syn::ExprLit { lit: syn::Lit::Str(s), .. }) => Some(s),
                _ => None,
            });
            if let Some(s) = fmt {
                let at = start(s.span());
                for capture in captures(&s.value()) {
                    let leads = self.w.resolve_segs(self.scope(at), false, std::slice::from_ref(&capture), Ns::Value, false, &mut Vec::new());
                    self.record(capture, at, leads);
                }
            }
        }
        for a in args {
            self.visit_expr(a);
        }
    }
}

/// The names a format string reads implicitly: `{name}` and `{name:...}`.
fn captures(fmt: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut rest = fmt;
    while let Some(open) = rest.find('{') {
        rest = &rest[open + 1..];
        if let Some(stripped) = rest.strip_prefix('{') {
            rest = stripped;
            continue;
        }
        let close = rest.find('}').unwrap_or(rest.len());
        let inner = &rest[..close];
        let name = inner.split(':').next().unwrap_or("").trim();
        let ident = name.starts_with(|c: char| c.is_alphabetic() || c == '_') && name.chars().all(|c| c.is_alphanumeric() || c == '_');
        if ident && !out.iter().any(|n| n == name) {
            out.push(name.to_owned());
        }
        rest = &rest[close.min(rest.len())..];
    }
    out
}

/// Whether `e` is a name or a field chain rooted at one: such a receiver is
/// reported as part of the call or field access, not on its own.
fn is_chain(e: &syn::Expr) -> bool {
    match e {
        syn::Expr::Path(p) => p.qself.is_none(),
        syn::Expr::Field(f) => is_chain(&f.base),
        _ => false,
    }
}

impl Visit<'static> for Collector<'_> {
    fn visit_item(&mut self, i: &'static syn::Item) {
        if self.overlaps(i.span()) {
            visit::visit_item(self, i);
        }
    }

    fn visit_impl_item(&mut self, i: &'static syn::ImplItem) {
        if self.overlaps(i.span()) {
            visit::visit_impl_item(self, i);
        }
    }

    fn visit_trait_item(&mut self, i: &'static syn::TraitItem) {
        if self.overlaps(i.span()) {
            visit::visit_trait_item(self, i);
        }
    }

    fn visit_stmt(&mut self, s: &'static syn::Stmt) {
        if self.overlaps(s.span()) {
            visit::visit_stmt(self, s);
        }
    }

    fn visit_attribute(&mut self, _: &'static syn::Attribute) {}

    fn visit_item_use(&mut self, u: &'static syn::ItemUse) {
        let module = self.w.module_at(self.w.traced, start(u.span()));
        let mut leaves = Vec::new();
        flatten_use(&u.tree, Vec::new(), &mut leaves);
        for leaf in leaves {
            if !self.in_range(leaf.line) {
                continue;
            }
            let scope = Scope { module, at: None };
            let global = u.leading_colon.is_some();
            let resolve = |ns: Ns| self.w.resolve_segs(scope, global, &leaf.segs, ns, true, &mut Vec::new());
            let (subject, leads) = if leaf.glob {
                (format!("{}::*", leaf.segs.join("::")), resolve(Ns::Type))
            } else {
                let found: Vec<Lead> = [Ns::Type, Ns::Value, Ns::Macro].into_iter().flat_map(&resolve).collect();
                let live: Vec<Lead> = found.iter().filter(|l| !l.is_stop()).cloned().collect();
                let mut leads = if live.is_empty() { resolve(Ns::Type) } else { live };
                let mut seen: Vec<Candidate> = Vec::new();
                leads.retain(|l| {
                    let c = self.w.candidate(l.clone());
                    let new = !seen.contains(&c);
                    seen.push(c);
                    new
                });
                match &leaf.name {
                    Some(n) => (n.clone(), leads),
                    None => (leaf.segs.join("::"), leads),
                }
            };
            self.record(subject, (leaf.line, 0), leads);
        }
    }

    fn visit_expr_path(&mut self, p: &'static syn::ExprPath) {
        if p.qself.is_none() {
            self.record_path(&p.path, Ns::Value);
        }
        visit::visit_expr_path(self, p);
    }

    fn visit_expr_field(&mut self, f: &'static syn::ExprField) {
        if !is_chain(&f.base) {
            return visit::visit_expr_field(self, f);
        }
        let at = start(f.span());
        if self.in_range(f.member.span().start().line) || self.in_range(at.0) {
            let leads = self.field_leads(f);
            let subject = self.text(f.span());
            let line = f.member.span().start().line.max(at.0).min(self.to);
            self.record(subject, (line, 0), leads);
        }
    }

    fn visit_expr_call(&mut self, c: &'static syn::ExprCall) {
        match &*c.func {
            syn::Expr::Path(p) if p.qself.is_none() => {
                let at = start(p.span());
                let leads = self.path_call_leads(&p.path, at);
                let name = p.path.segments.last().map(|s| s.ident.to_string()).unwrap_or_default();
                self.call(path_text(&p.path), at, name, CallKind::Path, leads);
                visit::visit_path(self, &p.path);
            }
            func => {
                let at = start(func.span());
                let shown = self.text(func.span());
                let why = format!("the callee is the value of `{shown}`, computed at run time");
                let leads = vec![Lead::stop(Cause::Computed, shown.clone(), why, format!("look at `{shown}`"))];
                self.call(shown, at, String::new(), CallKind::Computed, leads);
                self.visit_expr(func);
            }
        }
        for a in &c.args {
            self.visit_expr(a);
        }
    }

    fn visit_expr_method_call(&mut self, m: &'static syn::ExprMethodCall) {
        let at = start(m.method.span());
        if self.in_range(at.0) {
            let leads = self.method_leads(m);
            let subject = format!("{}.{}", self.text(m.receiver.span()), m.method);
            self.call(subject, at, m.method.to_string(), CallKind::Method, leads);
            if let syn::Expr::Path(p) = &*m.receiver {
                if let Some(id) = p.path.get_ident() {
                    self.receivers.extend(self.w.frame.locals_at(&id.to_string(), start(id.span())).first());
                }
            }
        }
        if !is_chain(&m.receiver) {
            self.visit_expr(&m.receiver);
        }
        if let Some(t) = &m.turbofish {
            self.visit_angle_bracketed_generic_arguments(t);
        }
        for a in &m.args {
            self.visit_expr(a);
        }
    }

    fn visit_expr_struct(&mut self, s: &'static syn::ExprStruct) {
        if s.qself.is_none() {
            self.record_path(&s.path, Ns::Type);
        }
        visit::visit_expr_struct(self, s);
    }

    fn visit_type_path(&mut self, t: &'static syn::TypePath) {
        if t.qself.is_none() {
            self.record_path(&t.path, Ns::Type);
        }
        visit::visit_type_path(self, t);
    }

    fn visit_trait_bound(&mut self, b: &'static syn::TraitBound) {
        self.record_path(&b.path, Ns::Type);
        visit::visit_trait_bound(self, b);
    }

    fn visit_item_impl(&mut self, i: &'static syn::ItemImpl) {
        if let Some((_, path, _)) = &i.trait_ {
            self.record_path(path, Ns::Type);
        }
        visit::visit_item_impl(self, i);
    }

    fn visit_pat_tuple_struct(&mut self, p: &'static syn::PatTupleStruct) {
        if p.qself.is_none() {
            self.record_path(&p.path, Ns::Value);
        }
        visit::visit_pat_tuple_struct(self, p);
    }

    fn visit_pat_struct(&mut self, p: &'static syn::PatStruct) {
        if p.qself.is_none() {
            self.record_path(&p.path, Ns::Type);
        }
        visit::visit_pat_struct(self, p);
    }

    fn visit_pat_ident(&mut self, p: &'static syn::PatIdent) {
        let at = start(p.ident.span());
        if self.in_range(at.0) && self.w.names_constant(&p.ident, at) {
            let path = syn::Path::from(p.ident.clone());
            self.record_path(&path, Ns::Value);
        }
        visit::visit_pat_ident(self, p);
    }

    /// An item-position macro is recorded as a call only: its input usually
    /// names the items it defines, which read as unresolved uses if parsed.
    fn visit_item_macro(&mut self, m: &'static syn::ItemMacro) {
        if m.ident.is_none() {
            self.macro_call(&m.mac);
        }
    }

    fn visit_macro(&mut self, m: &'static syn::Macro) {
        self.macro_call(m);
        if self.overlaps(m.delimiter.span().join()) {
            self.macro_args(m);
        }
    }
}
