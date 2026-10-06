#!/bin/bash
# MCP-QoS figure pipeline: convert user images -> slots, compile v3 TikZ, ship, rebuild paper.
set -uo pipefail
ROOT=~/Downloads/MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures-main
IMG=~/Downloads/"mcp images"
FIGS="$ROOT/paper/figures"
TEXF="$ROOT/paper/tex/figs"

echo "== 1/5 convert user images =="
cd "$IMG" || exit 1
sips -s format pdf *06_22_52*.png --out "$FIGS/fig_problem.pdf"          >/dev/null && echo "  fig_problem          <- 06_22_52"
sips -s format pdf *06_31_25*.png --out "$FIGS/fig_queue_relocation.pdf" >/dev/null && echo "  fig_queue_relocation <- 06_31_25"
sips -s format pdf *06_37_49*.png --out "$FIGS/fig_whyfail.pdf"          >/dev/null && echo "  fig_whyfail          <- 06_37_49"
sips -s format pdf *06_48_07*.png --out "$FIGS/fig_contention.pdf"       >/dev/null && echo "  fig_contention       <- 06_48_07"
sips -s format pdf *06_53_50*.png --out "$FIGS/fig_lifecycle.pdf"        >/dev/null && echo "  fig_lifecycle        <- 06_53_50"

echo "== 2/5 compile v3 TikZ (slots not covered by images) =="
cd "$TEXF" || exit 1
for f in fig02_architecture fig04_controller fig07_principles fig08_capacity_id fig09_realmcp fig10_landscape; do
  rm -f "$f.pdf"
  if tectonic "$f.tex" >"/tmp/$f.log" 2>&1 && [ -f "$f.pdf" ]; then echo "  OK  $f"
  else echo "  ERR $f"; grep -m2 -iE 'error|undefined|! ' "/tmp/$f.log"; fi
done

echo "== 3/5 install TikZ outputs (never touching the 5 image slots or f1_degradation) =="
cp -f fig02_architecture.pdf "$FIGS/fig_architecture.pdf"   && echo "  fig_architecture"
cp -f fig04_controller.pdf   "$FIGS/fig_controller.pdf"     && echo "  fig_controller"
cp -f fig07_principles.pdf   "$FIGS/fig_principles.pdf"     && echo "  fig_principles"
cp -f fig08_capacity_id.pdf  "$FIGS/fig_capacity_schem.pdf" && echo "  fig_capacity_schem"
cp -f fig09_realmcp.pdf      "$FIGS/fig_realmcp.pdf"        && echo "  fig_realmcp"
cp -f fig10_landscape.pdf    "$FIGS/fig_landscape.pdf"      && echo "  fig_landscape"

echo "== 4/5 sync mirror =="
cp -f "$FIGS"/*.pdf "$ROOT/paper/tex/figures/" && echo "  mirror synced"

echo "== 5/5 rebuild paper (2 passes) =="
cd "$ROOT/paper/tex" || exit 1
tectonic main.tex >/tmp/paper1.log 2>&1
tectonic main.tex >/tmp/paper2.log 2>&1
echo "  hard errors : $(grep -icE '^error|! |fatal' /tmp/paper2.log)"
echo "  undefined   : $(grep -cE 'undefined' /tmp/paper2.log)"
echo "  placeholders: $(grep -icE 'figure placeholder' /tmp/paper2.log)"
echo "  ?? in PDF   : $(pdftotext main.pdf - 2>/dev/null | grep -c '??')"
echo "  pages       : $(pdfinfo main.pdf 2>/dev/null | awk '/Pages/{print $2}')"
echo "ALL-DONE"
