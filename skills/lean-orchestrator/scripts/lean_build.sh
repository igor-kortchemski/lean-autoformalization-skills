#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# lean_build.sh: a machine-wide build gate. Install it as `lean-build` on the
# machine's PATH; workers then compile with `lean-build TARGET` instead of
# `lake build TARGET`.
#
# It runs `lake build ARGS` with at most LEAN_BUILD_SLOTS builds at once on the
# machine, each with LEAN_NUM_THREADS Lean threads; a build waits for a free
# slot, and the exit code is that of `lake build`. Workers share a slot folder
# under /tmp. Each build holds a kernel lock (`flock`) on its slot until the
# last process with the file descriptor exits, even after a forced stop.
#
# Without `flock` the gate uses GNU parallel's `sem`. Use `flock` when workers
# run in separate PID namespaces. Two such builds can have the same PID and
# `sem` can mistake one build for the other or keep a killed build's slot.
#
# Landings (campaign-phases.md, "Landing a group"):
#   lean-build --pause    new builds wait; returns once no admitted build runs
#                         (run it again to renew a pause during a long landing)
#                         This checks the locks in this gate's folder. With
#                         `sem`, it looks for the gate's mark using `pgrep`.
#   lean-build --resume   new builds go on
# A pause file older than LEAN_BUILD_PAUSE_MAX_MINUTES (default 180) is
# ignored, with a warning, so that a landing that died cannot stop the workers.
#
# Waiting: when LEAN_GATE_WAIT_FILE is set (codex_worker.py sets it), each
# build appends {"pid": P, "asked": T0} to that file when it asks for a slot,
# and {"pid": P, "asked": T0, "admitted": T1} when it gets one (epoch seconds;
# P is this script's process). With flock, pending notes also give "waiting",
# the latest observed timestamp. The launcher can credit that wait even if
# this PID is invisible or belongs to a different process in its namespace.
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

if command -v flock >/dev/null 2>&1; then GATE=flock
elif command -v sem >/dev/null 2>&1; then GATE=sem
else echo "lean-build: neither flock nor GNU parallel's sem is installed" >&2; exit 2
fi
SLOTS="$PARALLEL_HOME/slots"
mkdir -p "$SLOTS" || exit 2

building() {
  if [ "$GATE" = flock ]; then
    if [ ! -r "$SLOTS" ] || [ ! -x "$SLOTS" ]; then
      echo "lean-build: cannot inspect slots in $SLOTS" >&2
      exit 2
    fi
    for slot in "$SLOTS"/*; do
      [ -e "$slot" ] || continue
      flock -n "$slot" true || { [ "$?" -eq 1 ] && return 0; exit 2; }
    done
    return 1
  fi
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
  # Wait for two clear polls in case a build just passed its pause check.
  while building || { sleep "$POLL"; building; }
  do sleep "$POLL"; done
  echo "lean-build: paused; no build is running"
  exit 0 ;;
--resume)
  rm -f "$PAUSE"
  echo "lean-build: resumed"
  exit 0 ;;
esac

if ! [ "$LEAN_BUILD_SLOTS" -gt 0 ] 2>/dev/null; then
  echo "lean-build: LEAN_BUILD_SLOTS must be a positive integer" >&2
  exit 2
fi
asked=$(date +%s)
note_wait() {
  [ -n "${LEAN_GATE_WAIT_FILE:-}" ] || return 0
  printf '{"pid": %s, "asked": %s, "waiting": %s}\n' "$$" "$asked" "$(date +%s)" \
    >> "$LEAN_GATE_WAIT_FILE" 2>/dev/null
}
if paused; then echo "lean-build: a landing paused new builds; waiting" >&2; fi
if [ "$GATE" = sem ]; then
  if [ -n "${LEAN_GATE_WAIT_FILE:-}" ]; then
    printf '{"pid": %s, "asked": %s}\n' "$$" "$asked" >> "$LEAN_GATE_WAIT_FILE" 2>/dev/null
  fi
  while paused 2>/dev/null; do sleep "$POLL"; done
  # `-q` preserves each argument. $0 is the mark, $1 the time asked and $2 this process.
  # shellcheck disable=SC2016  # Expanded by the inner sh.
  exec sem --will-cite --id lean-build -j "$LEAN_BUILD_SLOTS" --fg --ungroup -q sh -c '
    if [ -n "${LEAN_GATE_WAIT_FILE:-}" ]; then
      printf "{\"pid\": %s, \"asked\": %s, \"admitted\": %s}\n" "$2" "$1" "$(date +%s)" \
        >> "$LEAN_GATE_WAIT_FILE" 2>/dev/null
    fi
    shift 2
    exec lake build "$@"' "$MARK" "$asked" "$$" "$@"
fi

# Lake inherits descriptor 9. Check for a pause again after acquiring the
# lock so a waiter cannot start a build during a landing.
while :; do
  note_wait
  if ! paused 2>/dev/null; then
    i=1
    while [ "$i" -le "$LEAN_BUILD_SLOTS" ]; do
      exec 9>>"$SLOTS/$i"
      if flock -n 9; then
        if paused 2>/dev/null; then
          exec 9>&-
          break
        fi
        if [ -n "${LEAN_GATE_WAIT_FILE:-}" ]; then
          printf '{"pid": %s, "asked": %s, "admitted": %s}\n' "$$" "$asked" "$(date +%s)" \
            >> "$LEAN_GATE_WAIT_FILE" 2>/dev/null
        fi
        exec lake build "$@"
      else
        # Exit 1 means a busy slot. Report other errors instead of waiting forever.
        [ "$?" -eq 1 ] || exit 2
      fi
      exec 9>&-
      i=$((i + 1))
    done
  fi
  sleep 1
done
