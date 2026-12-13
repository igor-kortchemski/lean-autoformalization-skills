#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Record approved Lean files and check that only their proof holes changed.

`record` saves each `--file` by its SHA-256 (the file is frozen whole) and each
`--holes` file in full (its `sorry` tokens in code, outside comments, strings,
raw strings and `«…»` names, are the registered holes), with the Git commit. The
paths are stored relative to `--root`: an absolute path inside it is converted,
one outside it is refused, so that `check --root WORKTREE` always reads the
worktree's files. It
also freezes the Lake configuration (`lakefile.lean`, `lakefile.toml`,
`lean-toolchain`, `lake-manifest.json`: contents, and which of them exist) and
the source state of every dependency of the manifest: for a Git dependency its
commit and a fingerprint of any local change or untracked file, outside `.lake`;
for a path dependency a hash of its files outside `.lake` and `.git`. It refuses
an `--out` inside `--root`, where a worker could rewrite the record, and a Lake
project whose `lake-manifest.json` does not exist yet: the first build creates
it, and `check` would then report the configuration changed. With
`--decl` (and the `--module` files that declare them), it builds those modules
(`lake -R build`), then saves, hashed under the declaration's full name, the
type of each named declaration and of every declaration of the project that
these types use, and the value of each such definition, transitively. Since
format 5 they are written as the structure of their Lean expressions
(fingerprint `expr-v1`: constants with their universe levels, applications,
binders with their names and binder information, `let`, literals, projections,
shared subterms written once), never as Lean's printed text, which a
delaborator in an imported module can make match a changed declaration. Each
named declaration must be declared in the `--module` modules or in their
imports. The project's declarations are
those of every module that comes neither from the Lean toolchain nor from
`.lake/packages`, whatever its library. It also hashes the `.olean` file of
every dependency module that holds a declaration these reach (through types,
definition values and constructors), so a dependency's compiled definitions
cannot change unseen. The proofs of theorems are not recorded. Run it right
after the approval; it prints the record's SHA-256, which the coordinator keeps
in its report to the user, and `check` prints it again.

`check` first compares the Lake configuration and the dependencies' source
state, without running Lake, and stops at the first difference: a legitimate
update needs a new approval and a new record. It passes a `--holes` file when
the current text is the approved text with each hole replaced by proof text,
and a `--file` file when its hash is unchanged. A filled hole must contain
proof text only: no Lean command such as `local instance`, `notation`,
`attribute`, `seal`, `open` or `set_option` without `in`, or `#exit`, anywhere
in it, and no comment, string or `«…»` name left open, because Lean accepts a
command after a tactic block and it would change the meaning of the frozen text
that follows. This is a lexical filter, not a parser; the printed declarations
are the guarantee, so pass every statement of a frozen file with `--decl`.
Put helpers in an owned helper module instead. When the record has
declarations, `check` rebuilds the modules with `lake -R build`, reads the
declarations again within those modules and their imports, and requires the
same hashes and the same dependency `.olean` hashes. A record holding an
absolute path, or a path leaving the root, fails. Format 4 records are
still checked by Lean's printed text (`pp.all`, nothing elided),
with a warning that a delaborator can defeat them; `rerecord` replaces them.
Older formats are refused. It also lists, as warnings, the commands with a
global effect (instances, notations, macros, attribute changes) and the
pretty-printer attributes (`delab`, `app_delab`, `app_unexpander`, `pp_*`) in
the helper modules: the project modules that a file with holes imports directly
and that are not frozen themselves. It reads files under `--root` (default:
the current directory), so it works in a worktree, and exits with 0 when all
pass, 1 otherwise (2 when `record` cannot record).

`check --axioms DECL` (repeatable) is the seal's axiom gate: after the gates
above, on the same build (the record's frozen modules and any `--module` given,
built once), one Lean probe imports those modules and runs `collectAxioms` on
each named declaration, as `lean-library`'s `check_library.py` does. It prints
one line per declaration and fails on any axiom outside `propext`,
`Classical.choice` and `Quot.sound` (`sorryAx` included), on a missing
declaration, and on incomplete output. Name the node being sealed, not the
whole file: the other nodes may still be holes. It does not check the
independent re-audit.

`check-many RECORD... --root TREE` checks many records against one tree, for a
checkpoint sweep: the same gates, with the tree's Lake configuration and
dependency state read once. Format 5 records get one `lake -R build` of the
union of their modules and one Lean session per `--chunk` of records (default
50; `--jobs` sessions at once, a further one started only while `--min-free-gb`
of memory is free), where each record's declarations are read within its own
modules' imports and written by structure, so that the other records' modules
change nothing; format 4 records are each checked alone. It prints, for each
record, `== RECORD` and then the lines `check` prints for it, then a summary
line, and exits 0 when all pass. A session that fails (two modules that cannot
be imported together) is split down to single records. A record whose
declarations fail in the batch is checked again alone, and that result stands
(`--no-confirm` keeps the batch's). `--results FILE` appends one JSON line per
record; `--axioms` builds the union of the records' modules and the `--module`
ones, then runs once on them.

`rerecord OLD --root WORKTREE --out NEW` replaces a format 4 record by a format
5 one: in a clean worktree at OLD's commit (`git worktree add --detach WT
COMMIT`), OLD must pass first, so the worktree holds the approved state; NEW
then keeps OLD's frozen files and approved hole texts and fingerprints the
declarations. It prints both records' SHA-256, for the user, and NEW names the
record it replaces. With `--later`, the worktree may be at a later commit
instead, under two conditions that it checks itself: OLD's commit is an
ancestor of the worktree's, and neither commit's tracked `.lean` files hold
code that can change how Lean prints (a delaborator, an unexpander, the
pretty-printer API, a `pp_*` attribute, `notation3`, an `initialize` block;
comments included). OLD's check there already requires the recorded Lake
configuration and dependency sources, so both commits print with the same
code, and a declaration printed as the approved one is the approved one; the
new record must then read the same declarations as OLD. Several records can be
replaced at once (`--out` is then a folder; the names are kept): one build,
each older record checked alone (`--jobs` at once), then their declarations
read in one Lean session per 50 records. The worktree must have no change to
tracked files and no untracked or ignored `.lean` file outside `.lake`; a new
record never overwrites a file. Exit 0 when every record is replaced, 1 when
one failed its check, 2 when one was refused before.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

FORMAT = 5
OLDEST_FORMAT = 4  # format 4: declarations compared by printed text; still checked, never batched

# Lean identifier characters around a keyword: a keyword inside a name is not a keyword.
BEFORE, AFTER = r"(?<![\w.'!?])", r"(?![\w'!?])"
# A hole is a `sorry` token in code with the blanks before it, so `by sorry` may become
# `by\n  ...`.
SORRY = re.compile(BEFORE + r"sorry" + AFTER)
COMMAND_WORDS = (
    "theorem lemma def abbrev instance example axiom opaque structure class inductive "
    "coinductive mutual notation notation3 infix infixl infixr prefix postfix macro "
    "macro_rules syntax elab elab_rules declare_syntax_cat local scoped attribute namespace "
    "section end variable universe export noncomputable private protected partial unsafe "
    "nonrec initialize builtin_initialize irreducible_def alias deriving omit include simproc "
    "dsimproc unif_hint binder_predicate run_cmd run_elab run_meta add_decl_doc register_option "
    "register_simp_attr library_note assert_not_exists seal unseal grind_pattern simproc_decl "
    "dsimproc_decl declare_simp_like_tactic declare_config_elab").split()
COMMAND = re.compile(BEFORE + r"(?:" + "|".join(COMMAND_WORDS) + r")" + AFTER
                     + r"|@\[|" + BEFORE + r"#[a-z_]{2,}")
# `open` and `set_option` are tactics and terms too, when followed by `in` and the rest.
SCOPED = re.compile(BEFORE + r"(?:open|set_option)" + AFTER)
NAME = r"[^\W\d][\w.'!?]*"
# What may follow `open` before `in`: namespaces, `scoped`, `(names)`, `hiding` and `renaming`.
OPEN_IN = re.compile(r"open(?:\s+(?:scoped|hiding|renaming|→|->|\([^()]*\)|(?!(?:in|open|set_option)" + AFTER + r")"
                     + NAME + r"))+\s+in" + AFTER)
SET_OPTION_IN = re.compile(r"set_option\s+" + NAME + r"\s+(?:(?!in" + AFTER + r")\S+\s+)?in" + AFTER)
GLOBAL_WORDS = (
    "instance notation notation3 infix infixl infixr prefix postfix macro macro_rules syntax "
    "elab elab_rules declare_syntax_cat unif_hint binder_predicate axiom initialize "
    "builtin_initialize export default_instance implemented_by extern").split()
GLOBAL = re.compile(BEFORE + r"(?:" + "|".join(GLOBAL_WORDS) + r")" + AFTER
                    + r"|" + BEFORE + r"attribute\s*\[\s*-")
# A pretty-printer extension (a delaborator, an unexpander, a `pp_*` attribute) changes Lean's printed text, which
# format 4 records compare: it can make a changed declaration print as the approved one.
PRETTY = re.compile(r"(?:@\[|" + BEFORE + r"attribute\s*\[)[^\]]*?" + BEFORE
                    + r"(?:delab|app_delab|app_unexpander|pp_[a-z_]+)" + AFTER)
# `rerecord --later`: any Lean code that can change how a declaration prints, searched with `git grep -E` in the
# tracked `.lean` files of a commit, comments included: delaborators, unexpanders, the pretty-printer API, `pp_*`
# attributes, Mathlib's `notation3` (which writes delaborators) and `initialize` blocks (code run at import, which
# can register any of them). Case-sensitive, so that `FaceSideLabel` is not read as `delab`.
PRINTER_CODE = (r"delab|Delab|DELAB|unexpand|Unexpand|PrettyPrinter|notation3|(^|[^A-Za-z0-9_.])pp_[a-z]"
                r"|^[[:space:]]*(builtin_)?initialize([[:space:]]|$)")
# What `strip_code` matches at a position: the character before a raw string or character
# literal (which must not continue a name), the opening of a raw string, a character literal.
NAME_CHAR = re.compile(r"[\w'!?.]")
RAW_OPEN = re.compile(r'r(#*)"')
CHAR = re.compile(r"'(?:\\.[^']*|[^\\'])'")
IMPORT = re.compile(r"^[ \t]*(?:public[ \t]+)?(?:meta[ \t]+)?import[ \t]+(?:all[ \t]+)?([^\s]+)",
                    re.M)


def blank(text):
    """Spaces in place of `text`, keeping its line breaks, so offsets and lines stay valid."""
    return re.sub(r"[^\n]", " ", text)


def strip_code(text):
    """Text with comments, string, raw string and character literals and «names» blanked,
    and the problems found.

    The result has the length and the line breaks of `text`."""
    out, problems, i, n = [], [], 0, len(text)
    while i < n:
        if text.startswith("/-", i):
            depth, j = 1, i + 2
            while j < n and depth:
                if text.startswith("/-", j):
                    depth, j = depth + 1, j + 2
                elif text.startswith("-/", j):
                    depth, j = depth - 1, j + 2
                else:
                    j += 1
            if depth:
                problems.append("a comment is opened and not closed")
            out.append(blank(text[i:j]))
            i = j
        elif text.startswith("-/", i):
            problems.append("a comment is closed that was not opened")
            out.append("  ")
            i += 2
        elif text.startswith("--", i):
            j = text.find("\n", i)
            j = n if j < 0 else j
            out.append(blank(text[i:j]))
            i = j
        elif text[i] == "r" and (i == 0 or not NAME_CHAR.match(text, i - 1)) and (
                m := RAW_OPEN.match(text, i)):
            close = '"' + m.group(1)
            j = text.find(close, m.end())
            if j < 0:
                problems.append("a raw string is opened and not closed")
                j = n
            else:
                j += len(close)
            out.append(blank(text[i:j]))
            i = j
        elif text[i] == "«":
            j = text.find("»", i + 1)
            if j < 0:
                problems.append("a «name» is opened and not closed")
                j = n
            else:
                j += 1
            out.append(blank(text[i:j]))
            i = j
        elif text[i] == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            if j >= n:
                problems.append("a string is opened and not closed")
            j = min(j + 1, n)
            out.append(blank(text[i:j]))
            i = j
        elif text[i] == "'" and (i == 0 or not NAME_CHAR.match(text, i - 1)) and (
                m := CHAR.match(text, i)):
            out.append(blank(m.group(0)))
            i = m.end()
        else:
            out.append(text[i])
            i += 1
    return "".join(out), problems


def hole_spans(text):
    """(start, end) of each hole of `text`: a `sorry` token in code with the blanks before it."""
    spans = []
    for m in SORRY.finditer(strip_code(text)[0]):
        start = m.start()
        while start and text[start - 1] in " \t":
            start -= 1
        spans.append((start, m.end()))
    return spans


def fill_problems(fill):
    """Why a filled hole is not proof text only, or an empty list."""
    code, problems = strip_code(fill)
    # `scoped`, `hiding` and `renaming` after `open` are part of a scoped `open … in`.
    scan = code
    for m in SCOPED.finditer(code):
        if m.group(0) == "open" and (scoped := OPEN_IN.match(code, m.start())):
            scan = scan[:m.start()] + blank(scan[m.start():scoped.end()]) + scan[scoped.end():]
    for m in COMMAND.finditer(scan):
        problems.append(f"command {m.group(0)!r}")
    for m in SCOPED.finditer(code):
        scoped = (OPEN_IN if m.group(0) == "open" else SET_OPTION_IN).match(code, m.start())
        if not scoped or not code[scoped.end():].strip():
            problems.append(f"{m.group(0)!r} without `in` and the rest of the proof")
    return problems


def git(root, *args):
    try:
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def match_holes(approved, current):
    """(None, fills) if `current` is `approved` with each hole filled; else (approved line, None)."""
    spans = hole_spans(approved)
    cuts = [0] + [offset for span in spans for offset in span] + [len(approved)]
    segments = [approved[cuts[k]:cuts[k + 1]] for k in range(0, len(cuts), 2)]
    starts = [0] + [end for _, end in spans]

    def line(offset):
        return approved[:offset].count("\n") + 1

    def common_prefix(a, b):
        n = 0
        while n < min(len(a), len(b)) and a[n] == b[n]:
            n += 1
        return n

    if not current.startswith(segments[0]):
        return line(common_prefix(approved, current)), None
    if len(segments) == 1:
        return (None, []) if current == approved else (line(len(approved)), None)
    # Leftmost matching of the fixed segments decides a pattern s0 * s1 * ... * sN.
    pos, fills = len(segments[0]), []
    for i in range(1, len(segments) - 1):
        at = current.find(segments[i], pos)
        if at < 0:
            return line(starts[i]), None  # somewhere in this segment, up to the next hole
        fills.append((line(starts[i]), current[pos:at]))
        pos = at + len(segments[i])
    last = segments[-1]
    if current.endswith(last) and len(current) - len(last) >= pos:
        fills.append((line(starts[-1]), current[pos:len(current) - len(last)]))
        return None, fills
    return line(len(approved) - common_prefix(last[::-1], current[::-1])), None


def module_path(root, module):
    return root / (module.replace(".", "/") + ".lean")


def lean_name(name):
    return "`" + ".".join(part if re.fullmatch(r"[^\W\d][\w'!?]*", part) else f"«{part}»"
                          for part in name.split("."))


# Without a step limit, Lean elides parts of a large term as `⋯`, which can hide a change.
ELIDED = "⋯"

# Each entry starts with a marker line holding the full name, quoted by Lean, then the text
# printed. The nonce makes the marker impossible to forge from printed text.
PROBE = """open Lean Elab Command in
set_option pp.all true in
set_option pp.maxSteps 1000000000 in
set_option pp.deepTerms true in
#eval show CommandElabM Unit from do
  let env ← getEnv
  let lib := (← getLibDir (← findSysroot)).toString
  let names := env.allImportedModuleNames
  let mut kind : Std.HashMap ModuleIdx Bool := {{}}  -- true: project, false: dependency
  let mut oleans : Std.HashMap ModuleIdx String := {{}}
  for m in names do
    let olean := (← findOLean m).toString
    if let some i := env.getModuleIdx? m then
      if !olean.startsWith lib then
        kind := kind.insert i ((olean.splitOn "/.lake/packages/").length == 1)
        oleans := oleans.insert i olean
  let mut todo : Array Name := #[{decls}]
  let mut seen : NameSet := {{}}
  let mut depMods : Std.HashSet ModuleIdx := {{}}
  let mut out : Array (String × MessageData) := #[]
  while h : todo.size > 0 do
    let c := todo.back
    todo := todo.pop
    if seen.contains c then continue
    seen := seen.insert c
    let some info := env.find? c | throwError m!"unknown declaration {{c}}"
    let place := (env.getModuleIdxFor? c).bind kind.get?
    if place == some false then
      if let some i := env.getModuleIdxFor? c then depMods := depMods.insert i
    if place != some true then
      -- A dependency's declaration: follow it to find the modules to hash, print nothing.
      if place == none then continue
    else
      out := out.push (c.toString ++ " :", m!"[freeze {nonce}] {{c.toString.quote}} :\\n[freeze] {{c}} : {{info.type}}")
    let mut used := info.type.getUsedConstants
    match info with
    | .defnInfo d =>
      if place == some true then
        out := out.push (c.toString ++ " :=", m!"[freeze {nonce}] {{c.toString.quote}} :=\\n[freeze] {{c}} := {{d.value}}")
      used := used ++ d.value.getUsedConstants
    | .opaqueInfo d =>
      if place == some true then
        out := out.push (c.toString ++ " :=", m!"[freeze {nonce}] {{c.toString.quote}} :=\\n[freeze] {{c}} := {{d.value}}")
      used := used ++ d.value.getUsedConstants
    | .inductInfo d => used := used ++ d.ctors.toArray
    | .ctorInfo d => used := used.push d.induct
    | _ => pure ()
    for u in used do
      if !seen.contains u then todo := todo.push u
  let sorted := out.qsort (fun a b => a.1 < b.1)
  let mods : Array MessageData := depMods.toArray.map (fun i => m!"[olean {nonce}] {{names[i]!}} {{oleans.getD i ""}}")
  logInfo (MessageData.joinSep ((sorted.map (·.2)).toList ++ mods.toList) "\\n")
"""

# Format 5's probe, for `record`, `check` and `check-many`: for each group of declarations (one group per record,
# with the record's own modules), the walk of PROBE, each entry written as the structure of its `Expr`, which no
# delaborator or other imported module can change. A root declaration declared outside the import closure of its
# group's modules is reported missing, as an import of those modules alone would miss it. Shared subterms are
# written once and referred to by number (in the order their writing ends), and `mdata` is skipped.
PROBE5 = r"""open Lean in
def frzBI : BinderInfo → String
  | .default => ""
  | .implicit => "i"
  | .strictImplicit => "s"
  | .instImplicit => "c"

open Lean in
partial def frzLevel : Level → String
  | .zero => "0"
  | .succ l => "s(" ++ frzLevel l ++ ")"
  | .max a b => "m(" ++ frzLevel a ++ "," ++ frzLevel b ++ ")"
  | .imax a b => "i(" ++ frzLevel a ++ "," ++ frzLevel b ++ ")"
  | .param n => "p" ++ n.toString.quote
  | .mvar _ => "?"

structure FrzKey where
  e : Lean.Expr

instance : BEq FrzKey := ⟨fun a b => a.e.equal b.e⟩
instance : Hashable FrzKey := ⟨fun a => hash a.e⟩

abbrev FrzM := StateM (Std.HashMap FrzKey Nat × Array String)

def frzEmit (s : String) : FrzM Unit :=
  modify fun (m, out) => (m, out.push s)

open Lean in
partial def frzGo (e : Expr) : FrzM Unit := do
  let shared := e.isApp || e.isLambda || e.isForall || e.isLet || e.isProj
  if shared then
    if let some i := (← get).1.get? ⟨e⟩ then
      frzEmit s!"R{i};"
      return
  match e with
  | .bvar i => frzEmit s!"B{i};"
  | .fvar _ => frzEmit "F;"
  | .mvar _ => frzEmit "M;"
  | .sort u => frzEmit ("S" ++ frzLevel u ++ ";")
  | .const n us => frzEmit ("C" ++ n.toString.quote ++ "{" ++ ",".intercalate (us.map frzLevel) ++ "};")
  | .app f a => do frzEmit "A("; frzGo f; frzGo a; frzEmit ")"
  | .lam n t b bi => do frzEmit ("L" ++ n.toString.quote ++ frzBI bi ++ "("); frzGo t; frzGo b; frzEmit ")"
  | .forallE n t b bi => do frzEmit ("P" ++ n.toString.quote ++ frzBI bi ++ "("); frzGo t; frzGo b; frzEmit ")"
  | .letE n t v b nd => do
    frzEmit ("Z" ++ n.toString.quote ++ (if nd then "n" else "d") ++ "("); frzGo t; frzGo v; frzGo b; frzEmit ")"
  | .lit (.natVal n) => frzEmit s!"N{n};"
  | .lit (.strVal s) => frzEmit ("T" ++ s.quote ++ ";")
  | .mdata _ b => frzGo b
  | .proj s i b => do frzEmit ("J" ++ s.toString.quote ++ s!"{i}("); frzGo b; frzEmit ")"
  if shared then
    modify fun (m, out) => (m.insert ⟨e⟩ m.size, out)

open Lean in
def frzExpr (e : Expr) : String :=
  let (_, (_, out)) := (frzGo e).run ({}, #[])
  String.join out.toList

open Lean Elab Command in
#eval show CommandElabM Unit from do
  let env ← getEnv
  let lib := (← getLibDir (← findSysroot)).toString
  let names := env.allImportedModuleNames
  let mut kind : Std.HashMap ModuleIdx Bool := {}  -- true: project, false: dependency
  let mut oleans : Std.HashMap ModuleIdx String := {}
  for m in names do
    let olean := (← findOLean m).toString
    if let some i := env.getModuleIdx? m then
      if !olean.startsWith lib then
        kind := kind.insert i ((olean.splitOn "/.lake/packages/").length == 1)
        oleans := oleans.insert i olean
  let groups : Array (Array Name × Array Name) := #[@@GROUPS@@]
  let modData := env.header.moduleData
  let mut out : Array String := #["[fbegin @@NONCE@@]"]
  let mut printed : NameSet := {}
  for g in [:groups.size] do
    let (mods, roots) := groups[g]!
    -- The import closure of this record's own modules: its declarations must come from it.
    let mut closure : Std.HashSet ModuleIdx := {}
    let mut stack : Array Name := mods
    while h : stack.size > 0 do
      let m := stack.back
      stack := stack.pop
      if let some i := env.getModuleIdx? m then
        if !closure.contains i then
          closure := closure.insert i
          for imp in modData[i]!.imports do
            stack := stack.push imp.module
    let mut missing : Array Name := #[]
    for r in roots do
      match env.getModuleIdxFor? r with
      | some i => if !closure.contains i then missing := missing.push r
      | none => missing := missing.push r
    if h : missing.size > 0 then
      out := out.push s!"[gmissing @@NONCE@@] {g} {missing[0].toString.quote}"
      continue
    let mut todo : Array Name := roots
    let mut seen : NameSet := {}
    let mut depMods : Std.HashSet ModuleIdx := {}
    while h : todo.size > 0 do
      let c := todo.back
      todo := todo.pop
      if seen.contains c then continue
      seen := seen.insert c
      let some info := env.find? c | throwError m!"unknown constant {c}"
      let place := (env.getModuleIdxFor? c).bind kind.get?
      if place == some false then
        if let some i := env.getModuleIdxFor? c then depMods := depMods.insert i
      if place != some true then
        if place == none then continue
      else
        out := out.push s!"[gkey @@NONCE@@] {g} {c.toString.quote} :"
        if !printed.contains c then
          out := out.push s!"[f5 @@NONCE@@] {c.toString.quote} : {frzExpr info.type}"
      let mut used := info.type.getUsedConstants
      match info with
      | .defnInfo d =>
        if place == some true then
          out := out.push s!"[gkey @@NONCE@@] {g} {c.toString.quote} :="
          if !printed.contains c then
            out := out.push s!"[f5 @@NONCE@@] {c.toString.quote} := {frzExpr d.value}"
        used := used ++ d.value.getUsedConstants
      | .opaqueInfo d =>
        if place == some true then
          out := out.push s!"[gkey @@NONCE@@] {g} {c.toString.quote} :="
          if !printed.contains c then
            out := out.push s!"[f5 @@NONCE@@] {c.toString.quote} := {frzExpr d.value}"
        used := used ++ d.value.getUsedConstants
      | .inductInfo d => used := used ++ d.ctors.toArray
      | .ctorInfo d => used := used.push d.induct
      | _ => pure ()
      if place == some true then printed := printed.insert c
      for u in used do
        if !seen.contains u then todo := todo.push u
    for i in depMods.toArray do
      out := out.push s!"[golean @@NONCE@@] {g} {names[i]!} {oleans.getD i ""}"
  out := out.push "[gend @@NONCE@@]"
  IO.println (String.intercalate "\n" out.toList)
"""

# The fingerprint written in format 5 records: a later change of the serialization gets a new name.
FINGERPRINT = "expr-v1"


def lake_command(lake, *args):
    # `-R` elaborates the (verified) configuration files instead of a cached build of them.
    return [lake, "-R", *args]


def run_lean(root, probe, lake, exact=False):
    """Lean's standard output for the probe file. With EXACT, the bytes decoded as they are, with no newline
    translation (format 5): only `\\n` then separates lines."""
    with tempfile.NamedTemporaryFile("w", suffix=".lean", delete=False, encoding="utf-8") as f:
        f.write(probe)
    try:
        if exact:
            done = subprocess.run(lake_command(lake, "env", "lean", f.name), cwd=root, capture_output=True)
            out, err = done.stdout.decode("utf-8", "surrogateescape"), done.stderr.decode("utf-8", "replace")
        else:
            done = subprocess.run(lake_command(lake, "env", "lean", f.name), cwd=root,
                                  capture_output=True, text=True, encoding="utf-8", errors="replace")
            out, err = done.stdout, done.stderr
    except OSError as error:
        raise RuntimeError(str(error))
    finally:
        Path(f.name).unlink()
    if done.returncode != 0:
        raise RuntimeError((out + err).strip()[-2000:])
    return out


def build(root, modules, lake):
    """Build the modules with Lake, so the check never reads stale `.olean` files; or raise."""
    try:
        done = subprocess.run(lake_command(lake, "build", *modules), cwd=root, capture_output=True,
                              text=True, encoding="utf-8", errors="replace")
    except OSError as error:
        raise RuntimeError(str(error))
    if done.returncode != 0:
        raise RuntimeError((done.stdout + done.stderr).strip()[-2000:])


def unquote(text):
    """The Lean string literal at the start of `text`, decoded, and the rest; or raise."""
    if not text.startswith('"'):
        raise ValueError("no quoted name")
    out, i = [], 1
    simple = {"n": "\n", "t": "\t", "\\": "\\", '"': '"', "'": "'", "r": "\r", "0": "\0"}
    while i < len(text):
        c = text[i]
        if c == '"':
            return "".join(out), text[i + 1:]
        if c == "\\":
            e = text[i + 1]
            if e in simple:
                out.append(simple[e]); i += 2
            elif e == "x":
                out.append(chr(int(text[i + 2:i + 4], 16))); i += 4
            elif e == "u":
                close = text.index("}", i)
                out.append(chr(int(text[i + 3:close], 16))); i = close + 1
            else:
                raise ValueError(f"unknown escape \\{e}")
        else:
            out.append(c); i += 1
    raise ValueError("unterminated quoted name")


def probe_output(root, modules, decls, lake):
    """(entries, dependency .olean paths) printed by the probe; or raise RuntimeError.

    entries maps 'name :' and 'name :=' (full names) to the printed text."""
    nonce = os.urandom(8).hex()
    probe = "import Lean\n" + "".join(f"import {m}\n" for m in modules) + PROBE.format(
        nonce=nonce, decls=", ".join(lean_name(d) for d in decls))
    output = run_lean(root, probe, lake)
    found, oleans, key = {}, {}, None
    marker, olean = f"[freeze {nonce}] ", f"[olean {nonce}] "
    for line in output.splitlines():
        if line.startswith(marker):
            try:
                name, rest = unquote(line[len(marker):])
            except (ValueError, IndexError):
                raise RuntimeError(f"unreadable probe line: {line[:200]}")
            key = name + (" :=" if rest == " :=" else " :")
            if key in found:
                raise RuntimeError(f"two printed entries for {key!r}")
            found[key] = None
        elif line.startswith(olean):
            module, _, path = line[len(olean):].partition(" ")
            oleans[module] = path
            key = None
        elif key:
            found[key] = line if found[key] is None else found[key] + "\n" + line
    return found, oleans


def probe5_output(root, groups, lake):
    """For each group (modules, declarations), one per record, its (entries, dependency .olean paths) in format 5,
    or a RuntimeError when a root declaration is not declared in the group's own modules: one Lean session for all.
    Raise RuntimeError when the session fails (an import or elaboration error) or its output is unreadable."""
    nonce = os.urandom(8).hex()
    modules = list(dict.fromkeys(m for mods, _ in groups for m in mods))
    probe = "import Lean\n" + "".join(f"import {m}\n" for m in modules) + PROBE5.replace(
        "@@NONCE@@", nonce).replace("@@GROUPS@@", ", ".join(
            "(#[" + ", ".join(lean_name(m) for m in mods) + "], #[" + ", ".join(lean_name(d) for d in decls) + "])"
            for mods, decls in groups))
    output = run_lean(root, probe, lake, exact=True)
    entries, keys, oleans, missing = {}, {}, {}, {}
    begun = ended = False
    try:
        for line in output.split("\n"):
            if line == f"[fbegin {nonce}]":
                begun = True
            elif line == f"[gend {nonce}]":
                ended = True
            elif line.startswith(f"[f5 {nonce}] "):
                text = line[len(f"[f5 {nonce}] "):]
                name, rest = unquote(text)
                key = name + (" :=" if rest.startswith(" := ") else " :")
                if key in entries:
                    raise RuntimeError(f"two printed entries for {key!r}")
                entries[key] = text
            elif line.startswith(f"[gkey {nonce}] "):
                index, _, rest = line[len(f"[gkey {nonce}] "):].partition(" ")
                name, after = unquote(rest)
                keys.setdefault(int(index), []).append(name + (" :=" if after == " :=" else " :"))
            elif line.startswith(f"[golean {nonce}] "):
                index, _, rest = line[len(f"[golean {nonce}] "):].partition(" ")
                module, _, path = rest.partition(" ")
                oleans.setdefault(int(index), {})[module] = path
            elif line.startswith(f"[gmissing {nonce}] "):
                index, _, rest = line[len(f"[gmissing {nonce}] "):].partition(" ")
                missing[int(index)] = unquote(rest)[0]
    except (ValueError, IndexError) as error:
        raise RuntimeError(f"unreadable probe output: {error}")
    if not (begun and ended):
        raise RuntimeError("incomplete probe output (no begin or end line)")
    results = []
    for group in range(len(groups)):
        if group in missing:
            results.append(RuntimeError(f"{missing[group]} is not declared in the record's modules "
                                        f"({', '.join(groups[group][0])}) or in their imports"))
            continue
        found = {}
        for key in keys.get(group, []):
            if key not in entries:
                raise RuntimeError(f"no printed entry for {key!r}")
            found[key] = entries[key]
        results.append((found, oleans.get(group, {})))
    return results


# The axioms a sealed proof may use; `sorryAx` (a hole) and any other axiom fail.
ALLOWED_AXIOMS = ("propext", "Classical.choice", "Quot.sound")

# One line per declaration, by its position in `decls`, then an end line: a missing line shows incomplete output.
AXIOM_PROBE = """open Lean Elab Command in
#eval show CommandElabM Unit from do
  let env ← getEnv
  let decls : Array Name := #[{decls}]
  let mut out : Array String := #[]
  for i in [:decls.size] do
    if env.contains decls[i]! then
      let names := (← collectAxioms decls[i]!).toList.map toString
      let used := String.intercalate " " names
      out := out.push s!"[axioms {nonce}] {{i}} uses: {{used}}"
    else
      out := out.push s!"[axioms {nonce}] {{i}} missing"
  logInfo (String.intercalate "\\n" (out.push "[axioms {nonce}] end").toList)
"""


def axiom_probe(modules, decls, nonce):
    return "import Lean\n" + "".join(f"import {m}\n" for m in modules) + AXIOM_PROBE.format(
        nonce=nonce, decls=", ".join(lean_name(d) for d in decls))


def axiom_results(output, decls, nonce):
    """(label, state) for each declaration, from the axiom probe's output; the state is OK or why not."""
    marker, found, ended = f"[axioms {nonce}] ", {}, False
    for line in output.splitlines():
        index, _, rest = line.partition(marker)[2].partition(" ")
        if index == "end":
            ended = True
        elif index.isdigit():
            found[int(index)] = rest
    results = []
    for i, decl in enumerate(decls):
        rest = found.get(i) if ended else None
        if rest is None:
            results.append((f"axioms of {decl}", "NO RESULT (incomplete probe output)"))
        elif rest == "missing":
            results.append((f"axioms of {decl}", "MISSING (no such declaration)"))
        else:
            used = rest.removeprefix("uses:").split()
            bad = [a for a in used if a not in ALLOWED_AXIOMS]
            results.append((f"axioms of {decl} ({', '.join(used) or 'none'})",
                            f"FORBIDDEN AXIOM ({', '.join(bad)})" if bad else "OK"))
    return results


def axiom_check(root, modules, decls, lake):
    """One Lean probe on the built MODULES: (label, state) for each declaration of DECLS."""
    nonce = os.urandom(8).hex()
    try:
        output = run_lean(root, axiom_probe(modules, decls, nonce), lake)
    except RuntimeError as error:
        last = (str(error).splitlines() or ["no output"])[-1]
        return [(f"axioms of {d}", f"NOT CHECKED (the probe failed: {last})") for d in decls]
    return axiom_results(output, decls, nonce)


def elided(text):
    """Whether Lean elided a subterm: a `⋯` outside string literals and «names»."""
    return ELIDED in re.sub(r'"(?:\\.|[^"\\])*"|«[^»]*»', "", text)


def sha(data):
    return hashlib.sha256(data).hexdigest()


CONFIG_FILES = ("lakefile.lean", "lakefile.toml", "lean-toolchain", "lake-manifest.json")


def config_state(root):
    """SHA-256 of each Lake configuration file, or None when it does not exist."""
    return {name: sha((root / name).read_bytes()) if (root / name).is_file() else None
            for name in CONFIG_FILES}


def tree_hash(directory):
    """SHA-256 of the files under `directory`, outside `.lake` and `.git`, by path and content."""
    digest = hashlib.sha256()
    for parent, dirs, names in os.walk(directory):
        dirs[:] = sorted(d for d in dirs if d not in (".lake", ".git"))
        for name in sorted(names):
            path = Path(parent) / name
            digest.update(str(path.relative_to(directory)).encode() + b"\0")
            digest.update(path.read_bytes() if path.is_file() and not path.is_symlink()
                          else os.readlink(path).encode() if path.is_symlink() else b"")
    return digest.hexdigest()


def git_state(directory):
    """(commit, fingerprint of local changes and untracked files outside `.lake`), or None."""
    head = git(directory, "rev-parse", "HEAD")
    if not head or not (directory / ".git").exists():
        return None
    try:
        status = subprocess.run(["git", "-C", str(directory), "status", "--porcelain=v1", "-z",
                                 "--untracked-files=all", "--ignored=no"], capture_output=True,
                                check=True).stdout
        diff = subprocess.run(["git", "-C", str(directory), "diff", "HEAD", "--binary", "--",
                               ".", ":(exclude).lake"], capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    digest = hashlib.sha256(diff)
    for item in status.split(b"\0"):
        path = item[3:].decode(errors="replace")
        if not item or path == ".lake" or path.startswith(".lake/"):
            continue
        digest.update(item + b"\0")
        if item.startswith(b"??") and (directory / path).is_file():
            digest.update((directory / path).read_bytes())
    return head, digest.hexdigest()


def dependency_state(root):
    """Source state of each dependency of `lake-manifest.json`, by name."""
    manifest_path = root / "lake-manifest.json"
    if not manifest_path.is_file():
        return {}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    packages_dir = root / manifest.get("packagesDir", ".lake/packages")
    state = {}
    for package in manifest.get("packages", []):
        name = package.get("name")
        if package.get("type") == "path":
            directory = (root / package.get("dir", "")).resolve()
            state[name] = {"type": "path", "dir": package.get("dir"),
                           "files_sha256": tree_hash(directory) if directory.is_dir() else None}
            continue
        directory = packages_dir / name
        found = git_state(directory) if directory.is_dir() else None
        if found:
            state[name] = {"type": "git", "manifest_rev": package.get("rev"), "commit": found[0],
                           "changes_sha256": found[1]}
        else:
            state[name] = {"type": package.get("type"), "manifest_rev": package.get("rev"),
                           "commit": None,
                           "files_sha256": tree_hash(directory) if directory.is_dir() else None}
    return state


def olean_digests(root, oleans):
    """{module: SHA-256 of its .olean} for the dependency modules found by the probe."""
    return {module: sha(Path(path).read_bytes()) if Path(path).is_file() else None
            for module, path in sorted(oleans.items())}


def statement_names(root, paths):
    """Names declared in the frozen files, found lexically, for the `--decl` warning."""
    found = set()
    pattern = re.compile(BEFORE + r"(?:theorem|lemma|def|abbrev|instance|opaque|structure|class|"
                         r"inductive)\s+(" + NAME + r")")
    for path in paths:
        try:
            code = strip_code((root / path).read_text(encoding="utf-8"))[0]
        except (OSError, UnicodeDecodeError):
            continue
        found.update(m.group(1) for m in pattern.finditer(code))
    return found


def relative_path(root, path):
    """PATH as a path relative to ROOT, `/`-separated, or raise ValueError when it lies outside ROOT.

    A record keeps relative paths, so that `check --root WORKTREE` reads the worktree's files, never the checkout
    where the record was made."""
    full = (root / path).resolve() if not Path(path).is_absolute() else Path(path).resolve()
    if not full.is_relative_to(root):
        raise ValueError(f"{path} is outside the project root {root}")
    return full.relative_to(root).as_posix()


def write_record(root, out, files, holes, decls, modules, lake, extra=None, probed=None):
    """Write a format 5 record of ROOT's current state to OUT and return its summary, or raise RuntimeError.

    FILES are relative paths frozen whole; HOLES maps relative paths to their approved text (read from the
    tree unless given). PROBED, when given, is the declarations' (entries, .olean paths), already read from
    the built modules (`rerecord` reads many records in one session)."""
    head = git(root, "rev-parse", "HEAD")
    data = {"format": FORMAT,
            "recorded_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "commit": head, "clean_tree": (git(root, "status", "--porcelain") == "") if head else None,
            "files": [], "holes": [], "types": None, **(extra or {})}
    try:
        for path in files:
            data["files"].append({"path": path, "sha256": sha((root / path).read_bytes())})
        for path, text in holes.items():
            text = (root / path).read_text(encoding="utf-8") if text is None else text
            data["holes"].append({"path": path, "holes": len(hole_spans(text)), "text": text})
        data["config"] = config_state(root)
        data["dependencies"] = dependency_state(root)
    except OSError as error:
        raise RuntimeError(f"cannot read {error.filename}")
    except (UnicodeDecodeError, ValueError) as error:
        raise RuntimeError(f"cannot read a frozen file or the manifest: {error}")
    warnings = [f"dependency {name}: commit {d['commit']} is not the manifest's {d['manifest_rev']}"
                for name, d in data["dependencies"].items()
                if d.get("commit") and d.get("manifest_rev") and d["commit"] != d["manifest_rev"]]
    if decls:
        if not modules:
            raise RuntimeError("--decl needs the --module files that declare it")
        try:
            if probed is None:
                build(root, modules, lake)
            result = probe5_output(root, [(modules, decls)], lake)[0] if probed is None else probed
        except RuntimeError as error:
            raise RuntimeError(f"cannot build or read the declarations:\n{error}")
        if isinstance(result, Exception):
            raise RuntimeError(str(result))
        found, oleans = result
        data["types"] = {"fingerprint": FINGERPRINT, "modules": modules, "decls": decls,
                         "entries": len(found), "serialized_characters": sum(len(t) for t in found.values()),
                         "sha256": {k: sha(t.encode()) for k, t in found.items()},
                         "dependency_oleans": olean_digests(root, oleans)}
        absent = [m for m, d in data["types"]["dependency_oleans"].items() if d is None]
        if absent:
            raise RuntimeError(f"dependency .olean files not found: {absent[:5]}")
    frozen_names = {d.split(".")[-1] for d in decls}
    unfrozen = sorted(n for n in statement_names(root, list(holes) + list(files))
                      if n.split(".")[-1] not in frozen_names)
    if unfrozen:
        warnings.append("declared in a frozen file but not passed with --decl, so frozen by text "
                        f"only: {', '.join(unfrozen[:20])}")
    text = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
    Path(out).write_text(text, encoding="utf-8")
    return {"recorded": str(out), "record_sha256": sha(text.encode()), "format": FORMAT, "commit": head,
            "clean_tree": data["clean_tree"], "files": list(files),
            "holes": {h["path"]: h["holes"] for h in data["holes"]}, "decls": list(decls),
            "declarations_frozen": len({k.rsplit(" ", 1)[0] for k in data["types"]["sha256"]}) if data["types"] else 0,
            "dependency_oleans": len(data["types"]["dependency_oleans"]) if data["types"] else 0,
            "dependencies": len(data["dependencies"]), "warnings": warnings}


def refuse_out_inside(root, out):
    # A worker can write anywhere in the project: the record that checks its work must be out of its reach.
    if Path(out).resolve().is_relative_to(root):
        print(f"--out {out} is inside the project: keep the record outside it", file=sys.stderr)
        return True
    return False


def no_manifest_yet(root):
    if any((root / name).is_file() for name in ("lakefile.lean", "lakefile.toml")) \
            and not (root / "lake-manifest.json").is_file():
        # The first build creates it, and `check` would then see the configuration changed.
        print("lake-manifest.json does not exist yet: run `lake build` once, then record", file=sys.stderr)
        return True
    return False


def record(args):
    if not (args.file or args.holes or args.decl):
        # A record with no target would make `check` pass while checking no statement.
        print("nothing to freeze: give --file, --holes or --decl", file=sys.stderr)
        return 2
    root = Path(args.root).resolve()
    if refuse_out_inside(root, args.out) or no_manifest_yet(root):
        return 2
    try:
        files = [relative_path(root, p) for p in args.file]
        holes = {relative_path(root, p): None for p in args.holes}
        summary = write_record(root, args.out, files, holes, args.decl, args.module, args.lake)
    except (ValueError, RuntimeError) as error:
        print(f"not recorded: {error}", file=sys.stderr)
        return 2
    print(json.dumps(summary, ensure_ascii=False))
    return 0


def printer_code(root, commit):
    """The lines of COMMIT's tracked `.lean` files that match PRINTER_CODE (empty when none), or raise
    RuntimeError when Git cannot search that commit."""
    try:
        done = subprocess.run(["git", "-C", str(root), "grep", "-I", "-n", "-E", PRINTER_CODE, commit, "--",
                               "*.lean"], capture_output=True, text=True)
    except OSError as error:
        raise RuntimeError(f"cannot run git grep: {error}")
    if done.returncode == 1:
        return []
    if done.returncode != 0:
        raise RuntimeError(f"cannot search the commit {commit}: {done.stderr.strip()[:200]}")
    return done.stdout.splitlines()


def untracked_lean(root):
    """The untracked or ignored `.lean` files of the worktree, outside `.lake`: a commit does not hold them, yet
    a module can import them."""
    try:
        done = subprocess.run(["git", "-C", str(root), "ls-files", "--others", "-z", "--", "*.lean",
                               ":(exclude).lake", ":(exclude,glob)**/.lake/**"], capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError) as error:
        raise RuntimeError(f"cannot list the untracked files: {error}")
    return [p for p in done.stdout.decode(errors="replace").split("\0") if p and ".lake" not in Path(p).parts]


def later_problems(root, head, commit, cache):
    """Why a record made at COMMIT cannot be replaced at HEAD, a later commit; empty when it can.

    The older record compares Lean's printed text. Its check at HEAD shows that HEAD's declarations print as the
    approved ones did, and that the Lake configuration and every dependency's sources are the recorded ones. When
    neither commit's own `.lean` files hold code that can change printing, both were printed by the same code,
    so HEAD's declarations are the approved ones and their structure can be recorded at HEAD."""
    problems = []
    if git(root, "merge-base", "--is-ancestor", commit, head) is None:
        problems.append(f"the record's commit {commit} is not an ancestor of the worktree's commit {head} "
                        "(or is unknown here)")
        return problems
    for at in (commit, head):
        try:
            found = cached(cache, ("printer", at), lambda at=at: printer_code(root, at))
        except RuntimeError as error:
            problems.append(str(error))
            continue
        if found:
            problems.append(f"code that can change how Lean prints, at {at[:12]}: " + "; ".join(found[:3])
                            + (f" (and {len(found) - 3} more)" if len(found) > 3 else ""))
    return problems


def rerecord(args):
    """Write the format 5 record of older records, in a clean worktree at their commit or, with --later, at a
    later commit.

    Each older record must pass there first. At its own commit the worktree then holds the approved state. At a
    later commit (--later), its commit must be an ancestor of the worktree's, and neither commit may hold code that
    can change printing (`later_problems`); its printed declarations then match the approved ones under the same
    printing code. Files frozen whole keep their digests (the check just compared them), holes keep the older
    record's approved text, and the declarations are fingerprinted afresh, in one Lean session per chunk of
    records. At a later commit the new record must read the same declarations as the older one. Both records'
    SHA-256 are printed, for the user. Exit 0 when every record is replaced, 1 when one failed its check, 2 when
    one was refused before."""
    root = Path(args.root).resolve()
    paths = list(dict.fromkeys(args.records))
    if refuse_out_inside(root, args.out):
        return 2
    head = git(root, "rev-parse", "HEAD")
    if not head:
        print(f"{root} is not a Git worktree", file=sys.stderr)
        return 2
    if git(root, "status", "--porcelain", "--untracked-files=no"):
        print("the worktree has changes to tracked files: use a clean worktree", file=sys.stderr)
        return 2
    try:
        stray = untracked_lean(root)
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        return 2
    if stray:
        print(f"the worktree has untracked or ignored .lean files, which its commit does not hold: "
              f"{', '.join(stray[:5])}", file=sys.stderr)
        return 2
    if len(paths) > 1 or Path(args.out).is_dir():
        targets = {path: Path(args.out) / Path(path).name for path in paths}
        if len(set(targets.values())) < len(paths):
            print("two older records have the same file name: convert them into separate folders",
                  file=sys.stderr)
            return 2
    else:
        targets = {paths[0]: Path(args.out)}
    existing = [str(t) for t in targets.values() if t.exists()]
    if existing:
        print(f"a new record would overwrite {', '.join(existing[:5])}: a record is never overwritten",
              file=sys.stderr)
        return 2
    if len(paths) > 1:
        Path(args.out).mkdir(parents=True, exist_ok=True)
    cache, ready, refused, failed = {}, [], {}, {}
    for path in paths:
        try:
            raw, old = load_record(path)
        except (OSError, ValueError) as error:
            refused[path] = f"cannot read the record: {error}"
            continue
        if not isinstance(old, dict):
            refused[path] = "not a record"
            continue
        version, commit = old.get("format", 1), old.get("commit")
        frozen = [f.get("path", "") for f in old.get("files", [])] + [h.get("path", "") for h in old.get("holes", [])]
        if version >= FORMAT:
            refused[path] = f"already format {version}: nothing to do"
        elif version < OLDEST_FORMAT:
            refused[path] = f"format {version} is no longer accepted: record again by hand from the approved revision"
        elif any(Path(p).is_absolute() for p in frozen):
            refused[path] = "holds absolute paths: record again by hand from the approved revision"
        elif not commit:
            refused[path] = "the record names no commit"
        elif commit != head and not args.later:
            refused[path] = (f"the worktree is at {head}, not at the record's commit {commit}: use "
                             f"`git worktree add --detach <dir> {commit}`, or --later in a worktree at a later "
                             "commit")
        elif commit != head and (problems := later_problems(root, head, commit, cache)):
            refused[path] = "not at a later commit: " + "; ".join(problems)
        else:
            ready.append((path, raw, old))
    # The older records' checks: one build of all their modules, then one Lean session per record (format 4 is
    # never batched), --jobs at once. If the shared build fails, each record is built and checked alone, in turn.
    union = list(dict.fromkeys(m for _, _, old in ready for m in (old.get("types") or {}).get("modules", [])))
    shared = True
    if union:
        try:
            build(root, union, args.lake)
        except RuntimeError:
            shared = False
    if ready:
        configuration_problems(root, ready[0][2], cache)  # read the tree's state once, before the threads

    def old_check(item):
        path, raw, old = item[0]
        prepared = None
        types = old.get("types")
        if shared:
            probe = None
            if types:
                try:
                    probe = probe_output(root, types["modules"], types["decls"], args.lake)
                except (RuntimeError, KeyError, TypeError) as error:
                    probe = RuntimeError(str(error))
            prepared = {"build_error": None, "probe": probe}
        try:
            return {path: check_record(root, path, args.lake, cache=cache, prepared=prepared)}
        except Exception as error:  # a malformed record fails alone, never the whole run
            return {path: ([f"cannot check the record: {type(error).__name__}: {error}", "FAIL"], False)}
    checked = run_chunks([[item] for item in ready], old_check, args.jobs if shared else 1, args.min_free_gb)
    passing = []
    for path, raw, old in ready:
        lines, passed = checked[path]
        if lines and lines[0].startswith("record sha256: ") and lines[0] != f"record sha256: {sha(raw)}":
            failed[path] = ["the record changed during the run"]
        elif not passed:
            failed[path] = lines + [("the older record does not pass at its own commit: record again by hand from "
                                     "the approved revision") if old["commit"] == head else
                                    "the older record does not pass at this later commit"]
        else:
            passing.append((path, raw, old))
    items = [(path, list(old["types"]["modules"]), list(old["types"]["decls"]))
             for path, _, old in passing if old.get("types")]
    chunks = [items[i:i + 50] for i in range(0, len(items), 50)]
    probed = run_chunks(chunks, lambda chunk: probe_records(root, chunk, args.lake), args.jobs, args.min_free_gb)
    replaced = 0
    for path, raw, old in passing:
        types = old.get("types") or {}
        later = old["commit"] != head
        result = probed.get(path) if types else None
        if types and result is None:
            result = RuntimeError("not read")
        if isinstance(result, Exception):
            failed[path] = [f"cannot read the declarations by structure: {result}"]
            continue
        if later and types and set(result[0]) != set(types.get("sha256", {})):
            # Only what the older record compared is known to be approved.
            extra_keys = sorted(set(result[0]) ^ set(types.get("sha256", {})))
            failed[path] = [f"the new record would read other declarations than the older one ({', '.join(extra_keys[:5])}): "
                            "rerecord it at its own commit"]
            continue
        replaces = {"record_sha256": sha(raw), "format": old.get("format", 1), "commit": old["commit"],
                    "at": "a later commit" if later else "its commit"}
        if later:
            replaces["printer_code"] = "none in the tracked .lean files of either commit"
            replaces["clean_tree"] = old.get("clean_tree")
        try:
            summary = write_record(root, targets[path], [f["path"] for f in old.get("files", [])],
                                   {h["path"]: h["text"] for h in old.get("holes", [])},
                                   types.get("decls", []), types.get("modules", []), args.lake,
                                   extra={"replaces": replaces}, probed=result)
        except RuntimeError as error:
            failed[path] = [f"not recorded: {error}"]
            continue
        if later and old.get("clean_tree") is False:
            summary["warnings"].append("the older record was made from a tree with uncommitted changes: the search "
                                       "for printing code read its commit, not that tree")
        print(json.dumps({**summary, "older_record": str(path), "replaces_record_sha256": sha(raw),
                          "at": replaces["at"]}, ensure_ascii=False), flush=True)
        replaced += 1
    for path, why in refused.items():
        print(f"== {path}\nrefused: {why}", file=sys.stderr)
    for path, lines in failed.items():
        print(f"== {path}\n" + "\n".join(lines), file=sys.stderr)
    if len(paths) > 1:
        print(f"rerecord: {replaced}/{len(paths)} records replaced"
              + (f"; {len(failed)} failed" if failed else "") + (f"; {len(refused)} refused" if refused else ""))
    return 0 if replaced == len(paths) else 1 if failed else 2


def global_commands(root, data):
    """Commands with a global effect in the helper modules: the project modules that a
    file with holes imports directly and that are not frozen themselves."""
    frozen = {f["path"] for f in data["files"]} | {h["path"] for h in data["holes"]}
    helpers = set()
    for frozen_holes in data["holes"]:
        try:
            helpers.update(IMPORT.findall(strip_code((root / frozen_holes["path"]).read_text(
                encoding="utf-8"))[0]))
        except (OSError, UnicodeDecodeError):
            pass
    warnings = []
    for module in sorted(helpers):
        path = module_path(root, module)
        if not path.is_file() or str(path.relative_to(root)) in frozen:
            continue
        try:
            code = strip_code(path.read_text(encoding="utf-8"))[0]
        except (OSError, UnicodeDecodeError):
            warnings.append(f"{path.relative_to(root)}: not readable as UTF-8")
            continue
        for m in GLOBAL.finditer(code):
            before = code[:m.start()].split()
            if before and before[-1] in ("local", "[local"):
                continue
            line = code[:m.start()].count("\n") + 1
            warnings.append(f"{path.relative_to(root)}:{line}: {m.group(0)!r}")
        for m in PRETTY.finditer(code):
            line = code[:m.start()].count("\n") + 1
            warnings.append(f"{path.relative_to(root)}:{line}: pretty-printer attribute {m.group(0)!r}")
    return warnings


def cached(cache, key, compute):
    """compute(), or its result (an exception included) kept in CACHE under KEY when CACHE is a dict."""
    if cache is None:
        return compute()
    if key not in cache:
        try:
            cache[key] = ("value", compute())
        except Exception as error:  # re-raised to each record, as a fresh computation would raise it
            cache[key] = ("error", error)
    kind, value = cache[key]
    if kind == "error":
        raise value
    return value


def configuration_problems(root, data, cache=None):
    """Differences in the Lake configuration and the dependencies' sources, without running Lake.

    With CACHE (`check-many`), the tree's state is read once for all the records."""
    problems = []
    try:
        now = cached(cache, "config", lambda: config_state(root))
    except OSError as error:
        return [f"cannot read {error.filename}"]
    for name in CONFIG_FILES:
        if now[name] != data["config"].get(name):
            what = ("added" if data["config"].get(name) is None else
                    "removed" if now[name] is None else "changed")
            problems.append(f"{name} {what}")
    if problems:
        return problems  # the manifest may differ: do not read the dependencies from it
    try:
        deps = cached(cache, "dependencies", lambda: dependency_state(root))
    except (OSError, ValueError, UnicodeDecodeError) as error:
        return [f"cannot read the dependencies: {error}"]
    for name in sorted(deps.keys() | data["dependencies"].keys()):
        old, new = data["dependencies"].get(name), deps.get(name)
        if old != new:
            if old is None or new is None:
                problems.append(f"dependency {name} {'added' if old is None else 'removed'}")
            else:
                fields = [k for k in old.keys() | new.keys() if old.get(k) != new.get(k)]
                problems.append(f"dependency {name}: {', '.join(sorted(fields))} changed")
    return problems


def load_record(path):
    """(raw bytes, data) of a record, or raise OSError or ValueError."""
    raw = Path(path).read_bytes()
    return raw, json.loads(raw.decode("utf-8"))


def check(args):
    lines, passed = check_record(Path(args.root).resolve(), args.record, args.lake, args.axioms, args.module)
    print("\n".join(lines))
    return 0 if passed else 1


def check_record(root, record_path, lake, axioms=(), extra_modules=(), cache=None, prepared=None):
    """The lines `check` prints for one record, and whether it passed.

    `check-many` passes CACHE (the tree's Lake configuration and dependency state, read once) and PREPARED: the
    shared build's error for this record, if any, and its result of the shared probe, so that no Lake or Lean
    process starts here. Without PREPARED, this record's modules are built and probed alone."""
    lines = []
    try:
        raw, data = load_record(record_path)
    except (OSError, ValueError) as error:
        return [f"cannot read the record: {error}", "FAIL"], False
    lines.append(f"record sha256: {sha(raw)}")
    version = data.get("format", 1)
    if version < OLDEST_FORMAT:
        return lines + [f"record format {version} (before version 2.0.0) is no longer accepted: record again "
                        "from its recorded commit, in a worktree at that commit", "FAIL"], False
    problems = configuration_problems(root, data, cache)
    if problems:
        # Stop before running Lake: the configuration or a dependency is not the frozen one.
        lines += [f"Lake configuration or dependency: CHANGED ({problem})" for problem in problems]
        return lines + ["stopped before running Lake: a legitimate update needs a new approval and a new record",
                        "FAIL"], False
    lines.append("Lake configuration and dependency sources: OK")
    results = []

    def outside(path):
        """Why a frozen path cannot be read in this tree: an absolute path would read another checkout."""
        if Path(path).is_absolute():
            return "ABSOLUTE PATH (points to the original checkout): record again"
        if not (root / path).resolve().is_relative_to(root):
            return "OUTSIDE THE ROOT"
        return None
    for frozen in data["files"]:
        if why := outside(frozen["path"]):
            results.append((frozen["path"], why))
            continue
        try:
            same = sha((root / frozen["path"]).read_bytes()) == frozen["sha256"]
            results.append((frozen["path"], "OK" if same else "CHANGED"))
        except OSError:
            results.append((frozen["path"], "NO FILE"))
    for frozen in data["holes"]:
        if why := outside(frozen["path"]):
            results.append((frozen["path"], why))
            continue
        try:
            line, fills = match_holes(frozen["text"], (root / frozen["path"]).read_text(encoding="utf-8"))
        except OSError:
            results.append((frozen["path"], "NO FILE"))
            continue
        except UnicodeDecodeError:
            results.append((frozen["path"], "CHANGED (not UTF-8)"))
            continue
        if line is not None:
            results.append((frozen["path"], f"CHANGED (outside the holes, from approved line {line} on)"))
            continue
        bad = [(at, problems) for at, fill in fills if (problems := fill_problems(fill))]
        results.append((frozen["path"], "OK" if not bad else "NOT PROOF TEXT IN A HOLE ("
                        + "; ".join(f"hole of approved line {at}: {', '.join(p[:3])}"
                                    for at, p in bad) + ")"))
    types = data.get("types")
    recorded = types["modules"] if types else []
    modules = (recorded + [m for m in extra_modules if m not in recorded]) if axioms else recorded
    build_error = None
    if prepared is not None:
        build_error = prepared.get("build_error")
    elif modules:
        try:
            build(root, modules, lake)  # once, for the frozen declarations and the axioms
        except RuntimeError as error:
            build_error = error
    if types:
        try:
            if build_error:
                raise build_error
            if prepared is not None:
                probed = prepared.get("probe")
                if probed is None:
                    raise RuntimeError("not probed")
                if isinstance(probed, Exception):
                    raise probed
                found, oleans = probed
            elif version >= 5:
                probed = probe5_output(root, [(types["modules"], types["decls"])], lake)[0]
                if isinstance(probed, Exception):
                    raise probed
                found, oleans = probed
            else:
                found, oleans = probe_output(root, types["modules"], types["decls"], lake)
            new, old = {k: sha(t.encode()) for k, t in found.items()}, types["sha256"]
            changed = sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))
            old_o, new_o = types.get("dependency_oleans", {}), olean_digests(root, oleans)
            changed += sorted(f"{m} (.olean)" for m in old_o.keys() | new_o.keys()
                              if old_o.get(m) != new_o.get(m))
            if version < 5 and any(t is None or elided(t) for t in found.values()):
                state = f"NOT EXHAUSTIVE (Lean elided part of the output: {ELIDED})"
            elif changed or not new:
                state = f"CHANGED ({', '.join(changed[:10]) or 'nothing printed'})"
            else:
                state = "OK"
        except RuntimeError as error:
            state = f"NOT BUILT OR NOT ELABORATED ({(str(error).splitlines() or ['no output'])[-1]})"
        what = "structure" if version >= 5 else "printed text"
        results.append((f"frozen declarations ({what} of types and definition values, and dependency .olean "
                        "files)", state))
    if axioms:
        why = None if modules and not build_error else \
            f"the build failed: {(str(build_error).splitlines() or ['no output'])[-1]}" if modules else \
            "no module to import: the record has none, give --module"
        results += axiom_check(root, modules, axioms, lake) if why is None else \
            [(f"axioms of {d}", f"NOT CHECKED ({why})") for d in axioms]
    if not results:
        results.append(("frozen targets", "NONE (the record freezes no file, hole or declaration)"))
    passed = all(state == "OK" for _, state in results)
    lines += [f"{path}: {state}" for path, state in results]
    lines += [f"warning: global command in a helper module: {warning}" for warning in global_commands(root, data)]
    if types and version < 5:
        lines.append("warning: format 4 record: its declarations are compared by Lean's printed text, which a "
                     "delaborator can make match a changed declaration; replace it with `freeze_check.py rerecord`, "
                     "run in a worktree at its approved commit, or with --later at a later commit")
    return lines + ["PASS" if passed else "FAIL"], passed


def free_memory_gb():
    """Memory a new process can use, in GB (macOS `vm_stat`: free, inactive and speculative pages; Linux
    `MemAvailable`), or None when it cannot be read."""
    try:
        meminfo = Path("/proc/meminfo")
        if meminfo.is_file():
            kb = int(re.search(r"^MemAvailable:\s+(\d+)", meminfo.read_text(), re.M).group(1))
            return kb / 2**20
        out = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=10).stdout
        page = int(re.search(r"page size of (\d+) bytes", out).group(1))
        pages = sum(int(re.search(rf"^Pages {kind}:\s+(\d+)", out, re.M).group(1))
                    for kind in ("free", "inactive", "speculative"))
        return pages * page / 2**30
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return None


def probe_records(root, items, lake):
    """{record path: (entries, .olean paths) or RuntimeError} for ITEMS, a list of (path, modules, decls) of
    format 5 records, in one Lean session; a session that fails (two modules that cannot be imported together,
    say) is split in two, down to single records, whose error is then their own."""
    try:
        found = probe5_output(root, [(mods, decls) for _, mods, decls in items], lake)
    except RuntimeError as error:
        if len(items) == 1:
            return {items[0][0]: error}
        half = len(items) // 2
        return {**probe_records(root, items[:half], lake), **probe_records(root, items[half:], lake)}
    return {path: result for (path, _, _), result in zip(items, found)}


def run_chunks(chunks, work, jobs, min_free_gb):
    """work(chunk) for each chunk, at most JOBS at once; a further one starts only while at least MIN_FREE_GB
    of memory is free, or when none runs (so the run always moves on). Returns the merged dictionaries."""
    from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED

    def short_of_memory():
        free = free_memory_gb()
        return free is not None and free < min_free_gb
    merged, running = {}, set()
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        for chunk in chunks:
            while running and (len(running) >= jobs or short_of_memory()):
                done, running = wait(running, timeout=10, return_when=FIRST_COMPLETED)
                for future in done:
                    merged.update(future.result())
            running.add(pool.submit(work, chunk))
        for future in running:
            merged.update(future.result())
    return merged


def check_many(args):
    """Check several records against one tree: format 5 records with one build of all their modules and one
    Lean session per chunk of them, format 4 records each alone; then each record's verdict, printed as `check`
    prints it. A format 5 record's result does not depend on the other records (its declarations are read by
    structure, within its own modules' imports); a record whose declarations fail in the batch is checked again
    alone all the same (unless --no-confirm), and that result stands."""
    root, cache = Path(args.root).resolve(), {}
    paths = list(dict.fromkeys(args.records))
    batched = []  # (path, modules, decls) of the format 5 records whose declarations the batch probes
    for path in paths:
        try:
            data = load_record(path)[1]
            types = data.get("types")
            if data.get("format", 1) >= 5 and types and not configuration_problems(root, data, cache):
                batched.append((path, list(types["modules"]), list(types["decls"])))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue  # checked alone below, where an unreadable record is reported as such
    in_batch = {item[0] for item in batched}
    build_errors = {}
    union = list(dict.fromkeys(m for _, mods, _ in batched for m in mods))
    if union:
        try:
            build(root, union, args.lake)
        except RuntimeError:  # find whose modules fail: build each record's alone
            for path, mods, _ in batched:
                try:
                    build(root, mods, args.lake)
                except RuntimeError as error:
                    build_errors[path] = error
    todo = [item for item in batched if item[0] not in build_errors]
    size = args.chunk if args.chunk > 0 else max(1, len(todo))
    chunks = [todo[i:i + size] for i in range(0, len(todo), size)]
    probed = run_chunks(chunks, lambda chunk: probe_records(root, chunk, args.lake), args.jobs, args.min_free_gb)
    verdicts, rechecked = [], 0
    for path in paths:
        try:
            if path in in_batch:
                prepared = {"build_error": build_errors.get(path), "probe": probed.get(path)}
                lines, passed = check_record(root, path, args.lake, cache=cache, prepared=prepared)
                declarations = next((l for l in lines if l.startswith("frozen declarations")), "")
                alone = not passed and not args.no_confirm and not declarations.endswith(": OK")
                if alone:  # the reference: `check` alone
                    lines, passed = check_record(root, path, args.lake, cache=cache)
                    rechecked += 1
            else:
                lines, passed = check_record(root, path, args.lake, cache=cache)
                alone = True
        except Exception as error:  # a malformed record fails alone, never the whole run
            lines, passed, alone = [f"cannot check the record: {type(error).__name__}: {error}", "FAIL"], False, True
        verdicts.append((path, lines, passed, alone))
        print(f"== {path}")
        print("\n".join(lines), flush=True)
    axioms_ok = True
    if args.axioms:
        modules = list(dict.fromkeys(union + args.module))
        why = None if modules else "no module to import: give --module"
        if modules and why is None:
            try:
                build(root, modules, args.lake)  # the --module ones too, so no stale .olean is read
            except RuntimeError as error:
                why = f"the build failed: {(str(error).splitlines() or ['no output'])[-1]}"
        results = axiom_check(root, modules, args.axioms, args.lake) if why is None else \
            [(f"axioms of {d}", f"NOT CHECKED ({why})") for d in args.axioms]
        print("== (axioms of the union of the records' modules)")
        for label, state in results:
            print(f"{label}: {state}")
        axioms_ok = all(state == "OK" for _, state in results)
    if args.results:
        with open(args.results, "a", encoding="utf-8") as out:
            for path, lines, passed, alone in verdicts:
                record_sha = lines[0].removeprefix("record sha256: ") if lines and lines[0].startswith(
                    "record sha256: ") else None
                out.write(json.dumps({"record": str(path), "record_sha256": record_sha, "pass": passed,
                                      "checked_alone": alone, "lines": lines}, ensure_ascii=False) + "\n")
            if args.axioms:
                out.write(json.dumps({"axioms": args.axioms, "pass": axioms_ok}) + "\n")
    failed = [path for path, _, passed, _ in verdicts if not passed]
    print(f"check-many: {len(verdicts) - len(failed)}/{len(verdicts)} records pass"
          + (f"; {rechecked} checked again alone" if rechecked else "")
          + ("" if axioms_ok else "; axioms: FAIL"))
    return 0 if not failed and axioms_ok else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="action", required=True)
    rec = sub.add_parser("record", help="record the approved files")
    rec.add_argument("--out", required=True, help="JSON record to write")
    rec.add_argument("--root", default=".", help="project root (default: current directory)")
    rec.add_argument("--file", action="append", default=[], metavar="PATH", help="frozen whole")
    rec.add_argument("--holes", action="append", default=[], metavar="PATH",
                     help="frozen except its `sorry` holes")
    rec.add_argument("--decl", action="append", default=[], metavar="NAME",
                     help="frozen declaration, recorded with the project declarations it uses")
    rec.add_argument("--module", action="append", default=[], metavar="MODULE",
                     help="module imported to elaborate the declarations, e.g. Project.Statements")
    rec.add_argument("--lake", default="lake", help="Lake executable")
    chk = sub.add_parser("check", help="check a tree against the record")
    chk.add_argument("record", help="JSON record written by `record`")
    chk.add_argument("--root", default=".", help="project root or worktree (default: current directory)")
    chk.add_argument("--lake", default="lake", help="Lake executable")
    chk.add_argument("--axioms", action="append", default=[], metavar="DECL",
                     help="declaration whose axioms must lie within propext, Classical.choice and Quot.sound: "
                          "the node being sealed (repeatable)")
    chk.add_argument("--module", action="append", default=[], metavar="MODULE",
                     help="with --axioms, a module to import besides the record's frozen modules")
    rr = sub.add_parser("rerecord", help="write the format 5 record of older records, in a clean worktree at "
                                          "their commit (or a later one with --later), after each passes there")
    rr.add_argument("records", nargs="+", metavar="record", help="the older records (format 4)")
    rr.add_argument("--root", required=True,
                    help="a clean worktree at the older records' commit, or at a later commit with --later")
    rr.add_argument("--out", required=True,
                    help="the new record, outside the project; with several older records, a folder where each "
                         "new record takes its older record's file name. Never overwritten")
    rr.add_argument("--later", action="store_true",
                    help="accept a worktree at a later commit, when the older record's commit is an ancestor of it "
                         "and neither commit's tracked .lean files hold code that can change printing")
    rr.add_argument("--jobs", type=int, default=1, help="Lean sessions at once (default 1)")
    rr.add_argument("--min-free-gb", type=float, default=4,
                    help="start a further session only while this much memory is free (default 4)")
    rr.add_argument("--lake", default="lake", help="Lake executable")
    many = sub.add_parser("check-many", help="check several records against one tree: one build, one Lean "
                                             "session per chunk of records, each verdict as `check` prints it")
    many.add_argument("records", nargs="+", help="JSON records written by `record`")
    many.add_argument("--root", default=".", help="project root or worktree (default: current directory)")
    many.add_argument("--lake", default="lake", help="Lake executable")
    many.add_argument("--chunk", type=int, default=50,
                      help="records per Lean session (default 50; 0: all in one)")
    many.add_argument("--jobs", type=int, default=1, help="Lean sessions at once (default 1)")
    many.add_argument("--min-free-gb", type=float, default=4,
                      help="start a further session only while this much memory is free (default 4)")
    many.add_argument("--no-confirm", action="store_true",
                      help="do not check a record that fails again alone (faster; its failure is then the batch's)")
    many.add_argument("--results", metavar="FILE", help="append one JSON line per record (verdict and lines)")
    many.add_argument("--axioms", action="append", default=[], metavar="DECL",
                      help="as for `check`, once, importing every record's modules and the --module ones")
    many.add_argument("--module", action="append", default=[], metavar="MODULE",
                      help="with --axioms, a module to import besides the records' modules")
    args = parser.parse_args()
    return {"record": record, "check": check, "check-many": check_many, "rerecord": rerecord}[args.action](args)


if __name__ == "__main__":
    sys.exit(main())
