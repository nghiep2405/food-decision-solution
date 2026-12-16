# Menu OCR pseudocode

```text
PROCESS_MENU_UPLOAD(restaurant_id, image, method, optional_crop)
    verify that restaurant_id exists
    verify MIME type is JPEG, PNG, or WebP
    verify image is non-empty, <= 10 MB, decodable,
           and MIME type matches actual image format
    if optional_crop exists:
        validate crop coordinates and prepare selected image region
    else:
        use the original image

    verify Faculty AI configuration
    save original image and create pending OCR run

    TRY
        IF method is Visual:
            send image to Faculty AI using visual prompt
            source_type <- ocr_visual
        ELSE:
            text <- Tesseract(image, language="vie+eng")
            IF text is empty:
                raise OCR input error
            send text to Faculty AI text structurer
            source_type <- ocr_text_pipeline

        verify response is a JSON object containing an items list
        menu <- normalize_menu_output(response, source_type)
        save raw evidence, normalized JSON, latency, and unverified draft
        return menu
    CATCH OCR/provider/validation error:
        save failed run status and error information
        return an error

VERIFY_MENU_DRAFT(draft, user_edits)
    verify item and variant IDs match the draft
    validate edited names and exact/ranged prices
    create a new verified menu version
    record field-level before/after corrections
    preserve the original OCR draft
    return verified version
```

**Important:** the benchmark did not exercise an automatic Visual-to-Text switch. The Text Pipeline is a separately selectable secondary method; do not draw an automatic fallback arrow as if it were implemented.
