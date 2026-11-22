# Library build setup, CI, and release checks

One-time setup and release material for
[`lean-library`](../SKILL.md#configure-the-build-so-that-green-means-checked).
The rules there (green means checked, the repository check, `--allow-sorry`
during a campaign) apply throughout; this file says how to configure them.

## Lake options and linters

Set the library's options in the Lake configuration as Mathlib does:
`autoImplicit = false`, `maxSynthPendingDepth = 3` (so instance search behaves
as it will upstream), and Mathlib's style linters with the `weak.` prefix
(`weak.linter.style.native`, `weak.linter.style.maxHeartbeats`,
`weak.linter.style.longFile = 1500`, and `weak.linter.style.header` if the
library targets Mathlib, whose copyright header it requires), so that a module
importing only core or Batteries still compiles. Do not set `warningAsError`
there: it would break the campaign mode (`check.py --allow-sorry`) and turn a
consumer's deprecation warnings into errors. The check fails on warnings
instead (`lake build --wfail`), as Mathlib's CI does. Use the module system
when the pinned toolchain and Mathlib do.

## Pins and upgrades

Pin Lean and Mathlib exactly (`rev` is a full commit) and commit
`lake-manifest.json`. An upgrade is its own commit, changing `lean-toolchain`,
the Lake configuration and the manifest together, followed by the full check.
These files are owner decisions; during a campaign the orchestrator's freeze
record also covers them, so any change, a Mathlib bump included, needs the
user's approval and a new record.

## Vendored sources

Vendor a non-Mathlib source only with a `vendor/<package>/README.md` recording
its upstream URL, commit, license, and every compatibility edit; keep its
per-file notices and the library's toolchain.

## CI jobs

CI runs exactly `scripts/check.py` with the Mathlib cache (`lean-action` with
`use-mathlib-cache`). Add a second, non-blocking job for Mathlib's linters: in
its disposable checkout, add `weak.linter.mathlibStandardSet = true` to the
Lake configuration (a TOML configuration takes no option from the command
line), build the library, report the warnings, then run
`check.py --lint-report` for the environment linters (`#lint`, Mathlib's own
included). Once it reports nothing, make it blocking: `lake build --wfail` and
`check.py --lint-report --strict`. A `nolint` needs a reason in the docstring.

## Kernel replay for a release

For a release, also replay the default targets in the kernel in CI:
`lake check` exports them, replays them, and refuses non-standard axioms (its
sandbox needs `bwrap`, so Linux); `lean-action` offers the same through its
`leanchecker` input. Use Comparator for the results a Challenge covers.
