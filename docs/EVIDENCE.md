# Git Evidence

This file is updated after the Git exercises so the exact commit hashes remain auditable.

## Repository snapshot

```text
Pending final verification.
```

## Merge conflict

```text
Starting commit: b68045d
Branch A commit: 4ceaa6c - W07 update home title from branch A
Branch B commit: 3e0db0d - W07 update home title from branch B

Conflict produced by:
git merge --no-ff feature/update-title-b

Git reported:
CONFLICT (content): Merge conflict in site/index.html
Automatic merge failed; fix conflicts and then commit the result.

Resolution:
The final heading keeps "Hôm nay ăn gì ở Sài Gòn?" and the merge is completed
without deleting either parent commit.

Resolution commit: c9c81de - W07 resolve home title merge conflict
```

## Revert

```text
Faulty commit:
f81bf43266b9b9ec45a71ba7614873d32148931e
W07 introduce invalid navigation link for revert exercise

Command:
git revert f81bf43266b9b9ec45a71ba7614873d32148931e

Revert commit:
ff8ca6c02da45bb884df73a490ba0192ad746c7c
Revert "W07 introduce invalid navigation link for revert exercise"

Result:
The invalid missing-home.html link was replaced by the original index.html link.
Both commits remain in the history.
```

## Interface evidence

- `docs/images/home-desktop.png` - desktop home page.
- `docs/images/budget-responsive.png` - responsive budget calculator.

## Release

```text
Pending tag and deployment verification.
```

