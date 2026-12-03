//! What the Rust language and its standard library provide without a `use`:
//! primitive types, the prelude of each edition, the standard macros, and the
//! derives and blanket impls the compiler or `std` supplies.

use crate::cargo::Edition;

pub const PRIMITIVES: &[&str] = &[
    "bool", "char", "str", "i8", "i16", "i32", "i64", "i128", "isize", "u8", "u16", "u32", "u64", "u128", "usize", "f32",
    "f64",
];

pub struct PreludeItem {
    pub name: &'static str,
    pub path: &'static str,
    /// The first edition whose prelude holds the name.
    pub since: Edition,
    pub ty: bool,
    pub value: bool,
}

const fn item(name: &'static str, path: &'static str, since: Edition, ty: bool, value: bool) -> PreludeItem {
    PreludeItem { name, path, since, ty, value }
}

const E15: Edition = Edition::E2015;

pub static PRELUDE: &[PreludeItem] = &[
    item("Copy", "std::marker::Copy", E15, true, false),
    item("Send", "std::marker::Send", E15, true, false),
    item("Sized", "std::marker::Sized", E15, true, false),
    item("Sync", "std::marker::Sync", E15, true, false),
    item("Unpin", "std::marker::Unpin", E15, true, false),
    item("Drop", "std::ops::Drop", E15, true, false),
    item("Fn", "std::ops::Fn", E15, true, false),
    item("FnMut", "std::ops::FnMut", E15, true, false),
    item("FnOnce", "std::ops::FnOnce", E15, true, false),
    item("drop", "std::mem::drop", E15, false, true),
    item("size_of", "std::mem::size_of", E15, false, true),
    item("size_of_val", "std::mem::size_of_val", E15, false, true),
    item("align_of", "std::mem::align_of", E15, false, true),
    item("align_of_val", "std::mem::align_of_val", E15, false, true),
    item("Box", "std::boxed::Box", E15, true, false),
    item("ToOwned", "std::borrow::ToOwned", E15, true, false),
    item("Clone", "std::clone::Clone", E15, true, false),
    item("PartialEq", "std::cmp::PartialEq", E15, true, false),
    item("PartialOrd", "std::cmp::PartialOrd", E15, true, false),
    item("Eq", "std::cmp::Eq", E15, true, false),
    item("Ord", "std::cmp::Ord", E15, true, false),
    item("AsRef", "std::convert::AsRef", E15, true, false),
    item("AsMut", "std::convert::AsMut", E15, true, false),
    item("Into", "std::convert::Into", E15, true, false),
    item("From", "std::convert::From", E15, true, false),
    item("Default", "std::default::Default", E15, true, false),
    item("Iterator", "std::iter::Iterator", E15, true, false),
    item("Extend", "std::iter::Extend", E15, true, false),
    item("IntoIterator", "std::iter::IntoIterator", E15, true, false),
    item("DoubleEndedIterator", "std::iter::DoubleEndedIterator", E15, true, false),
    item("ExactSizeIterator", "std::iter::ExactSizeIterator", E15, true, false),
    item("Option", "std::option::Option", E15, true, false),
    item("Some", "std::option::Option::Some", E15, true, true),
    item("None", "std::option::Option::None", E15, true, true),
    item("Result", "std::result::Result", E15, true, false),
    item("Ok", "std::result::Result::Ok", E15, true, true),
    item("Err", "std::result::Result::Err", E15, true, true),
    item("String", "std::string::String", E15, true, false),
    item("ToString", "std::string::ToString", E15, true, false),
    item("Vec", "std::vec::Vec", E15, true, false),
    item("TryFrom", "std::convert::TryFrom", Edition::E2021, true, false),
    item("TryInto", "std::convert::TryInto", Edition::E2021, true, false),
    item("FromIterator", "std::iter::FromIterator", Edition::E2021, true, false),
    item("Future", "std::future::Future", Edition::E2024, true, false),
    item("IntoFuture", "std::future::IntoFuture", Edition::E2024, true, false),
];

pub fn prelude(name: &str, edition: Edition, ty: bool) -> Option<&'static PreludeItem> {
    PRELUDE.iter().find(|p| p.name == name && p.since <= edition && if ty { p.ty } else { p.value })
}

/// Macros every crate can call by bare name: those `std` exports, which the
/// implicit `#[macro_use] extern crate std` brings in.
pub const STD_MACROS: &[&str] = &[
    "assert", "assert_eq", "assert_ne", "cfg", "column", "compile_error", "concat", "dbg", "debug_assert",
    "debug_assert_eq", "debug_assert_ne", "env", "eprint", "eprintln", "file", "format", "format_args", "include",
    "include_bytes", "include_str", "line", "matches", "module_path", "option_env", "panic", "print", "println",
    "stringify", "thread_local", "todo", "try", "unimplemented", "unreachable", "vec", "write", "writeln",
];

/// Standard macros whose first string literal is a format string, so
/// `{name}` in it reads the variable `name`.
pub const FORMAT_MACROS: &[&str] = &[
    "format", "format_args", "print", "println", "eprint", "eprintln", "write", "writeln", "panic", "unreachable",
    "todo", "unimplemented", "assert", "assert_eq", "assert_ne", "debug_assert", "debug_assert_eq", "debug_assert_ne",
];

/// Methods the standard derives supply, and the trait that defines each.
pub const DERIVED: &[(&str, &str, &[&str])] = &[
    ("Clone", "std::clone::Clone", &["clone", "clone_from"]),
    ("Debug", "std::fmt::Debug", &["fmt"]),
    ("Default", "std::default::Default", &["default"]),
    ("PartialEq", "std::cmp::PartialEq", &["eq", "ne"]),
    ("PartialOrd", "std::cmp::PartialOrd", &["partial_cmp", "lt", "le", "gt", "ge"]),
    ("Ord", "std::cmp::Ord", &["cmp", "max", "min", "clamp"]),
    ("Hash", "std::hash::Hash", &["hash"]),
];

/// Methods `std` gives every type meeting a bound, through a blanket impl.
pub const BLANKET: &[(&str, &str, &str)] = &[
    ("to_string", "std::string::ToString::to_string", "for every type implementing `Display`"),
    ("to_owned", "std::borrow::ToOwned::to_owned", "for every type implementing `Clone`"),
    ("into", "std::convert::Into::into", "for every `T` where the target implements `From<T>`"),
    ("try_into", "std::convert::TryInto::try_into", "for every `T` where the target implements `TryFrom<T>`"),
    ("borrow", "std::borrow::Borrow::borrow", "for every type"),
    ("borrow_mut", "std::borrow::BorrowMut::borrow_mut", "for every type"),
    ("type_id", "std::any::Any::type_id", "for every `'static` type"),
];

/// Smart pointers whose methods reach the pointee by auto-deref.
pub const POINTERS: &[&str] = &["std::boxed::Box", "std::rc::Rc", "std::sync::Arc"];

pub const PANIC_METHODS: &[&str] = &["unwrap", "expect", "unwrap_err", "expect_err"];

pub const PANIC_MACROS: &[&str] = &[
    "panic", "unreachable", "todo", "unimplemented", "assert", "assert_eq", "assert_ne", "debug_assert",
    "debug_assert_eq", "debug_assert_ne",
];

pub const ASSERT_MACROS: &[&str] =
    &["assert", "assert_eq", "assert_ne", "debug_assert", "debug_assert_eq", "debug_assert_ne"];

/// Standard modules whose functions act on the world outside the process.
pub const IO_MODULES: &[&str] = &["std::fs", "std::io", "std::net", "std::process", "std::env", "std::thread"];

pub const IO_NAMES: &[&str] = &[
    "read", "read_to_string", "read_to_end", "read_line", "read_exact", "write", "write_all", "write_fmt", "flush",
    "open", "create", "create_dir", "create_dir_all", "remove_file", "remove_dir", "remove_dir_all", "rename", "copy",
    "send", "send_to", "recv", "recv_from", "connect", "bind", "listen", "accept", "spawn", "execute", "query",
    "fetch", "request", "post", "upload", "download", "load", "save", "persist", "commit", "sync_all", "set_var",
    "remove_var", "exit", "sleep", "kill",
];

pub const MUTATOR_NAMES: &[&str] = &[
    "push", "push_str", "push_back", "push_front", "pop", "pop_back", "pop_front", "insert", "remove", "clear",
    "extend", "append", "truncate", "drain", "retain", "sort", "sort_by", "sort_by_key", "sort_unstable", "dedup",
    "reverse", "swap", "resize", "take", "replace", "set", "fill", "split_off", "entry", "get_or_insert",
    "get_or_insert_with",
];
