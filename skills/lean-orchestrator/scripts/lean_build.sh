#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# lean_build.sh: a machine-wide build gate. Install it as `lean-build` on the
# machine's PATH; workers then compile with `lean-build TARGET` instead of
# `lake build TARGET`.
#
# It runs `lake build ARGS` with at most LEAN_BUILD_SLOTS builds at once on the
# machine, each with LEAN_NUM_THREADS Lean threads; a build waits for a free
# slot, and the exit code is that of `lake build`. The slots are a GNU parallel
# semaphore (`sem`) under /tmp, which Codex's workspace-write sandbox may
# write, so sandboxed and unsandboxed workers share the same slots.
#
# Set the defaults below to the machine's measured values (remote-node.md,
# "Build gate"); override one run with LEAN_BUILD_SLOTS=... LEAN_NUM_THREADS=...

LEAN_BUILD_SLOTS=${LEAN_BUILD_SLOTS:-2}
LEAN_NUM_THREADS=${LEAN_NUM_THREADS:-2}
PARALLEL_HOME=${LEAN_BUILD_SEMAPHORE_DIR:-/tmp/lean-build-semaphore}
PATH="$HOME/.elan/bin:$PATH"
export LEAN_NUM_THREADS PARALLEL_HOME PATH

command -v sem >/dev/null 2>&1 || { echo "lean-build: GNU parallel's sem is not installed" >&2; exit 2; }
mkdir -p "$PARALLEL_HOME" || exit 2
exec sem --will-cite --id lean-build -j "$LEAN_BUILD_SLOTS" --fg --ungroup lake build "$@"
