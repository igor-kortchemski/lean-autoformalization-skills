# Lean Autoformalization Skills — Claude Orchestrator

Eight [Claude Code](https://claude.com/claude-code) skills for faithful Lean 4
formalization: proving and repairing results, accompanying a research paper
with a complete formalization, building reusable libraries, formalizing books,
and publishing on GitHub, Palomar, or both. For large projects, Claude Code
coordinates a campaign: it freezes approved statements, hands proofs to
parallel workers, and seals each result only after a build, an axiom check and
an independent audit.

Version 3.2.0, 22 December 2026. See the [changelog](CHANGELOG.md). Adapted
from [Scott Armstrong's collection](https://github.com/scottnarmstrong/LeanAutoformalizationSkills),
via an earlier Codex-orchestrator edition. See
[attribution and licensing](ATTRIBUTION.md).

## Skills

| Skill | When it helps |
| --- | --- |
| [lean-workflow](skills/lean-workflow/SKILL.md) | Prove or repair a result; search Mathlib; maintain paper coverage; compile and check |
| [lean-project-architecture](skills/lean-project-architecture/SKILL.md) | Choose encodings, module boundaries, main statements, and a small Comparator interface |
| [lean-statement-audit](skills/lean-statement-audit/SKILL.md) | Review statement fidelity, including hidden binder types and vacuous limits, paper coverage, proof correspondence, or final evidence |
| [lean-elaboration](skills/lean-elaboration/SKILL.md) | Diagnose actual slowness or run a requested benchmark |
| [lean-orchestrator](skills/lean-orchestrator/SKILL.md) | Coordinate a campaign from Claude Code with Sonnet subagents, optional Claude workers, and Codex or Open Math OS workers |
| [lean-publication](skills/lean-publication/SKILL.md) | Prepare and verify GitHub publication, Palomar submission, or revisions after Palomar review |
| [lean-library](skills/lean-library/SKILL.md) | Layer, check, document and audit a reusable library |
| [lean-book](skills/lean-book/SKILL.md) | Formalize a book by other authors as a library, with honest coverage claims |

Use `lean-workflow` for ordinary Lean work. Add the other skills when their
tasks arise.

## Requirements

- A Lean 4 project with its toolchain and dependencies available. For a Mathlib
  project, fetch its build cache with `lake exe cache get`.
- Claude Code for the campaign coordinator. The standalone skills can also be
  installed for a Codex session.
- Python 3 (tested with 3.14.4) for the bundled checks, Git for worktrees
  and integration, and `rsync` for the installation example below.
- Optional: a logged-in Codex CLI for background work and cross-family
  reviews, or [Lean Beam](https://github.com/leanprover/lean-beam) for probes
  in Claude Code.

Use Claude Code, native subagents and local Lean builds to start. Add one
[Codex worker](skills/lean-orchestrator/references/codex-worker.md) if the
project needs bounded background work or cross-family review. The
[Claude profile](skills/lean-orchestrator/references/claude-profile.md#editable-settings)
describes the optional [Open Math OS VM](skills/lean-orchestrator/references/openmathos-vm.md),
[Gemini](skills/lean-orchestrator/references/gemini-worker.md), and
[SSH workers](skills/lean-orchestrator/references/remote-node.md), including
which tools and accounts each one needs.

## Installation

When upgrading a campaign, refresh the agent definitions as well as the
skills. If you installed `lean-build` separately, let all running and
queued builds finish before replacing that copy. The [build gate](skills/lean-orchestrator/references/remote-node.md#build-gate)
now prefers `flock`, required for separate PID namespaces. Check that your
optional [Codex worker](skills/lean-orchestrator/references/codex-worker.md)
supports the new feature flags.

Each directory under `skills/` is a skill. Install them where Claude Code reads
skills (`.claude/skills/` in a project, or `~/.claude/skills/`) and, for Codex
workers, where Codex reads them (`.agents/skills/` or `~/.agents/skills/`); a
symlink keeps one copy. Keep each skill's `references/`, `scripts/` and
`assets/` with its `SKILL.md`.

For a fresh Claude Code installation, replace `/path/to/project` with the
absolute path to your Lean project. If you already have a copy, check for
local customizations before replacing any files.

```sh
git clone --branch v3.2.0 https://github.com/igor-kortchemski/lean-autoformalization-skills.git lean-skills
cd lean-skills
project="/path/to/project"
mkdir -p "$project/.claude/skills"
rsync -a --exclude='.DS_Store' --exclude='._*' --exclude='.git/' --exclude='.lake/' --exclude='__pycache__/' skills/ "$project/.claude/skills/"
```

For campaigns, also install the reviewer and worker definitions from the
same checkout.

```sh
mkdir -p "$project/.claude/agents"
cp skills/lean-orchestrator/assets/agents/*.md "$project/.claude/agents/"
```

Record the tag in the project so the installed copy can be compared with it
by `diff -r`. Keep one edition per discovery location.
Before using this edition on an existing project, check whether its
instructions designate another coordinator. Codex reads `AGENTS.md` but not
`CLAUDE.md`, so worker briefs repeat the project rules they depend on.

In a project with a Claude coordinator, add the checklist hook to the
project's `.claude/settings.json`, with the plan's path. When a session
starts, resumes, is compacted or is cleared, Claude Code then adds the profile's
checklist and the plan's path to the context, rather than relying on the
coordinator to reread them. The command below assumes the skills are in the
project's `.claude/skills/` (a copy or a symlink); with an installation under
`~/.claude/skills/` only, put that script path in the command instead.

```json
{
  "hooks": {
    "SessionStart": [
      {
        "matcher": "startup|resume|compact|clear",
        "hooks": [
          {
            "type": "command",
            "command": "python3 -I \"$CLAUDE_PROJECT_DIR/.claude/skills/lean-orchestrator/scripts/checklist_hook.py\" --plan PLAN.md"
          }
        ]
      }
    ]
  }
}
```

From the project root, check that the hook prints the checklist and finds
your plan. Adjust `PLAN.md` to match the hook configuration.

```sh
python3 -I .claude/skills/lean-orchestrator/scripts/checklist_hook.py --plan PLAN.md </dev/null
```

When workers need sources that Git ignores (the paper, a converted book), list
their paths, one per line, in a committed `.worktree-sources` at the project's
root: new worktrees, local or on a worker node, receive clones of them (see the
[Codex worker guide](skills/lean-orchestrator/references/codex-worker.md)).

Lean Beam is optional and used only on the Claude side: install it with its
own installer (`./scripts/install-beam.sh --claude --claude-mcp --toolchain
<the project's toolchain>`), without its Codex options, which also installs
its `lean-beam` skill; this package does not include it.

## Authorizing external workers

Installing the skills authorizes nothing. A campaign sends project material
(Lean code, compiler output, the relevant parts of the sources) to a provider
only where your instructions allow it, in `~/.claude/CLAUDE.md` or the
project's `CLAUDE.md`. For example:

```markdown
## Authorization for Codex workers

I authorize Claude Code to send the material of my Lean projects under
`~/Lean` (sources, Lean code, compiler output) to OpenAI through Codex workers,
for formalization work. Unpublished coauthor material is excluded unless the
project says otherwise.
```

Write one such paragraph per provider (Codex, Open Math OS, the Open Math OS
VM, a worker node), and narrow it in a project's own instructions when needed.
The coordinator asks before any publication, submission or other outside
action.

Where the skills support several accounts (Codex accounts chosen by remaining
quota, or a separate launcher for background Claude workers, which this
package does not include), use only accounts you hold, within each provider's
terms. Choosing among accounts spreads work over the limits each account
already has; it does not raise or bypass any of them.

## First steps

Start Claude Code from the Lean project directory, then ask, for example:

- “Use /lean-workflow to prove this lemma and check its axioms.”
- “Use /lean-orchestrator to coordinate this paper formalization.”
- “Use /lean-statement-audit to compare these exports and the coverage table with the paper.”
- “Use /lean-publication to prepare this paper companion for GitHub only.”
- “Use /lean-library to audit this library for public reuse, without changing it.”
- “Use /lean-book to set up the formalization of this book.”

For a campaign, start the coordinator in the Lean project root and follow
the profile's [setup steps](skills/lean-orchestrator/references/claude-profile.md#apply-the-settings).
More starters are in [Prompt suggestions](PROMPT_SUGGESTIONS.md).

## How a campaign runs

The coordinator builds a dependency plan and presents key statements for
approval. After approval, it records the frozen statements and assigns
dependency-ready proofs. At each integration checkpoint it compares the
diff against the approved scope, checks that the declarations elaborate
and build, checks their axioms, and obtains independent review as required.

The [Claude profile](skills/lean-orchestrator/references/claude-profile.md)
covers the checklist, routes and resource limits. The
[campaign phases](skills/lean-orchestrator/references/campaign-phases.md)
describe the mathematical review and integration from setup to handoff.
The [scripts](skills/lean-orchestrator/scripts/) include `freeze_check.py`
for statement and dependency checks, `merge_check.py` for integration, and
`checkpoint_sweep.py` for reconciling active freeze records across a change.

## Paper companion

For a paper formalization, use `lean-workflow`'s templates as needed. They are
installed with the skill, so a project copies them from its own skills folder:

- [FORMALIZATION_REPORT.md](skills/lean-workflow/assets/FORMALIZATION_REPORT.md):
  the coverage and correspondence record, mapping every result in the declared
  scope to proved Lean code and recording substantive departures.
- [MANUSCRIPT_RECOMMENDATIONS.md](skills/lean-workflow/assets/MANUSCRIPT_RECOMMENDATIONS.md):
  optional advisory remarks on the paper.
- [ERRATUM.tex](skills/lean-workflow/assets/ERRATUM.tex)
  (journal paper) or
  [MANUSCRIPT_CORRECTIONS.md](skills/lean-workflow/assets/MANUSCRIPT_CORRECTIONS.md)
  (arXiv or submitted) for audited errors in the paper, and
  [CITED_WORKS_ERRATA.md](skills/lean-workflow/assets/CITED_WORKS_ERRATA.md)
  for errors in cited works. All are drafts for the user, never sent.

Obtain an independent statement review before substantial proof work on a main
result. Preserve the paper's main strategy by default; routine differences need
no report. When the paper changes, `lean-statement-audit`'s `source_diff.py`
lists which statements changed. When publication is planned, prepare a
Palomar-compatible GitHub artifact by default, and install `lean-publication`'s
pre-push hook, which scans every push for private material; publishing,
submission and registration are separate, explicitly authorized actions.

Project instructions always govern versions, permitted actions, frozen
declarations, build concurrency and public release; these skills authorize no
new Challenge holes, toolchain or license changes, publication or submission.

## Testing

[TESTING.md](TESTING.md) records the release checks. The
[validation guide](validation/README.md) lists the package check (also run
in CI), the regression suites and optional
[statement audit examples](validation/StatementAudit.lean) for Mathlib.

## License

The instruction text is under [CC BY 4.0](LICENSE) and the code (Python,
shell and Lean) under [Apache-2.0](LICENSES/Apache-2.0.txt). See
[ATTRIBUTION.md](ATTRIBUTION.md) for details and third-party notices.
