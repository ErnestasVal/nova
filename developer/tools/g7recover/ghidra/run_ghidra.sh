#!/usr/bin/env bash
# run_ghidra.sh -- import the decrypted G7 program into a Ghidra project, auto-analyze it, and run
# FindPlatformSyms.java to locate fs_open + the file-API cluster and emit g7.h.
#
# Uses a Java GhidraScript (no PyGhidra/Jython needed -- Ghidra 12.x dropped Jython and its headless
# PyGhidra needs a jpype wheel that doesn't exist for Python 3.14). The project is kept, so re-runs
# reuse the analysis (fast); pass --reimport to analyze from scratch.
#
# Usage:
#   GHIDRA_HOME=/home/you/Downloads/ghidra_12.2_PUBLIC ./run_ghidra.sh [--reimport]
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
repo_root="$(cd "$here/../../../.." && pwd)"
prog="$repo_root/decrypted_g7/program.plaintext.bin"
out="$here/out"
proj_dir="$here/ghidra_proj"
proj_name="g7port"
mkdir -p "$out" "$proj_dir"

reimport=0
[[ "${1:-}" == "--reimport" ]] && reimport=1

[[ -f "$prog" ]] || { echo "error: $prog not found (run fwdecrypt.py first)." >&2; exit 1; }

HEADLESS=""
if command -v analyzeHeadless >/dev/null 2>&1; then HEADLESS="$(command -v analyzeHeadless)"
elif [[ -n "${GHIDRA_HOME:-}" && -x "$GHIDRA_HOME/support/analyzeHeadless" ]]; then HEADLESS="$GHIDRA_HOME/support/analyzeHeadless"
else echo "error: analyzeHeadless not found; set GHIDRA_HOME or put it on PATH." >&2; exit 1; fi
echo "using: $HEADLESS"

if [[ $reimport -eq 0 && -f "$proj_dir/$proj_name.rep/project.prp" ]]; then
  echo "reusing analyzed project (pass --reimport to redo analysis)"
  "$HEADLESS" "$proj_dir" "$proj_name" \
    -process "program.plaintext.bin" -noanalysis \
    -scriptPath "$here" -postScript FindPlatformSyms.java "$out"
else
  echo "importing + analyzing: $prog  (base 0x20000, ARM:LE:32:v7) -- a few minutes"
  rm -rf "$proj_dir/$proj_name.rep" "$proj_dir/$proj_name.gpr" 2>/dev/null || true
  "$HEADLESS" "$proj_dir" "$proj_name" \
    -import "$prog" -loader BinaryLoader -loader-baseAddr 0x20000 -processor "ARM:LE:32:v7" \
    -scriptPath "$here" -postScript FindPlatformSyms.java "$out"
fi

echo
echo "==== findings.txt ===="; cat "$out/findings.txt" 2>/dev/null || echo "(none -- script error, see above)"
echo "==== g7.h ===="; cat "$out/g7.h" 2>/dev/null || true
