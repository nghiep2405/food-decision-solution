# Food Decision data workspace

- `raw/` and `processed/` contain the original development fixtures.
- `datasets/q1-q5-2026/` is the packaged 20-restaurant dataset for Quận 1 and Quận 5.
- `collect_data/` contains collection, OCR, validation and packaging evidence.
- `food_decision.db` is generated locally and ignored by Git.

Seed the final dataset from `backend`:

```powershell
.\.venv\Scripts\python.exe -m app.data.seed_db --fixture-root data\datasets\q1-q5-2026 --reset
```

Restaurant records are OSM-derived, menus come from Faculty AI Visual OCR plus
manual verification, and reviews are labelled evaluation fixtures rather than
real customer reviews. Read `docs/DATASET_Q1_Q5_2026.md` before reuse.
