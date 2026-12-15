$ErrorActionPreference = 'Stop'

$reportRoot = $PSScriptRoot
$buildRoot = Join-Path $reportRoot 'build'
New-Item -ItemType Directory -Force -Path $buildRoot | Out-Null

foreach ($tool in @('pdflatex', 'bibtex')) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw "Missing $tool. Install TinyTeX, TeX Live, or MiKTeX and add it to PATH."
    }
}

function Invoke-PdfLatex {
    & pdflatex `
        -interaction=nonstopmode `
        -halt-on-error `
        -file-line-error `
        -output-directory=build `
        main.tex
    if ($LASTEXITCODE -ne 0) {
        throw "pdflatex failed. See $buildRoot\main.log."
    }
}

Push-Location -LiteralPath $reportRoot
try {
    Invoke-PdfLatex
    & bibtex build/main
    if ($LASTEXITCODE -ne 0) {
        throw "BibTeX failed. See $buildRoot\main.blg."
    }
    Invoke-PdfLatex
    Invoke-PdfLatex
    Copy-Item -LiteralPath (Join-Path $buildRoot 'main.pdf') `
        -Destination (Join-Path $reportRoot 'Report.pdf') `
        -Force
    Write-Output "PDF: $(Join-Path $reportRoot 'Report.pdf')"
}
finally {
    Pop-Location
}

