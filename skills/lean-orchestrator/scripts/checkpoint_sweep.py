#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Checkpoint sweep: every active freeze record, and the library check, at one commit, with a fixed manifest.

    checkpoint_sweep.py init   --out DIR --root ROOT --commit REV --records RECORDS_DIR [--per-record]
                               [--library-check CMD] [--may-change GLOB]...
    checkpoint_sweep.py run    --out DIR --worktree WT [--part I/N] [--reverse] [--batch N]
                               [--jobs N] [--chunk N] [--min-free-gb G] [--lake PATH] [--wrap CMD] [--host NAME]
    checkpoint_sweep.py seed   --out DIR --worktree WT --from KEPT_WT --from-sweep KEPT_DIR
    checkpoint_sweep.py status --out DIR
    checkpoint_sweep.py valid  --out DIR --root ROOT [--commit REV]

`init` writes DIR/manifest.json, once, in a new or empty DIR outside the project. It records:
- the commit;
- this skill's `freeze_check.py` and its SHA-256 (inside the project, it must equal its version at the
  commit);
- the mode: batch (`check-many`) by default, or `--per-record` (`check` on each record, the reference mode,
  for a release);
- the library check's command, if any;
- the globs of paths that may change later without invalidating the evidence (default `.agents/*` and
  `.claude/*`);
- each record's name and SHA-256.

It copies the records of RECORDS_DIR (`*.json`, at least one) into DIR/records, and every run checks that copy,
so a sweep always reads the bytes its manifest names. A library-check command that names a path inside the main
checkout is refused: the check would read that checkout, not the worktree. So is one that holds a shell operator
(`&&`, `;`, `|`, a redirection): it runs without a shell, so put several steps in a committed script.

`run` checks, in WT, a linked worktree at the manifest's commit (`git worktree add --detach WT COMMIT`) with no
change, no untracked file and no ignored file outside `.lake` (Finder's `.DS_Store` and Python caches excepted). It checks the records of part I of N (indices i
with i % N == I in sorted order; default 0/1), in reverse order with `--reverse`, `--batch` records at a time
(default 100; `--jobs`, `--chunk` and `--min-free-gb` go to `check-many`).
- Before each batch it reloads the results, so that work another machine finished and copied in is skipped. It
  also checks again the worktree's HEAD and state and the checker's SHA-256.
- The library check runs once, in part 0.
- Results go to DIR/results-HOST.jsonl. Each line carries the manifest's SHA-256, the mode, and the record digest
  the check itself reported. In per-record mode that digest is the `record sha256:` line of `check`'s output,
  and the PASS line is required.
- A batch that gives no verdict (a crash, a missing tool) is recorded as not checked, not as failed.
- `--wrap` prefixes every check command, the library check's and `python3 -I freeze_check.py ...`: it must be a
  command prefix that runs the whole command after it (a project gate's semaphore wrapper, say). `lean-build`
  is not one, since it takes Lake targets only (`lean-build X` runs `lake build X`): `--wrap lean-build` fails
  both checks with argument errors. Its paths resolve from the caller's directory.

`seed`, before `run`, clones into WT the build of KEPT_WT, the worktree of the accepted sweep KEPT_DIR, so that
Lake rebuilds only what changed since. Lake's hash traces decide what is rebuilt, so the seed changes how much
is built, never what is checked. It refuses, and WT then builds cold, unless:
- KEPT_DIR is accepted, and KEPT_WT is a clean linked worktree of the same repository at its commit, with a build;
- that commit is an ancestor of the manifest's;
- no Lake or Lean process works in KEPT_WT or WT, and WT has no `.lake` yet;
- between the two commits, no `lean-toolchain`, `lake-manifest.json` or Lake file changed, at any depth, and
  nothing inside a path dependency.
It clones `.lake` and the `.lake` of each path dependency inside the project (`cp -c` on macOS, `--reflink=auto`
elsewhere; one outside the project is left alone), into temporary folders renamed once complete: a seed that
fails or is interrupted leaves no `.lake`, or a `.lake-seed-tmp` folder that `run` refuses. Before the rename it
removes from `.lake/build` the files of every module with no `.lean` file at the manifest's commit, so that no
stale `.olean` can satisfy an import: a module `A.B` keeps its files when a tracked path ends with `A/B.lean` (a
library's `srcDir` is a prefix), which can only keep a module that has a source. A build holding `.olean` files
outside `.lake/build/lib/lean` (another Lake layout) is refused. It writes DIR/seed.json last: both commits, the
kept worktree, the seed's manifest digest, what it cloned and removed.

`status` accepts the checkpoint (exit 0) when, over the union of DIR's results files and for this manifest:
- every record passed in the manifest's mode (a per-record pass also satisfies a batch manifest);
- the library check passed with the manifest's command.

It reports conflicting results (a pass and a failure for the same record).

`valid` tells whether the evidence holds at a later commit (default HEAD). It holds only when:
- the checkpoint is accepted;
- the commit descends from the manifest's;
- every path that changed between them matches a `--may-change` glob of the manifest;
- no changed path is the freeze checker or lies inside a path dependency of `lake-manifest.json`, at either
  commit;
- the checker outside the project, if it is there, is unchanged.

A missed glob only costs a new sweep: gate integration on this, not on HEAD.

Exit codes: 0 done (`status`, `valid`: accepted); 1 not accepted, a check failed or did not run; 2 the sweep
cannot run (bad arguments, Git failing, no or unreadable manifest, a worktree or checker that does not match).
Standard library only.
"""
import argparse
import fnmatch
import hashlib
import json
import os
from pathlib import Path
import posixpath
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import time

CHECKER = Path(__file__).resolve().with_name("freeze_check.py")
DEFAULT_MAY_CHANGE = [".agents/*", ".claude/*"]
LIBRARY = "__library_check__"
SHELL_OPERATORS = {"&&", "||", "|", ";", "&", ">", ">>", "<", "2>", "2>&1"}  # refused in --library-check
MANIFEST_FORMAT = 2


class Stop(Exception):
    """The sweep cannot run (exit 2)."""


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    return sha_bytes(Path(path).read_bytes())


def git(root, *args, binary=False):
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                          env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
    if done.returncode != 0:
        raise Stop(f"git {' '.join(args)} failed: {done.stderr.decode(errors='replace').strip()[:300]}")
    return done.stdout if binary else done.stdout.decode("utf-8", "surrogateescape")


def main_checkout(root):
    """The main worktree of ROOT's repository."""
    common = Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir").strip())
    return common.parent if common.name == ".git" else common


def is_linked_worktree(root):
    git_dir = git(root, "rev-parse", "--path-format=absolute", "--git-dir").strip()
    common = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return Path(git_dir).resolve() != Path(common).resolve()


def path_dependencies(root, commit):
    """The directories of the path dependencies of `lake-manifest.json` at COMMIT, relative to the root and
    normalized (`vendor/a/../b` is `vendor/b`; one outside the project starts with `..`)."""
    try:
        manifest = json.loads(git(root, "show", f"{commit}:lake-manifest.json"))
    except (Stop, ValueError):
        return []
    found = []
    for package in manifest.get("packages", []):
        if package.get("type") == "path" and package.get("dir"):
            found.append(posixpath.normpath(Path(package["dir"]).as_posix()))
    return found


def manifest_and_digest(out):
    try:
        raw = (Path(out) / "manifest.json").read_bytes()
        manifest = json.loads(raw)
    except (OSError, ValueError) as error:
        raise Stop(f"no readable manifest in {out}: {error}")
    if manifest.get("format") != MANIFEST_FORMAT:
        raise Stop(f"manifest format {manifest.get('format')}, not {MANIFEST_FORMAT}: write a new manifest")
    return manifest, sha_bytes(raw)


def load_results(out):
    results = []
    for path in sorted(Path(out).glob("results-*.jsonl")):
        for line in path.read_text(errors="replace").splitlines():
            try:
                results.append(json.loads(line))
            except ValueError:
                pass  # a partial last line of a file copied while another machine wrote it
    return results


def ours(results, manifest, digest):
    return [r for r in results if r.get("manifest_sha256") == digest and r.get("commit") == manifest["commit"]
            and r.get("checker_sha256") == manifest["checker_sha256"]]


def passed(results, manifest, digest, name):
    for r in ours(results, manifest, digest):
        if r.get("name") != name or r.get("exit") != 0:
            continue
        if name == LIBRARY:
            if r.get("command") == manifest["library_check"]:
                return True
        elif r.get("record_sha256") == manifest["entries"][name] and (
                r.get("mode") == "check" or manifest["mode"] == "batch" and r.get("mode") == "check-many"):
            return True
    return False


def accepted(manifest, digest, results):
    """(accepted, the records missing, the failed ones, whether the library check passed)."""
    names = sorted(manifest["entries"])
    missing = [n for n in names if not passed(results, manifest, digest, n)]
    failed = sorted({r["name"] for r in ours(results, manifest, digest)
                     if r.get("exit") == 1 and r.get("name") in missing})
    library = not manifest.get("library_check") or passed(results, manifest, digest, LIBRARY)
    return not missing and library, missing, failed, library


def cmd_init(args):
    root, out = Path(args.root).resolve(), Path(args.out).resolve()
    if out.is_relative_to(root):
        raise Stop(f"--out {args.out} is inside the project: keep the sweep outside it, out of a worker's reach")
    if out.exists() and any(out.iterdir()):
        raise Stop(f"{out} is not empty: a manifest is written once, in a new folder")
    records = Path(args.records)
    if not records.is_dir():
        raise Stop(f"--records {args.records} is not a folder of records")
    files = sorted(records.glob("*.json"))
    if not files:
        raise Stop(f"--records {args.records} holds no record (*.json)")
    if any(f.stem == LIBRARY for f in files):
        raise Stop(f"a record may not be named {LIBRARY}")
    if args.library_check:
        main = main_checkout(root)
        tokens = shlex.split(args.library_check)
        operator = next((t for t in tokens if t in SHELL_OPERATORS or t.endswith(";")), None)
        if operator:
            raise Stop(f"the library check holds {operator!r}, but it runs without a shell: put its steps in a "
                       f"committed script and pass `sh <script>`")
        for token in tokens:
            if Path(token).is_absolute() and Path(token).resolve().is_relative_to(main):
                raise Stop(f"the library check names {token}, inside the main checkout: write it relative to the "
                           f"worktree (for example `python3 scripts/check.py`)")
    commit = git(root, "rev-parse", "--verify", f"{args.commit}^{{commit}}").strip()
    checker_in_project = CHECKER.resolve().is_relative_to(main_checkout(root))
    if checker_in_project:  # the manifest must not pin an uncommitted change of the checker
        relative = CHECKER.resolve().relative_to(main_checkout(root)).as_posix()
        committed = subprocess.run(["git", "-C", str(root), "show", f"{commit}:{relative}"], capture_output=True)
        if committed.returncode != 0 or sha_bytes(committed.stdout) != sha_file(CHECKER):
            raise Stop(f"{relative} differs from its version at {commit[:12]}: run the sweep with the checker of "
                       f"that commit")
    manifest = {"format": MANIFEST_FORMAT, "commit": commit, "checker": str(CHECKER),
                "checker_sha256": sha_file(CHECKER),
                "checker_path": CHECKER.resolve().relative_to(main_checkout(root)).as_posix()
                if checker_in_project else None,
                "mode": "per-record" if args.per_record else "batch", "library_check": args.library_check,
                "may_change": args.may_change or DEFAULT_MAY_CHANGE,
                "entries": {f.stem: sha_file(f) for f in files},
                "created": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    (out / "records").mkdir(parents=True, exist_ok=True)
    for f in files:
        shutil.copy2(f, out / "records" / f.name)
    tmp = out / ".manifest.json.tmp"
    tmp.write_text(json.dumps(manifest, indent=1) + "\n")
    os.replace(tmp, out / "manifest.json")
    print(f"manifest: {len(files)} records at {commit[:12]}, mode {manifest['mode']}, checker "
          f"{manifest['checker_sha256'][:16]}" + (f", library check: {args.library_check}" if args.library_check
                                                  else "") + f"; may change: {', '.join(manifest['may_change'])}")
    return 0


def harmless(path):
    """An ignored path that no build or check reads: the build folder, Finder's and Python's caches."""
    parts = path.rstrip("/").split("/")
    return ".lake" in parts or parts[-1] == ".DS_Store" or "__pycache__" in parts


def worktree_problem(wt, manifest, checker=True):
    """Why WT cannot be used for this manifest, or None (CHECKER: also require the manifest's freeze checker)."""
    if not is_linked_worktree(wt):
        return "it is the main checkout: use a linked worktree (`git worktree add --detach WT COMMIT`)"
    head = git(wt, "rev-parse", "HEAD").strip()
    if head != manifest["commit"]:
        return f"it is at {head[:12]}, not at the manifest's {manifest['commit'][:12]}"
    status = git(wt, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignored")
    stray = [entry[3:] for entry in status.split("\0") if entry and not (entry.startswith("!! ") and harmless(entry[3:]))]
    if stray:
        return f"it has changes, untracked or ignored files outside .lake: {', '.join(stray[:10])}"
    if checker and sha_file(CHECKER) != manifest["checker_sha256"]:
        return "freeze_check.py differs from the manifest's"
    return None


def append(out, host, entry):
    with open(Path(out) / f"results-{host}.jsonl", "a") as f:
        f.write(json.dumps(entry) + "\n")


def cmd_run(args):
    out = Path(args.out)
    manifest, digest = manifest_and_digest(out)
    try:
        part, parts = (int(x) for x in args.part.split("/"))
    except ValueError:
        raise Stop(f"--part {args.part}: expected I/N")
    if not (parts >= 1 and 0 <= part < parts):
        raise Stop(f"--part {args.part}: I must lie between 0 and N - 1")
    wt = Path(args.worktree).resolve()
    if problem := worktree_problem(wt, manifest):
        raise Stop(f"the worktree cannot be used: {problem}")
    records = out / "records"
    for name, want in manifest["entries"].items():
        path = records / f"{name}.json"
        if not path.is_file() or sha_file(path) != want:
            raise Stop(f"the sweep's copy of record {name} is missing or differs from the manifest")
    wrap = [str(Path(token).resolve()) if os.sep in token and Path(token).exists() else token
            for token in shlex.split(args.wrap)] if args.wrap else []
    host = args.host or socket.gethostname()
    logs = out / "logs"
    logs.mkdir(exist_ok=True)
    base = {"manifest_sha256": digest, "commit": manifest["commit"], "checker_sha256": manifest["checker_sha256"],
            "host": host}
    names = [n for i, n in enumerate(sorted(manifest["entries"])) if i % parts == part]
    if args.reverse:
        names.reverse()
    stamp = lambda: time.strftime("%Y-%m-%dT%H:%M:%S%z")
    failed = unchecked = 0
    results = load_results(out)
    todo = [n for n in names if not passed(results, manifest, digest, n)]
    library = bool(manifest.get("library_check")) and part == 0 and not passed(results, manifest, digest, LIBRARY)
    print(f"{len(todo)} to check" + (" and the library check" if library else ""), flush=True)
    if library:
        started = stamp()
        with open(logs / f"{LIBRARY}.{host}.{int(time.time())}.log", "w") as log:
            try:
                code = subprocess.run(wrap + shlex.split(manifest["library_check"]), cwd=wt, stdout=log,
                                      stderr=subprocess.STDOUT).returncode
            except OSError as error:
                log.write(f"cannot run the library check: {error}\n")
                code = None
        append(out, host, {**base, "name": LIBRARY, "command": manifest["library_check"], "exit": code,
                           "started": started, "ended": stamp()})
        failed += code not in (0, None)
        unchecked += code is None
        print(f"library check {code}", flush=True)
    size = 1 if manifest["mode"] == "per-record" else max(1, args.batch)
    while True:
        results = load_results(out)  # another machine's copied results count
        todo = [n for n in todo if not passed(results, manifest, digest, n)]
        if not todo:
            break
        if problem := worktree_problem(wt, manifest):
            raise Stop(f"the worktree changed during the run: {problem}")
        batch, todo = todo[:size], todo[size:]
        paths = {n: str((records / f"{n}.json").resolve()) for n in batch}
        started = stamp()
        log_path = logs / f"{batch[0]}{'' if len(batch) == 1 else f'+{len(batch) - 1}'}.{host}.{int(time.time())}.log"
        verdicts = {}
        if manifest["mode"] == "per-record":
            argv = [sys.executable, "-I", str(CHECKER), "check", paths[batch[0]], "--root", str(wt), "--lake", args.lake]
            try:
                done = subprocess.run(wrap + argv, cwd=wt, capture_output=True, text=True)
                log_path.write_text(done.stdout + done.stderr)
                lines = done.stdout.splitlines()
                reported = lines[0].removeprefix("record sha256: ") if lines and lines[0].startswith(
                    "record sha256: ") else None
                verdict = lines[-1] if lines else None
                verdicts[batch[0]] = (None if verdict not in ("PASS", "FAIL") or reported is None else
                                      0 if verdict == "PASS" and done.returncode == 0 else 1, reported)
            except OSError as error:
                log_path.write_text(f"cannot run the check: {error}\n")
                verdicts[batch[0]] = (None, None)
            mode = "check"
        else:
            with tempfile.TemporaryDirectory() as tmp:
                verdict_file = Path(tmp) / "verdicts.jsonl"
                argv = [sys.executable, "-I", str(CHECKER), "check-many", *paths.values(), "--root", str(wt),
                        "--lake", args.lake, "--jobs", str(args.jobs), "--chunk", str(args.chunk),
                        "--min-free-gb", str(args.min_free_gb), "--results", str(verdict_file)]
                try:
                    with open(log_path, "w") as log:
                        subprocess.run(wrap + argv, cwd=wt, stdout=log, stderr=subprocess.STDOUT)
                except OSError as error:
                    log_path.write_text(f"cannot run the check: {error}\n")
                lines = verdict_file.read_text().splitlines() if verdict_file.is_file() else []
            by_path = {}
            for line in lines:
                try:
                    v = json.loads(line)
                    if "record" in v:
                        by_path[v["record"]] = v
                except ValueError:
                    pass
            for name in batch:
                v = by_path.get(paths[name])
                verdicts[name] = (None, None) if v is None else (0 if v.get("pass") else 1, v.get("record_sha256"))
            mode = "check-many"
        for name in batch:
            code, reported = verdicts[name]
            if code == 0 and reported != manifest["entries"][name]:
                code = 1  # the check passed other bytes than the manifest's
            append(out, host, {**base, "name": name, "record_sha256": reported, "mode": mode, "exit": code,
                               "log": str(log_path), "started": started, "ended": stamp()})
            failed += code == 1
            unchecked += code is None
            print(f"{name} {'not checked' if code is None else code}", flush=True)
    print("part done" + (f": {failed} failed" if failed else "") + (f", {unchecked} not checked" if unchecked else ""))
    return 1 if failed or unchecked else 0


BUILD_CONFIG = {"lean-toolchain", "lake-manifest.json", "lakefile.lean", "lakefile.toml"}


def lean_processes(folders):
    """Lake and Lean processes whose working directory lies in one of FOLDERS, read with `lsof`."""
    try:
        done = subprocess.run(["lsof", "-n", "-w", "-d", "cwd", "-F", "pcn"], capture_output=True, text=True,
                              errors="replace", timeout=300)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Stop(f"cannot read the processes' working directories with lsof: {error}")
    if not done.stdout:  # lsof exits 1 when it cannot read some processes; an empty listing proves nothing
        raise Stop(f"lsof listed no process: {done.stderr.strip()[:200]}")
    found, pid, command = [], None, ""
    for line in done.stdout.splitlines():
        tag, value = line[:1], line[1:]
        if tag == "p":
            pid, command = value, ""
        elif tag == "c":
            command = value
        elif tag == "n" and command.lower().startswith(("lake", "lean")):
            where = Path(value)
            if any(where == f or where.is_relative_to(f) for f in folders):
                found.append(f"{command} (pid {pid}, in {value})")
    return found


def clone_tree(source, target):
    """Copy the folder SOURCE to TARGET (absent), as a copy-on-write clone where the file system allows it."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fast = ["cp", "-c", "-R", "-p"] if sys.platform == "darwin" else ["cp", "-a", "--reflink=auto"]
    done = subprocess.run([*fast, str(source), str(target)], capture_output=True, text=True)
    if done.returncode != 0 and sys.platform == "darwin":  # clonefile fails across volumes: copy instead
        shutil.rmtree(target, ignore_errors=True)
        done = subprocess.run(["cp", "-R", "-p", str(source), str(target)], capture_output=True, text=True)
    if done.returncode != 0:
        shutil.rmtree(target, ignore_errors=True)
        raise Stop(f"cannot copy {source} to {target}: {done.stderr.strip()[:300]}")


def stale_artifacts(build, sources):
    """(stale modules, their files) in the Lake build folder BUILD: the modules of `lib/lean` with no `.lean` file
    among SOURCES (paths relative to the root), and their files in `lib/lean` and `ir`.

    A library's `srcDir` is a prefix of its files' paths, so a module `A.B` has a source when a path ends with
    `A/B.lean`. The `.olean` files on Lean's search path are in `lib/lean`; `ir` holds the C files.
    """
    names = set()
    for path in sources:
        if path.endswith(".lean"):
            parts = Path(path).with_suffix("").parts
            names.update(Path(*parts[i:]).as_posix() for i in range(len(parts)))
    lib = build / "lib" / "lean"
    modules = sorted({o.relative_to(lib).with_suffix("").as_posix() for o in lib.rglob("*.olean")} - names
                     if lib.is_dir() else set())
    found = []
    for module in modules:
        stem = Path(module)
        for area in (lib, build / "ir"):
            folder = area / stem.parent
            if folder.is_dir():
                found += [f for f in folder.iterdir() if f.is_file() and f.name.startswith(stem.name + ".")]
    return modules, sorted(set(found))


def cmd_seed(args):
    out = Path(args.out)
    manifest, digest = manifest_and_digest(out)
    if list(out.glob("results-*.jsonl")):
        raise Stop("this sweep's run has started: a seed goes in before `run`")
    if (out / "seed.json").exists():
        raise Stop("this sweep is already seeded")
    wt, kept = Path(args.worktree).resolve(), Path(args.from_worktree).resolve()
    if problem := worktree_problem(wt, manifest):
        raise Stop(f"the worktree cannot be used: {problem}")
    if (wt / ".lake").exists():
        raise Stop(f"{wt / '.lake'} exists: seed a fresh worktree (the seed brings .lake/packages too)")
    source, source_digest = manifest_and_digest(args.from_sweep)
    ok, missing, _, _ = accepted(source, source_digest, load_results(args.from_sweep))
    if not ok:
        raise Stop(f"the sweep {args.from_sweep} is not accepted ({len(missing)} record(s) not passed): "
                   f"seed only from an accepted checkpoint")
    if problem := worktree_problem(kept, source, checker=False):
        raise Stop(f"the kept worktree cannot seed: {problem}")
    common = lambda w: Path(git(w, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()).resolve()
    if common(kept) != common(wt):
        raise Stop("the kept worktree belongs to another repository")
    if not (kept / ".lake" / "build").is_dir():
        raise Stop(f"{kept} has no .lake/build to seed from")
    seed_commit, commit = source["commit"], manifest["commit"]
    if subprocess.run(["git", "-C", str(wt), "merge-base", "--is-ancestor", seed_commit, commit],
                      capture_output=True).returncode != 0:
        raise Stop(f"the kept build's commit {seed_commit[:12]} is not an ancestor of {commit[:12]}: build cold")
    if busy := lean_processes([kept, wt]):
        raise Stop(f"Lake or Lean is running in the kept worktree or the worktree: {'; '.join(busy[:5])}")
    fields = git(wt, "diff", "--name-status", "-z", "--no-renames", seed_commit, commit, "--").split("\0")
    changes = list(zip(fields[0::2], fields[1::2]))
    dependencies = sorted(set(path_dependencies(wt, seed_commit)) | set(path_dependencies(wt, commit)))
    config = [p for _, p in changes if Path(p).name in BUILD_CONFIG
              or any(p == d or p.startswith(d + "/") for d in dependencies)]
    if config:
        raise Stop(f"the build configuration changed since {seed_commit[:12]} ({', '.join(config[:10])}): build cold")
    build = kept / ".lake" / "build"
    other = next((o for o in build.rglob("*.olean") if not o.is_relative_to(build / "lib" / "lean")), None)
    if other is not None:
        raise Stop(f"{other} lies outside .lake/build/lib/lean (another Lake layout): build cold")
    inside = [d for d in dependencies if d != ".." and not d.startswith(("../", "/"))]
    folders = [".lake"] + [f"{d}/.lake" for d in inside if (kept / d / ".lake").is_dir()]
    if present := [f for f in folders if (wt / f).exists() or (wt / f).with_name(".lake-seed-tmp").exists()]:
        raise Stop(f"{', '.join(present)} already exist in {wt}: seed a fresh worktree")
    sources = [p for p in git(wt, "ls-tree", "-r", "-z", "--name-only", "--full-tree", commit).split("\0") if p]
    staged = []  # (temporary folder, final folder), renamed only once every copy and the cleaning succeeded
    try:
        for folder in folders:
            final = wt / folder
            temporary = final.with_name(".lake-seed-tmp")
            staged.append((temporary, final))
            clone_tree(kept / folder, temporary)
        stale_modules, stale = stale_artifacts(staged[0][0] / "build", sources)
        for f in stale:
            f.unlink()
        for temporary, final in reversed(staged):  # the root's .lake last
            os.rename(temporary, final)
    except BaseException:
        for temporary, final in staged:
            shutil.rmtree(temporary, ignore_errors=True)
            shutil.rmtree(final, ignore_errors=True)
        raise
    record = {"seed_commit": seed_commit, "seed_sweep": str(Path(args.from_sweep).resolve()),
              "seed_manifest_sha256": source_digest, "kept_worktree": str(kept), "commit": commit,
              "manifest_sha256": digest, "worktree": str(wt), "cloned": folders,
              "outside_dependencies_left_alone": [d for d in dependencies if d not in inside],
              "stale_modules": stale_modules,
              "removed_artifacts": [f.relative_to(staged[0][0]).as_posix() for f in stale],
              "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    tmp = out / ".seed.json.tmp"
    tmp.write_text(json.dumps(record, indent=1) + "\n")
    os.replace(tmp, out / "seed.json")
    print(f"seeded {wt} from {kept} ({seed_commit[:12]} -> {commit[:12]}): cloned {', '.join(folders)}"
          + (f"; removed the files of {len(stale_modules)} module(s) with no source: {', '.join(stale_modules[:10])}"
             if stale_modules else ""))
    return 0


def cmd_status(args):
    manifest, digest = manifest_and_digest(args.out)
    results = load_results(args.out)
    ok, missing, failed, library = accepted(manifest, digest, results)
    names = sorted(manifest["entries"])
    mine = ours(results, manifest, digest)
    try:
        seed = json.loads((Path(args.out) / "seed.json").read_text())
        print(f"seeded from the build at {seed['seed_commit'][:12]} ({seed['kept_worktree']})")
    except (OSError, ValueError, KeyError):
        pass
    conflicts = sorted({r["name"] for r in mine if r.get("exit") == 1}
                       & {r["name"] for r in mine if r.get("exit") == 0})
    print(f"{len(names) - len(missing)}/{len(names)} records pass at {manifest['commit'][:12]} ({manifest['mode']})"
          + ("" if not manifest.get("library_check") else
             f"; library check {'passed' if library else 'NOT passed'}")
          + f"; failed: {', '.join(failed) or 'none'}; not yet checked: {len(missing) - len(failed)}"
          + (f"; CONFLICTING results (passed and failed): {', '.join(conflicts)}" if conflicts else ""))
    return 0 if ok else 1


def cmd_valid(args):
    manifest, digest = manifest_and_digest(args.out)
    ok, missing, _, library = accepted(manifest, digest, load_results(args.out))
    if not ok:
        print(f"not valid: the checkpoint at {manifest['commit'][:12]} is not accepted ({len(missing)} record(s) "
              f"not passed{'' if library else ', library check not passed'})")
        return 1
    root = Path(args.root)
    commit = git(root, "rev-parse", "--verify", f"{args.commit}^{{commit}}").strip()
    if subprocess.run(["git", "-C", str(root), "merge-base", "--is-ancestor", manifest["commit"], commit],
                      capture_output=True).returncode != 0:
        print(f"not valid at {commit[:12]}: it does not descend from the checkpoint's commit {manifest['commit'][:12]}")
        return 1
    changed = [p for p in git(root, "diff", "--name-only", "-z", "--no-renames", manifest["commit"], commit,
                              "--").split("\0") if p]
    dependencies = set(path_dependencies(root, manifest["commit"])) | set(path_dependencies(root, commit))
    problems = []
    for path in changed:
        if manifest.get("checker_path") and path == manifest["checker_path"]:
            problems.append(f"{path} (the freeze checker)")
        elif any(path == d or path.startswith(d + "/") for d in dependencies):
            problems.append(f"{path} (inside a path dependency)")
        elif not any(fnmatch.fnmatch(path, g) for g in manifest["may_change"]):
            problems.append(path)
    if not manifest.get("checker_path"):
        checker = Path(manifest["checker"])
        if not checker.is_file() or sha_file(checker) != manifest["checker_sha256"]:
            problems.append(f"{checker} (the freeze checker, outside the project, changed)")
    if problems:
        print(f"not valid at {commit[:12]}: {len(problems)} change(s) since {manifest['commit'][:12]} outside the "
              f"allowed paths ({', '.join(manifest['may_change'])}): "
              + ", ".join(problems[:20]) + (" …" if len(problems) > 20 else ""))
        return 1
    print(f"valid at {commit[:12]}: the {len(changed)} path(s) changed since {manifest['commit'][:12]} are all "
          f"allowed ({', '.join(manifest['may_change'])})")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="action", required=True)
    i = sub.add_parser("init", help="write the manifest and copy the records")
    i.add_argument("--out", required=True, help="a new or empty folder, outside the project")
    i.add_argument("--root", required=True, help="the project's Git checkout")
    i.add_argument("--commit", required=True)
    i.add_argument("--records", required=True, help="the folder of the active freeze records (*.json)")
    i.add_argument("--per-record", action="store_true", help="`check` on each record: the reference mode")
    i.add_argument("--library-check", help="command run once in the worktree, e.g. 'python3 scripts/check.py'")
    i.add_argument("--may-change", action="append", default=[], metavar="GLOB",
                   help="a path that may change later without invalidating the evidence (repeatable; "
                        "default .agents/* and .claude/*)")
    r = sub.add_parser("run", help="check this machine's part")
    r.add_argument("--out", required=True)
    r.add_argument("--worktree", required=True, help="a clean linked worktree at the manifest's commit")
    r.add_argument("--part", default="0/1", help="I/N: this machine's part (default 0/1: all)")
    r.add_argument("--reverse", action="store_true", help="in reverse order (to help with another part)")
    r.add_argument("--batch", type=int, default=100, help="records per check-many call (default 100)")
    r.add_argument("--jobs", type=int, default=1, help="passed to check-many")
    r.add_argument("--chunk", type=int, default=50, help="passed to check-many")
    r.add_argument("--min-free-gb", type=float, default=4, help="passed to check-many")
    r.add_argument("--lake", default="lake", help="Lake executable, passed to freeze_check.py")
    r.add_argument("--wrap", help="a command prefix that runs the whole check command after it, e.g. a semaphore "
                                  "wrapper; not lean-build, which takes Lake targets only")
    r.add_argument("--host", help="this machine's name in the results file (default: the host name)")
    d = sub.add_parser("seed", help="clone an accepted checkpoint's build into the worktree, before `run`")
    d.add_argument("--out", required=True)
    d.add_argument("--worktree", required=True, help="a fresh, clean linked worktree at the manifest's commit")
    d.add_argument("--from", dest="from_worktree", required=True, help="the kept worktree of an accepted sweep")
    d.add_argument("--from-sweep", required=True, help="that accepted sweep's folder")
    s = sub.add_parser("status", help="accept the checkpoint or say what is missing")
    s.add_argument("--out", required=True)
    v = sub.add_parser("valid", help="whether the evidence holds at a later commit")
    v.add_argument("--out", required=True)
    v.add_argument("--root", required=True)
    v.add_argument("--commit", default="HEAD")
    try:
        args = parser.parse_args()
    except SystemExit as error:
        return 2 if error.code else 0
    try:
        return {"init": cmd_init, "run": cmd_run, "seed": cmd_seed, "status": cmd_status,
                "valid": cmd_valid}[args.action](args)
    except Stop as error:
        print(f"checkpoint_sweep: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
