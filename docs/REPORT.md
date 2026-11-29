# PROJECT REPORT - SAIGON FOOD DECISION

## 1. Project Overview

Saigon Food Decision is a static five-page website that helps users discover restaurants, select dishes, and estimate a shared meal budget. The website is implemented with HTML, CSS, and vanilla JavaScript, with no backend or database requirement.

- Repository: <https://github.com/nghiep2405/food-decision-solution>
- GitHub Pages: <https://nghiep2405.github.io/food-decision-solution/>
- Release: `v1.0.0`

### Submission note

The assignment workflow was completed using one GitHub account because additional accounts were unavailable. Separate branches simulate independent roles, but the report does not present self-review as an independent team review.

## 2. Contributions

| Account | Assigned tasks | Contributions | Evidence |
|---|---|---|---|
| `nghiep2405` | Tasks 1-7 | Website, branches, commits, conflict exercise, revert exercise, documentation, release and deployment | Repository history, Pull Requests, tag and Pages workflow |

## 3. Implementation and Evidence

### Task 1 - Repository and commits

**Work completed:** Prepared the repository, five HTML pages, root `README.md`, `.gitignore`, and `CHANGELOG.md`. Commits use clear messages and contain focused changes.

**Evidence:**

```text
git status
git log --oneline --decorate --graph
git show <commit>
git diff <commit>^ <commit>
```

**Result:** The complete project and documentation are version-controlled without secrets or generated dependencies.

### Task 2 - Branches

**Work completed:** Existing project feature branches are retained. Additional focused branches are used for documentation, the title-conflict exercise, and the revert exercise.

**Evidence:**

```text
git branch --all
```

**Result:** The repository contains more than five feature branches and changes are isolated by purpose.

### Task 3 - Pull Requests

**Work completed:** Pull Requests are used to integrate feature work. The repository already contains merged Pull Requests, and the final submission adds focused release-related Pull Requests where remote access permits.

**Evidence:** <https://github.com/nghiep2405/food-decision-solution/pulls?q=is%3Apr>

**Result:** Changes can be inspected as diffs before integration. Because only one account was available, independent approval cannot be represented truthfully.

### Task 4 - Merge conflict

**Work completed:** Two branches created from the same starting commit change the same home-page heading differently. The first branch is integrated, the second then produces a conflict, and the conflict is resolved explicitly.

**Evidence:** See `docs/EVIDENCE.md` for exact commit hashes and command output.

**Result:** The final heading is selected intentionally and the resolution is preserved in Git history.

### Task 5 - Revert a commit

**Work completed:** A commit intentionally points the home navigation item to an invalid file. A subsequent `git revert` restores the correct link without deleting history.

**Evidence:** See `docs/EVIDENCE.md` for the faulty and revert commit hashes.

**Result:** Navigation works again, while both the mistake and correction remain auditable.

### Task 6 - Release and deployment

**Work completed:** Updated the project documentation, prepared tag `v1.0.0`, and added a GitHub Actions workflow that deploys the `site/` folder to GitHub Pages.

**Evidence:**

- Workflow: `.github/workflows/deploy-pages.yml`
- Release tag: <https://github.com/nghiep2405/food-decision-solution/releases/tag/v1.0.0>
- Published website: <https://nghiep2405.github.io/food-decision-solution/>

**Result:** The project is prepared as a reproducible static release.

### Task 7 - Markdown report

**Work completed:** Created this report at `docs/REPORT.md`, linked it from the root README, and separated report updates into meaningful commits during the Git exercise.

**Evidence:** Commit history for `docs/REPORT.md` and supporting material in `docs/EVIDENCE.md`.

**Result:** The report is readable directly on GitHub and can be updated with the repository.

## 4. Functional checklist

- [x] At least five meaningful HTML pages.
- [x] Every page is connected through navigation links.
- [x] No framework, backend, or database is required for the submitted static site.
- [x] Responsive interface for desktop and mobile.
- [x] Restaurant filter works in the browser.
- [x] Menu selection calculates a total.
- [x] Budget calculator divides the bill among users.
- [x] README, `.gitignore`, changelog and Markdown report are present.
- [x] Conflict and revert workflows are documented.
- [x] GitHub Pages deployment workflow is present.

## 5. Conclusion

The project demonstrates how Git and GitHub can manage a small software project from implementation through release. The repository retains evidence of normal development events, including branches, meaningful commits, a conflict, a reverted error, documentation, and a tagged deployment.

