#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
r"""Compare two versions of a paper's LaTeX source statement by statement, with a map of old lines to new.

Usage: `source_diff.py OLD.tex NEW.tex [--json]`. Run it when the paper changes after the formalization
started (a new version, a title or citation fix, a file "renamed" that may also be revised), before trusting
the formalization report's statement table and its `paper.tex:120-131` citations. Each file is read alone:
its `\input`, `\include`, `\subfile` and `\import` are listed as not followed, and a change in that list
counts as a difference.

What it compares:
- the theorem-like environments: those declared by `\newtheorem{name}{Title}`, with a shared counter
  (`\newtheorem{name}[counter]{Title}`) or a parent (`\newtheorem{name}{Title}[within]`), by
  `\spnewtheorem` or by thmtools' `\declaretheorem`. `\newtheorem*` declares an unnumbered one: it is
  compared too, outside the numbering. The amsthm names theorem, lemma, proposition, corollary,
  definition, remark, conjecture, assumption and example (starred: unnumbered) are accepted when the file
  uses them without declaring them, assumed to share the counter `theorem` (the notes say so). Proofs are
  not compared;
- the labelled displays: `equation`, `align`, `gather`, `multline`, `flalign`, `alignat`, `eqnarray`,
  their starred (unnumbered) forms and `\[ ... \]`, when they hold a `\label`. Unlabelled displays are not
  listed, but they step the equation counter.
For each it records the environment, the labels, the optional title `[...]`, the section (how many
`\section` headings, starred ones included, come before it) and the subsection within it, the printed
number predicted from the counters (`\numberwithin`, `\newaliascnt`, `\appendix`, `\setcounter`,
`\tag`, `\nonumber` and `subequations` are followed; a redefined `\thetheorem` is not, and the notes say
so) with its order among the environments that step the same counter, the line range, and the
normalized text: comments and `\label{...}` removed, blanks collapsed. Texts are compared token by token
(control sequences, words, numbers, single symbols), so a line break, an indent or a space between two
symbols is not a change.

Matching: by label first, then the rest by order (an alignment of the two sequences that keeps their
order: identical texts first, then the same environment at the same place), reported as matched by order.
Each statement is `unchanged`, `text changed` (with a word-level diff of the normalized texts,
`[-old-] {+new+}`), `label changed`, `moved` (its section, subsection or predicted number changed: a
citation by number must follow), `added` or `removed`; a statement can be both text changed and moved.
The script does not decide whether a change is notation only or substantive: a reviewer classifies each
listed change. The line map gives, for every matched statement, its old line range and its new one, to
remap the report's citations; a line outside the statements is not mapped.

It does not expand macros, follow included files, compare prose outside the statements, or know about
`verbatim`; it changes nothing. Output: text, or JSON with `--json` (every statement with its record, the
line map, the notes, the exit code and the verdict). Exit codes: 0 when every statement and labelled
display is unchanged and both files include the same files, 1 when anything differs, 2 when a file cannot
be read. Standard library only.
"""
import argparse
import bisect
import difflib
import json
from pathlib import Path
import re
import sys

DEFAULT_THEOREMS = ("theorem", "lemma", "proposition", "corollary", "definition", "remark", "conjecture",
                    "assumption", "example")
ROW_DISPLAYS = {"align", "gather", "flalign", "alignat", "xalignat", "eqnarray"}  # one number per row
ONE_DISPLAYS = {"equation", "multline"}  # one number
PLAIN_DISPLAYS = {"displaymath"}  # no number
SECTIONS = ("chapter", "section", "subsection", "subsubsection")
NOT_LETTER = r"(?![A-Za-z@])"
# What the walk reads, in order: a line break (never \[), \begin, \end, \[ and \], any other command.
TOKEN = re.compile(r"\\\\\*?|\\begin\s*\{([^{}]*)\}|\\end\s*\{([^{}]*)\}|\\[\[\]]|\\([A-Za-z@]+)(\*?)|\\.",
                   re.S)
COMMENT = re.compile(r"\\.|%[^\n]*", re.S)
TEX_COMMENT = re.compile(r"\\.|%[^\n]*(?:\n[ \t]*)?", re.S)  # TeX also drops the line break and the indent
COMMENT_ENV = re.compile(r"\\begin\s*\{comment\}.*?\\end\s*\{comment\}", re.S)
LABEL = re.compile(r"\\label\s*\{[^{}]*\}")
WORD = re.compile(r"\\[A-Za-z@]+|\\.|[^\W\d_]+|\d+|\S", re.S)
ROW = re.compile(r"\\\\\*?|\\[{}]|\\begin\s*\{[^{}]*\}|\\end\s*\{[^{}]*\}|\\.|[{}]", re.S)
TAG = re.compile(r"\\tag\*?(?=\s*\{)")
NONUMBER = re.compile(r"\\(?:nonumber|notag)" + NOT_LETTER)
INCLUDE = re.compile(r"\\(input|include|subfile|import|subimport|includefrom|subincludefrom)" + NOT_LETTER)
SHOWN = 60  # results printed per section; --json gives them all


def blank(text):
    """Spaces in place of TEXT, keeping its line breaks, so offsets and lines stay valid."""
    return re.sub(r"[^\n]", " ", text)


def blank_comments(text):
    """TEXT with its comments (an unescaped % to the end of the line, the comment environment) blanked."""
    code = COMMENT.sub(lambda m: m.group(0) if m.group(0)[0] == "\\" else blank(m.group(0)), text)
    return COMMENT_ENV.sub(lambda m: blank(m.group(0)), code)


def normalize(source):
    """(text, words) of a statement's source: comments and labels removed, blanks collapsed.

    Each word is (token, whether a blank precedes it); comparisons use the tokens only."""
    source = TEX_COMMENT.sub(lambda m: m.group(0) if m.group(0)[0] == "\\" else "", source)
    source = LABEL.sub("", COMMENT_ENV.sub(" ", source))
    text = " ".join(source.split())
    return text, [(m.group(0), m.start() > 0 and text[m.start() - 1] == " ") for m in WORD.finditer(text)]


def group(code, i, kind="{"):
    """(content, end) of the {group} or [option] that opens at I after blanks, or (None, I)."""
    j = i
    while j < len(code) and code[j] in " \t\n":
        j += 1
    if code[j:j + 1] != kind:
        return None, i
    braces = brackets = 0
    k = j
    while k < len(code):
        c = code[k]
        if c == "\\":
            k += 2
            continue
        if c == "{":
            braces += 1
        elif c == "}":
            braces -= 1
            if braces < 0:
                return None, i
            if kind == "{" and braces == 0:
                return code[j + 1:k], k + 1
        elif kind == "[" and braces == 0 and c in "[]":
            brackets += 1 if c == "[" else -1
            if brackets == 0:
                return code[j + 1:k], k + 1
        k += 1
    return None, i


def alpha(value):
    return chr(64 + value) if 1 <= value <= 26 else str(value)


def declarations(code):
    """(numbered {environment: counter}, unnumbered environments, parents {counter: parent}, aliases)."""
    numbered, unnumbered, parents, aliases = {}, set(), {}, {}
    for m in re.finditer(r"\\(?:new|spnew)theorem" + NOT_LETTER + r"\s*(\*?)", code):
        name, end = group(code, m.end())
        if not name or "#" in name:
            continue  # inside a macro definition
        name = name.strip()
        if m.group(1):
            unnumbered.add(name)
            continue
        counter, end = group(code, end, "[")
        _, end = group(code, end)  # the title
        within = None if counter else group(code, end, "[")[0]
        numbered[name] = counter.strip() if counter else name
        if within:
            parents[name] = within.strip()
    for m in re.finditer(r"\\declaretheorem" + NOT_LETTER, code):
        before, end = group(code, m.end(), "[")
        names, end = group(code, end)
        after, _ = group(code, end, "[")
        if not names or "#" in names:
            continue
        options = {}
        for part in ",".join(filter(None, (before, after))).split(","):
            key, _, value = part.partition("=")
            options[key.strip().lower()] = value.strip().strip("{}").strip()
        for name in filter(None, (n.strip() for n in names.split(","))):
            if options.get("numbered", "yes").lower() == "no":
                unnumbered.add(name)
                continue
            shared = next((options[k] for k in ("sibling", "sharenumber", "numberlike", "sharecounter")
                           if options.get(k)), None)
            numbered[name] = shared or name
            within = next((options[k] for k in ("parent", "numberwithin", "within") if options.get(k)), None)
            if within and not shared:
                parents[name] = within
    for m in re.finditer(r"\\newaliascnt" + NOT_LETTER, code):
        alias, end = group(code, m.end())
        target, _ = group(code, end)
        if alias and target:
            aliases[alias.strip()] = target.strip()
    for m in re.finditer(r"\\(numberwithin|counterwithin|counterwithout)" + NOT_LETTER + r"\s*\*?", code):
        _, end = group(code, m.end(), "[")
        counter, end = group(code, end)
        parent, _ = group(code, end)
        if counter and parent:
            if m.group(1) == "counterwithout":
                parents.pop(counter.strip(), None)
            else:
                parents[counter.strip()] = parent.strip()
    return numbered, unnumbered, parents, aliases


def read(path):
    """The text of PATH and a note when it is not UTF-8; raises OSError."""
    data = Path(path).read_bytes()
    try:
        return data.decode("utf-8"), None
    except UnicodeDecodeError:
        return data.decode("latin-1"), "not UTF-8: read as Latin-1"


def parse(path):
    """{items, includes, notes} of one file: its statements and labelled displays in order. Raises OSError."""
    text, note = read(path)
    text = text.replace("\r\n", "\n")
    code = blank_comments(text)
    notes = [note] if note else []
    breaks = [k for k, c in enumerate(text) if c == "\n"]

    def line(offset):
        return bisect.bisect_right(breaks, offset - 1) + 1

    begin = re.search(r"\\begin\s*\{document\}", code)
    start = begin.end() if begin else 0
    end = re.compile(r"\\end\s*\{document\}").search(code, start)
    stop = end.start() if end else len(code)
    numbered, unnumbered, parents, aliases = declarations(code)
    declared = set(numbered) | unnumbered
    used = {name.strip() for name in re.findall(r"\\begin\s*\{([^{}]*)\}", code[start:stop])}
    assumed = sorted(n for n in used - declared if n.rstrip("*") in DEFAULT_THEOREMS and n.count("*") <= 1)
    for name in assumed:
        if name.endswith("*"):
            unnumbered.add(name)
        else:
            numbered[name] = "theorem"
    if assumed:
        notes.append("used without a declaration in this file, assumed numbered with the counter theorem "
                     f"(starred: unnumbered): {', '.join(assumed)}")

    def resolve(counter):
        seen = set()
        while counter in aliases and counter not in seen:
            seen.add(counter)
            counter = aliases[counter]
        return counter

    chapters = re.search(r"\\chapter" + NOT_LETTER, code[start:stop]) is not None
    parent = {"subsection": "section", "subsubsection": "subsection"}
    if chapters:
        parent.update(section="chapter", equation="chapter")
    parent.update(parents)
    parent = {resolve(c): resolve(p) for c, p in parent.items() if resolve(c) != resolve(p)}
    children = {}
    for counter, above in parent.items():
        children.setdefault(above, []).append(counter)
    redefined = sorted({resolve(c) for c in numbered.values()} | {"equation", "section"})
    redefined = [c for c in redefined if re.search(r"\\(?:renewcommand\*?|def)\s*\{?\s*\\the" + re.escape(c)
                                                   + NOT_LETTER, code)]
    if redefined:
        notes.append("redefines " + ", ".join("\\the" + c for c in redefined)
                     + ": the printed numbers may differ from the predicted ones (their changes still count)")
    top = "chapter" if chapters else "section"
    value, steps, state = {}, {}, {"appendix": False, "sub": None}

    def reset(counter, seen=()):
        for child in children.get(counter, ()):
            if child not in seen:
                value[child] = 0
                reset(child, (*seen, counter))

    def step(counter):
        value[counter] = value.get(counter, 0) + 1
        steps[counter] = steps.get(counter, 0) + 1
        reset(counter)
        return steps[counter]

    def printed(counter, depth=0):
        own = value.get(counter, 0)
        if counter == "equation" and state["sub"] is not None:
            return state["sub"] + alpha(own).lower()
        own = alpha(own) if state["appendix"] and counter == top else str(own)
        above = parent.get(counter)
        return f"{printed(above, depth + 1)}.{own}" if above and depth < 8 else own

    def rows(a, b):
        """(start, end) of each row of a display body: split at \\ outside braces and inner environments."""
        depth, cuts = 0, [a]
        for m in ROW.finditer(code, a, b):
            token = m.group(0)
            if token == "{" or token.startswith("\\begin"):
                depth += 1
            elif token == "}" or token.startswith("\\end"):
                depth -= 1
            elif token.startswith("\\\\") and depth == 0 and len(token.rstrip("*")) == 2:
                cuts.append(m.end())
        bounds = list(zip(cuts, cuts[1:] + [b]))
        return bounds[:-1] if len(bounds) > 1 and not LABEL.sub("", code[bounds[-1][0]:b]).strip() else bounds

    def display_numbers(frame, at):
        """(printed numbers, order of the first) of a display, stepping the equation counter."""
        name = frame["name"]
        unnumbered_display = name.endswith("*") or name in PLAIN_DISPLAYS or name == "\\["
        bounds = rows(frame["inner"], at) if name.rstrip("*") in ROW_DISPLAYS else [(frame["inner"], at)]
        numbers, first = [], None
        for a, b in bounds:
            row = code[a:b]
            tag = TAG.search(row)
            if tag:
                numbers.append(" ".join((group(code, a + tag.end())[0] or "?").split()))
            elif not unnumbered_display and not NONUMBER.search(row):
                order = step("equation")
                first = first or order
                numbers.append(printed("equation"))
        return numbers, first

    section = {"index": 0, "sub": 0, "number": None, "title": ""}
    stack, items = [], []

    def record(kind, frame, at, after, labels, number, order, counter, title=None):
        text_, words = normalize(text[frame["inner"]:at])
        where = frame["section"]
        return {"kind": kind, "environment": frame["name"], "label": labels[0] if labels else None,
                "labels": labels, "title": title, "counter": counter, "number": number, "order": order,
                "section": where["index"], "subsection": where["sub"], "section_number": where["number"],
                "section_title": where["title"], "lines": [line(frame["at"]), line(after - 1)],
                "text": text_, "_words": words}

    def close(frame, at, after):
        if "theorem" in frame:
            labels = [label for label, direct in frame["labels"] if direct]
            items.append(record("theorem-like", frame, at, after, labels, *frame["theorem"]))
        elif frame.get("display"):
            numbers, order = display_numbers(frame, at)
            labels = [label for label, _ in frame["labels"]]
            if labels:
                items.append(record("display", frame, at, after, labels, ", ".join(numbers) or None, order,
                                    "equation" if order else None))
        elif frame["name"] == "subequations":
            value["equation"], state["sub"] = frame["saved"]

    for m in TOKEN.finditer(code, start, stop):
        token = m.group(0)
        if m.group(1) is not None or token == "\\[":
            name = m.group(1).strip() if m.group(1) is not None else "\\["
            frame = {"name": name, "at": m.start(), "inner": m.end(), "labels": [], "section": dict(section)}
            if name in numbered or name in unnumbered:
                title = group(code, m.end(), "[")[0]
                title = " ".join(title.split()) if title is not None else None
                counter = resolve(numbered[name]) if name in numbered else None
                order = step(counter) if counter else None
                frame["theorem"] = (printed(counter) if counter else None, order, counter, title)
            elif name == "\\[" or name.rstrip("*") in ROW_DISPLAYS | ONE_DISPLAYS | PLAIN_DISPLAYS:
                frame["display"] = True
            elif name == "subequations":
                step("equation")
                frame["saved"] = (value["equation"], state["sub"])
                state["sub"], value["equation"] = printed("equation"), 0
            stack.append(frame)
        elif m.group(2) is not None or token == "\\]":
            name = m.group(2).strip() if m.group(2) is not None else "\\["
            if any(frame["name"] == name for frame in stack):
                while stack:
                    frame = stack.pop()
                    if frame["name"] != name:
                        notes.append(f"\\begin{{{frame['name']}}} at line {line(frame['at'])} is not closed")
                    close(frame, m.start(), m.end())
                    if frame["name"] == name:
                        break
        elif m.group(3):
            command, star = m.group(3), bool(m.group(4))
            if command == "label":
                label = group(code, m.end())[0]
                if label is not None:
                    for frame in stack:
                        frame["labels"].append((label.strip(), frame is stack[-1]))
            elif command in SECTIONS:
                _, after = group(code, m.end(), "[")
                title = " ".join((group(code, after)[0] or "").split())
                if not star:
                    step(command)
                if command == "section":
                    section.update(index=section["index"] + 1, sub=0, title=title,
                                   number=None if star else printed("section"))
                elif command == "subsection":
                    section["sub"] += 1
                elif command == "chapter":
                    section.update(number=None, title=title)
            elif command == "appendix":
                state["appendix"] = True
                value[top] = value["subsection" if top == "section" else "section"] = 0
            elif command in ("setcounter", "addtocounter", "stepcounter", "refstepcounter"):
                counter, after = group(code, m.end())
                amount = group(code, after)[0] if command.endswith("tocounter") or command == "setcounter" else ""
                if counter is None:
                    continue
                counter = resolve(counter.strip())
                if command.endswith("stepcounter"):
                    step(counter)
                elif amount is not None and re.fullmatch(r"\s*-?\d+\s*", amount):
                    value[counter] = int(amount) + (value.get(counter, 0) if command == "addtocounter" else 0)
    for frame in reversed(stack):
        notes.append(f"\\begin{{{frame['name']}}} at line {line(frame['at'])} is not closed")
        close(frame, stop, stop)
    items.sort(key=lambda item: item["lines"])

    includes = []
    for m in INCLUDE.finditer(code):
        argument, end = group(code, m.end())
        if argument is None:
            bare = re.match(r"[ \t]*([^\s{}\\%]+)", code[m.end():]) if m.group(1) == "input" else None
            if not bare:
                continue
            argument = bare.group(1)
        if m.group(1) in ("import", "subimport", "includefrom", "subincludefrom"):
            argument += group(code, end)[0] or ""
        includes.append({"line": line(m.start()), "command": f"\\{m.group(1)}{{{argument.strip()}}}"})
    labels = [label for item in items for label in item["labels"]]
    twice = sorted({label for label in labels if labels.count(label) > 1})
    if twice:
        notes.append(f"labels used twice (only the first is matched by label): {', '.join(twice)}")
    return {"path": str(path), "items": items, "includes": includes, "notes": notes}


def words_of(item):
    return [word for word, _ in item["_words"]]


def word_diff(old, new, context=6, width=300):
    """Hunks of a word-level diff of two word lists, `[-removed-] {+added+}` with a few words around."""
    def render(words):
        return "".join((" " if spaced and k else "") + word for k, (word, spaced) in enumerate(words))
    a, b = [w for w, _ in old], [w for w, _ in new]
    hunks = []
    for opcodes in difflib.SequenceMatcher(None, a, b, autojunk=False).get_grouped_opcodes(context):
        parts = []
        for tag, i1, i2, j1, j2 in opcodes:
            if tag == "equal":
                parts.append(render(old[i1:i2]))
                continue
            if i2 > i1:
                parts.append("[-" + render(old[i1:i2]) + "-]")
            if j2 > j1:
                parts.append("{+" + render(new[j1:j2]) + "+}")
        hunk = " ".join(parts)
        hunk = hunk if len(hunk) <= width else hunk[:width] + " ..."
        hunks.append(("... " if opcodes[0][1] else "") + hunk + (" ..." if opcodes[-1][2] < len(a) else ""))
    return hunks


def where(item):
    if not item["section"]:
        return "before any section"
    number = item["section_number"] or f"#{item['section']} (unnumbered)"
    sub = f", subsection #{item['subsection']}" if item["subsection"] else ""
    title = f' "{item["section_title"][:40]}"' if item["section_title"] else ""
    return f"section {number}{title}{sub}"


def pair_result(old, new, how):
    status, diff, moved = [], [], []
    if old["environment"] != new["environment"]:
        diff.append(f"environment {old['environment']} -> {new['environment']}")
    if words_of(old) != words_of(new):
        diff += word_diff(old["_words"], new["_words"])
    if diff:
        status.append("text changed")
    if old["labels"] != new["labels"]:
        status.append("label changed")
    if (old["section"], old["subsection"]) != (new["section"], new["subsection"]):
        moved.append(f"{where(old)} -> {where(new)}")
    if old["number"] != new["number"]:
        moved.append(f"number {old['number'] or 'none'} -> {new['number'] or 'none'}")
    if moved:
        status.append("moved")
    return {"status": status or ["unchanged"], "matched_by": how, "old": old, "new": new, "diff": diff,
            "moved": moved}


def compare(old, new):
    """Results [{status, matched_by, old, new, diff, moved}], in the new file's order (a removed one after the
    statement that preceded it)."""
    pairs, first_new, seen = {}, {}, set()
    for j, item in enumerate(new):
        if item["label"]:
            first_new.setdefault(item["label"], j)
    for i, item in enumerate(old):
        label = item["label"]
        if label and label not in seen and label in first_new:
            seen.add(label)
            pairs[i] = (first_new[label], "label")
    taken = {j for j, _ in pairs.values()}
    rest_old = [i for i in range(len(old)) if i not in pairs]
    rest_new = [j for j in range(len(new)) if j not in taken]

    def key(item):
        return item["environment"], tuple(words_of(item))
    matcher = difflib.SequenceMatcher(None, [key(old[i]) for i in rest_old], [key(new[j]) for j in rest_new],
                                      autojunk=False)
    for tag, a1, a2, b1, b2 in matcher.get_opcodes():
        if tag == "equal":
            pairs.update((i, (j, "order")) for i, j in zip(rest_old[a1:a2], rest_new[b1:b2]))
        elif tag == "replace":
            free = rest_new[b1:b2]
            for i in rest_old[a1:a2]:
                # Two different labels are two statements, not one relabelled.
                j = next((j for j in free if new[j]["environment"] == old[i]["environment"]
                          and not (old[i]["label"] and new[j]["label"])), None)
                if j is not None:
                    pairs[i] = (j, "order")
                    free.remove(j)
    results, anchor = [], 0
    matched = {j for j, _ in pairs.values()}
    for i, item in enumerate(old):
        if i in pairs:
            j, how = pairs[i]
            anchor = new[j]["lines"][0]
            results.append(((anchor, 0), pair_result(item, new[j], how)))
        else:
            results.append(((anchor, 1), {"status": ["removed"], "matched_by": None, "old": item, "new": None,
                                          "diff": [], "moved": []}))
    for j, item in enumerate(new):
        if j not in matched:
            results.append(((item["lines"][0], 0), {"status": ["added"], "matched_by": None, "old": None,
                                                    "new": item, "diff": [], "moved": []}))
    return [result for _, result in sorted(results, key=lambda pair: pair[0])]


def name(item):
    number = item["number"]
    shown = (f"({number})" if item["kind"] == "display" else number) if number else "unnumbered"
    return f"{item['environment']} {item['label'] or '(no label)'} [{shown}]"


def span(item):
    first, last = item["lines"]
    return f"{first}-{last}" if last != first else str(first)


def report(old, new):
    results = compare(old["items"], new["items"])
    line_map = sorted(({"old": r["old"]["lines"], "new": r["new"]["lines"], "environment":
                        r["new"]["environment"], "label": r["new"]["label"] or r["old"]["label"],
                        "status": r["status"]} for r in results if r["old"] and r["new"]),
                      key=lambda entry: entry["old"])
    counts = {status: sum(status in r["status"] for r in results) for status in
              ("unchanged", "text changed", "label changed", "moved", "added", "removed")}
    counts["matched by order"] = sum(r["matched_by"] == "order" for r in results)
    includes_differ = [i["command"] for i in old["includes"]] != [i["command"] for i in new["includes"]]
    differs = includes_differ or counts["unchanged"] != len(results)
    return {"old": old, "new": new, "results": results, "line_map": line_map, "summary": counts,
            "includes_differ": includes_differ, "differs": differs}


def show(found):
    old, new = found["old"], found["new"]
    print(f"Source diff: OLD {old['path']} ({len(old['items'])} statements and labelled displays) -> "
          f"NEW {new['path']} ({len(new['items'])})")
    changed = [r for r in found["results"] if r["status"] != ["unchanged"]]
    for r in changed[:SHOWN]:
        item = r["new"] or r["old"]
        lines = (f"old lines {span(r['old'])} -> new lines {span(r['new'])}" if r["old"] and r["new"] else
                 f"new lines {span(r['new'])}" if r["new"] else f"old lines {span(r['old'])}")
        label = f" (old label {r['old']['label'] or 'none'})" if "label changed" in r["status"] else ""
        print(f"{' + '.join(s.upper() for s in r['status'])}: {name(item)}{label}, {lines}"
              + (", matched by order" if r["matched_by"] == "order" else ""))
        for move in r["moved"]:
            print(f"    moved: {move}")
        for hunk in r["diff"]:
            print(f"    {hunk}")
    if len(changed) > SHOWN:
        print(f"... and {len(changed) - SHOWN} more changes (--json lists them all)")
    by_order = [r for r in found["results"] if r["matched_by"] == "order"]
    if by_order:
        print("Matched by order, without a shared label: " + "; ".join(
            f"{r['old']['environment']} old {span(r['old'])} -> new {span(r['new'])}" for r in by_order[:SHOWN]))
    if found["line_map"]:
        print("Line map (old -> new) of every matched statement:")
        for entry in found["line_map"]:
            a, b = entry["old"], entry["new"]
            print(f"  {a[0]}-{a[1]} -> {b[0]}-{b[1]}  {entry['environment']} {entry['label'] or '(no label)'}"
                  + ("" if entry["status"] == ["unchanged"] else f"  ({', '.join(entry['status'])})"))
    for side, data in (("OLD", old), ("NEW", new)):
        if data["includes"]:
            print(f"{side}: included files not followed: "
                  + ", ".join(f"{i['command']} (line {i['line']})" for i in data["includes"]))
        for note in data["notes"]:
            print(f"{side}: note: {note}")
    if found["includes_differ"]:
        print("The two files do not include the same files: compare the included files too")
    print(", ".join(f"{count} {status}" for status, count in found["summary"].items()))


def strip(found):
    """FOUND without the internal word lists, for JSON."""
    def clean(item):
        return {k: v for k, v in item.items() if not k.startswith("_")} if item else item
    return {**found, "old": {**found["old"], "items": [clean(i) for i in found["old"]["items"]]},
            "new": {**found["new"], "items": [clean(i) for i in found["new"]["items"]]},
            "results": [{**r, "old": clean(r["old"]), "new": clean(r["new"])} for r in found["results"]]}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("old", help="the earlier version of the paper's .tex file")
    parser.add_argument("new", help="the later version")
    parser.add_argument("--json", action="store_true", help="print the comparison as JSON")
    args = parser.parse_args()
    parsed = []
    for path in (args.old, args.new):
        try:
            parsed.append(parse(path))
        except OSError as error:
            verdict = f"UNREADABLE: cannot read {path}: {error.strerror or error}"
            print(json.dumps({"exit": 2, "verdict": verdict}, indent=1) if args.json else verdict)
            return 2
    found = report(*parsed)
    code = 1 if found["differs"] else 0
    verdict = ("DIFFERS: a reviewer classifies each listed change (notation only or substantive) against the "
               "formalization, and the report's line citations are remapped with the line map" if code else
               "UNCHANGED: every statement and labelled display has the same text, label, section and number")
    if args.json:
        print(json.dumps({**strip(found), "exit": code, "verdict": verdict}, indent=1, ensure_ascii=False))
    else:
        show(found)
        print(verdict)
    return code


if __name__ == "__main__":
    sys.exit(main())
