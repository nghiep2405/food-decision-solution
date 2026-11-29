# Saigon Food Decision

Saigon Food Decision is a small static website that helps users discover food, view a sample menu, and estimate a meal budget. The project is intentionally simple: its main purpose is to demonstrate a complete Git and GitHub workflow.

## Website pages

1. `index.html` - project home page.
2. `discover.html` - restaurant discovery and filtering.
3. `menu.html` - sample menu and dish selection.
4. `budget.html` - meal budget calculator.
5. `about.html` - project and Git workflow summary.

Every page is connected through the same navigation bar. No backend, database, framework, or API key is required.

## Run locally

Open `site/index.html` directly in a browser, or serve the folder locally:

```powershell
python -m http.server 8080 --directory site
```

Then open <http://127.0.0.1:8080>.

## Git workflow

- Features are developed on separate branches.
- Changes are integrated through Pull Requests.
- Meaningful commits are kept in the repository history.
- A conflict-resolution exercise and a `git revert` exercise are documented in the report.
- The release is marked with tag `v1.0.0`.

This submission uses one GitHub account to simulate the required roles because additional accounts were unavailable. The limitation is recorded transparently rather than presenting a self-review as an independent review.

## Documentation

- [Project report](docs/REPORT.md)
- [Changelog](CHANGELOG.md)

## Deployment

The static website is deployed with GitHub Pages from the `site/` directory by the workflow in `.github/workflows/deploy-pages.yml`.

Expected URL: <https://nghiep2405.github.io/food-decision-solution/>

## Repository

<https://github.com/nghiep2405/food-decision-solution>

