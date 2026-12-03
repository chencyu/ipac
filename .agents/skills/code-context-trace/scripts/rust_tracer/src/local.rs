//! The traced file's local scopes: every binding with the stretch of code in
//! which it is visible, the generic parameters and `Self` in force at each
//! position, and the functions holding them.

use crate::resolve::{Scope, To};
use crate::source::{end, start, Pos, Region};
use crate::types::type_params;
use crate::world::{ImplId, Node, DefId, Ns, World};
use syn::spanned::Spanned;
use syn::visit::{self, Visit};

/// Where a binding's value, and so its type, comes from: a root, then the
/// steps a destructuring pattern takes into it.
#[derive(Clone)]
pub struct Source {
    pub root: Root,
    pub proj: Vec<Proj>,
}

#[derive(Clone, Copy)]
pub enum Root {
    Type(&'static syn::Type),
    Expr(&'static syn::Expr),
    /// An item of what the expression iterates over.
    Elem(&'static syn::Expr),
    /// `self`, typed by the impl or trait in force at this position.
    SelfParam(Pos),
    Unknown(&'static str),
}

#[derive(Clone)]
pub enum Proj {
    Tuple(usize),
    Field(String),
    /// Field `k` of the tuple struct or variant the path names.
    Ctor(&'static syn::Path, usize),
    Elem,
}

impl Source {
    fn with(&self, p: Proj) -> Source {
        let mut proj = self.proj.clone();
        proj.push(p);
        Source { root: self.root, proj }
    }
}

pub struct Local {
    pub name: String,
    pub line: usize,
    pub at: Pos,
    pub visible: Region,
    /// The function whose body holds it; closures do not stop visibility.
    pub owner: Option<usize>,
    pub qual: String,
    pub note: String,
    pub mutable: bool,
    pub param: bool,
    pub source: Source,
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum SelfOf {
    Impl(ImplId),
    Trait(DefId),
}

pub struct SelfScope {
    pub region: Region,
    pub of: SelfOf,
}

pub struct Generic {
    pub name: String,
    pub line: usize,
    pub region: Region,
    pub owner: String,
    pub bounds: Vec<&'static syn::TypeParamBound>,
    pub scope_at: Pos,
}

pub struct FnScope {
    pub region: Region,
    pub qual: String,
    pub name: String,
}

#[derive(Default)]
pub struct Frame {
    pub locals: Vec<Local>,
    pub generics: Vec<Generic>,
    pub selfs: Vec<SelfScope>,
    pub fns: Vec<FnScope>,
}

impl Frame {
    pub fn build(w: &World) -> Frame {
        let mut b = Builder { w, frame: Frame::default(), fn_stack: Vec::new() };
        if let Ok(ast) = &w.traced.ast {
            b.visit_file(ast);
        }
        b.frame
    }

    /// The innermost function whose item holds `pos`.
    pub fn fn_at(&self, pos: Pos) -> Option<usize> {
        innermost(self.fns.iter().map(|f| f.region), pos)
    }

    /// Bindings named `name` visible at `pos`, the one in force first.
    pub fn locals_at(&self, name: &str, pos: Pos) -> Vec<usize> {
        let owner = self.fn_at(pos);
        let mut found: Vec<usize> = (0..self.locals.len())
            .filter(|&i| {
                let l = &self.locals[i];
                l.name == name && l.owner == owner && l.visible.holds(pos)
            })
            .collect();
        found.sort_by(|&a, &b| self.locals[b].at.cmp(&self.locals[a].at));
        found
    }

    pub fn self_at(&self, pos: Pos) -> Option<&SelfScope> {
        innermost(self.selfs.iter().map(|s| s.region), pos).map(|i| &self.selfs[i])
    }

    pub fn generic_at(&self, name: &str, pos: Pos) -> Option<usize> {
        let mut best: Option<usize> = None;
        for (i, g) in self.generics.iter().enumerate() {
            if g.name == name && g.region.holds(pos) && best.map_or(true, |b| self.generics[b].region.encloses(g.region)) {
                best = Some(i);
            }
        }
        best
    }

}

fn innermost(regions: impl Iterator<Item = Region>, pos: Pos) -> Option<usize> {
    let mut best: Option<(usize, Region)> = None;
    for (i, r) in regions.enumerate() {
        if r.holds(pos) && best.map_or(true, |(_, b)| b.encloses(r)) {
            best = Some((i, r));
        }
    }
    best.map(|(i, _)| i)
}

impl World {
    /// An identifier pattern names a constant, unit struct or unit variant
    /// when one is in scope; only otherwise does it bind.
    pub fn names_constant(&self, ident: &syn::Ident, at: Pos) -> bool {
        let name = ident.to_string();
        if !name.starts_with(|c: char| c.is_uppercase()) {
            return false;
        }
        let scope = Scope { module: self.module_at(self.traced, at), at: None };
        self.resolve_segs(scope, false, &[name], Ns::Value, false, &mut Vec::new()).iter().any(|l| match &l.to {
            To::Def(d) => matches!(self.defs[*d].node, Node::Const(_) | Node::Static(_) | Node::Struct(_) | Node::Variant(_)),
            To::Prelude(item, _) => item.value,
            _ => false,
        })
    }
}

struct Builder<'w> {
    w: &'w World,
    frame: Frame,
    fn_stack: Vec<usize>,
}

impl Builder<'_> {
    fn fn_qual(&self, sig: &'static syn::Signature) -> String {
        self.w
            .defs
            .iter()
            .find(|d| matches!(d.node, Node::Fn(s) if std::ptr::eq(s, sig)))
            .map(|d| d.qual.clone())
            .unwrap_or_else(|| sig.ident.to_string())
    }

    fn owner_qual(&self) -> String {
        match self.fn_stack.last() {
            Some(&f) => self.frame.fns[f].qual.clone(),
            None => String::new(),
        }
    }

    fn generics(&mut self, g: &'static syn::Generics, region: Region, owner: &str) {
        for (ident, bounds) in type_params(g) {
            self.frame.generics.push(Generic {
                name: ident.to_string(),
                line: ident.span().start().line,
                region,
                owner: owner.to_owned(),
                bounds,
                scope_at: start(ident.span()),
            });
        }
    }

    fn function(&mut self, sig: &'static syn::Signature, block: &'static syn::Block, region: Region) {
        let qual = self.fn_qual(sig);
        self.generics(&sig.generics, region, &qual);
        self.frame.fns.push(FnScope { region, qual: qual.clone(), name: sig.ident.to_string() });
        self.fn_stack.push(self.frame.fns.len() - 1);
        let body = Region::of(block.span());
        let note = format!("parameter of {}", sig.ident);
        for arg in &sig.inputs {
            match arg {
                syn::FnArg::Receiver(r) => {
                    let at = start(r.self_token.span);
                    self.push_local("self".into(), at, body, &note, r.mutability.is_some(), true, Source { root: Root::SelfParam(at), proj: vec![] });
                }
                syn::FnArg::Typed(pt) => {
                    self.bind(&pt.pat, Source { root: Root::Type(&pt.ty), proj: vec![] }, body, &note, true);
                }
            }
        }
        self.visit_block(block);
        self.fn_stack.pop();
    }

    #[allow(clippy::too_many_arguments)]
    fn push_local(&mut self, name: String, at: Pos, visible: Region, note: &str, mutable: bool, param: bool, source: Source) {
        let owner_qual = self.owner_qual();
        let qual = if owner_qual.is_empty() { name.clone() } else { format!("{owner_qual}::{name}") };
        self.frame.locals.push(Local {
            name,
            line: at.0,
            at,
            visible,
            owner: self.fn_stack.last().copied(),
            qual,
            note: note.to_owned(),
            mutable,
            param,
            source,
        });
    }

    /// Records the bindings a pattern introduces, each visible in `visible`.
    fn bind(&mut self, pat: &'static syn::Pat, src: Source, visible: Region, note: &str, param: bool) {
        use syn::Pat;
        match pat {
            Pat::Ident(pi) => {
                let at = start(pi.ident.span());
                if !self.names_constant(&pi.ident, at) {
                    self.push_local(pi.ident.to_string(), at, visible, note, pi.mutability.is_some(), param, src.clone());
                }
                if let Some((_, sub)) = &pi.subpat {
                    self.bind(sub, src, visible, note, param);
                }
            }
            Pat::Type(pt) => self.bind(&pt.pat, Source { root: Root::Type(&pt.ty), proj: vec![] }, visible, note, param),
            Pat::Tuple(t) => self.bind_seq(&t.elems, &src, visible, note, param, Proj::Tuple),
            Pat::TupleStruct(ts) => self.bind_seq(&ts.elems, &src, visible, note, param, |k| Proj::Ctor(&ts.path, k)),
            Pat::Struct(ps) => {
                for f in &ps.fields {
                    let name = match &f.member {
                        syn::Member::Named(i) => i.to_string(),
                        syn::Member::Unnamed(i) => i.index.to_string(),
                    };
                    self.bind(&f.pat, src.with(Proj::Field(name)), visible, note, param);
                }
            }
            Pat::Reference(r) => self.bind(&r.pat, src, visible, note, param),
            Pat::Paren(p) => self.bind(&p.pat, src, visible, note, param),
            Pat::Slice(s) => {
                for e in &s.elems {
                    self.bind(e, src.with(Proj::Elem), visible, note, param);
                }
            }
            // Every alternative binds the same names; the first stands for all.
            Pat::Or(o) => {
                if let Some(first) = o.cases.first() {
                    self.bind(first, src, visible, note, param);
                }
            }
            _ => {}
        }
    }

    fn bind_seq(
        &mut self,
        elems: &'static syn::punctuated::Punctuated<syn::Pat, syn::Token![,]>,
        src: &Source,
        visible: Region,
        note: &str,
        param: bool,
        proj: impl Fn(usize) -> Proj,
    ) {
        let mut after_rest = false;
        for (k, e) in elems.iter().enumerate() {
            if matches!(e, syn::Pat::Rest(_)) {
                after_rest = true;
                continue;
            }
            let s = if after_rest {
                Source { root: Root::Unknown("its position follows `..` in the pattern"), proj: vec![] }
            } else {
                src.with(proj(k))
            };
            self.bind(e, s, visible, note, param);
        }
    }

    /// An identifier pattern names a constant, unit struct or unit variant
    /// when one is in scope; only otherwise does it bind.
    fn names_constant(&self, ident: &syn::Ident, at: Pos) -> bool {
        self.w.names_constant(ident, at)
    }

    fn let_bindings(&mut self, local: &'static syn::Local, visible: Region) {
        if let Some(init) = &local.init {
            self.visit_expr(&init.expr);
            if let Some((_, diverge)) = &init.diverge {
                self.visit_expr(diverge);
            }
        }
        let src = match &local.init {
            Some(init) => Source { root: Root::Expr(&init.expr), proj: vec![] },
            None => Source { root: Root::Unknown("declared without a type or an initial value"), proj: vec![] },
        };
        let note = if local.init.as_ref().is_some_and(|i| i.diverge.is_some()) { "bound by `let ... else`" } else { "" };
        self.bind(&local.pat, src, visible, note, false);
    }

    /// The `let` conditions of an `if` or `while`, joined by `&&`.
    fn conditions(&mut self, cond: &'static syn::Expr, visible: Region, note: &str) {
        match cond {
            syn::Expr::Let(l) => {
                self.visit_expr(&l.expr);
                self.bind(&l.pat, Source { root: Root::Expr(&l.expr), proj: vec![] }, visible, note, false);
            }
            syn::Expr::Binary(b) if matches!(b.op, syn::BinOp::And(_)) => {
                self.conditions(&b.left, visible, note);
                self.conditions(&b.right, visible, note);
            }
            other => self.visit_expr(other),
        }
    }
}

impl Visit<'static> for Builder<'_> {
    fn visit_item_fn(&mut self, f: &'static syn::ItemFn) {
        self.function(&f.sig, &f.block, Region::of(f.span()));
    }

    fn visit_impl_item_fn(&mut self, f: &'static syn::ImplItemFn) {
        self.function(&f.sig, &f.block, Region::of(f.span()));
    }

    fn visit_trait_item_fn(&mut self, f: &'static syn::TraitItemFn) {
        let region = Region::of(f.span());
        match &f.default {
            Some(block) => self.function(&f.sig, block, region),
            None => {
                let qual = self.fn_qual(&f.sig);
                self.generics(&f.sig.generics, region, &qual);
            }
        }
    }

    fn visit_item_impl(&mut self, i: &'static syn::ItemImpl) {
        let region = Region::of(i.span());
        if let Some(id) = self.w.impls.iter().position(|im| std::ptr::eq(im.item, i)) {
            self.frame.selfs.push(SelfScope { region, of: SelfOf::Impl(id) });
        }
        self.generics(&i.generics, region, &crate::world::impl_name(i));
        for item in &i.items {
            self.visit_impl_item(item);
        }
    }

    fn visit_item_trait(&mut self, t: &'static syn::ItemTrait) {
        let region = Region::of(t.span());
        if let Some(d) = self.w.defs.iter().position(|d| matches!(d.node, Node::Trait(x) if std::ptr::eq(x, t))) {
            self.frame.selfs.push(SelfScope { region, of: SelfOf::Trait(d) });
            let owner = self.w.defs[d].qual.clone();
            self.generics(&t.generics, region, &owner);
        }
        for item in &t.items {
            self.visit_trait_item(item);
        }
    }

    fn visit_item_struct(&mut self, s: &'static syn::ItemStruct) {
        self.generics(&s.generics, Region::of(s.span()), &s.ident.to_string());
    }

    fn visit_item_enum(&mut self, e: &'static syn::ItemEnum) {
        self.generics(&e.generics, Region::of(e.span()), &e.ident.to_string());
    }

    fn visit_block(&mut self, b: &'static syn::Block) {
        let block_end = start(b.brace_token.span.close());
        for stmt in &b.stmts {
            match stmt {
                syn::Stmt::Local(l) => {
                    let visible = Region { from: end(l.semi_token.span), to: block_end };
                    self.let_bindings(l, visible);
                }
                other => self.visit_stmt(other),
            }
        }
    }

    fn visit_expr_if(&mut self, e: &'static syn::ExprIf) {
        self.conditions(&e.cond, Region::of(e.then_branch.span()), "bound by `if let`");
        self.visit_block(&e.then_branch);
        if let Some((_, other)) = &e.else_branch {
            self.visit_expr(other);
        }
    }

    fn visit_expr_while(&mut self, e: &'static syn::ExprWhile) {
        self.conditions(&e.cond, Region::of(e.body.span()), "bound by `while let`");
        self.visit_block(&e.body);
    }

    fn visit_expr_for_loop(&mut self, e: &'static syn::ExprForLoop) {
        self.visit_expr(&e.expr);
        let src = Source { root: Root::Elem(&e.expr), proj: vec![] };
        self.bind(&e.pat, src, Region::of(e.body.span()), "bound by `for`", false);
        self.visit_block(&e.body);
    }

    fn visit_expr_match(&mut self, e: &'static syn::ExprMatch) {
        self.visit_expr(&e.expr);
        for arm in &e.arms {
            let visible = Region { from: start(arm.pat.span()), to: end(arm.body.span()) };
            self.bind(&arm.pat, Source { root: Root::Expr(&e.expr), proj: vec![] }, visible, "bound by the match arm", false);
            if let Some((_, guard)) = &arm.guard {
                self.visit_expr(guard);
            }
            self.visit_expr(&arm.body);
        }
    }

    fn visit_expr_closure(&mut self, c: &'static syn::ExprClosure) {
        let visible = Region::of(c.body.span());
        for input in &c.inputs {
            let src = Source { root: Root::Unknown("a closure parameter without a type annotation; its caller decides its type"), proj: vec![] };
            self.bind(input, src, visible, "closure parameter", true);
        }
        self.visit_expr(&c.body);
    }

    fn visit_expr_let(&mut self, l: &'static syn::ExprLet) {
        visit::visit_expr(self, &l.expr);
    }
}
