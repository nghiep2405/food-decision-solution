# Menu OCR evaluation summary — for Section 6 integration

**Feature owner:** Lê Đặng Nhựt Anh  
**Primary evidence:** `docs/evaluation/final/FINAL03_OCR_Live_Faculty_AI_Evaluation.md`  
**Detailed evidence:** `docs/evaluation/final-03-menu-ocr/live-faculty-ai/`

## Dataset and method

- 20 menu images: 5 development images and 15 holdout images.
- Four configurations: Visual Full, Visual Crop, Text Full, and Text Crop.
- 80 independent runs in total (20 images × 4 configurations).
- Configured model: `Qwen-27B`; prompt versions: `visual-v1` and `text-v1`.
- Visual AI sends the image directly to Faculty AI.
- Text Pipeline runs Tesseract `vie+eng`, then asks Faculty AI to structure the extracted text.
- Both paths use the same `normalize_menu_output()` function and produce the `NormalizedMenu` contract.

## Holdout results

| Configuration | Common-target F1 | Price accuracy | Valid JSON / normalization | Success | Mean latency | P95 latency |
|---|---:|---:|---:|---:|---:|---:|
| Visual Full | 96.30% | 96.30% | 100% | 15/15 | 29,816.94 ms | 32,031.17 ms |
| Visual Crop | **97.53%** | **97.53%** | 100% | 15/15 | 26,971.33 ms | 31,821.25 ms |
| Text Full | 84.72% | 75.31% | 86.67% | 13/15 | 23,642.66 ms | 30,100.09 ms |
| Text Crop | 84.93% | 76.54% | 86.67% | 13/15 | 21,410.67 ms | 30,421.05 ms |

Across all 20 images, common-target F1 was 96.30%, 97.22%, 86.87%, and 87.00%, respectively.

## Interpretation and implementation decision

1. Visual Crop had the strongest holdout F1 and price accuracy (97.53%) and the lower mean latency of the two Visual AI configurations.
2. The deployment default remains **Visual Full** for a complete uploaded menu image. This decision was fixed using the development set before holdout results were examined.
3. **Visual Crop** is used when the user explicitly selects a menu region. Its holdout result is evidence for this mode, not a reason to silently change the preselected default.
4. Text Full and Text Crop are secondary options when Visual AI is unavailable and require user review.

## Manual review, failures, and limitations

- 76/80 runs succeeded; 4/80 failed; no fallback runs were recorded.
- All four failures were Text Pipeline runs on rotated images `11_rotated` and `12_rotated`, in both full and crop configurations. Tesseract did not produce useful text before the Faculty AI structuring step.
- All 40 Visual AI outputs were manually reviewed. Visual Full had 4 total edits (0.20 per output) and 10.81 seconds mean review time; Visual Crop had 2 total edits (0.10 per output) and 7.75 seconds mean review time.
- Text Pipeline outputs were not fully manually reviewed; do not imply equal manual verification coverage.
- One small naming disagreement was recorded for `13_low-light / visual-crop`: “Cháo thịt băm” versus “Cháo thịt bằm”.
- The benchmark does not establish API cost or generalization to every real-world menu image.
- Automatic Visual-to-Text switching was not tested. Text Pipeline is a proposed secondary/fallback option, not a verified automatic fallback behavior.

## Suggested concise paragraph for Section 6

The Menu OCR evaluation compared Visual AI and a Tesseract-based Text Pipeline on 20 menu images (five development and 15 holdout), using four full/crop configurations and 80 independent runs with Faculty AI `Qwen-27B`. On the holdout set, Visual Crop achieved the highest common-target F1 and price accuracy (97.53%), while Visual Full achieved 96.30% for both metrics; both Visual configurations produced valid normalized outputs in all 15 holdout cases. Text Full and Text Crop achieved lower F1 (84.72% and 84.93%) and price accuracy (75.31% and 76.54%), with 13/15 successful runs each. Four Text Pipeline failures occurred on two rotated images because Tesseract produced no useful input. All 40 Visual AI outputs were manually reviewed, whereas Text Pipeline outputs were not fully reviewed. Visual Full remains the default for complete menu uploads because the deployment decision was made from development data before holdout evaluation; Visual Crop is reserved for user-selected regions. The benchmark does not prove API-cost advantages, broad real-world generalization, or an automatic Visual-to-Text fallback.

