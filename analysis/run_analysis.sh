#!/usr/bin/env bash
# Wrapper for star_shape_analysis.py that sets up the Python env.
# Usage: run_analysis.sh [--csv OUT.csv|--json] FILES_OR_DIRS...
set -euo pipefail

# Resolve paths relative to this script so the repo can live anywhere.
# Follow symlinks so invoking via a symlinked launcher still works.
SOURCE="${BASH_SOURCE[0]}"
while [ -L "$SOURCE" ]; do
  DIR="$(cd "$(dirname "$SOURCE")" && pwd)"
  SOURCE="$(readlink "$SOURCE")"
  [ "${SOURCE#/}" = "$SOURCE" ] && SOURCE="$DIR/$SOURCE"  # relative link
done
SCRIPT_DIR="$(cd "$(dirname "$SOURCE")" && pwd)"
REPO_DIR="$(dirname "$SCRIPT_DIR")"

# venv with astropy/numpy/scipy (created once; see README in this dir)
VENV="${ASTRO_VENV:-$REPO_DIR/.venv}"

# NixOS: numpy/scipy need libstdc++.so.6 from a gcc-lib on LD_LIBRARY_PATH.
# Pick the newest gcc-lib in the nix store that actually has it.
if [ -z "${LD_LIBRARY_PATH:-}" ] || ! echo "${LD_LIBRARY_PATH:-}" | grep -q gcc; then
  GCCLIB=$(ls -d /nix/store/*gcc*-lib/lib 2>/dev/null | while read d; do
             [ -e "$d/libstdc++.so.6" ] && echo "$d"; done | sort | tail -1)
  export LD_LIBRARY_PATH="${GCCLIB:-}:${LD_LIBRARY_PATH:-}"
fi

exec "$VENV/bin/python" "$SCRIPT_DIR/star_shape_analysis.py" "$@"
