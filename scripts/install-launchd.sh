#!/bin/bash
# install-launchd.sh -- render the launchd/*.plist.template files for this
# machine and (optionally) load them.
#
# The templates are tracked because they're product: reinstalling automation
# from a fresh clone should not require retyping absolute paths by hand. The
# rendered plists are NOT tracked -- they are machine-local state (this
# user's home directory, this clone's location on disk) and are written
# under ~/Library/LaunchAgents, same as any other launchd job on the system.
set -Eeuo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TEMPLATE_DIR="${REPO_DIR}/launchd"
DEST_DIR="${HOME}/Library/LaunchAgents"
JOBTRACK_HOME="${JT_HOME:-$HOME/.jobtrack}"
# Jobs are named <prefix>.sync and <prefix>.daily-stale. Pick your own prefix
# (reverse-DNS style, e.g. com.yourname.jt) or keep the neutral default.
PREFIX="${JT_LAUNCHD_PREFIX:-local.jt}"
if [[ ! "$PREFIX" =~ ^[A-Za-z0-9][A-Za-z0-9.-]*$ ]]; then
  echo "error: JT_LAUNCHD_PREFIX must be letters, digits, dots and dashes (got: $PREFIX)" >&2
  exit 64
fi

LOAD=0
usage() {
  /usr/bin/printf 'usage: %s [--load]\n' "$0"
  /usr/bin/printf '  --load   also launchctl bootstrap the rendered jobs\n'
}
while (($#)); do
  case "$1" in
    --load) LOAD=1 ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; exit 64 ;;
  esac
  shift
done

shopt -s nullglob
templates=("${TEMPLATE_DIR}"/*.plist.template)
if ((${#templates[@]} == 0)); then
  echo "error: no *.plist.template files found in ${TEMPLATE_DIR}" >&2
  exit 1
fi

# Refuse to install a second copy of the jobs for this checkout under another
# name: both copies would run, so every sync and alert would happen twice.
for existing in "${DEST_DIR}"/*.plist; do
  grep -qF "${REPO_DIR}/scripts/" "$existing" || continue
  label="$(/usr/bin/basename "$existing" .plist)"
  case "$label" in
    "${PREFIX}.sync"|"${PREFIX}.daily-stale") continue ;;
  esac
  old_prefix="${label%.*}"
  echo "error: $existing already runs this checkout's jobs." >&2
  echo "  Reinstall under that name:  JT_LAUNCHD_PREFIX=${old_prefix} $0" >&2
  echo "  or unload and delete it first, then rerun." >&2
  exit 1
done

/bin/mkdir -p "$DEST_DIR" "$JOBTRACK_HOME/logs"

rendered=()
for tmpl in "${templates[@]}"; do
  job="$(basename "$tmpl" .plist.template)"   # jt.sync -> sync
  out="${DEST_DIR}/${PREFIX}.${job#jt.}.plist"
  sed \
    -e "s#__REPO_DIR__#${REPO_DIR}#g" \
    -e "s#__JOBTRACK_HOME__#${JOBTRACK_HOME}#g" \
    -e "s#__LABEL_PREFIX__#${PREFIX}#g" \
    "$tmpl" > "$out"
  rendered+=("$out")
  echo "rendered: $out"
done

if ((LOAD)); then
  for plist in "${rendered[@]}"; do
    label="$(/usr/bin/basename "$plist" .plist)"
    /bin/launchctl bootout "gui/$(/usr/bin/id -u)" "$plist" 2>/dev/null || true
    /bin/launchctl bootstrap "gui/$(/usr/bin/id -u)" "$plist"
    echo "loaded: $label"
  done
fi

echo
echo "Next: create/verify a Gmail token before enabling unattended mode:"
echo "  ${REPO_DIR}/.venv/bin/python ${REPO_DIR}/sync.py --dry-run"
echo "Reload after editing a template:"
echo "  $0 --load"
