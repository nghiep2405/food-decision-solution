#!/usr/bin/env bash
set -euo pipefail

REPORT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPORT_ROOT"
mkdir -p build

for tool in pdflatex bibtex; do
  command -v "$tool" >/dev/null 2>&1 || {
    echo "Missing $tool. Install TinyTeX or TeX Live." >&2
    exit 1
  }
done

pdflatex -interaction=nonstopmode -halt-on-error -file-line-error -output-directory=build main.tex
bibtex build/main
pdflatex -interaction=nonstopmode -halt-on-error -file-line-error -output-directory=build main.tex
pdflatex -interaction=nonstopmode -halt-on-error -file-line-error -output-directory=build main.tex
cp build/main.pdf Report.pdf
echo "PDF: $REPORT_ROOT/Report.pdf"

