//! Static types, as far as the code states them: annotations, constructor
//! and associated-function calls, struct literals, return types and fields.
//! A type the tracer cannot determine is `Ty::Unknown`, carrying why.

use crate::local::{Proj, Root, SelfOf};
use crate::out::Step;
use crate::resolve::{applies, Scope, To};
use crate::source::{start, Pos};
use crate::world::{DefId, ImplId, Node, Ns, Parent, World};
use syn::spanned::Spanned;

#[derive(Clone, Debug)]
pub enum Ty {
    /// A struct, enum or union of the project, with its type arguments.
    Adt(DefId, Vec<Ty>),
    Prim(String),
    /// A type outside the project, by path, with its type arguments;
    /// slices and arrays are `[]`.
    Ext(String, Vec<Ty>),
    Tuple(Vec<Ty>),
    /// A generic parameter, `impl Trait` or `dyn Trait`: known by its bounds.
    Param(String, Vec<Bound>),
    Unknown(String),
}

#[derive(Clone, Debug)]
pub enum Bound {
    Project(DefId),
    External(String),
}

pub const SLICE: &str = "[]";
pub const FUTURE: &str = "std::future::Future";
const OPTION: &str = "std::option::Option";
const RESULT: &str = "std::result::Result";
const STRING: &str = "std::string::String";
const VEC: &str = "std::vec::Vec";
const ITERATOR: &str = "std::iter::Iterator";

/// A type and the steps that established it.
pub struct Typed {
    pub ty: Ty,
    pub steps: Vec<Step>,
}

impl Typed {
    fn bare(ty: Ty) -> Typed {
        Typed { ty, steps: Vec::new() }
    }

    fn unknown(why: impl Into<String>) -> Typed {
        Typed::bare(Ty::Unknown(why.into()))
    }
}

/// What the names in a type mean where it is written.
#[derive(Clone)]
pub struct Env {
    pub scope: Scope,
    pub self_ty: Option<Ty>,
    /// Generic parameters, bound to a known type or to themselves.
    pub subst: Vec<(String, Ty)>,
}

impl Ty {
    pub fn display(&self, w: &World) -> String {
        let args = |a: &[Ty]| {
            if a.is_empty() {
                String::new()
            } else {
                format!("<{}>", a.iter().map(|t| t.display(w)).collect::<Vec<_>>().join(", "))
            }
        };
        match self {
            Ty::Adt(d, a) => format!("{}{}", w.defs[*d].name, args(a)),
            Ty::Prim(p) => p.clone(),
            Ty::Ext(p, a) if p == SLICE => format!("[{}]", a.first().map(|t| t.display(w)).unwrap_or_default()),
            Ty::Ext(p, a) => format!("{}{}", p.rsplit("::").next().unwrap_or(p), args(a)),
            Ty::Tuple(t) => format!("({})", t.iter().map(|t| t.display(w)).collect::<Vec<_>>().join(", ")),
            Ty::Param(name, _) => name.clone(),
            Ty::Unknown(_) => "?".into(),
        }
    }

    fn arg(&self, k: usize) -> Option<&Ty> {
        match self {
            Ty::Adt(_, a) | Ty::Ext(_, a) => a.get(k),
            _ => None,
        }
    }

    pub fn is_ext(&self, path: &str) -> bool {
        matches!(self, Ty::Ext(p, _) if p == path)
    }
}

/// The type parameters a generics list declares, with every bound on each,
/// inline or in the `where` clause.
pub fn type_params(g: &'static syn::Generics) -> Vec<(&'static syn::Ident, Vec<&'static syn::TypeParamBound>)> {
    g.params
        .iter()
        .filter_map(|p| match p {
            syn::GenericParam::Type(tp) => Some(tp),
            _ => None,
        })
        .map(|tp| {
            let mut bounds: Vec<&'static syn::TypeParamBound> = tp.bounds.iter().collect();
            for pred in g.where_clause.iter().flat_map(|w| w.predicates.iter()) {
                if let syn::WherePredicate::Type(pt) = pred {
                    if matches!(&pt.bounded_ty, syn::Type::Path(p) if p.path.is_ident(&tp.ident)) {
                        bounds.extend(pt.bounds.iter());
                    }
                }
            }
            (&tp.ident, bounds)
        })
        .collect()
}

fn type_args(path: &syn::Path) -> impl Iterator<Item = &syn::Type> {
    path.segments.last().into_iter().flat_map(|s| match &s.arguments {
        syn::PathArguments::AngleBracketed(a) => a
            .args
            .iter()
            .filter_map(|g| match g {
                syn::GenericArgument::Type(t) => Some(t),
                _ => None,
            })
            .collect(),
        _ => Vec::new(),
    })
}

fn text(t: &impl quote::ToTokens) -> String {
    crate::world::tokens_text(&t.to_token_stream())
}

impl World {
    pub fn env_at(&self, pos: Pos) -> Env {
        Env { scope: self.scope_at(pos), self_ty: None, subst: Vec::new() }
    }

    pub fn ty_of(&self, t: &syn::Type, env: &Env) -> Ty {
        use syn::Type;
        match t {
            Type::Reference(r) => self.ty_of(&r.elem, env),
            Type::Paren(p) => self.ty_of(&p.elem, env),
            Type::Group(g) => self.ty_of(&g.elem, env),
            Type::Tuple(tt) if tt.elems.is_empty() => Ty::Prim("()".into()),
            Type::Tuple(tt) => Ty::Tuple(tt.elems.iter().map(|e| self.ty_of(e, env)).collect()),
            Type::Slice(s) => Ty::Ext(SLICE.into(), vec![self.ty_of(&s.elem, env)]),
            Type::Array(a) => Ty::Ext(SLICE.into(), vec![self.ty_of(&a.elem, env)]),
            Type::Never(_) => Ty::Prim("!".into()),
            Type::ImplTrait(it) => Ty::Param(text(t), self.bounds_of(it.bounds.iter(), env.scope)),
            Type::TraitObject(to) => Ty::Param(text(t), self.bounds_of(to.bounds.iter(), env.scope)),
            Type::Path(p) if p.qself.is_none() => self.path_ty(&p.path, env),
            _ => Ty::Unknown(format!("the tracer does not follow the type `{}`", text(t))),
        }
    }

    fn path_ty(&self, path: &syn::Path, env: &Env) -> Ty {
        if let Some(id) = path.get_ident() {
            if let Some((_, t)) = env.subst.iter().find(|(n, _)| id == n) {
                return t.clone();
            }
            if let (true, Some(s)) = (id == "Self", &env.self_ty) {
                return s.clone();
            }
        }
        let args: Vec<Ty> = type_args(path).map(|t| self.ty_of(t, env)).collect();
        let leads = self.resolve_path(env.scope, path, Ns::Type);
        let shown = crate::world::path_text(path);
        let Some(lead) = applies(&leads) else {
            return match leads.first() {
                None => Ty::Unknown(format!("`{shown}` names no type")),
                Some(_) => Ty::Unknown(format!("`{shown}` names more than one type here (alternatives under different cfg)")),
            };
        };
        match &lead.to {
            To::Def(d) => match self.defs[*d].node {
                Node::Struct(_) | Node::Enum(_) | Node::Union(_) => Ty::Adt(*d, args),
                Node::Trait(_) => Ty::Param(shown, vec![Bound::Project(*d)]),
                Node::Alias(t) | Node::AssocType(Some(t)) => self.ty_of(t, &self.env_of_def(*d, None)),
                _ => Ty::Unknown(format!("`{shown}` is not a type")),
            },
            To::Prim(p) => Ty::Prim(p.clone()),
            To::Prelude(item, _) => Ty::Ext(item.path.to_owned(), args),
            To::External(p, _) => Ty::Ext(p.clone(), args),
            To::Generic(g) => self.generic_ty(*g),
            To::SelfTy(of) => env.self_ty.clone().unwrap_or_else(|| self.self_of_ty(*of)),
            To::Stop(s) => Ty::Unknown(s.why.clone()),
            _ => Ty::Unknown(format!("`{shown}` is not a type")),
        }
    }

    pub fn bounds_of<'a>(&self, bounds: impl Iterator<Item = &'a syn::TypeParamBound>, scope: Scope) -> Vec<Bound> {
        bounds
            .filter_map(|b| match b {
                syn::TypeParamBound::Trait(tb) => Some(&tb.path),
                _ => None,
            })
            .map(|path| {
                let leads = self.resolve_path(scope, path, Ns::Type);
                match applies(&leads).map(|l| &l.to) {
                    Some(To::Def(d)) if matches!(self.defs[*d].node, Node::Trait(_)) => Bound::Project(*d),
                    Some(To::Prelude(item, _)) => Bound::External(item.path.to_owned()),
                    Some(To::External(p, _)) => Bound::External(p.clone()),
                    _ => Bound::External(crate::world::path_text(path)),
                }
            })
            .collect()
    }

    pub fn generic_ty(&self, g: usize) -> Ty {
        let generic = &self.frame.generics[g];
        let scope = Scope { module: self.module_at(self.traced, generic.scope_at), at: Some(generic.scope_at) };
        Ty::Param(generic.name.clone(), self.bounds_of(generic.bounds.iter().copied(), scope))
    }

    pub fn self_of_ty(&self, of: SelfOf) -> Ty {
        match of {
            SelfOf::Impl(i) => self.impl_self_ty(i),
            SelfOf::Trait(t) => Ty::Param("Self".into(), vec![Bound::Project(t)]),
        }
    }

    fn params_of(&self, g: &'static syn::Generics, scope: Scope) -> Vec<(String, Ty)> {
        type_params(g)
            .into_iter()
            .map(|(id, bounds)| (id.to_string(), Ty::Param(id.to_string(), self.bounds_of(bounds.into_iter(), scope))))
            .collect()
    }

    pub fn impl_self_ty(&self, i: ImplId) -> Ty {
        let im = &self.impls[i];
        let scope = Scope { module: im.module, at: None };
        let env = Env { scope, self_ty: None, subst: self.params_of(&im.item.generics, scope) };
        self.ty_of(&im.item.self_ty, &env)
    }

    /// The meaning of names in item `d`'s signature; `recv` is the type the
    /// item is reached through, which fixes the impl's generic parameters.
    pub fn env_of_def(&self, d: DefId, recv: Option<&Ty>) -> Env {
        let def = &self.defs[d];
        let scope = Scope { module: def.module, at: None };
        let mut env = Env { scope, self_ty: None, subst: Vec::new() };
        match def.parent {
            Some(Parent::Impl(i)) => {
                let item = self.impls[i].item;
                env.subst = self.params_of(&item.generics, scope);
                if let Some(r) = recv {
                    unify(&item.self_ty, r, &mut env.subst);
                }
                env.self_ty = Some(recv.cloned().unwrap_or_else(|| self.ty_of(&item.self_ty, &env)));
            }
            Some(Parent::Def(t)) => {
                if let Node::Trait(tr) = self.defs[t].node {
                    env.subst = self.params_of(&tr.generics, scope);
                    env.self_ty = Some(recv.cloned().unwrap_or_else(|| Ty::Param("Self".into(), vec![Bound::Project(t)])));
                }
            }
            None => {}
        }
        if let Node::Fn(sig) = def.node {
            env.subst.extend(self.params_of(&sig.generics, scope));
        }
        env
    }

    /// The type a call of function `d` returns.
    pub fn fn_ret(&self, d: DefId, recv: Option<&Ty>) -> Ty {
        let Node::Fn(sig) = self.defs[d].node else {
            return Ty::Unknown(format!("`{}` is not a function", self.defs[d].qual));
        };
        let env = self.env_of_def(d, recv);
        let ret = match &sig.output {
            syn::ReturnType::Default => Ty::Prim("()".into()),
            syn::ReturnType::Type(_, t) => self.ty_of(t, &env),
        };
        match sig.asyncness {
            Some(_) => Ty::Ext(FUTURE.into(), vec![ret]),
            None => ret,
        }
    }

    /// Field `name` of a project struct, union or variant, with its type.
    pub fn field_of(&self, owner: DefId, name: &str, args: &[Ty]) -> Option<(DefId, Ty)> {
        let f = self.child(owner, name)?;
        let Node::Field(t) = self.defs[f].node else { return None };
        let generics = match self.defs[owner].node {
            Node::Struct(s) => Some(&s.generics),
            Node::Union(u) => Some(&u.generics),
            Node::Variant(_) => match self.defs[owner].parent {
                Some(Parent::Def(e)) => match self.defs[e].node {
                    Node::Enum(en) => Some(&en.generics),
                    _ => None,
                },
                _ => None,
            },
            _ => None,
        };
        let scope = Scope { module: self.defs[f].module, at: None };
        let mut subst = generics.map(|g| self.params_of(g, scope)).unwrap_or_default();
        for ((_, slot), arg) in subst.iter_mut().zip(args) {
            *slot = arg.clone();
        }
        Some((f, self.ty_of(t, &Env { scope, self_ty: None, subst })))
    }

    /// The type of an expression in the traced file.
    pub fn type_expr(&self, e: &'static syn::Expr, depth: usize) -> Typed {
        use syn::Expr;
        if depth > 12 {
            return Typed::unknown("the expression's type depends on too many others to follow");
        }
        let pos = start(e.span());
        match e {
            Expr::Path(p) if p.qself.is_none() => self.type_path_expr(&p.path, pos, depth),
            Expr::Paren(x) => self.type_expr(&x.expr, depth + 1),
            Expr::Group(x) => self.type_expr(&x.expr, depth + 1),
            Expr::Reference(r) => self.type_expr(&r.expr, depth + 1),
            Expr::Unary(u) => {
                let inner = self.type_expr(&u.expr, depth + 1);
                match u.op {
                    syn::UnOp::Deref(_) => Typed { ty: self.deref(inner.ty), steps: inner.steps },
                    _ => inner,
                }
            }
            Expr::Call(c) => self.type_call(c, depth),
            Expr::MethodCall(m) => self.type_method_call(m, depth),
            Expr::Field(f) => self.type_field(f, depth),
            Expr::Struct(s) => {
                let leads = self.resolve_path(self.scope_at(pos), &s.path, Ns::Type);
                Typed::bare(self.constructed(applies(&leads).map(|l| &l.to), &crate::world::path_text(&s.path), pos))
            }
            Expr::Try(t) => {
                let inner = self.type_expr(&t.expr, depth + 1);
                let ty = match &inner.ty {
                    Ty::Ext(p, a) if p == OPTION || p == RESULT => a.first().cloned(),
                    _ => None,
                };
                Typed { ty: ty.unwrap_or_else(|| Ty::Unknown("`?` is applied to a value not known to be an Option or Result".into())), steps: inner.steps }
            }
            Expr::Await(a) => {
                let inner = self.type_expr(&a.base, depth + 1);
                let ty = match &inner.ty {
                    Ty::Ext(p, a) if p == FUTURE => a.first().cloned(),
                    _ => None,
                };
                Typed { ty: ty.unwrap_or_else(|| Ty::Unknown("`.await` on a value whose output type is not known".into())), steps: inner.steps }
            }
            Expr::Lit(l) => Typed::bare(lit_ty(&l.lit)),
            Expr::Tuple(t) if t.elems.is_empty() => Typed::bare(Ty::Prim("()".into())),
            Expr::Tuple(t) => Typed::bare(Ty::Tuple(t.elems.iter().map(|x| self.type_expr(x, depth + 1).ty).collect())),
            Expr::Array(a) => {
                let elem = a.elems.first().map(|x| self.type_expr(x, depth + 1).ty).unwrap_or(Ty::Unknown("an empty array".into()));
                Typed::bare(Ty::Ext(SLICE.into(), vec![elem]))
            }
            Expr::Repeat(r) => Typed::bare(Ty::Ext(SLICE.into(), vec![self.type_expr(&r.expr, depth + 1).ty])),
            Expr::Cast(c) => Typed::bare(self.ty_of(&c.ty, &self.env_at(pos))),
            Expr::Index(i) => {
                let base = self.type_expr(&i.expr, depth + 1);
                Typed { ty: self.elem_ty(&self.deref(base.ty)), steps: base.steps }
            }
            Expr::Binary(b) => {
                use syn::BinOp::*;
                match b.op {
                    Eq(_) | Ne(_) | Lt(_) | Le(_) | Gt(_) | Ge(_) | And(_) | Or(_) => Typed::bare(Ty::Prim("bool".into())),
                    _ => self.type_expr(&b.left, depth + 1),
                }
            }
            Expr::Block(b) => self.block_ty(&b.block, depth),
            Expr::Unsafe(b) => self.block_ty(&b.block, depth),
            Expr::Macro(m) => {
                let name = m.mac.path.segments.last().map(|s| s.ident.to_string()).unwrap_or_default();
                match name.as_str() {
                    "format" => Typed::bare(Ty::Ext(STRING.into(), vec![])),
                    "vec" => Typed::bare(Ty::Ext(VEC.into(), vec![Ty::Unknown("the element type of a `vec!`".into())])),
                    _ => Typed::unknown(format!("`{name}!` is a macro; its expansion is not read")),
                }
            }
            _ => Typed::unknown(format!("the tracer does not infer the type of `{}`", self.traced.segment(e.span()))),
        }
    }

    fn block_ty(&self, b: &'static syn::Block, depth: usize) -> Typed {
        match b.stmts.last() {
            Some(syn::Stmt::Expr(e, None)) => self.type_expr(e, depth + 1),
            _ => Typed::bare(Ty::Prim("()".into())),
        }
    }

    fn type_path_expr(&self, path: &'static syn::Path, pos: Pos, depth: usize) -> Typed {
        let leads = self.resolve_path(self.scope_at(pos), path, Ns::Value);
        let shown = crate::world::path_text(path);
        let Some(lead) = applies(&leads) else {
            return Typed::unknown(format!("`{shown}` has more than one candidate binding here"));
        };
        match &lead.to {
            To::Local(i) => {
                let mut t = self.type_local(*i, depth);
                let mut steps = lead.steps.clone();
                steps.append(&mut t.steps);
                Typed { ty: t.ty, steps }
            }
            To::Def(d) => {
                let ty = match self.defs[*d].node {
                    Node::Const(t) | Node::Static(t) => self.ty_of(t, &self.env_of_def(*d, None)),
                    Node::Struct(_) => Ty::Adt(*d, vec![]),
                    Node::Variant(_) => self.constructed(Some(&lead.to), &shown, pos),
                    _ => Ty::Unknown(format!("`{shown}` is a function item, not a value the tracer types")),
                };
                Typed { ty, steps: lead.steps.clone() }
            }
            To::Prelude(item, _) if item.name == "None" => Typed::bare(Ty::Ext(OPTION.into(), vec![Ty::Unknown("the payload of `None`".into())])),
            To::Stop(s) => Typed { ty: Ty::Unknown(s.why.clone()), steps: lead.steps.clone() },
            _ => Typed::unknown(format!("`{shown}` is not a typed value")),
        }
    }

    /// The type a struct literal or constructor call of `to` builds.
    fn constructed(&self, to: Option<&To>, shown: &str, pos: Pos) -> Ty {
        match to {
            Some(To::Def(d)) => match self.defs[*d].node {
                Node::Struct(_) | Node::Union(_) => Ty::Adt(*d, vec![]),
                Node::Variant(_) => match self.defs[*d].parent {
                    Some(Parent::Def(e)) => Ty::Adt(e, vec![]),
                    _ => Ty::Unknown(format!("the enum of `{shown}` is not known")),
                },
                _ => Ty::Unknown(format!("`{shown}` is not a struct or variant")),
            },
            Some(To::SelfTy(of)) => self.self_of_ty(*of),
            Some(To::Stop(s)) => Ty::Unknown(s.why.clone()),
            _ => match self.frame.self_at(pos) {
                Some(s) if shown == "Self" => self.self_of_ty(s.of),
                _ => Ty::Unknown(format!("`{shown}` does not resolve to one struct or variant")),
            },
        }
    }

    pub fn type_local(&self, i: usize, depth: usize) -> Typed {
        let l = &self.frame.locals[i];
        let mut t = match l.source.root {
            Root::Type(t) => Typed::bare(self.ty_of(t, &self.env_at(l.at))),
            Root::Expr(e) => self.type_expr(e, depth + 1),
            Root::Elem(e) => {
                let base = self.type_expr(e, depth + 1);
                Typed { ty: self.elem_ty(&base.ty), steps: base.steps }
            }
            Root::SelfParam(p) => match self.frame.self_at(p) {
                Some(s) => {
                    let ty = self.self_of_ty(s.of);
                    let note = format!("`self` is `{}`", ty.display(self));
                    let step = match s.of {
                        SelfOf::Impl(im) => self.impl_step(im, note),
                        SelfOf::Trait(t) => self.def_step(t, &format!("`self` is the type implementing `{}`", self.defs[t].name)),
                    };
                    Typed { ty, steps: vec![step] }
                }
                None => Typed::unknown("`self` outside an impl or trait"),
            },
            Root::Unknown(why) => Typed::unknown(why),
        };
        for p in &l.source.proj {
            t.ty = self.project(&t.ty, p, l.at);
        }
        t
    }

    /// The part of a value of type `ty` a destructuring pattern binds.
    fn project(&self, ty: &Ty, p: &Proj, at: Pos) -> Ty {
        let ty = self.deref(ty.clone());
        match p {
            Proj::Tuple(k) => match &ty {
                Ty::Tuple(t) => t.get(*k).cloned().unwrap_or(Ty::Unknown("the tuple has fewer elements".into())),
                _ => Ty::Unknown(format!("destructures `{}` as a tuple", ty.display(self))),
            },
            Proj::Field(name) => match &ty {
                Ty::Adt(d, a) => self.field_of(*d, name, a).map(|(_, t)| t).unwrap_or(Ty::Unknown(format!("no field `{name}`"))),
                _ => Ty::Unknown(format!("the type holding field `{name}` is not known")),
            },
            Proj::Ctor(path, k) => {
                let leads = self.resolve_path(self.scope_at(at), path, Ns::Value);
                match applies(&leads).map(|l| &l.to) {
                    Some(To::Prelude(item, _)) => match item.name {
                        "Some" | "Ok" => ty.arg(0).cloned(),
                        "Err" => ty.arg(1).cloned(),
                        _ => None,
                    }
                    .unwrap_or(Ty::Unknown(format!("the payload of `{}`", item.name))),
                    Some(To::Def(v)) => {
                        let args = match &ty {
                            Ty::Adt(_, a) => a.clone(),
                            _ => Vec::new(),
                        };
                        self.field_of(*v, &k.to_string(), &args).map(|(_, t)| t).unwrap_or(Ty::Unknown("the matched field's type".into()))
                    }
                    _ => Ty::Unknown(format!("`{}` does not resolve to one variant or struct", crate::world::path_text(path))),
                }
            }
            Proj::Elem => self.elem_ty(&ty),
        }
    }

    pub fn deref(&self, ty: Ty) -> Ty {
        match &ty {
            Ty::Ext(p, a) if crate::tables::POINTERS.contains(&p.as_str()) => a.first().cloned().unwrap_or(ty),
            _ => ty,
        }
    }

    /// What iterating over or indexing a value of type `ty` yields.
    fn elem_ty(&self, ty: &Ty) -> Ty {
        match ty {
            Ty::Ext(p, a) => {
                let last = p.rsplit("::").next().unwrap_or(p);
                match (last, a.as_slice()) {
                    ("HashMap" | "BTreeMap", [k, v]) => Ty::Tuple(vec![k.clone(), v.clone()]),
                    ("[]" | "Vec" | "VecDeque" | "HashSet" | "BTreeSet" | "Option" | "Iterator" | "IntoIter" | "Range", [t, ..]) => t.clone(),
                    _ => Ty::Unknown(format!("the item type of `{}` is not followed", ty.display(self))),
                }
            }
            Ty::Unknown(why) => Ty::Unknown(why.clone()),
            _ => Ty::Unknown(format!("iterating `{}` yields its `IntoIterator::Item`, which the tracer does not follow", ty.display(self))),
        }
    }

    fn type_call(&self, c: &'static syn::ExprCall, depth: usize) -> Typed {
        let syn::Expr::Path(p) = &*c.func else {
            return Typed::unknown("the callee is computed");
        };
        let pos = start(c.span());
        let leads = self.resolve_path(self.scope_at(pos), &p.path, Ns::Value);
        let shown = crate::world::path_text(&p.path);
        let Some(lead) = applies(&leads) else {
            return Typed::unknown(format!("`{shown}` has more than one candidate here"));
        };
        let arg = |k: usize| c.args.iter().nth(k).map(|a| self.type_expr(a, depth + 1).ty).unwrap_or(Ty::Unknown("no argument".into()));
        let ty = match &lead.to {
            To::Def(d) => match self.defs[*d].node {
                Node::Fn(_) => {
                    let ret = self.fn_ret(*d, None);
                    let step = self.def_step(*d, &format!("returns `{}`", ret.display(self)));
                    return Typed { ty: ret, steps: vec![step] };
                }
                _ => self.constructed(Some(&lead.to), &shown, pos),
            },
            To::Prelude(item, _) => match item.name {
                "Some" => Ty::Ext(OPTION.into(), vec![arg(0)]),
                "Ok" => Ty::Ext(RESULT.into(), vec![arg(0), Ty::Unknown("the error type".into())]),
                "Err" => Ty::Ext(RESULT.into(), vec![Ty::Unknown("the success type".into()), arg(0)]),
                _ => Ty::Unknown(format!("`{shown}` returns a type the tracer does not read")),
            },
            To::External(path, _) => external_ctor(path),
            To::Stop(s) => Ty::Unknown(s.why.clone()),
            _ => Ty::Unknown(format!("`{shown}` is a value called as a function; its return type is not read")),
        };
        Typed::bare(ty)
    }

    fn type_method_call(&self, m: &'static syn::ExprMethodCall, depth: usize) -> Typed {
        let recv = self.type_expr(&m.receiver, depth + 1);
        let name = m.method.to_string();
        let leads = self.method(&recv.ty, &name);
        if let Some(To::Def(d)) = applies(&leads).map(|l| &l.to) {
            if matches!(self.defs[*d].node, Node::Fn(_)) {
                let ret = self.fn_ret(*d, Some(&recv.ty));
                let step = self.def_step(*d, &format!("returns `{}`", ret.display(self)));
                return Typed { ty: ret, steps: vec![step] };
            }
        }
        Typed::bare(self.std_method_ret(&recv.ty, &name))
    }

    fn type_field(&self, f: &'static syn::ExprField, depth: usize) -> Typed {
        let base = self.type_expr(&f.base, depth + 1);
        let ty = self.deref(base.ty);
        let ty = match (&ty, &f.member) {
            (Ty::Adt(d, a), syn::Member::Named(n)) => self.field_of(*d, &n.to_string(), a).map(|(_, t)| t),
            (Ty::Adt(d, a), syn::Member::Unnamed(i)) => self.field_of(*d, &i.index.to_string(), a).map(|(_, t)| t),
            (Ty::Tuple(t), syn::Member::Unnamed(i)) => t.get(i.index as usize).cloned(),
            (Ty::Unknown(why), _) => Some(Ty::Unknown(why.clone())),
            _ => None,
        };
        Typed { ty: ty.unwrap_or(Ty::Unknown("the field's type is not known".into())), steps: base.steps }
    }

    /// What a standard-library method returns, for the common ones whose
    /// result type follows from the receiver's.
    fn std_method_ret(&self, recv: &Ty, name: &str) -> Ty {
        let recv = self.deref(recv.clone());
        let unknown = || Ty::Unknown(format!("`{}::{name}` is outside the project; its return type is not read", recv.display(self)));
        match name {
            "clone" | "to_owned" if !matches!(&recv, Ty::Prim(p) if p == "str") => recv.clone(),
            "to_string" | "to_owned" | "to_uppercase" | "to_lowercase" | "trim_owned" => Ty::Ext(STRING.into(), vec![]),
            "len" | "count" | "capacity" => Ty::Prim("usize".into()),
            "is_empty" | "is_some" | "is_none" | "is_ok" | "is_err" | "contains" | "contains_key" | "starts_with" | "ends_with" | "eq" | "ne" => {
                Ty::Prim("bool".into())
            }
            "unwrap" | "expect" | "unwrap_or" | "unwrap_or_default" | "unwrap_or_else" | "unwrap_unchecked" => {
                match &recv {
                    Ty::Ext(p, a) if p == OPTION || p == RESULT => a.first().cloned().unwrap_or_else(unknown),
                    _ => unknown(),
                }
            }
            "ok" if recv.is_ext(RESULT) => Ty::Ext(OPTION.into(), recv.arg(0).cloned().into_iter().collect()),
            "as_ref" | "as_mut" | "as_deref" | "take" | "cloned" | "copied" if recv.is_ext(OPTION) => recv.clone(),
            "iter" | "iter_mut" | "into_iter" | "drain" => Ty::Ext(ITERATOR.into(), vec![self.elem_ty(&recv)]),
            "next" | "last" | "first" | "pop" | "get" | "get_mut" | "find" | "max" | "min" => {
                let elem = match (&recv, name) {
                    (Ty::Ext(p, a), "get" | "get_mut") if p.ends_with("Map") => a.get(1).cloned().unwrap_or_else(unknown),
                    _ => self.elem_ty(&recv),
                };
                Ty::Ext(OPTION.into(), vec![elem])
            }
            _ => unknown(),
        }
    }
}

/// `Type::new(...)` and its kin, for a type outside the project: the
/// conventional constructors return the type they are called on.
fn external_ctor(path: &str) -> Ty {
    let (ty, name) = path.rsplit_once("::").unwrap_or(("", path));
    let ctor = matches!(name, "new" | "default" | "from" | "with_capacity" | "from_iter") || name.starts_with("new_") || name.starts_with("with_");
    if ctor && !ty.is_empty() {
        Ty::Ext(ty.to_owned(), vec![])
    } else {
        Ty::Unknown(format!("`{path}` is outside the project; its return type is not read"))
    }
}

fn lit_ty(lit: &syn::Lit) -> Ty {
    let prim = |s: &str| Ty::Prim(s.to_owned());
    match lit {
        syn::Lit::Str(_) => prim("str"),
        syn::Lit::ByteStr(_) => Ty::Ext(SLICE.into(), vec![prim("u8")]),
        syn::Lit::Byte(_) => prim("u8"),
        syn::Lit::Char(_) => prim("char"),
        syn::Lit::Bool(_) => prim("bool"),
        syn::Lit::Int(i) if !i.suffix().is_empty() => prim(i.suffix()),
        syn::Lit::Int(_) => prim("i32"),
        syn::Lit::Float(f) if !f.suffix().is_empty() => prim(f.suffix()),
        syn::Lit::Float(_) => prim("f64"),
        _ => Ty::Unknown("a literal of an unusual kind".into()),
    }
}

/// Binds the impl's generic parameters that appear as type arguments of
/// its self type to the receiver's arguments in the same positions.
fn unify(pattern: &syn::Type, ty: &Ty, subst: &mut [(String, Ty)]) {
    let syn::Type::Path(p) = pattern else { return };
    if let Some(id) = p.path.get_ident() {
        if let Some((_, slot)) = subst.iter_mut().find(|(n, _)| id == n) {
            *slot = ty.clone();
            return;
        }
    }
    let args = match ty {
        Ty::Adt(_, a) | Ty::Ext(_, a) => a,
        _ => return,
    };
    for (t, a) in type_args(&p.path).zip(args) {
        unify(t, a, subst);
    }
}
