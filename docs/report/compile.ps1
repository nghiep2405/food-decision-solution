$ErrorActionPreference = 'Stop'

$reportRoot = $PSScriptRoot
$buildRoot = Join-Path $reportRoot 'build'
New-Item -ItemType Directory -Force -Path $buildRoot | Out-Null

if (-not (Get-Command 'pdflatex' -ErrorAction SilentlyContinue)) {
    throw 'Missing pdflatex. Install TinyTeX, TeX Live, or MiKTeX and add it to PATH.'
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

    $auxPath = Join-Path $buildRoot 'main.aux'
    $hasCitations = Select-String `
        -LiteralPath $auxPath `
        -SimpleMatch '\citation' `
        -Quiet

    if ($hasCitations) {
        if (-not (Get-Command 'bibtex' -ErrorAction SilentlyContinue)) {
            throw 'Missing bibtex. Install TinyTeX, TeX Live, or MiKTeX and add it to PATH.'
        }

        & bibtex build/main
        if ($LASTEXITCODE -ne 0) {
            throw "BibTeX failed. See $buildRoot\main.blg."
        }
    }
    else {
        foreach ($staleFile in @('main.bbl', 'main.blg')) {
            $stalePath = Join-Path $buildRoot $staleFile
            if (Test-Path -LiteralPath $stalePath) {
                Remove-Item -LiteralPath $stalePath -Force
            }
        }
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

