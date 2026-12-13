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
# Landings (campaign-phases.md, "Landing a group"):
#   lean-build --pause    new builds wait; returns once no admitted build runs
#                         (run it again to renew a pause during a long landing)
#                         It waits only for this gate's builds: each carries a mark derived
#                         from the semaphore folder on its command line, which `pgrep` finds
#                         across sandboxes (Codex's has its own process numbers). Other
#                         `sem` commands and other semaphore folders are not waited for.
#   lean-build --resume   new builds go on
# A pause file older than LEAN_BUILD_PAUSE_MAX_MINUTES (default 180) is
# ignored, with a warning, so that a landing that died cannot stop the workers.
#
# Waiting: when LEAN_GATE_WAIT_FILE is set (codex_worker.py sets it), each
# build appends {"pid": P, "asked": T0} to that file when it asks for a slot,
# and {"pid": P, "asked": T0, "admitted": T1} when it gets one (epoch seconds;
# P is this script's process), so that the launcher does not count the wait
# against the worker's time limit. A project's own gate may write the same notes.
#
# Set the defaults below to the machine's measured values (remote-node.md,
# "Build gate"); override one run with LEAN_BUILD_SLOTS=... LEAN_NUM_THREADS=...

LEAN_BUILD_SLOTS=${LEAN_BUILD_SLOTS:-2}
LEAN_NUM_THREADS=${LEAN_NUM_THREADS:-2}
PARALLEL_HOME=${LEAN_BUILD_SEMAPHORE_DIR:-/tmp/lean-build-semaphore}
PAUSE="$PARALLEL_HOME/paused"
PAUSE_MAX=${LEAN_BUILD_PAUSE_MAX_MINUTES:-180}
POLL=${LEAN_BUILD_PAUSE_POLL:-10}
MARK=lean-build-gate-$(printf %s "$PARALLEL_HOME" | cksum | cut -d' ' -f1)
PATH="$HOME/.elan/bin:$PATH"
export LEAN_NUM_THREADS PARALLEL_HOME PATH

command -v sem >/dev/null 2>&1 || { echo "lean-build: GNU parallel's sem is not installed" >&2; exit 2; }
mkdir -p "$PARALLEL_HOME" || exit 2

building() {  # a build of this gate is admitted or waits for a slot
  pgrep -f -- "--id lean-build .* $MARK " >/dev/null 2>&1
}

paused() {
  [ -e "$PAUSE" ] || return 1
  if [ -n "$(find "$PAUSE" -mmin +"$PAUSE_MAX" 2>/dev/null)" ]; then
    echo "lean-build: ignoring a pause older than $PAUSE_MAX minutes ($PAUSE): remove it" >&2
    return 1
  fi
  return 0
}

case "${1:-}" in
--pause)
  date +%s > "$PAUSE" || exit 2
  # Builds admitted before the pause run under `sem`: wait for them. Twice in a row with none,
  # so that a build that passed its pause check just before the pause file appeared is waited for too.
  while building || { sleep "$POLL"; building; }
  do sleep "$POLL"; done
  echo "lean-build: paused; no build is running"
  exit 0 ;;
--resume)
  rm -f "$PAUSE"
  echo "lean-build: resumed"
  exit 0 ;;
esac

asked=$(date +%s)
if [ -n "${LEAN_GATE_WAIT_FILE:-}" ]; then
  printf '{"pid": %s, "asked": %s}\n' "$$" "$asked" >> "$LEAN_GATE_WAIT_FILE" 2>/dev/null
fi
if paused; then
  echo "lean-build: a landing paused new builds; waiting" >&2
  while paused; do sleep "$POLL"; done
fi
# `-q` passes each argument as it is; inside, $0 is the mark, $1 the time asked and $2 this process.
exec sem --will-cite --id lean-build -j "$LEAN_BUILD_SLOTS" --fg --ungroup -q sh -c '
  if [ -n "${LEAN_GATE_WAIT_FILE:-}" ]; then
    printf "{\"pid\": %s, \"asked\": %s, \"admitted\": %s}\n" "$2" "$1" "$(date +%s)" \
      >> "$LEAN_GATE_WAIT_FILE" 2>/dev/null
  fi
  shift 2
  exec lake build "$@"' "$MARK" "$asked" "$$" "$@"
