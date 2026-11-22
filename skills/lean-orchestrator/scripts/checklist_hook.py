#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Print the coordinator's checklist when a Claude Code session starts, resumes, is compacted or is cleared.

A `SessionStart` hook: Claude Code adds what it prints to the session's context, so rereading the checklist
and the plan at these moments no longer depends on the coordinator remembering to. It prints the checklist
section of this skill's Claude profile and the plan's path, and says when either cannot be read. It reads the
hook's JSON on stdin only for the session's source, calls no model, writes nothing, and always exits with 0,
so it never stops a session from starting.

Install it in the project's `.claude/settings.json`, with the plan's path relative to the project:

    {"hooks": {"SessionStart": [{"matcher": "startup|resume|compact|clear", "hooks": [{"type": "command",
      "command": "python3 -I \"$CLAUDE_PROJECT_DIR/.claude/skills/lean-orchestrator/scripts/checklist_hook.py\" --plan PLAN.md"}]}]}}

The path assumes the skills are in the project's `.claude/skills/` (a copy or a symlink); with an installation
under `~/.claude/skills/` only, put that path in the command. Run the command once after installing it.

It does not reach workers: Claude workers launched with `--restricted` (as a `claude-workers` launcher does) ignore
project settings; Codex workers do not read them; native subagents do not start a session.
"""
import argparse
import json
import os
from pathlib import Path
import sys

PROFILE = Path(__file__).resolve().parent.parent / "references" / "claude-profile.md"


def checklist(text):
    """The profile's `## Checklist` section, without its heading, or None."""
    lines, inside = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            if inside:
                break
            inside = line.strip() == "## Checklist"
            continue
        if inside:
            lines.append(line)
    return "\n".join(lines).strip() or None


def source():
    """The session's source from the hook's JSON on stdin (startup, resume, compact, clear), or None."""
    try:
        data = json.load(sys.stdin)
    except (OSError, ValueError):
        return None
    return data.get("source") if isinstance(data, dict) else None


EVENTS = {"resume": "resumed", "compact": "compacted", "clear": "cleared", "startup": "started"}


def message(plan, project, how):
    shown = Path(plan) if plan else None
    lines = [f"Lean orchestrator, session {EVENTS.get(how, 'started')}: before the next step, reread the plan "
             f"and follow this checklist."]
    if shown is None:
        lines.append("Plan: not given to the hook (`--plan`); find it from AGENTS.md.")
    else:
        found = shown if shown.is_absolute() else Path(project) / shown
        lines.append(f"Plan: {shown}" + ("" if found.is_file() else " (not found: check its path in the hook)"))
    try:
        section = checklist(PROFILE.read_text(encoding="utf-8"))
    except OSError as error:
        section, why = None, f"unreadable ({error.strerror})"
    else:
        why = "has no Checklist section"
    if section is None:
        lines.append(f"The profile {PROFILE} {why}: read it before the next step.")
    else:
        lines += [f"Checklist (from {PROFILE}, whose sections its links name):", "", section]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--plan", help="the campaign plan, relative to the project or absolute")
    args, _ = parser.parse_known_args()  # an unknown option must not stop the session's start
    project = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    print(message(args.plan, project, source()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
