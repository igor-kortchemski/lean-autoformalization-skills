#!/bin/zsh
# SPDX-License-Identifier: Apache-2.0
# node_worker.sh: run Lean workers on a worker node reached over SSH, from the
# coordinator's machine. See references/remote-node.md for the workflow.
#
#   node_worker.sh status                       running tasks, load, memory, disk
#   node_worker.sh init PROJECT                 first copy of a project on the node
#   node_worker.sh sync PROJECT [PATH...]       push the current branch, copy ignored PATHs, build
#   node_worker.sh snapshot PROJECT TASK MODULE...
#                                               commit HEAD plus the uncommitted files of MODULE's import
#                                               closure (not on any branch) and push it as branch snap-TASK
#   node_worker.sh worktree PROJECT TASK [BASE] worktree + branch wt-TASK with a cloned .lake and the
#                                               ignored paths listed in the project's .worktree-sources
#   node_worker.sh launch PROJECT TASK BRIEF -- LAUNCHER ARGS...
#                                               run a worker launcher in tmux, wait for it
#   node_worker.sh wait PROJECT TASK            wait again, e.g. after exit 69 (node unreachable)
#   node_worker.sh fetch PROJECT TASK           fetch branch wt-TASK into the local repository
#   node_worker.sh remove PROJECT TASK          delete the node's worktree, branches wt-TASK and snap-TASK
#                                               (the local refs/node-snapshots/TASK stays)
#
# Environment: LEAN_NODE (required, user@host, key login); LEAN_NODE_ROOT, the
# folder under the home directory that holds the projects on both machines;
# LEAN_NODE_REMOTE, the local Git remote naming the node (default `node`), which
# must push to and fetch from user@host:PATH and nowhere else, or nothing is pushed or fetched;
# LEAN_NODE_INIT_PATH, directories put first in PATH on the node for `init`;
# LEAN_NODE_OPENMATHOS_KEYS, the node's Open Math OS key file under its home
# directory (default .config/lean-orchestrator/openmathos.env, mode 600, created
# by the user), loaded only into a launch with an argument containing
# `openmathos` (`--provider openmathos`, `openmathos_quota.py`);
# LEAN_NODE_WAIT_RETRY_MINUTES (default 30) and LEAN_NODE_WAIT_INTERVAL
# (seconds, default 60): how long and how often `wait` reconnects after a lost
# connection before exiting with 69, the run going on in tmux.
# PROJECT is a folder under LEAN_NODE_ROOT, at the same path on both machines.
set -u
NODE=${LEAN_NODE:-}
ROOT=${LEAN_NODE_ROOT:-}
REMOTE=${LEAN_NODE_REMOTE:-node}
INITPATH=${LEAN_NODE_INIT_PATH:-}
OMKEYS=${LEAN_NODE_OPENMATHOS_KEYS:-.config/lean-orchestrator/openmathos.env}
SSH=(ssh -o BatchMode=yes -o ConnectTimeout=15 -o ServerAliveInterval=30 $NODE)

die() { print -u2 -- "node_worker: $*"; exit 2 }
remote() { $SSH /bin/zsh -l -s }   # runs the script read on stdin in a login shell
unreachable() { (( $1 == 255 )) && die "the node is unreachable over SSH ($NODE)" }
remote_ok() { remote; local rc=$?; unreachable $rc; (( rc == 0 )) || die "$1" }  # dies with $1 on failure
node_test() { $SSH "$1"; local rc=$?; unreachable $rc; return $rc }  # a remote test; dies if unreachable
need() { (( $1 >= $2 )) || die "usage: $3" }
# The local remote must lead to this project on the node, and only there ($1 local root, $2 its path under
# the node's home): checked before anything is pushed, on every URL a push would reach after Git's rewriting
# (`insteadOf`, `pushInsteadOf`, several push URLs), and again after `init` (passing `add`) creates it.
node_remote() {
  local want="${NODE}:$2" urls
  if ! git -C $1 remote get-url $REMOTE >/dev/null 2>&1; then
    [[ ${3:-} == add ]] || die "$1 has no remote $REMOTE: run init first"
    git -C $1 remote add $REMOTE "$want" || die "could not add the remote $REMOTE to $1"
  fi
  urls=$(git -C $1 remote get-url --push --all $REMOTE) || die "cannot read the push URLs of $REMOTE in $1"
  [[ $urls == "$want" ]] || die "a push to the remote $REMOTE of $1 would reach ${(j:, :)${(f)urls}}, not only" \
    "$want: nothing pushed (correct its URLs with \`git remote set-url\`, remove any \`insteadOf\` rewriting" \
    "them, or name another remote with LEAN_NODE_REMOTE)"
}
# A fetch reads the remote's fetch URLs, which may differ from its push URLs: they must lead to the project too.
node_fetch_remote() {
  local want="${NODE}:$2" urls
  urls=$(git -C $1 remote get-url --all $REMOTE 2>/dev/null) || die "$1 has no remote $REMOTE: run init first"
  [[ $urls == "$want" ]] || die "a fetch from the remote $REMOTE of $1 would read ${(j:, :)${(f)urls}}, not" \
    "$want: nothing fetched (correct its URL with \`git remote set-url\`, or remove any \`insteadOf\` rewriting it)"
}
[[ -n $NODE ]] || die "set LEAN_NODE to the node's user@host"

cmd=${1:-}; (( $# )) && shift
case $cmd in

status)
  remote <<'EOF'
print "tasks: $(tmux -L workers list-windows -t w -F '#W' 2>/dev/null | tr '\n' ' ')"
print "load: $(uptime | sed 's/.*load averages*: //')"
if command -v memory_pressure >/dev/null; then
  memory_pressure | awk '/free percentage/ {print "memory free:", $NF}'
else
  free -h | awk '/^Mem:/ {print "memory available:", $7}'
fi
df -h ~ | awk 'NR==2 {print "disk free:", $4}'
print "lean builds running: $(pgrep -x lean | wc -l | tr -d ' ')"
EOF
  ;;

init)
  need $# 1 "init PROJECT"
  D=${ROOT:+$ROOT/}$1; local_root=~/$D
  br=$(git -C $local_root symbolic-ref --short HEAD) || die "no branch checked out in $local_root"
  node_remote $local_root $D add
  node_test "test ! -e ~/$D" || die "~/$D already exists on the node"
  remote_ok "git init failed on the node" <<EOF
git init -q ~/$D && git -C ~/$D config receive.denyCurrentBranch updateInstead
EOF
  git -C $local_root push -q $REMOTE --all || die "push failed"
  for h in $local_root/.git/hooks/*(N.x); do
    [[ $h == *.sample ]] || scp -q $h "${NODE}:${D}/.git/hooks/" || die "copy of hook $h failed"
  done
  remote_ok "the first checkout, cache download or build on the node failed" <<EOF
setopt pipefail
cd ~/$D && git checkout -q $br || exit 1
${INITPATH:+export PATH=$INITPATH:\$PATH}
if grep -q '"name": "mathlib"' lake-manifest.json 2>/dev/null; then lake exe cache get 2>&1 | tail -1 || exit 1; fi
lake build 2>&1 | tail -1
EOF
  print "init done; copy the ignored sources that workers read with: sync $1 PATH..."
  ;;

sync)
  need $# 1 "sync PROJECT [IGNORED_PATH...]"
  D=${ROOT:+$ROOT/}$1; shift; local_root=~/$D
  br=$(git -C $local_root symbolic-ref --short HEAD) || die "no branch checked out in $local_root"
  [[ -z $(git -C $local_root status --porcelain --untracked-files=no) ]] ||
    print -u2 "node_worker: note: uncommitted changes stay local; only commits reach the node (for a task that imports uncommitted files, see snapshot)"
  node_remote $local_root $D
  git -C $local_root push -q $REMOTE $br || die "push of $br failed (the node's checkout must be clean)"
  if (( $# )); then
    ( cd $local_root && rsync -aR --delete --exclude .DS_Store "$@" "${NODE}:${D}/" ) || die "rsync failed"
  fi
  remote_ok "the checkout or build on the node failed: do not start workers from it" <<EOF
setopt pipefail
cd ~/$D || exit 1
git checkout -q $br || exit 1
print "node at \$(git log -1 --format='%h %s')"
if command -v lean-build >/dev/null; then lean-build 2>&1 | tail -1; else lake build 2>&1 | tail -1; fi
EOF
  ;;

snapshot)
  need $# 3 "snapshot PROJECT TASK MODULE..."
  D=${ROOT:+$ROOT/}$1 T=$2; shift 2; local_root=~/$D
  [[ $T =~ '^[A-Za-z0-9._-]+$' ]] || die "TASK must be letters, digits, dots, dashes or underscores: $T"
  node_remote $local_root $D
  git -C $local_root rev-parse -q --verify "refs/node-snapshots/$T" >/dev/null &&
    die "a snapshot for $T exists: use a new TASK (remove deletes the old one)"
  out=$(python3 -I ${0:A:h}/import_closure.py --root $local_root --uncommitted "$@") || die "import closure not read"
  files=(${(f)out})
  head=$(git -C $local_root rev-parse --verify HEAD) || die "no HEAD in $local_root"
  scratch=$(mktemp -d) || die "no temporary folder"
  # A temporary index: the checkout's index, branch and files stay as they are.
  { GIT_INDEX_FILE=$scratch/index git -C $local_root read-tree $head &&
    { (( ${#files} == 0 )) || GIT_INDEX_FILE=$scratch/index git -C $local_root add -f -- $files } &&
    tree=$(GIT_INDEX_FILE=$scratch/index git -C $local_root write-tree) } ||
    { rm -rf $scratch; die "the snapshot's tree failed" }
  rm -rf $scratch
  c=$(git -C $local_root commit-tree $tree -p $head -m "node snapshot for $T: HEAD and ${#files} uncommitted file(s)") ||
    die "the snapshot's commit failed"
  git -C $local_root update-ref "refs/node-snapshots/$T" $c "" || die "could not record refs/node-snapshots/$T"
  git -C $local_root push -q $REMOTE "${c}:refs/heads/snap-$T" || die "push of snap-$T failed"
  print "snapshot snap-$T at $c: HEAD and ${#files} uncommitted file(s)"
  (( ${#files} )) && print -l -- "  "${^files}
  print "next: worktree $1 $T snap-$T; take back only the worker's change: git diff $c wt-$T"
  ;;

worktree)
  need $# 2 "worktree PROJECT TASK [BASE]"
  D=${ROOT:+$ROOT/}$1 T=$2 B=${3:-HEAD}
  remote_ok "no worktree created for $T" <<EOF
cd ~/$D || exit 1
W=~/$D-wt/$T
[ ! -e \$W ] || { print "worktree \$W already exists"; exit 1; }
mkdir -p ~/$D-wt
git worktree add -q -b wt-$T \$W $B || exit 1
if [ "\$(uname)" = Darwin ]; then cp -c -R -p .lake \$W/.lake; else cp -a --reflink=auto .lake \$W/.lake; fi || exit 1
# Ignored sources (the paper, a converted book) that a worker confined to its worktree must read.
if [ -f .worktree-sources ]; then
  while IFS= read -r p; do
    case "\$p" in ''|'#'*) continue ;; esac
    [ -e "\$p" ] || { print "\$p, listed in .worktree-sources, is missing on the node: sync it first"; exit 1; }
    mkdir -p "\$W/\$(dirname "\$p")"
    if [ "\$(uname)" = Darwin ]; then cp -c -R -p "\$p" "\$W/\$p"; else cp -a --reflink=auto "\$p" "\$W/\$p"; fi || exit 1
  done < .worktree-sources
fi
cd \$W
if lake build --no-build >/dev/null 2>&1; then
  print "worktree \$W ready: branch wt-$T at \$(git log -1 --format=%h), .lake up to date"
else
  print "worktree \$W ready, but its .lake is not up to date: run sync before worktree"
fi
EOF
  ;;

launch)
  need $# 4 "launch PROJECT TASK BRIEF -- LAUNCHER ARGS..."
  P=$1 D=${ROOT:+$ROOT/}$1 T=$2 BRIEF=$3; shift 3; [[ ${1:-} == -- ]] && shift
  (( $# )) || die "no launcher command after --"
  [[ -f $BRIEF ]] || die "brief $BRIEF not found"
  TD=$D/.orchestration/$T
  # Reserve the task atomically: mkdir fails when another launch, running or finished, holds it.
  node_test "mkdir -p ~/$TD && test ! -e ~/$TD/node-run.zsh && mkdir ~/$TD/node-run.lock 2>/dev/null" ||
    die "~/$TD already holds a run, running or finished: follow it with wait, or launch under a new TASK (a resumed attempt too)"
  # Rewrite the brief's absolute home paths when the coordinator and node use different home directories.
  NHOME=$($SSH 'echo "$HOME"'); unreachable $?
  SENT=$BRIEF
  if [[ -n $NHOME && $NHOME != $HOME ]]; then
    SENT=$(mktemp) || die "no temporary file for the brief"
    sed "s|${HOME}/|${NHOME}/|g" $BRIEF > $SENT || die "could not rewrite the brief's paths"
  fi
  scp -q $SENT "${NODE}:${TD}/brief.md" || die "copy of the brief failed"
  [[ $SENT == $BRIEF ]] || rm -f $SENT
  { print "cd ~/$D || { print 2 > ~/$TD/node-run.rc; exit 2; }"
    [[ -n ${CLAUDE_CODE_ORGANIZATION_UUID:-} ]] &&
      print "export CLAUDE_CODE_ORGANIZATION_UUID=${(q)CLAUDE_CODE_ORGANIZATION_UUID}"
    if (( ${argv[(I)*openmathos*]} )); then
      # The node's Keychain is closed to SSH: read the two Open Math OS keys
      # from the user's mode-600 file into this run's environment only.
      print -r -- "f=~/$OMKEYS out=~/$TD/node-run.out rc=~/$TD/node-run.rc"
      print -r -- 'case $(uname) in Darwin) m=$(stat -f %Lp $f 2>/dev/null) ;; *) m=$(stat -c %a $f 2>/dev/null) ;; esac'
      print -r -- '[[ $m == [46]00 ]] || { print "node_worker: $f is missing or readable by others (needs mode 600)" > $out; print 2 > $rc; exit 2; }'
      print -r -- 'while IFS="=" read -r k v || [[ -n $k ]]; do k=${k#export }; case $k in OPENMATHOS_API_KEY|OPENMATHOS_PLATFORM_KEY) export "$k=$v" ;; esac; done < $f; unset k v'
      print -r -- '[[ -n ${OPENMATHOS_API_KEY:-} && -n ${OPENMATHOS_PLATFORM_KEY:-} ]] || { print "node_worker: $f lacks OPENMATHOS_API_KEY or OPENMATHOS_PLATFORM_KEY (one NAME=value line each)" > $out; print 2 > $rc; exit 2; }'
    fi
    print -r -- "${(j: :)${(q)@}} > ~/$TD/node-run.out 2>&1"
    print "print \$? > ~/$TD/node-run.rc"
  } | $SSH "cat > ~/$TD/node-run.zsh" || die "copy of the run script failed"
  remote_ok "tmux start failed" <<EOF
tmux -L workers has-session -t w 2>/dev/null || tmux -L workers new-session -d -s w -n idle
tmux -L workers new-window -d -t w -n $T 'zsh -l ~/$TD/node-run.zsh'
EOF
  print "started $T on the node"
  exec zsh $0 wait $P $T
  ;;

wait)
  need $# 2 "wait PROJECT TASK"
  D=${ROOT:+$ROOT/}$1 T=$2; TD=$D/.orchestration/$T
  # The run goes on in tmux when the connection drops: reconnect every
  # INTERVAL seconds until the node has been unreachable for WINDOW seconds.
  # The last line of a completed wait, node_worker_rc=N, tells it from a drop.
  INTERVAL=${LEAN_NODE_WAIT_INTERVAL:-60}
  WINDOW=$(( ${LEAN_NODE_WAIT_RETRY_MINUTES:-30} * 60 ))
  deadline=$(( SECONDS + WINDOW ))
  while :; do
    start=$SECONDS
    result=$(remote <<EOF
while [ ! -f ~/$TD/node-run.rc ]; do
  if ! tmux -L workers list-windows -t w -F '#W' 2>/dev/null | grep -qx '$T'; then
    sleep 3; [ -f ~/$TD/node-run.rc ] || { print 'node_worker: the run ended without an exit code'; print node_worker_rc=3; exit 0; }
  fi
  sleep 15
done
cat ~/$TD/node-run.out
print "node_worker_rc=\$(cat ~/$TD/node-run.rc)"
EOF
)
    lines=("${(@f)result}")
    if [[ ${lines[-1]} == node_worker_rc=<-> ]]; then
      (( ${#lines} > 1 )) && print -rl -- "${(@)lines[1,-2]}"
      exit ${lines[-1]#node_worker_rc=}
    fi
    (( SECONDS - start > 2 * INTERVAL )) && deadline=$(( SECONDS + WINDOW ))
    if (( SECONDS + INTERVAL > deadline )); then
      print -u2 -- "node_worker: the node has been unreachable for $(( WINDOW / 60 )) min; $T goes on there: run wait again once the node is back"
      exit 69
    fi
    print -u2 -- "node_worker: lost the connection to the node while waiting for $T; retrying in $INTERVAL s"
    sleep $INTERVAL
  done
  ;;

fetch)
  need $# 2 "fetch PROJECT TASK"
  D=${ROOT:+$ROOT/}$1 T=$2
  node_fetch_remote ~/$D $D
  git -C ~/$D fetch -q $REMOTE "wt-${T}:refs/heads/wt-${T}" || die "fetch of wt-$T failed"
  git -C ~/$D log -1 --format="fetched wt-$T at %h %s" wt-$T
  ;;

remove)
  need $# 2 "remove PROJECT TASK"
  D=${ROOT:+$ROOT/}$1 T=$2
  remote_ok "worktree or branch wt-$T not removed" <<EOF
cd ~/$D || exit 1
git worktree remove --force ~/$D-wt/$T && git branch -q -D wt-$T && print "removed worktree and branch wt-$T"
rc=\$?
git branch -q -D snap-$T 2>/dev/null && print "removed branch snap-$T"
exit \$rc
EOF
  ;;

*)
  sed -n '2,29p' $0; exit 2 ;;
esac
