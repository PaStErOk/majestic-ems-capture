"""Единая точка распознавания кадра: действие (по тексту) + наличие bodycam.

Windows OCR на некоторых кадрах (яркое небо, много цветного текста) читает оригинал плохо,
но нормально читает ту же картинку после предобработки. Поэтому, если по оригиналу не
получилось найти действие или bodycam, пробуем варианты предобработки и берём недостающее.
Повторный скрин того же кадра ничего бы не дал — сбой воспроизводится на самой картинке."""
import classify
import ocr


def analyze(img, cfg, need_action: bool = True):
    """Возвращает (текст, действие, bodycam_ok). Текст — от варианта, давшего результат."""
    lang = cfg["ocr_lang"]
    exclude_boxes = cfg.get("exclude_boxes")
    toast_box = cfg.get("toast_box")
    need_bodycam = cfg.get("require_bodycam", True)

    text = ""
    action = None
    bodycam_ok = not need_bodycam

    for index, transform in enumerate((None,) + tuple(ocr.VARIANT_TRANSFORMS)):
        variant = img if transform is None else transform(img)
        result = ocr.recognize_full(variant, lang=lang)
        variant_text = ocr.text_from_result(result, variant.size, exclude_boxes, include_box=toast_box)
        if index == 0:
            text = variant_text

        if need_action and action is None:
            action = classify.detect_action(variant_text)
            if action is not None:
                text = variant_text

        if not bodycam_ok:
            bodycam_ok = ocr.bodycam_visible(result, variant.size, cfg["bodycam_crop"], cfg["bodycam_keywords"])

        if (action is not None or not need_action) and bodycam_ok:
            break

    return text, action, bodycam_ok
