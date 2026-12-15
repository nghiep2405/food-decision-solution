# Food Decision System - Project Report

The report uses the same modular LaTeX workflow as the reference GitHub project: one entry file, separate section files, BibTeX references, a figures directory, and reproducible PowerShell/Bash build scripts. The page layout and cover follow the accepted Group 06 midterm application report.

## Structure

```text
docs/report/
├── main.tex
├── sections/
│   ├── 01-team-contributions.tex
│   ├── 02-problem-definition.tex
│   ├── 03-computational-thinking.tex
│   ├── 04-algorithm-design.tex
│   ├── 05-application-development.tex
│   └── 06-testing-improvements.tex
├── appendices/appendix-a.tex
├── references/references.bib
├── figures/
├── compile.ps1
└── compile.sh
```

The six numbered sections match the official Project Report Outline.

## Build on Windows

Install MiKTeX once:

```powershell
winget install --id MiKTeX.MiKTeX --exact
```

Open **MiKTeX Console** once, finish the initial setup, and install the available updates.

Close and reopen PowerShell. Alternatively, refresh `PATH` in the current window:

```powershell
$env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
```

Then run from the repository root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\docs\report\compile.ps1
```

Output: `docs/report/Report.pdf`. On the first build, allow MiKTeX to install missing LaTeX packages when prompted.

## Build on Linux, macOS, or Git Bash

```bash
bash docs/report/compile.sh
```

## Prism or Overleaf

Upload the complete `docs/report/` folder, set `main.tex` as the main document, and compile with pdfLaTeX. Keep all figure paths relative to `figures/`.

## Writing rules

- Write in English.
- Replace every visible `TODO` before submission.
- Support contributions with Jira/Git/logbook references.
- Give every table and figure a caption, label, and discussion in the text.
- Report dataset origin, sample size, metric definition, model/prompt version, timeout, and fallback for every evaluation.
- Keep detailed raw results in the appendix; keep the main report concise.
- Do not include API keys, `.env`, private credentials, or unverified claims.

Find unfinished placeholders:

```powershell
rg -n "TODO|TBD|Figure placeholder" docs/report
```

Before submission, rename or copy the compiled artifact to `[Group 06]/Report.pdf` and package it with `Slide.pdf`, `Video Link.txt`, and `Github Link.txt`.

