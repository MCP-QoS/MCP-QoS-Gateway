#!/usr/bin/env bash
# Compile every conceptual figure (standalone TikZ) to PDF and copy into the paper's
# figures/ directory under the names main.tex expects (\figorph{fig_*}).
set -euo pipefail
cd "$(dirname "$0")"
OUT=../../figures            # paper/figures
mkdir -p "$OUT"

PAIRS="
fig01_problem:fig_problem
fig02_architecture:fig_architecture
fig03_lifecycle:fig_lifecycle
fig04_controller:fig_controller
fig05_queue_relocation:fig_queue_relocation
fig06_contention:fig_contention
fig07_principles:fig_principles
fig08_capacity_id:fig_capacity_schem
fig09_realmcp:fig_realmcp
fig10_landscape:fig_landscape
fig11_whyfail:fig_whyfail
"

n=0
for pair in $PAIRS; do
  src="${pair%%:*}"; dst="${pair##*:}"
  tectonic "$src.tex" >/dev/null 2>&1
  cp -f "$src.pdf" "$OUT/$dst.pdf"
  echo "  $src -> figures/$dst.pdf"
  n=$((n+1))
done
echo "done: $n figures rebuilt"
